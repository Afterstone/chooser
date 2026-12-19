import pytest

from chooser.ranking import RankingStrategy


@pytest.mark.parametrize(("n_candidates", "quota"), [(2, 1), (5, 4), (10, 7), (20, 14)])
def test_suggested_quota_is_root_of_the_number_of_possible_comparisons(strategy: RankingStrategy, n_candidates: int, quota: int) -> None:
    assert strategy.suggested_quota(n_candidates, n_participants=6) == quota
