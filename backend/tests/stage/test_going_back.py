import pytest
from sqlalchemy import Engine

from chooser.db import Stage
from chooser.events import Event
from chooser.judging import Judging
from chooser.setup import Me
from chooser.stage import ConfirmationRequired, Stages

from ..builder import EXP, arrange
from ..judging.builder import judge_once


def _judge_three_times(judging: Judging) -> None:
    judge_once(judging, "ann", "sad", "a")
    judge_once(judging, "bob", "sad", "skip")
    judge_once(judging, "ann", "sad", "b")


def _answered(judging: Judging) -> list[int]:
    return [t.answered for t in judging.turn(EXP, "ann", "sad").tabs]


def _in_judging_with_three_judgements(engine: Engine, stages: Stages, judging: Judging) -> Me:
    ann = arrange(engine)["ann"]
    stages.move(ann, "judging", 0)
    _judge_three_times(judging)
    return ann


def test_from_judging_every_go_back_warns_it_deletes_all_judgements_and_advancing_deletes_none(engine: Engine, stages: Stages, judging: Judging) -> None:
    _in_judging_with_three_judgements(engine, stages, judging)

    controls = stages.controls(EXP)

    assert controls.advance is not None
    assert controls.advance.deletes_judgements == 0
    assert {t.to: t.deletes_judgements for t in controls.go_back} == {"clustering": 3, "review": 3, "brainstorm": 3}


def test_from_results_going_back_to_judging_deletes_nothing(engine: Engine, stages: Stages, judging: Judging) -> None:
    ann = _in_judging_with_three_judgements(engine, stages, judging)
    stages.move(ann, "results", 1)

    controls = stages.controls(EXP)

    assert {t.to: t.deletes_judgements for t in controls.go_back} == {"judging": 0, "clustering": 3, "review": 3, "brainstorm": 3}


def test_before_judging_no_move_deletes_judgements(engine: Engine, stages: Stages) -> None:
    arrange(engine)

    controls = stages.controls(EXP)

    assert [t.deletes_judgements for t in (controls.advance, *controls.go_back) if t is not None] == [0, 0, 0, 0]


@pytest.mark.parametrize("to", ["clustering", "review", "brainstorm"])
def test_a_go_back_that_deletes_judgements_needs_confirmation_and_changes_nothing_without_it(
    engine: Engine, stages: Stages, judging: Judging, events: list[tuple[str, Event]], to: Stage
) -> None:
    ann = _in_judging_with_three_judgements(engine, stages, judging)
    before = stages.controls(EXP)
    events.clear()

    with pytest.raises(ConfirmationRequired) as raised:
        stages.move(ann, to, before.revision)

    assert raised.value.controls == before == stages.controls(EXP)
    assert _answered(judging) == [2]
    assert events == []


def test_a_confirmed_go_back_deletes_every_judgement_and_the_candidates_are_made_again(engine: Engine, stages: Stages, judging: Judging) -> None:
    ann = _in_judging_with_three_judgements(engine, stages, judging)

    stages.move(ann, "clustering", 1, confirmed=True)
    assert stages.controls(EXP).go_back[0].deletes_judgements == 0
    stages.move(ann, "judging", 2)

    assert _answered(judging) == [0]


def test_a_go_back_from_judging_with_no_judgements_moves_without_confirmation(engine: Engine, stages: Stages, judging: Judging) -> None:
    ann = arrange(engine)["ann"]
    stages.move(ann, "judging", 0)
    judging.turn(EXP, "ann", "sad")

    assert stages.move(ann, "clustering", 1).stage == "clustering"
