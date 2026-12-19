import numpy as np
import pytest
from scipy.stats import kendalltau

from chooser.ranking import BayesianBradleyTerry, RankingStrategy, UniformRandom
from chooser.ranking.simulation import simulate

# Ten Candidates 0.44 logits apart: neighbours beat each other only about 61% of the time.
TRUE_SCORES = {f"c{i}": s for i, s in enumerate(np.linspace(-2.0, 2.0, 10))}
PARTICIPANTS = ("ann", "bob", "cat", "dan", "eve", "fay")


def recovery(strategy: RankingStrategy, judgements_each: int, seed: int) -> float:
    log = simulate(strategy, TRUE_SCORES, PARTICIPANTS, judgements_each=judgements_each, rng=np.random.default_rng(seed))
    scores = strategy.fit(log).scores
    candidates = list(TRUE_SCORES)
    return kendalltau([scores[c].mean for c in candidates], [TRUE_SCORES[c] for c in candidates]).statistic


@pytest.mark.slow
def test_active_selection_recovers_the_true_order_within_ten_judgements_each() -> None:
    assert np.mean([recovery(BayesianBradleyTerry(), 10, seed) for seed in range(20)]) >= 0.8


@pytest.mark.slow
def test_at_least_a_tenth_of_comparisons_are_also_put_to_another_participant() -> None:
    strategy = BayesianBradleyTerry()
    quota = strategy.suggested_quota(len(TRUE_SCORES), len(PARTICIPANTS))
    shares = []
    for seed in range(20):
        log = simulate(strategy, TRUE_SCORES, PARTICIPANTS, judgements_each=quota, rng=np.random.default_rng(seed))
        asked: dict[frozenset[str], set[str]] = {}
        repeats = 0
        for s in log.served:
            people = asked.setdefault(frozenset((s.a, s.b)), set())
            repeats += bool(people - {s.participant})
            people.add(s.participant)
        shares.append(repeats / len(log.served))

    assert np.mean(shares) >= 0.1


@pytest.mark.slow
def test_active_selection_beats_uniform_random_at_the_quota() -> None:
    quota = BayesianBradleyTerry().suggested_quota(len(TRUE_SCORES), len(PARTICIPANTS))

    gains = [recovery(BayesianBradleyTerry(), quota, seed) - recovery(UniformRandom(), quota, seed) for seed in range(200)]

    assert np.mean(gains) > 0
