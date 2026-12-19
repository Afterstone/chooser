from collections.abc import Callable

from sqlalchemy import Engine

from chooser.judging import Judge, Judging, Shown
from chooser.ranking import Outcome

from .builder import EXP, arrange, move_stage

type Answer = Callable[[Shown], Outcome]


def prefer_earlier_letter(shown: Shown) -> Outcome:
    return "a" if shown.a.name < shown.b.name else "b"


def judge_rounds(judging: Judging, answer: Answer, rounds: int, participants: tuple[str, ...] = ("ann", "bob")) -> None:
    for _ in range(rounds):
        for p in participants:
            shown = judging.turn(EXP, p, "sad").comparison
            assert shown is not None
            judging.turn(EXP, p, "sad", Judge(shown.served, answer(shown)))


def test_results_rank_candidates_by_score_highest_first(engine: Engine, judging: Judging) -> None:
    arrange(engine, candidates=("z", "x", "y"))
    move_stage(engine, judging, "judging")
    judge_rounds(judging, prefer_earlier_letter, rounds=6)
    move_stage(engine, judging, "results")

    (sad,) = judging.results(EXP)

    assert [r.candidate.name for r in sad.ranked] == ["x", "y", "z"]


def test_a_candidate_skipped_in_most_of_its_judgements_is_faded(engine: Engine, judging: Judging) -> None:
    arrange(engine, candidates=("w", "x", "y", "z"))
    move_stage(engine, judging, "judging")
    judge_rounds(judging, lambda shown: "skip" if "w" in (shown.a.name, shown.b.name) else prefer_earlier_letter(shown), rounds=6)
    move_stage(engine, judging, "results")

    (sad,) = judging.results(EXP)

    assert {r.candidate.name for r in sad.ranked if r.faded} == {"w"}
