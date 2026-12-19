from collections import OrderedDict
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from typing import get_args

import numpy as np
from sqlalchemy import Engine, func
from sqlmodel import Session, col, delete, select

from chooser.db import Axis, Candidate, Cluster, Experiment, Item, Participant, Stage
from chooser.ranking import AxisLog, Fit, Outcome, ParticipantId, RankingStrategy, Served

from ._tables import AxisDoneRow, JudgingAxisRow, ServedRow
from .types import (
    AlreadyJudged,
    AxisId,
    AxisProgress,
    AxisResult,
    AxisStatus,
    AxisSummary,
    CandidateResult,
    CandidateView,
    Dashboard,
    Event,
    ExperimentId,
    Judge,
    NotContributing,
    NotFound,
    NotJudging,
    ParticipantProgress,
    Publish,
    SetDone,
    Shown,
    Turn,
    UnknownComparison,
)

_JUDGING_STAGES: tuple[Stage, ...] = ("judging", "results")
_OUTCOMES: tuple[Outcome, ...] = get_args(Outcome.__value__)
_FADE_ABOVE = 0.5  # a Candidate Skipped in more than this share of its Judgements is drawn faded
_CACHED_FITS = 64


class Judging:
    def __init__(  # noqa: PLR0913 - the interface fixes these dependencies
        self,
        engine: Engine,
        strategies: Mapping[str, RankingStrategy],
        publish: Publish,
        clock: Callable[[], datetime],
        rng: np.random.Generator,
        *,
        default_strategy: str = "bayesian_bradley_terry",
    ) -> None:
        self._engine = engine
        self._strategies = strategies
        self._publish = publish
        self._clock = clock
        self._rng = rng
        self._default_strategy = default_strategy
        self._fits: OrderedDict[tuple[str, str, str], Fit] = OrderedDict()
        self._fits_lock = Lock()

    def turn(self, experiment: ExperimentId, participant: ParticipantId, axis: AxisId, move: Judge | SetDone | None = None) -> Turn:
        if isinstance(move, Judge) and move.outcome not in _OUTCOMES:
            raise ValueError(f"A Judgement is one of {_OUTCOMES}, not {move.outcome!r}")
        with self._transaction(write=True) as session:
            _check_turn(session, experiment, participant, axis)
            now = self._clock()
            events = _apply(session, participant, axis, move, now)
            axes = _axes(session, experiment)
            current = next(a for a in axes if a.id == axis)
            shown = self._serve(session, experiment, participant, current, now)
            done = set(session.exec(select(AxisDoneRow.axis_id).where(AxisDoneRow.participant_id == participant)))
        for event in events:
            self._publish(experiment, event)
        return Turn(axis=axis, prompt=current.prompt, comparison=shown, tabs=self._tabs(axes, participant, done))

    def dashboard(self, experiment: ExperimentId) -> Dashboard:
        with self._transaction(write=False) as session:
            _check_read(session, experiment)
            axes = _axes(session, experiment)
            contributing = select(Participant).where(Participant.experiment_id == experiment, col(Participant.contributing)).order_by(col(Participant.id))
            participants = [(p.id, p.name) for p in session.exec(contributing)]
            done = set(session.exec(select(AxisDoneRow.participant_id, AxisDoneRow.axis_id).where(col(AxisDoneRow.axis_id).in_([a.id for a in axes]))))
        return Dashboard(
            axes=tuple(AxisSummary(axis=a.id, name=a.name, quota=a.quota, confidence=self._fit(a.strategy, a.log).confidence) for a in axes),
            participants=tuple(
                ParticipantProgress(
                    participant=pid,
                    name=name,
                    per_axis={a.id: AxisProgress(answered=a.log.answered_count(pid), done=(pid, a.id) in done) for a in axes},
                )
                for pid, name in participants
            ),
        )

    def results(self, experiment: ExperimentId) -> tuple[AxisResult, ...]:
        with self._transaction(write=False) as session:
            _check_read(session, experiment)
            axes = _axes(session, experiment)
            views = _candidate_views(session, experiment)
        results = []
        for a in axes:
            fit = self._fit(a.strategy, a.log)
            skip_share = a.log.skip_share()
            ranked = sorted(
                (
                    CandidateResult(candidate=views[c], score=score, skip_share=skip_share[c], faded=skip_share[c] > _FADE_ABOVE)
                    for c, score in fit.scores.items()
                ),
                key=lambda r: -r.score.mean,
            )
            results.append(AxisResult(axis=a.id, confidence=fit.confidence, ranked=tuple(ranked)))
        return tuple(results)

    def stage_changed(self, session: Session, experiment: ExperimentId, before: Stage, after: Stage) -> None:
        if (before, after) == ("clustering", "judging"):
            strategy = self._strategies[self._default_strategy]
            minimum = session.get_one(Experiment, experiment).minimum_quota
            n_candidates = session.exec(select(func.count()).select_from(Candidate).where(Candidate.experiment_id == experiment)).one()
            n_contributing = session.exec(
                select(func.count()).select_from(Participant).where(Participant.experiment_id == experiment, col(Participant.contributing))
            ).one()
            quota = max(strategy.suggested_quota(n_candidates, n_contributing), minimum)
            for axis in session.exec(select(Axis).where(Axis.experiment_id == experiment)):
                session.add(JudgingAxisRow(axis_id=axis.id, strategy=self._default_strategy, quota=quota))
        elif before in _JUDGING_STAGES and after not in _JUDGING_STAGES:
            axes = select(Axis.id).where(Axis.experiment_id == experiment)
            for table in (ServedRow, AxisDoneRow, JudgingAxisRow):
                session.exec(delete(table).where(col(table.axis_id).in_(axes)))

    @contextmanager
    def _transaction(self, *, write: bool) -> Generator[Session]:
        """A write takes SQLite's write lock before reading anything, so writes run one at a time; a read sees one snapshot.

        Judging issues BEGIN itself rather than trusting the engine's configuration, so the ordering constraint holds for any engine.
        """
        with self._engine.connect() as connection:
            connection.execution_options(isolation_level="AUTOCOMMIT")  # stops the driver from issuing its own BEGIN
            connection.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
            with Session(bind=connection) as session:
                yield session
                session.flush()
            connection.commit()

    def _serve(self, session: Session, experiment: ExperimentId, participant: ParticipantId, axis: "_AxisState", now: datetime) -> Shown | None:
        """The ranking module's ordering constraint: fit, pick and insert inside the write transaction."""
        pick = self._fit(axis.strategy, axis.log).next_comparison(participant, now, self._rng)
        if pick is None:
            return None
        served_id = pick.reuse
        if served_id is None:
            row = ServedRow(axis_id=axis.id, participant_id=participant, a=pick.a, b=pick.b, strategy=pick.strategy, version=pick.version, served_at=now)
            session.add(row)
            session.flush()
            served_id = str(row.id)
        views = _candidate_views(session, experiment)
        return Shown(served=served_id, a=views[pick.a], b=views[pick.b])

    def _tabs(self, axes: list["_AxisState"], participant: ParticipantId, done: set[AxisId]) -> tuple[AxisStatus, ...]:
        """Computed after commit, so Confidence never holds the write lock."""
        return tuple(
            AxisStatus(
                axis=a.id,
                name=a.name,
                answered=a.log.answered_count(participant),
                quota=a.quota,
                done=a.id in done,
                confidence=self._fit(a.strategy, a.log).confidence,
            )
            for a in axes
        )

    def _fit(self, strategy_name: str, log: AxisLog) -> Fit:
        """Fits are pure in the log, so one is reused until the log changes. Confidence is computed once per Fit."""
        strategy = self._strategies[strategy_name]
        key = (strategy.name, strategy.version, log.fingerprint())
        with self._fits_lock:
            fit = self._fits.get(key)
            if fit is None:
                fit = self._fits[key] = strategy.fit(log)
                if len(self._fits) > _CACHED_FITS:
                    self._fits.popitem(last=False)
            else:
                self._fits.move_to_end(key)
        return fit


def _experiment_in(session: Session, experiment: ExperimentId, stages: tuple[Stage, ...]) -> None:
    found = session.get(Experiment, experiment)
    if found is None:
        raise NotFound(experiment)
    if found.stage not in stages:
        raise NotJudging(experiment)


def _check_turn(session: Session, experiment: ExperimentId, participant: ParticipantId, axis: AxisId) -> None:
    p = session.get(Participant, participant)
    a = session.get(Axis, axis)
    if p is None or a is None or p.experiment_id != experiment or a.experiment_id != experiment:
        raise NotFound(experiment, participant, axis)
    _experiment_in(session, experiment, ("judging",))
    if session.get(JudgingAxisRow, axis) is None:
        raise NotJudging(experiment)
    if not p.contributing:
        raise NotContributing(participant)


def _check_read(session: Session, experiment: ExperimentId) -> None:
    _experiment_in(session, experiment, _JUDGING_STAGES)


def _apply(session: Session, participant: ParticipantId, axis: AxisId, move: Judge | SetDone | None, now: datetime) -> list[Event]:
    """Applies the move and returns the events to publish after commit. A move that changes nothing publishes nothing."""
    if isinstance(move, Judge) and _record(session, participant, axis, move, now):
        status = Event("participant_status", participant=participant)
        return [status] if move.outcome == "skip" else [Event("confidence_updated", axis=axis), status]
    if isinstance(move, SetDone) and _set_done(session, participant, axis, done=move.done):
        return [Event("participant_status", participant=participant)]
    return []


def _set_done(session: Session, participant: ParticipantId, axis: AxisId, *, done: bool) -> bool:
    """Returns whether anything changed."""
    row = session.get(AxisDoneRow, (participant, axis))
    if done == (row is not None):
        return False
    if row is None:
        session.add(AxisDoneRow(participant_id=participant, axis_id=axis))
    else:
        session.delete(row)
    session.flush()
    return True


def _record(session: Session, participant: ParticipantId, axis: AxisId, move: Judge, now: datetime) -> bool:
    """Returns whether anything changed."""
    row = session.get(ServedRow, int(move.served)) if move.served.isdecimal() else None
    if row is None or row.participant_id != participant or row.axis_id != axis:
        raise UnknownComparison(move.served)
    if row.outcome == move.outcome:
        return False
    if row.outcome is not None:
        raise AlreadyJudged(move.served)
    row.outcome = move.outcome
    row.judged_at = now
    session.add(row)
    session.flush()
    return True


@dataclass(frozen=True)
class _AxisState:
    """One Axis as read inside a transaction, so it can be fitted after commit."""

    id: AxisId
    name: str
    prompt: str
    strategy: str
    quota: int
    log: AxisLog


def _axes(session: Session, experiment: ExperimentId) -> list[_AxisState]:
    rows = session.exec(
        select(Axis, JudgingAxisRow)
        .join(JudgingAxisRow, col(JudgingAxisRow.axis_id) == Axis.id)
        .where(Axis.experiment_id == experiment)
        .order_by(col(Axis.position))
    )
    return [
        _AxisState(
            id=axis.id,
            name=axis.name,
            prompt=axis.prompt,
            strategy=judging_axis.strategy,
            quota=judging_axis.quota,
            log=_axis_log(session, experiment, axis.id),
        )
        for axis, judging_axis in rows
    ]


def _axis_log(session: Session, experiment: ExperimentId, axis: AxisId) -> AxisLog:
    candidates = session.exec(select(Candidate.id).where(Candidate.experiment_id == experiment).order_by(col(Candidate.position)))
    rows = session.exec(select(ServedRow).where(ServedRow.axis_id == axis).order_by(col(ServedRow.served_at), col(ServedRow.id)))
    return AxisLog(candidates=tuple(candidates), served=tuple(_served(row) for row in rows))


def _served(row: ServedRow) -> Served:
    return Served(
        id=str(row.id),
        participant=row.participant_id,
        a=row.a,
        b=row.b,
        strategy=row.strategy,
        version=row.version,
        served_at=row.served_at,
        outcome=row.outcome,
        judged_at=row.judged_at,
    )


def _candidate_views(session: Session, experiment: ExperimentId) -> dict[str, CandidateView]:
    items = list(session.exec(select(Item).where(Item.experiment_id == experiment)))
    item_text = {i.id: i.text for i in items}
    clusters = {c.id: c.name for c in session.exec(select(Cluster).where(Cluster.experiment_id == experiment))}
    views = {}
    for c in session.exec(select(Candidate).where(Candidate.experiment_id == experiment)):
        if c.cluster_id is not None:
            views[c.id] = CandidateView(id=c.id, name=clusters[c.cluster_id], items=tuple(i.text for i in items if i.cluster_id == c.cluster_id))
        elif c.item_id is not None:
            views[c.id] = CandidateView(id=c.id, name=item_text[c.item_id], items=())
        else:
            raise ValueError(f"Candidate {c.id} is neither a Cluster nor an Item")
    return views
