from typing import cast

import pytest
from sqlalchemy import Engine

from chooser.db import Stage
from chooser.events import Event
from chooser.judging import Judging
from chooser.setup import UnknownLink
from chooser.stage import NotFound, Stages, StaleControls, Unreachable

from ..builder import EXP, arrange
from ..judging.builder import judge_once


@pytest.mark.parametrize(
    ("stage", "to"),
    [
        ("clustering", "clustering"),
        ("clustering", "results"),
        ("setup", "review"),
        ("judging", "setup"),
        ("results", "setup"),
        ("clustering", "bogus"),
    ],
)
def test_a_move_to_a_stage_that_is_not_a_target_is_unreachable_and_changes_nothing(
    engine: Engine, stages: Stages, events: list[tuple[str, Event]], stage: Stage, to: str
) -> None:
    ann = arrange(engine, stage=stage)["ann"]
    before = stages.controls(EXP)

    with pytest.raises(Unreachable) as raised:
        stages.move(ann, cast("Stage", to), before.revision, confirmed=True)

    assert raised.value.controls == before == stages.controls(EXP)
    assert events == []


def test_a_move_from_out_of_date_controls_to_another_stage_is_stale(engine: Engine, stages: Stages, events: list[tuple[str, Event]]) -> None:
    ann = arrange(engine)["ann"]
    stages.move(ann, "review", 0)
    events.clear()

    with pytest.raises(StaleControls) as raised:
        stages.move(ann, "brainstorm", 0)

    assert raised.value.controls == stages.controls(EXP)
    assert (raised.value.controls.stage, raised.value.controls.revision) == ("review", 1)
    assert events == []


def test_a_delayed_go_back_retried_after_judging_restarted_is_stale_and_keeps_the_new_judgements(engine: Engine, stages: Stages, judging: Judging) -> None:
    ann = arrange(engine)["ann"]
    stages.move(ann, "judging", 0)
    stages.move(ann, "clustering", 1)
    stages.move(ann, "judging", 2)
    judge_once(judging, "ann", "sad", "a")

    with pytest.raises(StaleControls):
        stages.move(ann, "clustering", 1, confirmed=True)

    assert [t.answered for t in judging.turn(EXP, "ann", "sad").tabs] == [1]


def test_an_unknown_experiment_is_not_found(engine: Engine, stages: Stages) -> None:
    ann = arrange(engine)["ann"]

    with pytest.raises(NotFound) as by_controls:
        stages.controls("other")
    with pytest.raises(UnknownLink) as by_move:
        stages.move(ann.__replace__(experiment="other"), "judging", 0)

    assert by_controls.value.controls is None
    assert by_move.value.view is None
