"""Bayesian Bradley-Terry scoring and Comparison picking shared by the strategies. Private to the ranking module."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
from itertools import combinations

import numpy as np

from .log import AxisLog, CandidateId, ParticipantId
from .strategy import Pick, Score

PRIOR_VARIANCE = 1.0
DEFAULT_OUTSTANDING_TTL = timedelta(minutes=2)
DEFAULT_OVERLAP_RATE = 0.1
_MIN_CANDIDATES = 2  # a Comparison, and an ordering, needs two Candidates
_NEWTON_STEPS = 50
_TOLERANCE = 1e-9
_CONFIDENCE_SAMPLES = 200

type _CandidateComparison = tuple[CandidateId, CandidateId]


def default_quota(n_candidates: int) -> int:
    return math.ceil(math.sqrt(n_candidates * (n_candidates - 1) / 2))


def win_probability(score_difference: np.ndarray | float) -> np.ndarray:
    """Bradley-Terry odds that the first Candidate is chosen, given s_first - s_second."""
    return 1.0 / (1.0 + np.exp(-np.asarray(score_difference)))


@dataclass(frozen=True)
class _Posterior:
    index: Mapping[CandidateId, int]
    mean: np.ndarray
    covariance: np.ndarray


def _laplace_posterior(log: AxisLog) -> _Posterior:
    """MAP estimate of P(winner beats loser) = sigmoid(s_winner - s_loser) under a N(0, PRIOR_VARIANCE) prior."""
    index = {c: i for i, c in enumerate(log.candidates)}
    answered = [s for s in log.served if s.answered]
    winners = np.array([index[s.a if s.outcome == "a" else s.b] for s in answered], dtype=int)
    losers = np.array([index[s.b if s.outcome == "a" else s.a] for s in answered], dtype=int)
    n = len(log.candidates)
    prior_precision = np.eye(n) / PRIOR_VARIANCE

    scores = np.zeros(n)
    hessian = prior_precision
    for _ in range(_NEWTON_STEPS):
        p_win = win_probability(scores[winners] - scores[losers])
        gradient = -prior_precision @ scores
        np.add.at(gradient, winners, 1.0 - p_win)
        np.add.at(gradient, losers, -(1.0 - p_win))
        curvature = p_win * (1.0 - p_win)
        hessian = prior_precision.copy()
        np.add.at(hessian, (winners, winners), curvature)
        np.add.at(hessian, (losers, losers), curvature)
        np.add.at(hessian, (winners, losers), -curvature)
        np.add.at(hessian, (losers, winners), -curvature)
        step = np.linalg.solve(hessian, gradient)
        scores = scores + step
        if np.max(np.abs(step), initial=0.0) < _TOLERANCE:
            break
    return _Posterior(index=index, mean=scores, covariance=np.linalg.inv(hessian))


@dataclass(frozen=True)
class BradleyTerryFit:
    log: AxisLog
    strategy: str
    version: str
    outstanding_ttl: timedelta
    overlap_rate: float
    active: bool

    @cached_property
    def _posterior(self) -> _Posterior:
        return _laplace_posterior(self.log)

    @cached_property
    def confidence(self) -> float:
        if len(self.log.candidates) < _MIN_CANDIDATES:
            return 1.0
        post = self._posterior
        rng = np.random.default_rng(int(self.log.fingerprint()[:16], 16))
        samples = rng.multivariate_normal(post.mean, post.covariance, size=_CONFIDENCE_SAMPLES, method="cholesky")
        i, j = np.triu_indices(len(post.mean), k=1)
        reference = np.sign(post.mean[i] - post.mean[j])
        agreement = np.sign(samples[:, i] - samples[:, j]) * reference
        tau = agreement.mean(axis=1)
        return float(np.clip(tau.mean(), 0.0, 1.0))

    def next_comparison(self, p: ParticipantId, now: datetime, rng: np.random.Generator) -> Pick | None:
        if len(self.log.candidates) < _MIN_CANDIDATES:
            return None
        own_outstanding = self.log.outstanding_for(p)
        if own_outstanding is not None:
            return Pick(a=own_outstanding.a, b=own_outstanding.b, strategy=own_outstanding.strategy, version=own_outstanding.version, reuse=own_outstanding.id)
        skipped = {s.candidates for s in self.log.skipped_by(p)}
        put_before = {s.candidates for s in self.log.put_to(p)} - skipped
        outstanding_for_others = {s.candidates for s in self.log.outstanding(now, self.outstanding_ttl)}
        candidate_comparisons = list(combinations(self.log.candidates, 2))

        def allowed(excluded: set[frozenset[CandidateId]], within: set[frozenset[CandidateId]] | None = None) -> list[_CandidateComparison]:
            return [c for c in candidate_comparisons if frozenset(c) not in excluded and (within is None or frozenset(c) in within)]

        choices = next(
            choices for excluded in (outstanding_for_others | put_before | skipped, put_before | skipped, skipped, set()) if (choices := allowed(excluded))
        )
        overlap = allowed(outstanding_for_others | put_before | skipped, within={s.candidates for s in self.log.judged_by_others(p)})
        if overlap and rng.random() < self.overlap_rate:
            choices = overlap
        a, b = self._most_informative(choices, rng) if self.active else choices[rng.integers(len(choices))]
        if rng.random() < 0.5:  # noqa: PLR2004 - fair coin for which Candidate is shown first
            a, b = b, a
        return Pick(a=a, b=b, strategy=self.strategy, version=self.version)

    def _most_informative(self, choices: list[_CandidateComparison], rng: np.random.Generator) -> _CandidateComparison:
        """Expected information from one Judgement, approximately p(1 - p) * Var(s_i - s_j). Ties broken at random."""
        post = self._posterior
        i = np.array([post.index[a] for a, _ in choices])
        j = np.array([post.index[b] for _, b in choices])
        p_win = win_probability(post.mean[i] - post.mean[j])
        variance = post.covariance[i, i] + post.covariance[j, j] - 2 * post.covariance[i, j]
        gain = p_win * (1.0 - p_win) * variance
        best = np.flatnonzero(gain >= gain.max() - 1e-12)
        return choices[best[rng.integers(len(best))]]

    @property
    def scores(self) -> Mapping[CandidateId, Score]:
        post = self._posterior
        return {c: Score(mean=float(post.mean[i]), variance=float(post.covariance[i, i])) for c, i in post.index.items()}
