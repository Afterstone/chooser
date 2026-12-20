from sqlalchemy import Engine

from chooser.events import Event
from chooser.judging import Judging
from chooser.stage import Stages

from ..builder import EXP, arrange
from ..judging.builder import shown


def test_advancing_to_judging_makes_the_candidates_judging_serves(engine: Engine, stages: Stages, judging: Judging, events: list[tuple[str, Event]]) -> None:
    ann = arrange(engine, items=("coffee",), clusters={"Meetings": ("standups", "retros")})["ann"]

    controls = stages.move(ann, "judging", 0)

    comparison = shown(judging.turn(EXP, "ann", "sad"))
    assert (controls.stage, controls.revision) == ("judging", 1)
    assert {(v.name, v.items) for v in (comparison.a, comparison.b)} == {("coffee", ()), ("Meetings", ("standups", "retros"))}
    assert events == [(EXP, Event("stage_changed"))]


def test_clusters_with_two_accepted_items_and_every_other_accepted_item_become_candidates(engine: Engine, stages: Stages, judging: Judging) -> None:
    people = arrange(
        engine,
        items=("coffee", "tea", "cake"),
        clusters={"Meetings": ("standups", "retros", "demos"), "Lunch": ("pizza", "salad")},
        decisions={"tea": "rejected", "cake": "pending", "demos": "rejected", "salad": "rejected"},
    )

    stages.move(people["ann"], "judging", 0)
    stages.move(people["ann"], "results", 1)

    (sad,) = judging.results(EXP)
    assert {(r.candidate.name, r.candidate.items) for r in sad.ranked} == {("Meetings", ("standups", "retros")), ("coffee", ()), ("pizza", ())}


def test_a_repeated_move_with_the_old_revision_changes_nothing_and_publishes_nothing(engine: Engine, stages: Stages, events: list[tuple[str, Event]]) -> None:
    ann = arrange(engine)["ann"]
    first = stages.move(ann, "judging", 0)
    events.clear()

    again = stages.move(ann, "judging", 0)

    assert again == first == stages.controls(EXP)
    assert events == []
