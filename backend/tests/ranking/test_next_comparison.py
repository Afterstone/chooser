import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from chooser.ranking import AxisLog, Pick, RankingStrategy

from .factories import at, served
from .gen import PARTICIPANTS, axis_logs


def rng() -> np.random.Generator:
    return np.random.default_rng(0)


@pytest.mark.parametrize("candidates", [(), ("x",)], ids=["none", "one"])
def test_nothing_is_served_when_there_is_nothing_to_compare(strategy: RankingStrategy, candidates: tuple[str, ...]) -> None:
    fit = strategy.fit(AxisLog(candidates=candidates, served=()))

    assert fit.next_comparison("ann", at(0), rng()) is None


def test_serves_two_different_candidates_stamped_with_the_strategy(strategy: RankingStrategy) -> None:
    pick = strategy.fit(AxisLog(candidates=("x", "y", "z"), served=())).next_comparison("ann", at(0), rng())

    assert pick is not None
    assert {pick.a, pick.b} <= {"x", "y", "z"}
    assert pick.a != pick.b
    assert (pick.strategy, pick.version, pick.reuse) == (strategy.name, strategy.version, None)


def test_a_participant_with_an_open_comparison_gets_it_back(strategy: RankingStrategy) -> None:
    open_one = served("ann", "y", "z", None, served_s=0, strategy=strategy.name, version=strategy.version)
    log = AxisLog(candidates=("w", "x", "y", "z"), served=(served("bob", "w", "x", "a"), open_one))

    pick = strategy.fit(log).next_comparison("ann", at(30), rng())

    assert pick == Pick(a="y", b="z", strategy=strategy.name, version=strategy.version, reuse=open_one.id)


def test_comparisons_open_for_someone_else_are_avoided(strategy: RankingStrategy) -> None:
    log = AxisLog(
        candidates=("x", "y", "z"),
        served=(served("bob", "x", "y", None, served_s=0), served("cat", "z", "x", None, served_s=0)),
    )
    fit = strategy.fit(log)

    picks = {frozenset(_pair(fit.next_comparison("ann", at(30), np.random.default_rng(seed)))) for seed in range(20)}

    assert picks == {frozenset({"y", "z"})}


def test_a_comparison_is_still_served_when_every_one_is_open_for_someone_else(strategy: RankingStrategy) -> None:
    log = AxisLog(candidates=("x", "y"), served=(served("bob", "x", "y", None, served_s=0),))

    pick = strategy.fit(log).next_comparison("ann", at(30), rng())

    assert pick is not None
    assert {pick.a, pick.b} == {"x", "y"}
    assert pick.reuse is None


def test_a_participant_is_not_served_a_comparison_they_skipped(strategy: RankingStrategy) -> None:
    log = AxisLog(
        candidates=("x", "y", "z"),
        served=(served("ann", "x", "y", "skip"), served("ann", "z", "x", "skip")),
    )
    fit = strategy.fit(log)

    picks = {frozenset(_pair(fit.next_comparison("ann", at(30), np.random.default_rng(seed)))) for seed in range(20)}

    assert picks == {frozenset({"y", "z"})}


@given(log=axis_logs(min_candidates=0), seed=st.integers(0, 2**32 - 1), participant=st.sampled_from(PARTICIPANTS))
def test_the_same_inputs_and_seed_give_the_same_pick(strategy: RankingStrategy, log: AxisLog, seed: int, participant: str) -> None:
    now = at(10 * len(log.served))

    first = strategy.fit(log).next_comparison(participant, now, np.random.default_rng(seed))
    again = strategy.fit(log).next_comparison(participant, now, np.random.default_rng(seed))

    assert first == again


def _pair(pick: Pick | None) -> tuple[str, str]:
    assert pick is not None
    return pick.a, pick.b
