import pytest
from sqlalchemy import Engine
from sqlmodel import Session

from chooser.db import Candidate, Item, Stage
from chooser.judging import Judging, SetDone

from .builder import EXP, arrange, judge_once, move_stage


def _judge_once_and_mark_done(judging: Judging) -> None:
    judge_once(judging, "ann", "sad", "a")
    judging.turn(EXP, "ann", "sad", SetDone(done=True))


def _answered_and_done(judging: Judging) -> list[tuple[int, bool]]:
    return [(t.answered, t.done) for t in judging.turn(EXP, "ann", "sad").tabs]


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

    assert _answered_and_done(judging) == [(0, False)]


def test_going_to_results_and_back_keeps_everything(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    _judge_once_and_mark_done(judging)
    move_stage(engine, judging, "results")
    move_stage(engine, judging, "judging")

    assert _answered_and_done(judging) == [(1, True)]


def test_nothing_is_deleted_when_the_stage_change_is_rolled_back(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    _judge_once_and_mark_done(judging)

    with Session(engine) as s:
        judging.stage_changed(s, EXP, "judging", "clustering")
        s.rollback()

    assert _answered_and_done(judging) == [(1, True)]


def test_stage_changes_before_judging_leave_the_quota_to_be_fixed_when_judging_starts(engine: Engine, judging: Judging) -> None:
    arrange(engine, candidates=("x", "y", "z"))
    for stage in ("review", "brainstorm", "review", "clustering"):
        move_stage(engine, judging, stage)
    with Session(engine) as s:
        s.add(Item(id="i-w", experiment_id=EXP, text="w"))
        s.flush()
        s.add(Candidate(id="w", experiment_id=EXP, position=3, item_id="i-w"))
        s.commit()

    move_stage(engine, judging, "judging")

    assert [t.quota for t in judging.turn(EXP, "ann", "sad").tabs] == [3]
