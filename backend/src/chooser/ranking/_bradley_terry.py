"""Bayesian Bradley-Terry scoring shared by the strategies. Private to the ranking module."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
from itertools import combinations

import numpy as np

from .log import AxisLog, CandidateId, ParticipantId
from .strategy import Pick, Score

PRIOR_VARIANCE = 1.0
_NEWTON_STEPS = 50
_TOLERANCE = 1e-9
_CONFIDENCE_SAMPLES = 200


@dataclass(frozen=True)
class _Posterior:
    mean: np.ndarray
    covariance: np.ndarray


def _laplace_posterior(log: AxisLog) -> _Posterior:
    """MAP estimate of P(winner beats loser) = sigmoid(s_winner - s_loser) under a N(0, PRIOR_VARIANCE) prior."""
    index = {c: i for i, c in enumerate(log.candidates)}
    winners, losers = [], []
    for s in log.served:
        if s.outcome == "a":
            winners.append(index[s.a])
            losers.append(index[s.b])
        elif s.outcome == "b":
            winners.append(index[s.b])
            losers.append(index[s.a])
    w, lo = np.array(winners, dtype=int), np.array(losers, dtype=int)
    n = len(log.candidates)
    prior_precision = np.eye(n) / PRIOR_VARIANCE

    s = np.zeros(n)
    hessian = prior_precision
    for _ in range(_NEWTON_STEPS):
        p = 1.0 / (1.0 + np.exp(-(s[w] - s[lo])))
        gradient = -prior_precision @ s
        np.add.at(gradient, w, 1.0 - p)
        np.add.at(gradient, lo, -(1.0 - p))
        curvature = p * (1.0 - p)
        hessian = prior_precision.copy()
        np.add.at(hessian, (w, w), curvature)
        np.add.at(hessian, (lo, lo), curvature)
        np.add.at(hessian, (w, lo), -curvature)
        np.add.at(hessian, (lo, w), -curvature)
        step = np.linalg.solve(hessian, gradient)
        s = s + step
        if np.max(np.abs(step), initial=0.0) < _TOLERANCE:
            break
    return _Posterior(mean=s, covariance=np.linalg.inv(hessian))


@dataclass(frozen=True)
class BradleyTerryFit:
    log: AxisLog
    strategy: str
    version: str
    outstanding_ttl: timedelta
    active: bool

    @cached_property
    def _posterior(self) -> _Posterior:
        return _laplace_posterior(self.log)

    @cached_property
    def confidence(self) -> float:
        if len(self.log.candidates) < 2:  # noqa: PLR2004 - ordering needs two Candidates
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
        if len(self.log.candidates) < 2:  # noqa: PLR2004 - a Comparison needs two Candidates
            return None
        outstanding = self.log.outstanding(now, self.outstanding_ttl)
        for s in outstanding:
            if s.participant == p:
                return Pick(a=s.a, b=s.b, strategy=s.strategy, version=s.version, reuse=s.id)
        taken = {frozenset((s.a, s.b)) for s in outstanding}
        taken |= {frozenset((s.a, s.b)) for s in self.log.served if s.participant == p and s.outcome == "skip"}
        pairs = list(combinations(self.log.candidates, 2))
        free = [pair for pair in pairs if frozenset(pair) not in taken] or pairs
        a, b = self._most_informative(free, rng) if self.active else free[rng.integers(len(free))]
        if rng.random() < 0.5:  # noqa: PLR2004 - fair coin for which Candidate is shown first
            a, b = b, a
        return Pick(a=a, b=b, strategy=self.strategy, version=self.version)

    def _most_informative(self, pairs: list[tuple[CandidateId, CandidateId]], rng: np.random.Generator) -> tuple[CandidateId, CandidateId]:
        """Expected information from one Judgement, approximately p(1 - p) * Var(s_i - s_j). Ties broken at random."""
        post = self._posterior
        index = {c: k for k, c in enumerate(self.log.candidates)}
        i = np.array([index[a] for a, _ in pairs])
        j = np.array([index[b] for _, b in pairs])
        p = 1.0 / (1.0 + np.exp(-(post.mean[i] - post.mean[j])))
        variance = post.covariance[i, i] + post.covariance[j, j] - 2 * post.covariance[i, j]
        gain = p * (1.0 - p) * variance
        best = np.flatnonzero(gain >= gain.max() - 1e-12)
        return pairs[best[rng.integers(len(best))]]

    @property
    def scores(self) -> Mapping[CandidateId, Score]:
        post = self._posterior
        return {c: Score(mean=float(post.mean[i]), variance=float(post.covariance[i, i])) for i, c in enumerate(self.log.candidates)}
