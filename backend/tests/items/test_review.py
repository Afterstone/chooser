from collections.abc import Mapping

import pytest

from chooser.events import Event
from chooser.items import Decide, Delete, Edit, Endorse, Items, ItemView, NotAllowed, NotFound, Seen, StaleItem, Tally, Write, WrongStage
from chooser.setup import Me
from chooser.stage import Stages

from .builder import move, row, texts


@pytest.fixture
def written(items: Items, people: Mapping[str, Me], stages: Stages) -> None:
    """Bob wrote "tea" and "Cake", Ann wrote "coffee", and the Experiment is in Review."""
    items.change(people["bob"], Write("tea"))
    items.change(people["ann"], Write("coffee"))
    items.change(people["bob"], Write("Cake"))
    move(stages, people["ann"], "review")


@pytest.mark.usefixtures("written")
def test_everyone_sees_every_item_ordered_by_text_ignoring_case(items: Items, people: Mapping[str, Me]) -> None:
    for me in people.values():
        assert texts(items.view(me)) == ["Cake", "coffee", "tea"]


@pytest.mark.usefixtures("written")
def test_a_contributor_sees_which_items_are_theirs_and_may_edit_only_those(items: Items, bob: Me) -> None:
    view = items.view(bob)

    assert view.items == (
        ItemView("Cake-2", "Cake", 0, "pending", mine=True, can_edit=True, can_delete=False, endorsements=Tally(0, 0, None)),
        ItemView("coffee-1", "coffee", 0, "pending", mine=False, can_edit=False, can_delete=False, endorsements=Tally(0, 0, None)),
        ItemView("tea-0", "tea", 0, "pending", mine=True, can_edit=True, can_delete=False, endorsements=Tally(0, 0, None)),
    )
    assert (view.total, view.pending, view.accepted, view.rejected) == (3, 3, 0, 0)
    assert (view.can_write, view.can_endorse, view.can_decide) == (False, True, False)


@pytest.mark.usefixtures("written")
def test_a_facilitator_may_edit_every_item_and_decide(items: Items, ann: Me, fay: Me) -> None:
    for me in (ann, fay):
        view = items.view(me)
        assert all(i.can_edit and not i.can_delete for i in view.items)
        assert view.can_decide
    assert items.view(ann).can_endorse
    assert not items.view(fay).can_endorse


@pytest.mark.usefixtures("written")
def test_endorsements_are_counted_and_each_person_sees_only_their_own(items: Items, people: Mapping[str, Me]) -> None:
    tea = row(items.view(people["bob"]), "tea").seen
    items.change(people["ann"], Endorse(tea, value=True))
    items.change(people["bob"], Endorse(tea, value=True))
    items.change(people["cat"], Endorse(tea, value=False))

    assert row(items.view(people["ann"]), "tea").endorsements == Tally(2, 1, mine=True)
    assert row(items.view(people["cat"]), "tea").endorsements == Tally(2, 1, mine=False)
    assert row(items.view(people["fay"]), "tea").endorsements == Tally(2, 1, mine=None)
    assert row(items.view(people["fay"]), "coffee").endorsements == Tally(0, 0, mine=None)


@pytest.mark.usefixtures("written")
def test_an_endorsement_can_be_changed_and_withdrawn(items: Items, cat: Me) -> None:
    tea = row(items.view(cat), "tea").seen

    assert row(items.change(cat, Endorse(tea, value=True)), "tea").endorsements == Tally(1, 0, mine=True)
    assert row(items.change(cat, Endorse(tea, value=False)), "tea").endorsements == Tally(0, 1, mine=False)
    assert row(items.change(cat, Endorse(tea, value=None)), "tea").endorsements == Tally(0, 0, mine=None)


@pytest.mark.usefixtures("written")
def test_endorsing_publishes_but_endorsing_the_same_way_again_or_withdrawing_nothing_does_not(items: Items, cat: Me, events: list[tuple[str, Event]]) -> None:
    tea = row(items.view(cat), "tea").seen
    events.clear()
    assert items.change(cat, Endorse(tea, value=None)) == items.view(cat)
    assert events == []

    endorsed = items.change(cat, Endorse(tea, value=True))
    assert events == [("exp", Event("item_updated"))]
    events.clear()

    assert items.change(cat, Endorse(tea, value=True)) == endorsed
    assert events == []


@pytest.mark.usefixtures("written")
def test_a_facilitator_who_opted_out_may_not_endorse(items: Items, fay: Me) -> None:
    with pytest.raises(NotAllowed) as raised:
        items.change(fay, Endorse(row(items.view(fay), "tea").seen, value=True))

    assert row(raised.value.view, "tea").endorsements == Tally(0, 0, None)


@pytest.mark.usefixtures("written")
def test_anyone_may_endorse_their_own_and_rejected_items(items: Items, ann: Me, bob: Me) -> None:
    tea = row(items.view(bob), "tea").seen
    items.change(ann, Decide((tea,), "rejected"))

    assert row(items.change(bob, Endorse(tea, value=True)), "tea").endorsements == Tally(1, 0, mine=True)


@pytest.mark.usefixtures("written")
def test_writing_and_deleting_are_over_once_review_starts(items: Items, bob: Me) -> None:
    for change in (Write("more"), Delete(row(items.view(bob), "tea").id)):
        with pytest.raises(WrongStage) as raised:
            items.change(bob, change)
        assert raised.value.view == items.view(bob)
    assert items.view(bob).total == 3


def test_endorsing_and_deciding_wait_for_review(items: Items, ann: Me) -> None:
    tea = row(items.change(ann, Write("tea")), "tea").seen

    for change in (Endorse(tea, value=True), Decide((tea,), "accepted")):
        with pytest.raises(WrongStage):
            items.change(ann, change)


@pytest.mark.usefixtures("written")
def test_endorsing_an_unknown_item_is_not_found(items: Items, cat: Me) -> None:
    with pytest.raises(NotFound):
        items.change(cat, Endorse(Seen("nope", 0), value=True))


@pytest.mark.usefixtures("written")
def test_endorsing_text_that_changed_since_it_was_seen_is_stale(items: Items, ann: Me, cat: Me) -> None:
    seen = row(items.view(cat), "tea").seen
    items.change(ann, Edit(seen, "green tea"))

    with pytest.raises(StaleItem) as raised:
        items.change(cat, Endorse(seen, value=True))

    assert row(raised.value.view, "green tea").endorsements == Tally(0, 0, None)
