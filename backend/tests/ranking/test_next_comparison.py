from datetime import datetime, timedelta
from itertools import combinations

import numpy as np
import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from chooser.ranking import AxisLog, Fit, Pick, RankingStrategy

from .conftest import StrategyClass
from .factories import at, served
from .gen import PARTICIPANTS, axis_logs


def rng() -> np.random.Generator:
    return np.random.default_rng(0)


def _picks_over_seeds(fit: Fit) -> set[frozenset[str]]:
    """Ann's picks at t=30s over 20 seeds, as the Candidates regardless of order."""
    return {frozenset(_candidates(fit.next_comparison("ann", at(30), np.random.default_rng(seed)))) for seed in range(20)}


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


def test_a_participant_with_an_outstanding_comparison_gets_it_back(strategy: RankingStrategy) -> None:
    theirs = served("ann", "y", "z", None, served_s=0, strategy=strategy.name, version=strategy.version)
    log = AxisLog(candidates=("w", "x", "y", "z"), served=(served("bob", "w", "x", "a"), theirs))

    pick = strategy.fit(log).next_comparison("ann", at(30), rng())

    assert pick == Pick(a="y", b="z", strategy=strategy.name, version=strategy.version, reuse=theirs.id)


def test_a_participant_who_returns_after_the_ttl_still_gets_their_outstanding_comparison_back(strategy: RankingStrategy) -> None:
    theirs = served("ann", "y", "z", None, served_s=0, strategy=strategy.name, version=strategy.version)
    log = AxisLog(candidates=("w", "x", "y", "z"), served=(theirs,))

    pick = strategy.fit(log).next_comparison("ann", at(600), rng())

    assert pick == Pick(a="y", b="z", strategy=strategy.name, version=strategy.version, reuse=theirs.id)


def test_candidates_outstanding_for_someone_else_are_avoided(strategy: RankingStrategy) -> None:
    log = AxisLog(
        candidates=("x", "y", "z"),
        served=(served("bob", "x", "y", None, served_s=0), served("cat", "z", "x", None, served_s=0)),
    )

    assert _picks_over_seeds(strategy.fit(log)) == {frozenset({"y", "z"})}


def test_a_comparison_is_still_served_when_every_one_is_outstanding_for_someone_else(strategy: RankingStrategy) -> None:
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

    assert _picks_over_seeds(strategy.fit(log)) == {frozenset({"y", "z"})}


def test_a_participant_is_not_asked_about_the_same_two_candidates_again(strategy: RankingStrategy) -> None:
    log = AxisLog(
        candidates=("x", "y", "z"),
        served=(served("ann", "x", "y", "a"), served("ann", "z", "x", "b")),
    )

    assert _picks_over_seeds(strategy.fit(log)) == {frozenset({"y", "z"})}


def test_candidates_outstanding_for_someone_else_are_allowed_before_repeats_and_skips(strategy: RankingStrategy) -> None:
    log = AxisLog(
        candidates=("x", "y", "z"),
        served=(served("ann", "x", "y", "a"), served("ann", "y", "z", "skip"), served("bob", "x", "z", None)),
    )

    assert _picks_over_seeds(strategy.fit(log)) == {frozenset({"x", "z"})}


def test_candidates_already_put_to_a_participant_are_allowed_before_ones_they_skipped(strategy: RankingStrategy) -> None:
    log = AxisLog(
        candidates=("x", "y", "z"),
        served=(served("ann", "x", "y", "a"), served("ann", "y", "z", "skip"), served("ann", "x", "z", "skip")),
    )

    assert _picks_over_seeds(strategy.fit(log)) == {frozenset({"x", "y"})}


def test_an_overlap_pick_puts_candidates_someone_else_has_judged(strategy_class: StrategyClass) -> None:
    log = AxisLog(
        candidates=("w", "x", "y", "z"),
        served=(served("bob", "x", "y", "a", served_s=0), served("cat", "w", "z", None, served_s=10)),
    )

    assert _picks_over_seeds(strategy_class(overlap_rate=1.0).fit(log)) == {frozenset({"x", "y"})}


def test_an_overlap_pick_is_made_as_usual_when_nobody_has_judged_anything(strategy_class: StrategyClass) -> None:
    log = AxisLog(candidates=("w", "x", "y", "z"), served=(served("bob", "x", "y", "skip"), served("cat", "w", "z", None, served_s=10)))
    always, never = strategy_class(overlap_rate=1.0).fit(log), strategy_class(overlap_rate=0.0).fit(log)

    for seed in range(20):
        assert always.next_comparison("ann", at(30), np.random.default_rng(seed)) == never.next_comparison("ann", at(30), np.random.default_rng(seed))


@given(log=axis_logs(min_candidates=0), seed=st.integers(0, 2**32 - 1), participant=st.sampled_from(PARTICIPANTS))
def test_the_same_inputs_and_seed_give_the_same_pick(strategy: RankingStrategy, log: AxisLog, seed: int, participant: str) -> None:
    now = at(10 * len(log.served))

    first = strategy.fit(log).next_comparison(participant, now, np.random.default_rng(seed))
    again = strategy.fit(log).next_comparison(participant, now, np.random.default_rng(seed))

    assert first == again


# The properties below restate each rule straight from the rows, independently of AxisLog's helpers.
TTL = timedelta(minutes=2)


@given(log=axis_logs(), seed=st.integers(0, 2**32 - 1), participant=st.sampled_from(PARTICIPANTS))
def test_a_participant_with_an_outstanding_comparison_always_gets_it_back(strategy: RankingStrategy, log: AxisLog, seed: int, participant: str) -> None:
    theirs = [s for s in log.served if s.participant == participant and s.outcome is None]
    assume(theirs)

    pick = strategy.fit(log).next_comparison(participant, at(10 * len(log.served)), np.random.default_rng(seed))

    assert pick is not None
    assert pick.reuse in {s.id for s in theirs}


def _fresh_pick(strategy_class: StrategyClass, log: AxisLog, participant: str, seed: int) -> tuple[frozenset[str], datetime]:
    now = at(10 * len(log.served))
    fit = strategy_class(outstanding_ttl=TTL).fit(log)
    pick = fit.next_comparison(participant, now, np.random.default_rng(seed))
    assume(pick is not None and pick.reuse is None)
    assert pick is not None
    return frozenset((pick.a, pick.b)), now


def _all(log: AxisLog) -> set[frozenset[str]]:
    return {frozenset(c) for c in combinations(log.candidates, 2)}


def _put_to(log: AxisLog, participant: str) -> set[frozenset[str]]:
    return {frozenset((s.a, s.b)) for s in log.served if s.participant == participant}


def _skipped_by(log: AxisLog, participant: str) -> set[frozenset[str]]:
    return {frozenset((s.a, s.b)) for s in log.served if s.participant == participant and s.outcome == "skip"}


def _outstanding_for_others(log: AxisLog, participant: str, now: datetime) -> set[frozenset[str]]:
    return {frozenset((s.a, s.b)) for s in log.served if s.participant != participant and s.outcome is None and now - s.served_at < TTL}


@given(log=axis_logs(), seed=st.integers(0, 2**32 - 1), participant=st.sampled_from(PARTICIPANTS))
def test_the_pick_breaks_no_rule_when_some_two_candidates_break_none(strategy_class: StrategyClass, log: AxisLog, seed: int, participant: str) -> None:
    pick, now = _fresh_pick(strategy_class, log, participant, seed)
    clean = _all(log) - _outstanding_for_others(log, participant, now) - _put_to(log, participant)
    assume(clean)

    assert pick in clean


@given(log=axis_logs(max_candidates=3), seed=st.integers(0, 2**32 - 1), participant=st.sampled_from(PARTICIPANTS))
def test_a_participant_is_asked_again_only_when_every_two_candidates_have_been_put_to_them(
    strategy_class: StrategyClass, log: AxisLog, seed: int, participant: str
) -> None:
    pick, _ = _fresh_pick(strategy_class, log, participant, seed)

    if pick in _put_to(log, participant):
        assert _put_to(log, participant) == _all(log)


@given(log=axis_logs(max_candidates=3), seed=st.integers(0, 2**32 - 1), participant=st.sampled_from(PARTICIPANTS))
def test_a_participant_is_served_a_skip_again_only_when_they_skipped_every_two_candidates(
    strategy_class: StrategyClass, log: AxisLog, seed: int, participant: str
) -> None:
    pick, _ = _fresh_pick(strategy_class, log, participant, seed)

    if pick in _skipped_by(log, participant):
        assert _skipped_by(log, participant) == _all(log)


def _candidates(pick: Pick | None) -> tuple[str, str]:
    assert pick is not None
    return pick.a, pick.b
