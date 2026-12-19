from collections.abc import Mapping

import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.items import MAX_TEXT, Delete, Edit, Invalid, Items, ItemsView, ItemView, NotAllowed, NotFound, Seen, Write
from chooser.setup import Me

from ..builder import arrange
from .builder import row, texts


def test_a_contributor_writes_an_item_and_sees_it_as_their_own(items: Items, bob: Me) -> None:
    view = items.change(bob, Write("Too many meetings"))

    assert view == ItemsView(
        stage="brainstorm",
        items=(ItemView("Too many meetings-0", "Too many meetings", 0, "pending", mine=True, can_edit=True, can_delete=True, endorsements=None),),
        total=1,
        pending=0,
        accepted=0,
        rejected=0,
        can_write=True,
        can_endorse=False,
        can_decide=False,
    )
    assert items.view(bob) == view


def test_everyone_sees_only_their_own_items_oldest_first_and_the_total_of_everyones(items: Items, ann: Me, bob: Me) -> None:
    items.change(bob, Write("tea"))
    items.change(ann, Write("coffee"))
    items.change(bob, Write("cake"))

    assert texts(items.view(bob)) == ["tea", "cake"]
    assert texts(items.view(ann)) == ["coffee"]
    assert items.view(ann).total == items.view(bob).total == 3


def test_a_facilitator_who_opted_out_sees_the_total_and_nothing_else(items: Items, bob: Me, fay: Me) -> None:
    items.change(bob, Write("tea"))

    view = items.view(fay)

    assert (view.items, view.total, view.can_write) == ((), 1, False)


def test_text_is_stored_trimmed_with_windows_line_breaks_turned_into_plain_ones(items: Items, bob: Me) -> None:
    view = items.change(bob, Write("  first line\r\nsecond line \n"))

    assert texts(view) == ["first line\nsecond line"]


@pytest.mark.parametrize(
    ("text", "problem"),
    [("", "text: empty"), (" \r\n\t", "text: empty"), ("x" * (MAX_TEXT + 1), f"text: longer than {MAX_TEXT}")],
    ids=["empty", "blank", "too-long"],
)
def test_empty_or_too_long_text_is_invalid(items: Items, bob: Me, events: list[tuple[str, Event]], text: str, problem: str) -> None:
    with pytest.raises(Invalid) as raised:
        items.change(bob, Write(text))

    assert raised.value.problems == (problem,)
    assert raised.value.view == items.view(bob)
    assert raised.value.view.total == 0
    assert events == []


def test_the_longest_text_allowed_is_accepted(items: Items, bob: Me) -> None:
    assert len(items.change(bob, Write("x" * MAX_TEXT + "  ")).items[0].text) == MAX_TEXT


def test_writing_the_same_text_again_ignoring_case_changes_nothing(items: Items, bob: Me, events: list[tuple[str, Event]]) -> None:
    first = items.change(bob, Write("Coffee"))
    events.clear()

    assert items.change(bob, Write(" coffee ")) == first
    assert events == []


def test_two_people_may_write_the_same_text(items: Items, ann: Me, bob: Me) -> None:
    items.change(ann, Write("coffee"))

    assert texts(items.change(bob, Write("coffee"))) == ["coffee"]
    assert items.view(bob).total == 2


def test_a_facilitator_who_opted_out_may_not_write(items: Items, fay: Me) -> None:
    with pytest.raises(NotAllowed) as raised:
        items.change(fay, Write("coffee"))

    assert raised.value.view == items.view(fay)


def test_writing_publishes_that_the_items_changed(items: Items, bob: Me, events: list[tuple[str, Event]]) -> None:
    items.change(bob, Write("coffee"))

    assert events == [("exp", Event("item_updated"))]


def test_an_author_edits_their_item_without_anyone_being_told(items: Items, bob: Me, events: list[tuple[str, Event]]) -> None:
    written = row(items.change(bob, Write("cofee")), "cofee")
    events.clear()

    view = items.change(bob, Edit(written.seen, "coffee"))

    assert row(view, "coffee") == written.__replace__(text="coffee", revision=1)
    assert events == []


def test_an_author_deletes_their_item(items: Items, bob: Me, events: list[tuple[str, Event]]) -> None:
    items.change(bob, Write("tea"))
    written = row(items.change(bob, Write("coffee")), "coffee")
    events.clear()

    view = items.change(bob, Delete(written.id))

    assert (texts(view), view.total) == (["tea"], 1)
    assert events == [("exp", Event("item_updated"))]


def test_deleting_an_item_that_is_already_gone_changes_nothing(items: Items, bob: Me, events: list[tuple[str, Event]]) -> None:
    written = row(items.change(bob, Write("coffee")), "coffee")
    deleted = items.change(bob, Delete(written.id))
    events.clear()

    assert items.change(bob, Delete(written.id)) == deleted
    assert events == []


@pytest.mark.parametrize("caller", ["ann", "cat"], ids=["facilitator", "contributor"])
def test_editing_someone_elses_item_is_not_found_exactly_like_an_unknown_one(items: Items, people: Mapping[str, Me], caller: str) -> None:
    written = row(items.change(people["bob"], Write("coffee")), "coffee")

    with pytest.raises(NotFound) as other:
        items.change(people[caller], Edit(written.seen, "tea"))
    with pytest.raises(NotFound) as unknown:
        items.change(people[caller], Edit(Seen("nope", 0), "tea"))

    assert other.value.view == unknown.value.view == items.view(people[caller])
    assert texts(items.view(people["bob"])) == ["coffee"]


@pytest.mark.parametrize("caller", ["ann", "cat"], ids=["facilitator", "contributor"])
def test_deleting_someone_elses_item_changes_nothing_exactly_like_deleting_one_already_gone(
    items: Items, people: Mapping[str, Me], events: list[tuple[str, Event]], caller: str
) -> None:
    written = row(items.change(people["bob"], Write("coffee")), "coffee")
    events.clear()

    assert items.change(people[caller], Delete(written.id)) == items.change(people[caller], Delete("nope")) == items.view(people[caller])
    assert texts(items.view(people["bob"])) == ["coffee"]
    assert events == []


def test_deleting_another_experiments_item_is_not_found(engine: Engine, items: Items, bob: Me) -> None:
    dan = arrange(engine, experiment="other", participants=("dan",), axes=(("mad", "Madder?"),), stage="brainstorm", items=())["dan"]
    theirs = row(items.change(dan, Write("elsewhere")), "elsewhere")

    with pytest.raises(NotFound):
        items.change(bob, Delete(theirs.id))

    assert texts(items.view(dan)) == ["elsewhere"]
