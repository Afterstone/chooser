from collections.abc import Callable

import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.judging import Judging
from chooser.stage import Blocked, Blocker, Stages

from ..builder import EXP, advance_until, arrange

type Arrange = Callable[[Engine], object]

CASES: dict[str, tuple[Arrange, tuple[Blocker, ...]]] = {
    "setup-ready": (lambda e: arrange(e, stage="setup"), ()),
    "setup-no-axis": (lambda e: arrange(e, stage="setup", axes=()), (Blocker("no_axis", 0, 1),)),
    "setup-no-contributor": (lambda e: arrange(e, stage="setup", participants=(), not_contributing=("fay",)), (Blocker("no_contributor", 0, 1),)),
    "setup-not-joined": (
        lambda e: arrange(e, stage="setup", participants=("ann", "bob", "cat"), not_contributing=("fay",), not_joined=("bob", "fay")),
        (Blocker("not_joined", 2, 0),),
    ),
    "setup-everything": (
        lambda e: arrange(e, stage="setup", axes=(), participants=(), not_contributing=("fay",), not_joined=("fay",)),
        (Blocker("no_axis", 0, 1), Blocker("no_contributor", 0, 1), Blocker("not_joined", 1, 0)),
    ),
    "brainstorm-with-no-items": (lambda e: arrange(e, stage="brainstorm", items=()), ()),
    "review-ready": (lambda e: arrange(e, stage="review", items=("x", "y", "z"), decisions={"z": "rejected"}), ()),
    "review-pending": (lambda e: arrange(e, stage="review", items=("x", "y", "z"), decisions={"z": "pending"}), (Blocker("pending_items", 1, 0),)),
    "review-too-few-accepted": (
        lambda e: arrange(e, stage="review", items=("x", "y", "z"), decisions={"y": "rejected", "z": "pending"}),
        (Blocker("pending_items", 1, 0), Blocker("too_few_accepted", 1, 2)),
    ),
    "review-no-items": (lambda e: arrange(e, stage="review", items=()), (Blocker("too_few_accepted", 0, 2),)),
    "clustering-one-cluster": (lambda e: arrange(e, items=(), clusters={"Meetings": ("standups", "retros")}), (Blocker("too_few_candidates", 1, 2),)),
    "clustering-cluster-of-one-accepted": (
        lambda e: arrange(e, items=("coffee",), clusters={"Meetings": ("standups", "retros")}, decisions={"retros": "rejected"}),
        (),
    ),
    "clustering-rejected-left-out": (
        lambda e: arrange(e, items=("coffee", "tea"), decisions={"tea": "rejected"}),
        (Blocker("too_few_candidates", 1, 2),),
    ),
}


@pytest.mark.parametrize(("given", "blockers"), CASES.values(), ids=CASES.keys())
def test_advance_shows_what_blocks_it(engine: Engine, stages: Stages, given: Arrange, blockers: tuple[Blocker, ...]) -> None:
    given(engine)

    advance = stages.controls(EXP).advance

    assert advance is not None
    assert advance.blockers == blockers


def test_judging_to_results_has_no_blockers(engine: Engine, judging: Judging, stages: Stages) -> None:
    arrange(engine)
    advance_until(engine, judging, "judging")

    advance = stages.controls(EXP).advance

    assert advance is not None
    assert (advance.to, advance.blockers) == ("results", ())


def test_a_blocked_advance_is_refused_and_changes_nothing(engine: Engine, stages: Stages, events: list[tuple[str, Event]]) -> None:
    ann = arrange(engine, stage="review", decisions={"x": "pending"})["ann"]
    before = stages.controls(EXP)

    with pytest.raises(Blocked) as raised:
        stages.move(ann, "clustering", before.revision)

    assert raised.value.controls == before == stages.controls(EXP)
    assert events == []
