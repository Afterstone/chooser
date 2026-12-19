import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

import numpy as np

from .log import AxisLog, CandidateId, ParticipantId, ServedId


@dataclass(frozen=True)
class Score:
    mean: float
    variance: float


@dataclass(frozen=True)
class Pick:
    a: CandidateId
    b: CandidateId
    strategy: str
    version: str
    reuse: ServedId | None = None


class Fit(Protocol):
    """One Axis, fitted. Never persisted."""

    @property
    def scores(self) -> Mapping[CandidateId, Score]: ...

    @property
    def confidence(self) -> float: ...

    def next_comparison(self, p: ParticipantId, now: datetime, rng: np.random.Generator) -> Pick | None: ...


class RankingStrategy(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...

    @property
    def accepts_foreign_data(self) -> bool: ...

    def suggested_quota(self, n_candidates: int, n_participants: int) -> int: ...

    def fit(self, log: AxisLog) -> Fit: ...


DEFAULT_OUTSTANDING_TTL = timedelta(minutes=2)


def default_quota(n_candidates: int) -> int:
    return math.ceil(math.sqrt(n_candidates * (n_candidates - 1) / 2))
