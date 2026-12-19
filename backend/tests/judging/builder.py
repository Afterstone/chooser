"""Drives Judging in tests: strategies, a stepped clock, and serving and judging in one call."""

from datetime import datetime, timedelta

import numpy as np
from sqlalchemy import Engine

from chooser.events import Publish
from chooser.judging import Judge, Judging, Shown, Turn
from chooser.ranking import AxisLog, BayesianBradleyTerry, Fit, Outcome, RankingStrategy

from ..builder import EXP, T0


class PerHead:
    """Scores like Bayesian Bradley-Terry, but suggests 10 Judgements per Participant, so tests can see who is counted."""

    name = "per_head"
    version = "1"
    accepts_foreign_data = True

    def suggested_quota(self, n_candidates: int, n_participants: int) -> int:
        return 10 * n_participants

    def fit(self, log: AxisLog) -> Fit:
        return BayesianBradleyTerry().fit(log)


REGISTRY: dict[str, RankingStrategy] = {s.name: s for s in (BayesianBradleyTerry(), PerHead())}


class StepClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def new_judging(
    engine: Engine, clock: StepClock, rng: np.random.Generator, publish: Publish = lambda _e, _ev: None, default_strategy: str = BayesianBradleyTerry.name
) -> Judging:
    return Judging(engine, REGISTRY, publish, clock, rng, default_strategy=default_strategy)


def shown(turn: Turn) -> Shown:
    if turn.comparison is None:
        raise AssertionError("no Comparison was served")
    return turn.comparison


def judge_once(judging: Judging, participant: str, axis: str, outcome: Outcome, *, experiment: str = EXP) -> Shown:
    """Serves a Comparison and judges it; returns what was judged."""
    comparison = shown(judging.turn(experiment, participant, axis))
    judging.turn(experiment, participant, axis, Judge(comparison.served, outcome))
    return comparison
