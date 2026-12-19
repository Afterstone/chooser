import os
import subprocess  # runs this interpreter on a fixed script  # nosec B404
import sys
from dataclasses import replace
from datetime import timedelta

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from chooser.ranking import AxisLog, Served

from .factories import at, served
from .gen import axis_logs


def test_answered_count_counts_only_a_and_b_judgements_by_that_participant() -> None:
    log = AxisLog(
        candidates=("x", "y", "z"),
        served=(
            served("ann", "x", "y", "a"),
            served("ann", "y", "z", "b"),
            served("ann", "x", "z", "skip"),
            served("ann", "x", "y", None),
            served("bob", "x", "y", "a"),
        ),
    )

    assert log.answered_count("ann") == 2


def test_skip_share_is_skips_over_judgements_involving_each_candidate() -> None:
    log = AxisLog(
        candidates=("x", "y", "z", "w"),
        served=(
            served("ann", "x", "y", "skip"),
            served("ann", "x", "z", "skip"),
            served("bob", "x", "y", "a"),
            served("bob", "y", "z", "b"),
            served("bob", "x", "z", None),
        ),
    )

    assert log.skip_share() == {"x": 2 / 3, "y": 1 / 3, "z": 1 / 2, "w": 0.0}


def test_outstanding_is_unanswered_comparisons_younger_than_the_ttl() -> None:
    stale = served("ann", "x", "y", None, served_s=0)
    fresh = served("bob", "x", "z", None, served_s=100)
    answered = served("cat", "y", "z", "a", served_s=150)
    log = AxisLog(candidates=("x", "y", "z"), served=(stale, fresh, answered))

    assert log.outstanding(now=at(200), ttl=timedelta(seconds=120)) == (fresh,)


def test_as_of_shows_the_log_as_it_stood_at_that_moment() -> None:
    early = served("ann", "x", "y", "a", served_s=0, judged_s=10)
    judged_later = served("bob", "x", "z", "b", served_s=20, judged_s=90)
    served_later = served("cat", "y", "z", "a", served_s=60, judged_s=70)
    log = AxisLog(candidates=("x", "y", "z"), served=(early, judged_later, served_later))

    assert log.as_of(at(50)) == AxisLog(
        candidates=("x", "y", "z"),
        served=(early, replace(judged_later, outcome=None, judged_at=None)),
    )


@pytest.mark.parametrize(
    "bad",
    [
        served("ann", "x", "nobody", "a"),
        served("ann", "x", "x", "a"),
        replace(served("ann", "x", "y", "a"), judged_at=None),
        replace(served("ann", "x", "y", None), judged_at=at(5)),
    ],
    ids=["unknown candidate", "candidate against itself", "outcome without time", "time without outcome"],
)
def test_inconsistent_log_is_rejected(bad: Served) -> None:
    with pytest.raises(ValueError):
        AxisLog(candidates=("x", "y"), served=(bad,))


@given(axis_logs())
def test_equal_logs_have_equal_fingerprints(log: AxisLog) -> None:
    copy = AxisLog(candidates=tuple(log.candidates), served=tuple(replace(s) for s in log.served))

    assert copy.fingerprint() == log.fingerprint()


@given(axis_logs(), st.data())
def test_changing_a_judgement_changes_the_fingerprint(log: AxisLog, data: st.DataObject) -> None:
    assume(log.served)
    i = data.draw(st.integers(0, len(log.served) - 1))
    old = log.served[i]
    new_outcome = data.draw(st.sampled_from([o for o in ("a", "b", "skip") if o != old.outcome]))
    changed = replace(old, outcome=new_outcome, judged_at=old.served_at + timedelta(seconds=5))
    other = replace(log, served=(*log.served[:i], changed, *log.served[i + 1 :]))

    assert other.fingerprint() != log.fingerprint()


def test_fingerprint_is_the_same_in_a_fresh_process() -> None:
    script = (
        "from tests.ranking.factories import served\n"
        "from chooser.ranking import AxisLog\n"
        "log = AxisLog(('x', 'y'), (served('ann', 'x', 'y', 'a'),))\n"
        "print(log.fingerprint())\n"
    )
    runs = {
        subprocess.run(  # fixed argv, no outside input  # nosec B603
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
        ).stdout
        for seed in ("1", "2")
    }

    assert len(runs) == 1
