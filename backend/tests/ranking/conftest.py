import pytest

from chooser.ranking import BayesianBradleyTerry, RankingStrategy, UniformRandom

type StrategyClass = type[BayesianBradleyTerry | UniformRandom]

STRATEGY_CLASSES: tuple[StrategyClass, ...] = (BayesianBradleyTerry, UniformRandom)


@pytest.fixture(scope="session", params=STRATEGY_CLASSES, ids=lambda cls: cls.__name__)
def strategy_class(request: pytest.FixtureRequest) -> StrategyClass:
    return request.param


@pytest.fixture(scope="session")
def strategy(strategy_class: StrategyClass) -> RankingStrategy:
    return strategy_class()
