"""Arranges Experiments: the Setup part through the real Setup module, and the rest in the shared tables, the way the Brainstorm, Review and
Clustering modules will once they exist."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from itertools import count
from pathlib import Path

from sqlalchemy import Engine
from sqlmodel import Session, SQLModel

from chooser.db import Cluster, Decision, Experiment, Item, Stage, make_engine
from chooser.judging import Judging
from chooser.setup import AddParticipant, AxisConfig, Config, Configure, Join, Me, SetRole, Setup
from chooser.stage import Controls, Stages

EXP = "exp"
T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def new_engine(path: Path) -> Engine:
    engine = make_engine(f"sqlite:///{path}")
    SQLModel.metadata.create_all(engine)
    return engine


def arrange(  # noqa: PLR0913 - test-data builder; every argument is an optional keyword
    engine: Engine,
    *,
    items: Sequence[str] = ("x", "y", "z"),
    clusters: Mapping[str, Sequence[str]] | None = None,
    axes: Sequence[tuple[str, str]] = (("sad", "Which made you more sad?"),),
    participants: Sequence[str] = ("ann", "bob"),
    not_contributing: Sequence[str] = (),
    not_joined: Sequence[str] = (),
    minimum_quota: int = 0,
    decisions: Mapping[str, Decision] | None = None,
    stage: Stage = "clustering",
    experiment: str = EXP,
    consent: bool | None = True,
) -> Mapping[str, Me]:
    """An Experiment, in Clustering unless `stage` says otherwise, with its Setup part made through the real Setup module. Each text in `items` is an
    unclustered Item; the Stage module makes the Candidates when it advances to Judging. Returns each Participant, by id.

    The first Participant is the creator, a Facilitator; those in `not_contributing` are Facilitators who opted out. Ids are the lowercased names.
    Every Participant has joined, giving `consent` where it is asked for, unless listed in `not_joined`. Every Item is Accepted unless `decisions`
    says otherwise. Items are created one second apart, in the order given.
    """
    setup = Setup(engine, lambda _e, _ev: None, lambda: T0, ai_provider="Test AI", new_id=str.lower)
    creator, *others = (*participants, *not_contributing)
    first = setup.who(setup.create(experiment, creator.title()).token, experiment)
    setup.change(first, Configure(Config(tuple(AxisConfig(n, p, "less", "more") for n, p in axes), minimum_quota), revision=0))
    for p in others:
        setup.change(first, AddParticipant(p.title(), facilitator=p in not_contributing))
    view = setup.view(first)
    for p in not_contributing:
        view = setup.change(first, SetRole(p, facilitator=True, contributing=False))
    people = {p.id: setup.who(p.token, experiment) for p in view.people if p.token is not None}  # the creator is a Facilitator, so every token is set
    for p, me in people.items():
        if p not in not_joined:
            people[p] = setup.change(me, Join(ai_consent=consent)).me

    decided = decisions or {}
    created = count()

    def item(text: str, cluster_id: str | None = None) -> Item:
        return _item(experiment, text, T0 + timedelta(seconds=next(created)), decided.get(text, "accepted"), cluster_id)

    with Session(engine) as s:
        s.get_one(Experiment, experiment).stage = stage
        for text in items:
            s.add(item(text))
        for name, texts in (clusters or {}).items():
            s.add(Cluster(id=f"k-{name}", experiment_id=experiment, name=name))
            s.flush()
            for text in texts:
                s.add(item(text, f"k-{name}"))
        s.commit()
    return people


def add_item(engine: Engine, text: str, *, experiment: str = EXP, author: str | None = None) -> None:
    """An Accepted, unclustered Item, added after `arrange`, the way Brainstorm and Review will."""
    with Session(engine) as s:
        s.add(_item(experiment, text, T0, "accepted", None, author=author))
        s.commit()


def _item(experiment: str, text: str, created_at: datetime, decision: Decision, cluster_id: str | None, *, author: str | None = None) -> Item:  # noqa: PLR0913 - test-data builder
    return Item(id=f"i-{text}", experiment_id=experiment, text=text, created_at=created_at, decision=decision, cluster_id=cluster_id, author_id=author)


def move_stage(engine: Engine, judging: Judging, to: Stage, *, experiment: str = EXP) -> Controls:
    """Moves through the real Stage module, confirming any loss of Judgements."""
    stages = _stages(engine, judging)
    return stages.move(experiment, to, stages.controls(experiment).revision, confirmed=True)


def advance_until(engine: Engine, judging: Judging, stage: Stage, *, experiment: str = EXP) -> None:
    """Advances one Stage at a time until the Experiment is in `stage`."""
    stages = _stages(engine, judging)
    controls = stages.controls(experiment)
    while controls.stage != stage and controls.advance is not None:
        controls = stages.move(experiment, controls.advance.to, controls.revision)


def _stages(engine: Engine, judging: Judging) -> Stages:
    return Stages(engine, judging, lambda _e, _ev: None)
