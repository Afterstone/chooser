import numpy as np
import pytest
from scipy.stats import kendalltau

from chooser.ranking import AxisLog, BayesianBradleyTerry, RankingStrategy, UniformRandom
from chooser.ranking.simulation import simulate

PRODUCTION: tuple[RankingStrategy, ...] = (BayesianBradleyTerry(),)
BASELINES: tuple[RankingStrategy, ...] = (UniformRandom(),)

# Ten Candidates 0.44 logits apart: neighbours beat each other only about 61% of the time.
TRUE_SCORES = {f"c{i}": s for i, s in enumerate(np.linspace(-2.0, 2.0, 10))}
PARTICIPANTS = ("ann", "bob", "cat", "dan", "eve", "fay")


def _name(strategy: RankingStrategy) -> str:
    return strategy.name


def recovery(strategy: RankingStrategy, judgements_each: int, seed: int) -> float:
    log = simulate(strategy, TRUE_SCORES, PARTICIPANTS, judgements_each=judgements_each, rng=np.random.default_rng(seed))
    scores = strategy.fit(log).scores
    candidates = list(TRUE_SCORES)
    return kendalltau([scores[c].mean for c in candidates], [TRUE_SCORES[c] for c in candidates]).statistic


def overlap_share(log: AxisLog) -> float:
    """Share of answered Judgements on two Candidates that another Participant had already judged."""
    judged: dict[frozenset[str], set[str]] = {}
    overlapping = answered = 0
    for s in log.served:
        if s.outcome not in ("a", "b"):
            continue
        people = judged.setdefault(frozenset((s.a, s.b)), set())
        overlapping += bool(people - {s.participant})
        answered += 1
        people.add(s.participant)
    return overlapping / answered


@pytest.mark.slow
@pytest.mark.parametrize("strategy", PRODUCTION, ids=_name)
def test_a_production_strategy_recovers_the_true_order_within_ten_judgements_each(strategy: RankingStrategy) -> None:
    assert np.mean([recovery(strategy, 10, seed) for seed in range(20)]) >= 0.8


@pytest.mark.slow
@pytest.mark.parametrize("baseline", BASELINES, ids=_name)
@pytest.mark.parametrize("strategy", PRODUCTION, ids=_name)
def test_a_production_strategy_beats_every_baseline_at_the_quota(strategy: RankingStrategy, baseline: RankingStrategy) -> None:
    quota = strategy.suggested_quota(len(TRUE_SCORES), len(PARTICIPANTS))

    gains = [recovery(strategy, quota, seed) - recovery(baseline, quota, seed) for seed in range(200)]

    assert np.mean(gains) > 0


@pytest.mark.slow
@pytest.mark.parametrize("n_participants", [3, 6, 9])
@pytest.mark.parametrize("n_candidates", [5, 10, 20])
@pytest.mark.parametrize("strategy", PRODUCTION + BASELINES, ids=_name)
def test_some_judgements_are_on_candidates_another_participant_has_judged(strategy: RankingStrategy, n_candidates: int, n_participants: int) -> None:
    true_scores = {f"c{i}": s for i, s in enumerate(np.linspace(-2.0, 2.0, n_candidates))}
    participants = tuple(f"p{i}" for i in range(n_participants))
    quota = strategy.suggested_quota(n_candidates, n_participants)

    shares = [overlap_share(simulate(strategy, true_scores, participants, quota, np.random.default_rng(seed))) for seed in range(20)]

    assert np.mean(shares) >= 0.08
