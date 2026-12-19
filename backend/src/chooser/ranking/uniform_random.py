from datetime import timedelta

from ._bradley_terry import DEFAULT_OUTSTANDING_TTL, DEFAULT_OVERLAP_RATE, BradleyTerryFit, default_quota
from .log import AxisLog
from .strategy import Fit


class UniformRandom:
    name = "uniform_random"
    version = "1"
    accepts_foreign_data = True

    def __init__(self, outstanding_ttl: timedelta = DEFAULT_OUTSTANDING_TTL, overlap_rate: float = DEFAULT_OVERLAP_RATE) -> None:
        self.outstanding_ttl = outstanding_ttl
        self.overlap_rate = overlap_rate

    def suggested_quota(self, n_candidates: int, n_participants: int) -> int:
        return default_quota(n_candidates)

    def fit(self, log: AxisLog) -> Fit:
        return BradleyTerryFit(
            log, strategy=self.name, version=self.version, outstanding_ttl=self.outstanding_ttl, overlap_rate=self.overlap_rate, active=False
        )
