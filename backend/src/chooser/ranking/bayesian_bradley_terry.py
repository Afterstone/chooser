from datetime import timedelta

from ._bradley_terry import BradleyTerryFit
from .log import AxisLog
from .strategy import DEFAULT_OUTSTANDING_TTL, default_quota


class BayesianBradleyTerry:
    name = "bayesian_bradley_terry"
    version = "1"
    accepts_foreign_data = True

    def __init__(self, outstanding_ttl: timedelta = DEFAULT_OUTSTANDING_TTL) -> None:
        self.outstanding_ttl = outstanding_ttl

    def suggested_quota(self, n_candidates: int, n_participants: int) -> int:
        return default_quota(n_candidates)

    def fit(self, log: AxisLog) -> BradleyTerryFit:
        return BradleyTerryFit(log, strategy=self.name, version=self.version, outstanding_ttl=self.outstanding_ttl, active=True)
