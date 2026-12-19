"""Random interleavings of Participants' moves across Axes, checked against a simple model."""

from collections import Counter
from itertools import count
from pathlib import Path
from typing import Literal

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlmodel import SQLModel

from chooser.db import make_engine
from chooser.judging import Judge, Judging, SetDone

from .builder import EXP, StepClock, arrange, move_stage
from .conftest import REGISTRY

type Kind = Literal["look", "a", "b", "skip", "done", "undone"]

_runs = count()
PARTICIPANTS = ("ann", "bob")
AXES = ("sad", "mad")
moves = st.lists(
    st.tuples(st.sampled_from(PARTICIPANTS), st.sampled_from(AXES), st.sampled_from(("look", "a", "b", "skip", "done", "undone")), st.integers(0, 300)),
    max_size=25,
)


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("runs")


@settings(max_examples=30, deadline=None)
@given(moves=moves)
def test_progress_and_done_always_match_what_participants_did(runs: Path, moves: list[tuple[str, str, Kind, int]]) -> None:
    engine = make_engine(f"sqlite:///{runs / f'run{next(_runs)}.db'}")
    SQLModel.metadata.create_all(engine)
    clock = StepClock()
    judging = Judging(engine, REGISTRY, lambda _e, _ev: None, clock, np.random.default_rng(0))
    arrange(engine, candidates=("w", "x", "y", "z"), axes=tuple((a, f"{a}?") for a in AXES), participants=PARTICIPANTS)
    move_stage(engine, judging, "judging")
    answered: Counter[tuple[str, str]] = Counter()
    done: set[tuple[str, str]] = set()

    for participant, axis, kind, seconds in moves:
        clock.advance(seconds)
        shown = judging.turn(EXP, participant, axis).comparison
        assert shown is not None
        assert judging.turn(EXP, participant, axis).comparison == shown, "asking again shows the same Comparison"
        if kind in ("a", "b", "skip"):
            judging.turn(EXP, participant, axis, Judge(shown.served, kind))
            answered[participant, axis] += kind != "skip"
        elif kind in ("done", "undone"):
            judging.turn(EXP, participant, axis, SetDone(done=kind == "done"))
            (done.add if kind == "done" else done.discard)((participant, axis))

    for participant in PARTICIPANTS:
        tabs = judging.turn(EXP, participant, AXES[0]).tabs
        assert [(t.answered, t.done) for t in tabs] == [(answered[participant, a], (participant, a) in done) for a in AXES]
        assert all(0.0 <= t.confidence <= 1.0 for t in tabs)
    dashboard = judging.dashboard(EXP)
    assert {(p.participant, a): (progress.answered, progress.done) for p in dashboard.participants for a, progress in p.per_axis.items()} == {
        (p, a): (answered[p, a], (p, a) in done) for p in PARTICIPANTS for a in AXES
    }
    engine.dispose()
