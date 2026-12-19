from sqlalchemy import Engine
from sqlmodel import Session

from chooser.judging import Judging

from ..builder import EXP, arrange, move_stage
from .builder import judge_once


def _count(engine: Engine, judging: Judging) -> int:
    with Session(engine) as s:
        return judging.judgement_count(s, EXP)


def test_counts_a_b_and_skip_judgements_on_every_axis_but_not_outstanding_comparisons(engine: Engine, judging: Judging) -> None:
    arrange(engine, axes=(("sad", "Sadder?"), ("mad", "Madder?")))
    move_stage(engine, judging, "judging")
    judge_once(judging, "ann", "sad", "a")
    judge_once(judging, "bob", "sad", "skip")
    judge_once(judging, "ann", "mad", "b")
    judging.turn(EXP, "bob", "mad")

    assert _count(engine, judging) == 3


def test_is_zero_before_any_judgement(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    judging.turn(EXP, "ann", "sad")

    assert _count(engine, judging) == 0


def test_counts_only_this_experiment(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    arrange(engine, experiment="other", items=("p", "q"), axes=(("mad", "Madder?"),), participants=("dan",))
    move_stage(engine, judging, "judging")
    move_stage(engine, judging, "judging", experiment="other")
    judge_once(judging, "ann", "sad", "a")
    judge_once(judging, "bob", "sad", "b")
    judge_once(judging, "dan", "mad", "a", experiment="other")

    with Session(engine) as s:
        assert (judging.judgement_count(s, EXP), judging.judgement_count(s, "other")) == (2, 1)
