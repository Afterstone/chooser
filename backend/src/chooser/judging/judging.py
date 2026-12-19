from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from threading import Lock

import numpy as np
from sqlalchemy import Engine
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

_JUDGING_STAGES = ("judging", "results")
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
        with Session(self._engine) as s:
            _check_turn(s, experiment, participant, axis)
            now = self._clock()
            events: list[Event] = []
            if isinstance(move, Judge) and _record(s, participant, axis, move, now):
                if move.outcome != "skip":
                    events.append(Event("confidence_updated", axis=axis))
                events.append(Event("participant_status", participant=participant))
            elif isinstance(move, SetDone) and _set_done(s, participant, axis, done=move.done):
                events.append(Event("participant_status", participant=participant))
            axes = _axes(s, experiment)
            current = next(a for a in axes if a.id == axis)
            pick = self._fit(current.strategy, current.log).next_comparison(participant, now, self._rng)
            shown = None
            if pick is not None:
                served_id = pick.reuse
                if served_id is None:
                    row = ServedRow(axis_id=axis, participant_id=participant, a=pick.a, b=pick.b, strategy=pick.strategy, version=pick.version, served_at=now)
                    s.add(row)
                    s.flush()
                    served_id = str(row.id)
                views = _candidate_views(s, experiment)
                shown = Shown(served=served_id, a=views[pick.a], b=views[pick.b])
            done = set(s.exec(select(AxisDoneRow.axis_id).where(AxisDoneRow.participant_id == participant)))
            s.commit()
        for event in events:
            self._publish(experiment, event)
        tabs = tuple(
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
        return Turn(axis=axis, prompt=current.prompt, comparison=shown, tabs=tabs)

    def dashboard(self, experiment: ExperimentId) -> Dashboard:
        with Session(self._engine) as s:
            _check_read(s, experiment)
            axes = _axes(s, experiment)
            participants = [
                (p.id, p.name)
                for p in s.exec(select(Participant).where(Participant.experiment_id == experiment, col(Participant.contributing)).order_by(col(Participant.id)))
            ]
            done = set(s.exec(select(AxisDoneRow.participant_id, AxisDoneRow.axis_id).where(col(AxisDoneRow.axis_id).in_([a.id for a in axes]))))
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
        with Session(self._engine) as s:
            _check_read(s, experiment)
            axes = _axes(s, experiment)
            views = _candidate_views(s, experiment)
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

    def stage_changed(self, session: Session, experiment: ExperimentId, before: Stage, after: Stage) -> None:
        if (before, after) == ("clustering", "judging"):
            strategy = self._strategies[self._default_strategy]
            minimum = session.get_one(Experiment, experiment).minimum_quota
            n_candidates = len(session.exec(select(Candidate.id).where(Candidate.experiment_id == experiment)).all())
            n_contributing = len(session.exec(select(Participant.id).where(Participant.experiment_id == experiment, col(Participant.contributing))).all())
            quota = max(strategy.suggested_quota(n_candidates, n_contributing), minimum)
            for axis in session.exec(select(Axis).where(Axis.experiment_id == experiment)):
                session.add(JudgingAxisRow(axis_id=axis.id, experiment_id=experiment, strategy=self._default_strategy, quota=quota))
        elif before in _JUDGING_STAGES and after not in _JUDGING_STAGES:
            axes = select(Axis.id).where(Axis.experiment_id == experiment)
            for table in (ServedRow, AxisDoneRow, JudgingAxisRow):
                session.exec(delete(table).where(col(table.axis_id).in_(axes)))


def _check_turn(s: Session, experiment: ExperimentId, participant: ParticipantId, axis: AxisId) -> None:
    exp = s.get(Experiment, experiment)
    p = s.get(Participant, participant)
    a = s.get(Axis, axis)
    if exp is None or p is None or a is None or p.experiment_id != experiment or a.experiment_id != experiment:
        raise NotFound(experiment, participant, axis)
    if exp.stage != "judging":
        raise NotJudging(experiment)
    if not p.contributing:
        raise NotContributing(participant)


def _check_read(s: Session, experiment: ExperimentId) -> None:
    exp = s.get(Experiment, experiment)
    if exp is None:
        raise NotFound(experiment)
    if exp.stage not in _JUDGING_STAGES:
        raise NotJudging(experiment)


def _set_done(s: Session, participant: ParticipantId, axis: AxisId, *, done: bool) -> bool:
    """Returns whether anything changed."""
    row = s.get(AxisDoneRow, (participant, axis))
    if done == (row is not None):
        return False
    if row is None:
        s.add(AxisDoneRow(participant_id=participant, axis_id=axis))
    else:
        s.delete(row)
    s.flush()
    return True


def _record(s: Session, participant: ParticipantId, axis: AxisId, move: Judge, now: datetime) -> bool:
    """Returns whether anything changed."""
    row = s.get(ServedRow, int(move.served)) if move.served.isdecimal() else None
    if row is None or row.participant_id != participant or row.axis_id != axis:
        raise UnknownComparison(move.served)
    if row.outcome == move.outcome:
        return False
    if row.outcome is not None:
        raise AlreadyJudged(move.served)
    row.outcome = move.outcome
    row.judged_at = now
    s.add(row)
    s.flush()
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


def _axes(s: Session, experiment: ExperimentId) -> list[_AxisState]:
    rows = s.exec(
        select(Axis, JudgingAxisRow)
        .join(JudgingAxisRow, col(JudgingAxisRow.axis_id) == Axis.id)
        .where(Axis.experiment_id == experiment)
        .order_by(col(Axis.position))
    )
    return [
        _AxisState(id=axis.id, name=axis.name, prompt=axis.prompt, strategy=j.strategy, quota=j.quota, log=_axis_log(s, experiment, axis.id))
        for axis, j in rows
    ]


def _axis_log(s: Session, experiment: ExperimentId, axis: AxisId) -> AxisLog:
    candidates = s.exec(select(Candidate.id).where(Candidate.experiment_id == experiment).order_by(col(Candidate.position)))
    rows = s.exec(select(ServedRow).where(ServedRow.axis_id == axis).order_by(col(ServedRow.served_at), col(ServedRow.id)))
    return AxisLog(candidates=tuple(candidates), served=tuple(_served(r) for r in rows))


def _served(r: ServedRow) -> Served:
    outcome: Outcome | None = r.outcome  # ty: ignore[invalid-assignment] - only "a", "b" or "skip" are ever stored
    return Served(
        id=str(r.id),
        participant=r.participant_id,
        a=r.a,
        b=r.b,
        strategy=r.strategy,
        version=r.version,
        served_at=r.served_at,
        outcome=outcome,
        judged_at=r.judged_at,
    )


def _candidate_views(s: Session, experiment: ExperimentId) -> dict[str, CandidateView]:
    items = list(s.exec(select(Item).where(Item.experiment_id == experiment)))
    item_text = {i.id: i.text for i in items}
    clusters = {c.id: c.name for c in s.exec(select(Cluster).where(Cluster.experiment_id == experiment))}
    views = {}
    for c in s.exec(select(Candidate).where(Candidate.experiment_id == experiment)):
        if c.cluster_id is not None:
            views[c.id] = CandidateView(id=c.id, name=clusters[c.cluster_id], items=tuple(i.text for i in items if i.cluster_id == c.cluster_id))
        else:
            views[c.id] = CandidateView(id=c.id, name=item_text[c.item_id], items=())  # ty: ignore[invalid-argument-type] - a Candidate is a Cluster or an Item
    return views
