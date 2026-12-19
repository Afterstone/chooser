import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.setup import AddParticipant, AxisConfig, Config, Configure, Join, Me, NotSetup, RemoveParticipant, SetRole, Setup
from chooser.stage import Blocker, Stages, Target

from ..builder import add_item
from .builder import MAD, SAD


def brainstorm(setup: Setup, stages: Stages, ann: Me) -> None:
    """Moves the ann's Experiment from Setup to Brainstorm through the real Stage module."""
    setup.change(ann, Configure(Config((SAD,)), revision=0))
    setup.change(ann, Join())
    stages.move(ann.experiment, "brainstorm", 0)


@pytest.mark.parametrize(
    "change",
    [
        Configure(Config((MAD,)), revision=1),
        AddParticipant("Bob"),
        RemoveParticipant("ann"),
        SetRole("ann", facilitator=True, contributing=False),
    ],
)
def test_setup_only_changes_are_refused_after_setup(
    setup: Setup, stages: Stages, ann: Me, events: list[tuple[str, Event]], change: Configure | AddParticipant | RemoveParticipant | SetRole
) -> None:
    brainstorm(setup, stages, ann)
    before = setup.view(ann)
    events.clear()

    with pytest.raises(NotSetup) as raised:
        setup.change(ann, change)

    assert raised.value.view == before == setup.view(ann)
    assert before.stage == "brainstorm"
    assert events == []


def test_setup_only_changes_work_again_after_going_back_to_setup(setup: Setup, stages: Stages, ann: Me) -> None:
    brainstorm(setup, stages, ann)
    stages.move(ann.experiment, "setup", 1)

    assert [p.name for p in setup.change(ann, AddParticipant("Bob")).people] == ["Ann", "Bob"]


def test_rejoining_after_setup_shows_the_current_stage(setup: Setup, stages: Stages, ann: Me, events: list[tuple[str, Event]]) -> None:
    brainstorm(setup, stages, ann)
    events.clear()

    assert setup.change(ann, Join()).stage == "brainstorm"
    assert events == []


def test_every_axis_label_reaches_later_stages(setup: Setup, stages: Stages, ann: Me) -> None:
    brainstorm(setup, stages, ann)

    assert setup.view(ann).config.axes == (AxisConfig("sad", "Which made you more sad?", "Not sad", "Very sad", id="sad"),)


def test_removing_an_author_keeps_their_items(engine: Engine, setup: Setup, stages: Stages, ann: Me) -> None:
    setup.change(ann, AddParticipant("Bob"))
    add_item(engine, "coffee", author="bob")
    add_item(engine, "tea", author="bob")

    setup.change(ann, RemoveParticipant("bob"))
    brainstorm(setup, stages, ann)
    controls = stages.move("exp", "review", 1)

    assert controls.advance is not None
    assert controls.advance.blockers == ()


def test_the_stage_module_sees_the_axes_contributors_and_joins_setup_wrote(setup: Setup, stages: Stages, ann: Me) -> None:
    assert stages.controls("exp").advance == Target("brainstorm", "advance", (Blocker("no_axis", 0, 1), Blocker("not_joined", 1, 0)), deletes_judgements=0)
    setup.change(ann, AddParticipant("Bob"))
    setup.change(ann, SetRole("ann", facilitator=True, contributing=False))
    setup.change(ann, RemoveParticipant("bob"))
    setup.change(ann, Configure(Config((SAD,)), revision=0))

    assert stages.controls("exp").advance == Target("brainstorm", "advance", (Blocker("no_contributor", 0, 1), Blocker("not_joined", 1, 0)), 0)

    setup.change(ann, SetRole("ann", facilitator=True))
    setup.change(ann, Join())

    assert stages.controls("exp").advance == Target("brainstorm", "advance", (), 0)
