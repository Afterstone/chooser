import pytest

from chooser.ranking import BayesianBradleyTerry, RankingStrategy, UniformRandom


@pytest.fixture(scope="session", params=[BayesianBradleyTerry, UniformRandom], ids=lambda cls: cls.__name__)
def strategy(request: pytest.FixtureRequest) -> RankingStrategy:
    return request.param()
