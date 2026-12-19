import pytest
from sqlalchemy import Engine
from sqlmodel import Session

from chooser.db import Stage
from chooser.judging import Judge, Judging, SetDone

from .builder import EXP, arrange, move_stage


def _judge_once_and_mark_done(judging: Judging) -> None:
    served = judging.turn(EXP, "ann", "sad").comparison
    assert served is not None
    judging.turn(EXP, "ann", "sad", Judge(served.served, "a"))
    judging.turn(EXP, "ann", "sad", SetDone(done=True))


@pytest.mark.parametrize("via", [(), ("results",)], ids=["from-judging", "from-results"])
@pytest.mark.parametrize("back_to", ["clustering", "review", "brainstorm", "setup"])
def test_going_back_before_judging_deletes_every_judgement_and_done_mark(engine: Engine, judging: Judging, via: tuple[Stage, ...], back_to: Stage) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    _judge_once_and_mark_done(judging)
    for stage in via:
        move_stage(engine, judging, stage)
    move_stage(engine, judging, back_to)
    if back_to != "clustering":
        move_stage(engine, judging, "clustering")
    move_stage(engine, judging, "judging")

    tabs = judging.turn(EXP, "ann", "sad").tabs

    assert [(t.answered, t.done) for t in tabs] == [(0, False)]


def test_going_to_results_and_back_keeps_everything(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    _judge_once_and_mark_done(judging)
    move_stage(engine, judging, "results")
    move_stage(engine, judging, "judging")

    tabs = judging.turn(EXP, "ann", "sad").tabs

    assert [(t.answered, t.done) for t in tabs] == [(1, True)]


def test_nothing_is_deleted_when_the_stage_change_is_rolled_back(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    _judge_once_and_mark_done(judging)

    with Session(engine) as s:
        judging.stage_changed(s, EXP, "judging", "clustering")
        s.rollback()

    assert [(t.answered, t.done) for t in judging.turn(EXP, "ann", "sad").tabs] == [(1, True)]
