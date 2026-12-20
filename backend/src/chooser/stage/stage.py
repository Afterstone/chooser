from typing import get_args

from sqlalchemy import Engine, func
from sqlmodel import Session, col, delete, select
from sqlmodel.sql.expression import SelectOfScalar

from chooser.db import JUDGING_STAGES, Axis, Candidate, Cluster, Experiment, Item, Participant, Stage, clears_judging, transaction
from chooser.events import Event, ExperimentId, Publish
from chooser.setup import Me, NotFacilitator, UnknownLink

from .types import Blocked, Blocker, BlockReason, ConfirmationRequired, Controls, NotFound, StageHook, StaleControls, Target, Unreachable

_ORDER: tuple[Stage, ...] = get_args(Stage.__value__)


class Stages:
    def __init__(self, engine: Engine, hook: StageHook, publish: Publish) -> None:
        self._engine = engine
        self._hook = hook
        self._publish = publish

    def controls(self, experiment: ExperimentId) -> Controls:
        with transaction(self._engine, write=False) as session:
            return _controls(session, _load(session, experiment), self._hook)

    def move(self, actor: Me, to: Stage, revision: int, *, confirmed: bool = False) -> Controls:
        experiment = actor.experiment
        with transaction(self._engine, write=True) as session:
            participant = session.get(Participant, actor.participant)
            if participant is None or participant.experiment_id != experiment:
                raise UnknownLink(None)
            if not participant.facilitator:
                raise NotFacilitator(None)
            stored = _load(session, experiment)
            before = stored.stage
            current = _controls(session, stored, self._hook)
            if revision != stored.stage_revision:
                if before == to:
                    return current  # a duplicate click: someone already made this move
                raise StaleControls(current)
            target = _target(current, to)
            if target is None:
                raise Unreachable(current)
            if target.blockers:
                raise Blocked(current)
            if target.deletes_judgements > 0 and not confirmed:
                raise ConfirmationRequired(current)
            if (before, to) == ("clustering", "judging"):
                session.add_all(_make_candidates(session, experiment))
            stored.stage = to
            stored.stage_revision += 1
            session.add(stored)
            session.flush()
            self._hook.stage_changed(session, experiment, before, to)
            if clears_judging(before, to):
                session.exec(delete(Candidate).where(col(Candidate.experiment_id) == experiment))
            controls = _controls(session, stored, self._hook)
        self._publish(experiment, Event("stage_changed"))
        return controls


def _load(session: Session, experiment: ExperimentId) -> Experiment:
    stored = session.get(Experiment, experiment)
    if stored is None:
        raise NotFound(None)
    return stored


def _reachable(before: Stage, to: Stage) -> bool:
    """Whether Go back may reach `to`: Setup can't be reached once Judging has started."""
    return not (before in JUDGING_STAGES and to == "setup")


def _target(controls: Controls, to: Stage) -> Target | None:
    return next((t for t in (controls.advance, *controls.go_back) if t is not None and t.to == to), None)


def _controls(session: Session, experiment: Experiment, hook: StageHook) -> Controls:
    """The one rule function: every Target and what blocks it, read in the caller's transaction."""
    stage = experiment.stage
    i = _ORDER.index(stage)
    judgements = hook.judgement_count(session, experiment.id) if stage in JUDGING_STAGES else 0
    advance = (
        Target(to=_ORDER[i + 1], direction="advance", blockers=_blockers(session, experiment.id, stage), deletes_judgements=0) if i + 1 < len(_ORDER) else None
    )
    go_back = tuple(
        Target(to=to, direction="go_back", blockers=(), deletes_judgements=judgements if clears_judging(stage, to) else 0)
        for to in reversed(_ORDER[:i])
        if _reachable(stage, to)
    )
    return Controls(stage=stage, revision=experiment.stage_revision, advance=advance, go_back=go_back)


def _blockers(session: Session, experiment: ExperimentId, stage: Stage) -> tuple[Blocker, ...]:
    """What stops an Advance from `stage`, in the order of `BlockReason`."""
    match stage:
        case "setup":
            participants = select(func.count()).select_from(Participant).where(Participant.experiment_id == experiment)
            blockers = (
                _at_least("no_axis", _count(session, select(func.count()).select_from(Axis).where(Axis.experiment_id == experiment)), 1),
                _at_least("no_contributor", _count(session, participants.where(col(Participant.contributing))), 1),
                _none_left("not_joined", _count(session, participants.where(col(Participant.joined_at).is_(None)))),
            )
        case "review":
            items = select(func.count()).select_from(Item).where(Item.experiment_id == experiment)
            blockers = (
                _none_left("pending_items", _count(session, items.where(Item.decision == "pending"))),
                _at_least("too_few_accepted", _count(session, items.where(Item.decision == "accepted")), 2),
            )
        case "clustering":
            blockers = (_at_least("too_few_candidates", len(_make_candidates(session, experiment)), 2),)
        case _:
            blockers = ()
    return tuple(b for b in blockers if b is not None)


def _at_least(reason: BlockReason, have: int, need: int) -> Blocker | None:
    return Blocker(reason, have, need) if have < need else None


def _none_left(reason: BlockReason, have: int) -> Blocker | None:
    return Blocker(reason, have, 0) if have > 0 else None


def _count(session: Session, query: SelectOfScalar[int]) -> int:
    return session.exec(query).one()


def _make_candidates(session: Session, experiment: ExperimentId) -> list[Candidate]:
    """Each Cluster with two or more Accepted Items, by name, then every other Accepted Item, in the order created."""
    accepted = list(
        session.exec(select(Item).where(Item.experiment_id == experiment, Item.decision == "accepted").order_by(col(Item.created_at), col(Item.id)))
    )
    clusters = session.exec(select(Cluster).where(Cluster.experiment_id == experiment).order_by(col(Cluster.name), col(Cluster.id)))
    qualifying = [c.id for c in clusters if sum(i.cluster_id == c.id for i in accepted) >= 2]  # noqa: PLR2004 - a Cluster has two or more Items
    singles = [i.id for i in accepted if i.cluster_id not in qualifying]
    return [
        *(Candidate(id=c, experiment_id=experiment, position=p, cluster_id=c) for p, c in enumerate(qualifying)),
        *(Candidate(id=i, experiment_id=experiment, position=len(qualifying) + p, item_id=i) for p, i in enumerate(singles)),
    ]
