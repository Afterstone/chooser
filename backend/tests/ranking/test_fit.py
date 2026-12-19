from dataclasses import replace

import pytest
from hypothesis import given

from chooser.ranking import AxisLog, RankingStrategy

from .factories import served
from .gen import axis_logs


def test_with_no_judgements_every_candidate_scores_the_same(strategy: RankingStrategy) -> None:
    scores = strategy.fit(AxisLog(candidates=("x", "y", "z"), served=())).scores

    assert scores["x"] == scores["y"] == scores["z"]


def test_candidates_that_keep_winning_rank_higher(strategy: RankingStrategy) -> None:
    log = AxisLog(
        candidates=("x", "y", "z"),
        served=(
            *[served("ann", "x", "y", "a") for _ in range(3)],
            *[served("bob", "z", "y", "b") for _ in range(3)],
            *[served("cat", "x", "z", "a") for _ in range(3)],
        ),
    )

    scores = strategy.fit(log).scores

    assert scores["x"].mean > scores["y"].mean > scores["z"].mean


@given(log=axis_logs())
def test_skips_never_move_scores(strategy: RankingStrategy, log: AxisLog) -> None:
    without_skips = replace(log, served=tuple(s for s in log.served if s.outcome != "skip"))

    assert strategy.fit(log).scores == strategy.fit(without_skips).scores


@given(log=axis_logs(min_candidates=0))
def test_scores_are_the_same_on_every_refit(strategy: RankingStrategy, log: AxisLog) -> None:
    assert strategy.fit(log).scores == strategy.fit(log).scores


@given(log=axis_logs(min_candidates=0))
def test_confidence_is_between_zero_and_one(strategy: RankingStrategy, log: AxisLog) -> None:
    assert 0.0 <= strategy.fit(log).confidence <= 1.0


@given(log=axis_logs(min_candidates=0))
def test_confidence_is_the_same_on_every_refit(strategy: RankingStrategy, log: AxisLog) -> None:
    assert strategy.fit(log).confidence == strategy.fit(log).confidence


@pytest.mark.parametrize("candidates", [(), ("x",)], ids=["none", "one"])
def test_confidence_is_one_when_there_is_nothing_to_order(strategy: RankingStrategy, candidates: tuple[str, ...]) -> None:
    assert strategy.fit(AxisLog(candidates=candidates, served=())).confidence == 1.0


def test_confidence_is_near_zero_before_any_judgements(strategy: RankingStrategy) -> None:
    assert strategy.fit(AxisLog(candidates=("x", "y", "z"), served=())).confidence < 0.1


def test_confidence_is_near_one_after_many_consistent_judgements(strategy: RankingStrategy) -> None:
    log = AxisLog(
        candidates=("x", "y", "z"),
        served=(
            *[served("ann", "x", "y", "a") for _ in range(30)],
            *[served("bob", "y", "z", "a") for _ in range(30)],
            *[served("cat", "x", "z", "a") for _ in range(30)],
        ),
    )

    assert strategy.fit(log).confidence > 0.9
