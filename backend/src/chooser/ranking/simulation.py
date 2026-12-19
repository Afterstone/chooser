"""Simulated Judging: noisy Participants with known true scores answer whatever a strategy serves."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta

import numpy as np

from ._bradley_terry import win_probability
from .log import AxisLog, CandidateId, Outcome, ParticipantId, Served
from .strategy import RankingStrategy

_START = datetime(2000, 1, 1, tzinfo=UTC)


def simulate(
    strategy: RankingStrategy,
    true_scores: Mapping[CandidateId, float],
    participants: Sequence[ParticipantId],
    judgements_each: int,
    rng: np.random.Generator,
) -> AxisLog:
    """Participants take turns. Each answers A with probability sigmoid(true_a - true_b), straight away."""
    log = AxisLog(candidates=tuple(true_scores), served=())
    step = 0
    for _ in range(judgements_each):
        for p in participants:
            now = _START + timedelta(seconds=step)
            pick = strategy.fit(log).next_comparison(p, now, rng)
            if pick is None:
                return log
            p_a = win_probability(true_scores[pick.a] - true_scores[pick.b])
            outcome: Outcome = "a" if rng.random() < p_a else "b"
            served = Served(
                id=f"sim{step}",
                participant=p,
                a=pick.a,
                b=pick.b,
                strategy=pick.strategy,
                version=pick.version,
                served_at=now,
                outcome=outcome,
                judged_at=now,
            )
            log = AxisLog(candidates=log.candidates, served=(*log.served, served))
            step += 1
    return log
