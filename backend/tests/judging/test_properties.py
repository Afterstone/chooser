"""Random interleavings of Participants' moves across Axes, checked against a simple model."""

from collections import Counter
from itertools import count
from pathlib import Path
from typing import Literal

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from chooser.judging import AlreadyJudged, Judge, SetDone, Shown
from chooser.ranking import Outcome

from ..builder import EXP, arrange, move_stage, new_engine
from .builder import StepClock, new_judging, shown

type Kind = Literal["look", "a", "b", "skip", "repeat", "change", "done", "undone"]

PARTICIPANTS = ("ann", "bob")
AXES = ("sad", "mad")
_KINDS: tuple[Kind, ...] = ("look", "a", "b", "skip", "repeat", "change", "done", "undone")
_OTHER: dict[Outcome, Outcome] = {"a": "b", "b": "a", "skip": "a"}
moves = st.lists(st.tuples(st.sampled_from(PARTICIPANTS), st.sampled_from(AXES), st.sampled_from(_KINDS), st.integers(0, 300)), max_size=25)
_runs = count()


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("runs")


@settings(max_examples=30, deadline=None)
@given(moves=moves)
def test_every_interleaving_of_moves_keeps_judging_consistent(runs: Path, moves: list[tuple[str, str, Kind, int]]) -> None:
    engine = new_engine(runs / f"run{next(_runs)}.db")
    clock = StepClock()
    judging = new_judging(engine, clock, np.random.default_rng(0))
    arrange(engine, items=("w", "x", "y", "z"), axes=tuple((a, f"{a}?") for a in AXES), participants=PARTICIPANTS)
    move_stage(engine, judging, "judging")
    answered: Counter[tuple[str, str]] = Counter()
    done: set[tuple[str, str]] = set()
    seen: dict[tuple[str, str], set[str]] = {}
    current: dict[tuple[str, str], Shown] = {}
    last_judged: dict[tuple[str, str], tuple[str, Outcome]] = {}

    for participant, axis, kind, seconds in moves:
        key = (participant, axis)
        clock.advance(seconds)
        turn = judging.turn(EXP, participant, axis)
        comparison = shown(turn)
        # Only one Comparison is Outstanding at a time: what is shown is the same one again, or one never shown before.
        assert comparison == current.get(key) or comparison.served not in seen.setdefault(key, set())
        seen[key].add(comparison.served)
        current[key] = comparison
        assert all(0.0 <= t.confidence <= 1.0 for t in turn.tabs)

        if kind in ("a", "b", "skip"):
            outcome: Outcome = kind
            judging.turn(EXP, participant, axis, Judge(comparison.served, outcome))
            answered[key] += outcome != "skip"
            last_judged[key] = (comparison.served, outcome)
        elif kind == "repeat" and key in last_judged:
            judging.turn(EXP, participant, axis, Judge(*last_judged[key]))
        elif kind == "change" and key in last_judged:
            served, outcome = last_judged[key]
            with pytest.raises(AlreadyJudged):
                judging.turn(EXP, participant, axis, Judge(served, _OTHER[outcome]))
        elif kind in ("done", "undone"):
            judging.turn(EXP, participant, axis, SetDone(done=kind == "done"))
            if kind == "done":
                done.add(key)
            else:
                done.discard(key)

    for participant in PARTICIPANTS:
        tabs = judging.turn(EXP, participant, AXES[0]).tabs
        assert [(t.answered, t.done) for t in tabs] == [(answered[participant, a], (participant, a) in done) for a in AXES]
    dashboard = judging.dashboard(EXP)
    assert {(p.participant, a): (progress.answered, progress.done) for p in dashboard.participants for a, progress in p.per_axis.items()} == {
        (p, a): (answered[p, a], (p, a) in done) for p in PARTICIPANTS for a in AXES
    }
    for result in judging.results(EXP):
        assert 0.0 <= result.confidence <= 1.0
        assert all(0.0 <= r.skip_share <= 1.0 for r in result.ranked)
    engine.dispose()
