import pytest

from chooser.events import Event
from chooser.setup import AddParticipant, Invalid, Join, LastFacilitator, Me, NotFacilitator, NotFound, RemoveParticipant, SetRole, Setup, UnknownLink

from .builder import add, token_of


def test_a_facilitator_adds_a_participant_who_gets_their_own_link(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    view = setup.change(ann, AddParticipant("Bob"))

    assert [(p.id, p.name, p.facilitator, p.contributing, p.joined) for p in view.people] == [
        ("ann", "Ann", True, True, False),
        ("bob", "Bob", False, True, False),
    ]
    bob = setup.who(token_of(view.people, "bob"), "exp")
    assert (bob.participant, bob.facilitator) == ("bob", False)
    assert events == [("exp", Event("participant_status", participant="bob"))]


def test_a_participant_who_is_not_a_facilitator_sees_no_links_and_cannot_change_the_roster(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    bob = add(setup, ann, "Bob")
    events.clear()

    with pytest.raises(NotFacilitator) as raised:
        setup.change(bob, AddParticipant("Cat"))

    assert raised.value.view == setup.view(bob)
    assert [p.token for p in setup.view(bob).people] == [None, None]
    assert [p.name for p in setup.view(ann).people] == ["Ann", "Bob"]
    assert events == []


@pytest.mark.parametrize(("name", "problem"), [("  ", "name: empty"), (" ann ", "name: duplicate"), ("BOB", "name: duplicate")])
def test_a_participant_needs_a_name_no_one_else_in_the_experiment_has(setup: Setup, ann: Me, events: list[tuple[str, Event]], name: str, problem: str) -> None:
    before = setup.change(ann, AddParticipant("Bob"))
    events.clear()

    with pytest.raises(Invalid) as raised:
        setup.change(ann, AddParticipant(name))

    assert raised.value.problems == (problem,)
    assert raised.value.view == before == setup.view(ann)
    assert events == []


def test_names_are_stored_without_surrounding_whitespace(setup: Setup, ann: Me) -> None:
    assert [p.name for p in setup.change(ann, AddParticipant("  Bob ")).people] == ["Ann", "Bob"]


def test_removing_a_participant_kills_their_link_at_once(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    token = token_of(setup.change(ann, AddParticipant("Bob")).people, "bob")
    bob = setup.who(token, "exp")
    events.clear()

    view = setup.change(ann, RemoveParticipant("bob"))

    assert [p.id for p in view.people] == ["ann"]
    with pytest.raises(UnknownLink):
        setup.who(token, "exp")
    with pytest.raises(UnknownLink):
        setup.view(bob)
    with pytest.raises(UnknownLink):
        setup.change(bob, Join())
    assert events == [("exp", Event("participant_status", participant="bob"))]


def test_removing_someone_already_gone_changes_nothing_and_tells_no_one(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    setup.change(ann, AddParticipant("Bob"))
    before = setup.change(ann, RemoveParticipant("bob"))
    events.clear()

    assert setup.change(ann, RemoveParticipant("bob")) == before
    assert events == []


def test_a_participant_of_another_experiment_is_not_found(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    setup.create("Other", "Dan")

    with pytest.raises(NotFound) as raised:
        setup.change(ann, RemoveParticipant("dan"))

    assert raised.value.view == setup.view(ann)
    assert events == []


def test_the_last_facilitator_cannot_be_removed(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    setup.change(ann, AddParticipant("Bob"))
    events.clear()

    with pytest.raises(LastFacilitator) as raised:
        setup.change(ann, RemoveParticipant("ann"))

    assert raised.value.view == setup.view(ann)
    assert events == []


def test_a_facilitator_may_remove_themself_while_another_remains_and_their_link_dies_at_once(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    cat = add(setup, ann, "Cat", as_facilitator=True)
    events.clear()

    with pytest.raises(UnknownLink) as raised:
        setup.change(ann, RemoveParticipant("ann"))

    assert raised.value.view is None
    assert [(p.id, p.facilitator) for p in setup.view(cat).people] == [("cat", True)]
    assert events == [("exp", Event("participant_status", participant="ann"))]


def test_a_participant_made_a_facilitator_sees_every_link(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    bob = add(setup, ann, "Bob")
    events.clear()

    setup.change(ann, SetRole("bob", facilitator=True))

    assert all(p.token is not None and p.facilitator for p in setup.view(bob).people)
    assert setup.view(bob).me.facilitator
    assert events == [("exp", Event("participant_status", participant="bob"))]


def test_a_facilitator_may_opt_out_of_contributing(setup: Setup, ann: Me) -> None:
    view = setup.change(ann, SetRole("ann", facilitator=True, contributing=False))

    assert (view.me.facilitator, view.me.contributing) == (True, False)


def test_only_a_facilitator_may_opt_out_of_contributing(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    setup.change(ann, AddParticipant("Bob"))
    events.clear()

    with pytest.raises(Invalid) as raised:
        setup.change(ann, SetRole("bob", facilitator=False, contributing=False))

    assert raised.value.problems == ("contributing: only a Facilitator may opt out",)
    assert events == []


def test_the_last_facilitator_cannot_be_demoted(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    with pytest.raises(LastFacilitator) as raised:
        setup.change(ann, SetRole("ann", facilitator=False))

    assert raised.value.view == setup.view(ann)
    assert events == []


def test_a_facilitator_may_demote_themself_while_another_remains(setup: Setup, ann: Me) -> None:
    setup.change(ann, AddParticipant("Cat", facilitator=True))

    view = setup.change(ann, SetRole("ann", facilitator=False))

    assert (view.me.facilitator, [p.token for p in view.people]) == (False, [None, None])


def test_setting_the_role_someone_already_has_changes_nothing_and_tells_no_one(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    before = setup.change(ann, AddParticipant("Bob"))
    events.clear()

    assert setup.change(ann, SetRole("bob", facilitator=False)) == before
    assert events == []


@pytest.mark.parametrize("participant", ["dan", "nobody"])
def test_setting_the_role_of_someone_not_in_the_experiment_is_not_found(setup: Setup, ann: Me, participant: str) -> None:
    setup.create("Other", "Dan")

    with pytest.raises(NotFound) as raised:
        setup.change(ann, SetRole(participant, facilitator=True))

    assert raised.value.view == setup.view(ann)
