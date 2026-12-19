"""The simulation harness driving the whole stack: Judging on real SQLite, with simulated Participants."""

from pathlib import Path

import numpy as np
import pytest
from scipy.stats import kendalltau

from chooser.judging import Judge

from ..builder import EXP, arrange, move_stage, new_engine
from .builder import StepClock, new_judging, shown

# The same setup as the ranking module's harness: ten Candidates 0.44 logits apart, six Participants.
TRUE_SCORES = {f"c{i}": s for i, s in enumerate(np.linspace(-2.0, 2.0, 10))}
PARTICIPANTS = ("ann", "bob", "cat", "dan", "eve", "fay")
SEEDS = 30


def win_probability(score_difference: float) -> float:
    """Bradley-Terry odds that the first Candidate is chosen."""
    return 1.0 / (1.0 + np.exp(-score_difference))


def recovery(tmp_path: Path, seed: int, judgements_each: int) -> float:
    engine = new_engine(tmp_path / f"run{seed}.db")
    rng = np.random.default_rng(seed)
    clock = StepClock()
    judging = new_judging(engine, clock, rng)
    arrange(engine, items=tuple(TRUE_SCORES), participants=PARTICIPANTS)
    move_stage(engine, judging, "judging")

    for _ in range(judgements_each):
        for p in PARTICIPANTS:
            comparison = shown(judging.turn(EXP, p, "sad"))
            chose_a = rng.random() < win_probability(TRUE_SCORES[comparison.a.name] - TRUE_SCORES[comparison.b.name])
            judging.turn(EXP, p, "sad", Judge(comparison.served, "a" if chose_a else "b"))
            clock.advance(1)

    move_stage(engine, judging, "results")
    (sad,) = judging.results(EXP)
    engine.dispose()
    scores = {r.candidate.name: r.score.mean for r in sad.ranked}
    return kendalltau([scores[c] for c in TRUE_SCORES], list(TRUE_SCORES.values())).statistic


@pytest.mark.slow
def test_judging_recovers_the_true_order_within_ten_judgements_each(tmp_path: Path) -> None:
    assert np.mean([recovery(tmp_path, seed, judgements_each=10) for seed in range(SEEDS)]) >= 0.8
