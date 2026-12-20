from collections.abc import Mapping

import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.items import Decide, Edit, Endorse, Invalid, Items, NotAllowed, StaleItem, Tally, Write
from chooser.judging import Judging
from chooser.setup import Me
from chooser.stage import Stages

from ..builder import EXP, T0, arrange
from .builder import move, row, texts


@pytest.fixture
def written(items: Items, people: Mapping[str, Me], stages: Stages) -> None:
    """Bob wrote "tea" and Cat "coffee". In Review, "tea" is Accepted with a ✅ from Ann and a ❌ from Cat."""
    items.change(people["bob"], Write("tea"))
    items.change(people["cat"], Write("coffee"))
    move(stages, people["ann"], "review")
    tea = row(items.view(people["ann"]), "tea").seen
    items.change(people["ann"], Endorse(tea, value=True))
    items.change(people["cat"], Endorse(tea, value=False))
    items.change(people["ann"], Decide((tea,), "accepted"))


@pytest.mark.usefixtures("written")
@pytest.mark.parametrize("editor", ["bob", "ann", "fay"], ids=["author", "facilitator", "opted-out-facilitator"])
def test_editing_makes_the_item_pending_again_with_no_endorsements(
    items: Items, people: Mapping[str, Me], events: list[tuple[str, Event]], editor: str
) -> None:
    events.clear()

    view = items.change(people[editor], Edit(row(items.view(people[editor]), "tea").seen, "green tea"))

    edited = row(view, "green tea")
    assert (edited.revision, edited.decision, edited.endorsements) == (1, "pending", Tally(0, 0, None))
    assert row(items.view(people["ann"]), "green tea").endorsements == Tally(0, 0, None)
    assert events == [("exp", Event("item_updated"))]


@pytest.mark.usefixtures("written")
def test_a_contributor_may_not_edit_someone_elses_item(items: Items, cat: Me) -> None:
    with pytest.raises(NotAllowed) as raised:
        items.change(cat, Edit(row(items.view(cat), "tea").seen, "green tea"))

    assert texts(raised.value.view) == ["coffee", "tea"]


@pytest.mark.usefixtures("written")
def test_an_edit_must_leave_valid_text(items: Items, bob: Me) -> None:
    with pytest.raises(Invalid) as raised:
        items.change(bob, Edit(row(items.view(bob), "tea").seen, "   "))

    assert raised.value.problems == ("text: empty",)
    assert row(raised.value.view, "tea").decision == "accepted"


@pytest.mark.usefixtures("written")
def test_two_editors_never_overwrite_each_other_blindly(items: Items, ann: Me, bob: Me) -> None:
    seen = row(items.view(bob), "tea").seen
    items.change(ann, Edit(seen, "green tea"))

    with pytest.raises(StaleItem) as raised:
        items.change(bob, Edit(seen, "black tea"))

    assert texts(raised.value.view) == ["coffee", "green tea"]


@pytest.mark.usefixtures("written")
def test_saving_the_same_text_again_changes_nothing_even_from_an_old_revision(items: Items, ann: Me, bob: Me, events: list[tuple[str, Event]]) -> None:
    seen = row(items.view(bob), "tea").seen
    edited = items.change(bob, Edit(seen, "green tea"))
    events.clear()

    assert items.change(ann, Edit(seen, " green tea\r\n")) == items.view(ann)
    assert items.change(bob, Edit(seen, "green tea")) == edited
    assert events == []


@pytest.mark.usefixtures("written")
def test_saving_unchanged_text_keeps_the_decision_and_endorsements(items: Items, ann: Me) -> None:
    tea = row(items.view(ann), "tea")

    assert row(items.change(ann, Edit(tea.seen, "tea ")), "tea") == tea


def test_an_edit_takes_the_item_out_of_its_cluster(engine: Engine, judging: Judging, stages: Stages) -> None:
    people = arrange(engine, items=("coffee",), clusters={"Meetings": ("standups", "retros")})
    items = Items(engine, lambda _e, _ev: None, lambda: T0)
    move(stages, people["ann"], "review")
    ann = people["ann"]
    edited = row(items.change(ann, Edit(row(items.view(ann), "retros").seen, "retrospectives")), "retrospectives")
    items.change(ann, Decide((edited.seen,), "accepted"))

    move(stages, people["ann"], "clustering")
    move(stages, people["ann"], "judging")

    assert _candidates(judging) == 3  # standups, retrospectives and coffee: a Cluster of one Accepted Item isn't a Candidate


def test_a_rejected_item_stays_in_its_cluster_and_returns_to_it_when_accepted_again(engine: Engine, judging: Judging, stages: Stages) -> None:
    people = arrange(engine, items=("coffee",), clusters={"Meetings": ("standups", "retros")})
    items = Items(engine, lambda _e, _ev: None, lambda: T0)
    move(stages, people["ann"], "review")
    ann = people["ann"]
    retros = row(items.view(ann), "retros").seen
    items.change(ann, Decide((retros,), "rejected"))
    items.change(ann, Decide((retros,), "accepted"))

    move(stages, people["ann"], "clustering")
    move(stages, people["ann"], "judging")

    assert _candidates(judging) == 2  # Meetings and coffee


def _candidates(judging: Judging) -> int:
    """The number of Candidates n, read from the Quota, ⌈√(n(n-1)/2)⌉, which is 1 for two Candidates and 2 for three."""
    (tab,) = judging.turn(EXP, "ann", "sad").tabs
    return {1: 2, 2: 3}[tab.quota]
