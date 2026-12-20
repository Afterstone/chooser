from collections.abc import Mapping

import pytest

from chooser.items import Decide, Endorse, Items, Tally, Write, accept_all_pending
from chooser.setup import Me
from chooser.stage import Blocker, Stages

from ..builder import EXP
from .builder import move, row


@pytest.fixture
def written(items: Items, people: Mapping[str, Me], stages: Stages) -> None:
    """Bob wrote "tea" and "cake", Cat "coffee", and the Experiment is in Review."""
    items.change(people["bob"], Write("tea"))
    items.change(people["cat"], Write("coffee"))
    items.change(people["bob"], Write("cake"))
    move(stages, people["ann"], "review")


def blockers(stages: Stages) -> tuple[Blocker, ...]:
    advance = stages.controls(EXP).advance
    assert advance is not None
    return advance.blockers


@pytest.mark.usefixtures("written")
def test_the_stage_module_counts_the_decisions_items_made(items: Items, stages: Stages, ann: Me) -> None:
    assert blockers(stages) == (Blocker("pending_items", 3, 0), Blocker("too_few_accepted", 0, 2))
    items.change(ann, Decide((row(items.view(ann), "tea").seen,), "accepted"))
    items.change(ann, Decide((row(items.view(ann), "cake").seen,), "rejected"))
    assert blockers(stages) == (Blocker("pending_items", 1, 0), Blocker("too_few_accepted", 1, 2))

    items.change(ann, accept_all_pending(items.view(ann)))

    assert blockers(stages) == ()


@pytest.mark.usefixtures("written")
def test_going_back_to_brainstorm_keeps_decisions_and_endorsements(items: Items, stages: Stages, ann: Me, bob: Me) -> None:
    tea = row(items.view(ann), "tea").seen
    items.change(ann, Endorse(tea, value=True))
    items.change(ann, Decide((tea,), "rejected"))

    move(stages, ann, "brainstorm")
    in_brainstorm = row(items.view(bob), "tea")
    move(stages, ann, "review")

    assert (in_brainstorm.decision, in_brainstorm.endorsements) == ("rejected", None)  # an author sees the decision, not the Endorsements
    assert (row(items.view(ann), "tea").decision, row(items.view(ann), "tea").endorsements) == ("rejected", Tally(1, 0, mine=True))


@pytest.mark.usefixtures("written")
def test_after_review_everyone_still_sees_every_item_but_can_change_nothing(items: Items, stages: Stages, people: Mapping[str, Me]) -> None:
    items.change(people["ann"], accept_all_pending(items.view(people["ann"])))
    move(stages, people["ann"], "clustering")

    for me in people.values():
        view = items.view(me)
        assert (view.stage, len(view.items), view.accepted) == ("clustering", 3, 3)
        assert not (view.can_write or view.can_endorse or view.can_decide)
        assert not any(i.can_edit or i.can_delete for i in view.items)


def test_in_setup_everyone_sees_only_their_own_items(items: Items, stages: Stages, ann: Me, bob: Me) -> None:
    items.change(bob, Write("tea"))
    move(stages, ann, "setup")

    view = items.view(ann)

    assert (view.items, view.total, view.can_write) == ((), 1, False)
    assert [i.text for i in items.view(bob).items] == ["tea"]
