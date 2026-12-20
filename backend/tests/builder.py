"""Arranges Experiments: the Setup part through the real Setup module, Items through the real Items module, and Clusters and the Stage in the
shared tables, the way the Clustering and Stage modules would."""

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from itertools import count
from pathlib import Path

from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, select

from chooser.db import Cluster, Decision, Experiment, Item, Participant, Stage, make_engine
from chooser.items import Decide, Items, Write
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
    authors: Mapping[str, str] | None = None,
) -> Mapping[str, Me]:
    """An Experiment, in Clustering unless `stage` says otherwise, with its Setup part made through the real Setup module. Each text in `items` is an
    unclustered Item; the Stage module makes the Candidates when it advances to Judging. Returns each Participant, by id.

    The first Participant is the creator, a Facilitator; those in `not_contributing` are Facilitators who opted out. Ids are the lowercased names.
    Every Participant has joined, giving `consent` where it is asked for, unless listed in `not_joined`. Items are written and decided through the
    real Items module, by the Participant `authors` gives for the text or else the first Contributor by id, and are Accepted unless `decisions` says otherwise.
    Their ids are `i-<text>`, and they are created one second apart, in the order given, Clustered ones last. Clusters are written directly.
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

    clustered = (t for texts in (clusters or {}).values() for t in texts)
    _write_and_decide(engine, people, experiment, (*items, *clustered), decisions=decisions or {}, authors=authors or {})
    with Session(engine) as s:
        for name, texts in (clusters or {}).items():
            s.add(Cluster(id=f"k-{name}", experiment_id=experiment, name=name))
            s.flush()
            for text in texts:
                s.get_one(Item, f"i-{text}").cluster_id = f"k-{name}"
        s.commit()
    _set_stage(engine, experiment, stage)
    return people


def add_item(engine: Engine, text: str, *, experiment: str = EXP, author: str | None = None) -> None:
    """An Accepted, unclustered Item, added after `arrange` through the real Items module, written by `author` or else the first Contributor."""
    setup = Setup(engine, lambda _e, _ev: None, lambda: T0, ai_provider="Test AI")
    with Session(engine) as s:
        people = {p.id: setup.who(p.token, experiment) for p in s.exec(select(Participant).where(Participant.experiment_id == experiment))}
        stage = s.get_one(Experiment, experiment).stage
    _write_and_decide(engine, people, experiment, (text,), decisions={}, authors={text: author} if author else {}, clock=lambda: T0)
    _set_stage(engine, experiment, stage)


def _write_and_decide(  # noqa: PLR0913 - test-data builder
    engine: Engine,
    people: Mapping[str, Me],
    experiment: str,
    texts: Sequence[str],
    *,
    decisions: Mapping[str, Decision],
    authors: Mapping[str, str],
    clock: Callable[[], datetime] | None = None,
) -> None:
    """Writes each text in Brainstorm and decides it in Review, through the real Items module, leaving the Experiment in Review. The ids are
    `i-<text>`. With no Contributor, no one can write, so there are no Items."""
    by_id = sorted(people.values(), key=lambda me: me.participant)
    writer = next((me for me in by_id if me.contributing), None)
    if writer is None:
        return
    facilitator = next(me for me in by_id if me.facilitator)
    seconds = count()
    module = Items(engine, lambda _e, _ev: None, clock or (lambda: T0 + timedelta(seconds=next(seconds))), new_id=lambda text: f"i-{text}")
    _set_stage(engine, experiment, "brainstorm")  # directly: not_joined would block a real Advance
    for text in texts:
        module.change(people.get(authors.get(text, ""), writer), Write(text))
    _set_stage(engine, experiment, "review")
    view = module.view(facilitator)
    for decision in ("accepted", "rejected"):
        module.change(facilitator, Decide(tuple(i.seen for i in view.items if i.text in texts and decisions.get(i.text, "accepted") == decision), decision))


def _set_stage(engine: Engine, experiment: str, stage: Stage) -> None:
    with Session(engine) as s:
        s.get_one(Experiment, experiment).stage = stage
        s.commit()


def _facilitator(engine: Engine, experiment: str) -> Me:
    setup = Setup(engine, lambda _e, _ev: None, lambda: T0, ai_provider="Test AI")
    summary = next(e for e in setup.experiments() if e.id == experiment)
    return setup.who(summary.facilitators[0][1], experiment)


def move_stage(engine: Engine, judging: Judging, to: Stage, *, experiment: str = EXP) -> Controls:
    """Moves through the real Stage module, confirming any loss of Judgements."""
    stages = _stages(engine, judging)
    return stages.move(_facilitator(engine, experiment), to, stages.controls(experiment).revision, confirmed=True)


def advance_until(engine: Engine, judging: Judging, stage: Stage, *, experiment: str = EXP) -> None:
    """Advances one Stage at a time until the Experiment is in `stage`."""
    stages = _stages(engine, judging)
    controls = stages.controls(experiment)
    actor = _facilitator(engine, experiment)
    while controls.stage != stage and controls.advance is not None:
        controls = stages.move(actor, controls.advance.to, controls.revision)


def _stages(engine: Engine, judging: Judging) -> Stages:
    return Stages(engine, judging, lambda _e, _ev: None)
