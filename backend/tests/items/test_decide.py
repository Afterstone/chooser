from collections.abc import Mapping

import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.items import Decide, Edit, Endorse, Items, NotAllowed, NotFound, Seen, StaleItem, Write, accept_all_pending
from chooser.setup import Me
from chooser.stage import Stages

from ..builder import arrange
from .builder import move, row


@pytest.fixture
def written(items: Items, people: Mapping[str, Me], stages: Stages) -> None:
    """Bob wrote "tea" and "cake", Cat wrote "coffee", and the Experiment is in Review."""
    items.change(people["bob"], Write("tea"))
    items.change(people["cat"], Write("coffee"))
    items.change(people["bob"], Write("cake"))
    move(stages, people["ann"], "review")


def decisions(items: Items, me: Me) -> dict[str, str]:
    return {i.text: i.decision for i in items.view(me).items}


@pytest.mark.usefixtures("written")
@pytest.mark.parametrize("caller", ["ann", "fay"], ids=["contributing", "opted-out"])
def test_a_facilitator_accepts_and_rejects_items_and_can_undo(items: Items, people: Mapping[str, Me], caller: str) -> None:
    me = people[caller]
    tea, cake = row(items.view(me), "tea").seen, row(items.view(me), "cake").seen

    items.change(me, Decide((tea,), "accepted"))
    view = items.change(me, Decide((cake,), "rejected"))

    assert decisions(items, people["bob"]) == {"cake": "rejected", "coffee": "pending", "tea": "accepted"}
    assert (view.pending, view.accepted, view.rejected) == (1, 1, 1)
    assert decisions(items, me) == {"cake": "rejected", "coffee": "pending", "tea": "accepted"}
    items.change(me, Decide((cake,), "pending"))
    assert decisions(items, me)["cake"] == "pending"


@pytest.mark.usefixtures("written")
def test_a_contributor_may_not_decide_even_on_their_own_item(items: Items, bob: Me) -> None:
    with pytest.raises(NotAllowed) as raised:
        items.change(bob, Decide((row(items.view(bob), "tea").seen,), "accepted"))

    assert raised.value.view.pending == 3


@pytest.mark.usefixtures("written")
def test_accept_all_pending_accepts_exactly_the_pending_items_on_screen(items: Items, ann: Me) -> None:
    items.change(ann, Decide((row(items.view(ann), "cake").seen,), "rejected"))

    view = items.change(ann, accept_all_pending(items.view(ann)))

    assert decisions(items, ann) == {"cake": "rejected", "coffee": "accepted", "tea": "accepted"}
    assert (view.pending, view.accepted, view.rejected) == (0, 2, 1)


@pytest.mark.usefixtures("written")
def test_accept_all_pending_with_an_item_edited_since_the_screen_was_drawn_decides_nothing(items: Items, ann: Me, bob: Me) -> None:
    on_screen = items.view(ann)
    items.change(bob, Edit(row(on_screen, "tea").seen, "green tea"))

    with pytest.raises(StaleItem) as raised:
        items.change(ann, accept_all_pending(on_screen))

    assert raised.value.view == items.view(ann)
    assert decisions(items, ann) == {"cake": "pending", "coffee": "pending", "green tea": "pending"}
    assert row(raised.value.view, "green tea").revision == 1


@pytest.mark.usefixtures("written")
def test_a_decision_on_text_that_was_edited_since_it_was_seen_is_stale(items: Items, ann: Me, bob: Me, events: list[tuple[str, Event]]) -> None:
    seen = row(items.view(ann), "tea").seen
    items.change(bob, Edit(seen, "green tea"))
    events.clear()

    with pytest.raises(StaleItem):
        items.change(ann, Decide((seen,), "accepted"))

    assert decisions(items, ann)["green tea"] == "pending"
    assert events == []


@pytest.mark.usefixtures("written")
def test_endorsements_and_decisions_never_make_a_decision_stale(items: Items, ann: Me, cat: Me) -> None:
    seen = row(items.view(ann), "tea").seen
    items.change(cat, Endorse(seen, value=True))
    items.change(ann, Decide((seen,), "rejected"))

    items.change(ann, Decide((seen,), "accepted"))

    assert decisions(items, ann)["tea"] == "accepted"


@pytest.mark.usefixtures("written")
def test_deciding_what_is_already_decided_changes_nothing_even_from_an_old_revision(items: Items, ann: Me, bob: Me, events: list[tuple[str, Event]]) -> None:
    seen = row(items.view(ann), "tea").seen
    edited = row(items.change(bob, Edit(seen, "green tea")), "green tea").seen
    decided = items.change(ann, Decide((edited,), "accepted"))
    events.clear()

    assert items.change(ann, Decide((seen,), "accepted")) == decided
    assert items.change(ann, Decide((), "rejected")) == decided
    assert events == []


@pytest.mark.usefixtures("written")
def test_an_item_listed_twice_is_decided_once(items: Items, ann: Me, events: list[tuple[str, Event]]) -> None:
    seen = row(items.view(ann), "tea").seen
    events.clear()

    view = items.change(ann, Decide((seen, seen), "accepted"))

    assert view.accepted == 1
    assert events == [("exp", Event("item_updated"))]


@pytest.mark.usefixtures("written")
def test_deciding_an_unknown_item_decides_nothing(items: Items, ann: Me) -> None:
    with pytest.raises(NotFound) as raised:
        items.change(ann, Decide((row(items.view(ann), "tea").seen, Seen("nope", 0)), "accepted"))

    assert raised.value.view.accepted == 0


def test_deciding_another_experiments_item_is_not_found(engine: Engine, items: Items, ann: Me, stages: Stages) -> None:
    other = arrange(engine, experiment="other", participants=("dan",), axes=(("mad", "Madder?"),), stage="review", items=("elsewhere",))
    move(stages, ann, "review")

    with pytest.raises(NotFound):
        items.change(ann, Decide((row(items.view(other["dan"]), "elsewhere").seen,), "rejected"))

    assert decisions(items, other["dan"]) == {"elsewhere": "accepted"}
