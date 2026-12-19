"""The simulation harness driving the whole stack: Judging on real SQLite, with simulated Participants."""

from pathlib import Path

import numpy as np
import pytest
from scipy.stats import kendalltau
from sqlmodel import SQLModel

from chooser.db import make_engine
from chooser.judging import Judge, Judging

from .builder import EXP, StepClock, arrange, move_stage
from .conftest import REGISTRY

# The same setup as the ranking module's harness: ten Candidates 0.44 logits apart, six Participants.
TRUE_SCORES = {f"c{i}": s for i, s in enumerate(np.linspace(-2.0, 2.0, 10))}
PARTICIPANTS = ("ann", "bob", "cat", "dan", "eve", "fay")
SEEDS = 20


def win_probability(score_difference: float) -> float:
    """Bradley-Terry odds that the first Candidate is chosen."""
    return 1.0 / (1.0 + np.exp(-score_difference))


def recovery(tmp_path: Path, seed: int, judgements_each: int) -> float:
    engine = make_engine(f"sqlite:///{tmp_path / f'run{seed}.db'}")
    SQLModel.metadata.create_all(engine)
    rng = np.random.default_rng(seed)
    clock = StepClock()
    judging = Judging(engine, REGISTRY, lambda _e, _ev: None, clock, rng)
    arrange(engine, candidates=tuple(TRUE_SCORES), participants=PARTICIPANTS)
    move_stage(engine, judging, "judging")

    for _ in range(judgements_each):
        for p in PARTICIPANTS:
            shown = judging.turn(EXP, p, "sad").comparison
            assert shown is not None
            chose_a = rng.random() < win_probability(TRUE_SCORES[shown.a.id] - TRUE_SCORES[shown.b.id])
            judging.turn(EXP, p, "sad", Judge(shown.served, "a" if chose_a else "b"))
            clock.advance(1)

    move_stage(engine, judging, "results")
    (sad,) = judging.results(EXP)
    engine.dispose()
    scores = {r.candidate.id: r.score.mean for r in sad.ranked}
    return kendalltau([scores[c] for c in TRUE_SCORES], list(TRUE_SCORES.values())).statistic


@pytest.mark.slow
def test_judging_recovers_the_true_order_within_ten_judgements_each(tmp_path: Path) -> None:
    assert np.mean([recovery(tmp_path, seed, judgements_each=10) for seed in range(SEEDS)]) >= 0.8
