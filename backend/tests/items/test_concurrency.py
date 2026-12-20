from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from chooser.events import Event
from chooser.items import Decide, Edit, Items, ItemsError, ItemsView, StaleItem, Write, accept_all_pending
from chooser.setup import Me
from chooser.stage import Stages

from .builder import move, row


def at_once(*changes: Callable[[], ItemsView]) -> list[ItemsView | ItemsError]:
    start = Barrier(len(changes))

    def run(change: Callable[[], ItemsView]) -> ItemsView | ItemsError:
        start.wait()
        try:
            return change()
        except ItemsError as e:
            return e

    with ThreadPoolExecutor(len(changes)) as pool:
        return list(pool.map(run, changes))


@pytest.fixture
def written(items: Items, people: Mapping[str, Me], stages: Stages) -> None:
    """Bob wrote "tea" and Cat "coffee", and the Experiment is in Review."""
    items.change(people["bob"], Write("tea"))
    items.change(people["cat"], Write("coffee"))
    move(stages, people["ann"], "review")


@pytest.mark.usefixtures("written")
@pytest.mark.parametrize("run", range(5))
def test_an_accept_racing_an_edit_never_leaves_edited_text_accepted(items: Items, ann: Me, bob: Me, run: int) -> None:
    seen = row(items.view(ann), "tea").seen

    accepted, edited = at_once(lambda: items.change(ann, Decide((seen,), "accepted")), lambda: items.change(bob, Edit(seen, "green tea")))

    assert isinstance(edited, ItemsView)
    assert isinstance(accepted, ItemsView | StaleItem)  # the Accept landed on the old text first, or saw the new text and was refused
    assert row(items.view(ann), "green tea").decision == "pending"


@pytest.mark.usefixtures("written")
@pytest.mark.parametrize("run", range(5))
def test_two_facilitators_accepting_all_pending_at_once_decide_once(items: Items, ann: Me, fay: Me, events: list[tuple[str, Event]], run: int) -> None:
    on_screen = items.view(ann)
    events.clear()

    results = at_once(lambda: items.change(ann, accept_all_pending(on_screen)), lambda: items.change(fay, accept_all_pending(on_screen)))

    assert all(isinstance(r, ItemsView) and r.accepted == 2 for r in results)
    assert events == [("exp", Event("item_updated"))]
