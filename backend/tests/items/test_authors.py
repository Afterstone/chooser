from collections.abc import Mapping

import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.items import Delete, Edit, Endorse, Items, NotAllowed, NotFound, Seen, Tally, Write
from chooser.setup import Me, RemoveParticipant, Setup, UnknownLink
from chooser.stage import Stages

from ..builder import T0
from .builder import move, row


@pytest.fixture
def setup(engine: Engine) -> Setup:
    return Setup(engine, lambda _e, _ev: None, lambda: T0, ai_provider="Test AI")


@pytest.fixture
def bob_removed(items: Items, setup: Setup, people: Mapping[str, Me], stages: Stages) -> None:
    """Bob wrote "tea" and Ann "coffee", and Bob gave "coffee" a ✅ in Review. Then Bob was removed in Setup, and the Experiment is back in
    Brainstorm."""
    items.change(people["bob"], Write("tea"))
    items.change(people["ann"], Write("coffee"))
    move(stages, people["ann"], "review")
    items.change(people["bob"], Endorse(row(items.view(people["bob"]), "coffee").seen, value=True))
    move(stages, people["ann"], "setup")
    setup.change(people["ann"], RemoveParticipant("bob"))
    move(stages, people["ann"], "brainstorm")


@pytest.mark.usefixtures("bob_removed")
def test_a_removed_authors_items_stay_and_are_no_ones(items: Items, stages: Stages, people: Mapping[str, Me]) -> None:
    move(stages, people["ann"], "review")

    for me in ("ann", "cat", "fay"):
        assert not row(items.view(people[me]), "tea").mine
    assert items.view(people["ann"]).total == 2


@pytest.mark.usefixtures("bob_removed")
def test_a_removed_authors_endorsements_go_with_them(items: Items, stages: Stages, ann: Me) -> None:
    move(stages, ann, "review")

    assert row(items.view(ann), "coffee").endorsements == Tally(0, 0, None)


@pytest.mark.usefixtures("bob_removed")
def test_in_review_only_facilitators_may_edit_a_removed_authors_items(items: Items, stages: Stages, ann: Me, cat: Me) -> None:
    move(stages, ann, "review")
    tea = row(items.view(cat), "tea")

    assert tea.can_edit is False
    assert (tea.can_edit, tea.can_delete) == (row(items.view(cat), "coffee").can_edit, row(items.view(cat), "coffee").can_delete)
    with pytest.raises(NotAllowed):
        items.change(cat, Edit(tea.seen, "green tea"))
    assert row(items.view(ann), "tea").can_edit
    assert row(items.change(ann, Edit(tea.seen, "green tea")), "green tea").mine is False


@pytest.mark.usefixtures("bob_removed")
def test_in_brainstorm_no_one_can_see_a_removed_authors_items(items: Items, ann: Me, events: list[tuple[str, Event]]) -> None:
    """Facilitators included: they can't edit an Item whose author was removed until Review."""
    tea_id = "tea-0"  # as the conftest's ids go: the text and a counter
    events.clear()

    assert [i.text for i in items.view(ann).items] == ["coffee"]
    with pytest.raises(NotFound):
        items.change(ann, Edit(Seen(tea_id, 0), "green tea"))
    assert items.change(ann, Delete(tea_id)) == items.view(ann)
    assert items.view(ann).total == 2
    assert events == []


@pytest.mark.usefixtures("bob_removed")
def test_a_removed_participant_can_neither_see_nor_change_anything(items: Items, bob: Me) -> None:
    with pytest.raises(UnknownLink):
        items.view(bob)
    with pytest.raises(UnknownLink):
        items.change(bob, Write("more"))
