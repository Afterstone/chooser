"""Random sequences of moves, some legal and some not, with current, old and future revisions."""

from itertools import count
from pathlib import Path
from typing import Literal, cast, get_args

import numpy as np
import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from chooser.db import Stage
from chooser.events import Event
from chooser.stage import Blocked, ConfirmationRequired, StageError, Stages, StaleControls, Unreachable

from ..builder import EXP, advance_until, arrange, new_engine
from ..judging.builder import StepClock, judge_once, new_judging

type Revision = Literal["current", "old", "future"]

STAGES: tuple[Stage, ...] = get_args(Stage.__value__)
ITEMS = ("x", "y", "z")
# Weighted towards an Advance and the current revision, so most runs reach Judging and many go back from it.
moves = st.lists(
    st.tuples(
        st.sampled_from(("advance", "advance", "advance", *STAGES, "bogus")),
        st.sampled_from(("current", "current", "current", "old", "future")),
        st.booleans(),
        st.booleans(),
    ),
    max_size=40,
)
_runs = count()


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("runs")


def _expected_error(stage: Stage, to: str, revision: Revision, *, confirmed: bool, stages: Stages) -> type[StageError] | None:
    """What `move` should do, read from the controls shown just before; None for a move that goes ahead."""
    if revision != "current":
        return None if stage == to else StaleControls
    controls = stages.controls(EXP)
    target = next((t for t in (controls.advance, *controls.go_back) if t is not None and t.to == to), None)
    if target is None:
        return Unreachable
    if target.blockers:
        return Blocked
    if target.deletes_judgements and not confirmed:
        return ConfirmationRequired
    return None


@settings(max_examples=40, deadline=None)
@given(moves=moves)
def test_every_sequence_of_moves_keeps_the_stage_revision_and_candidates_consistent(runs: Path, moves: list[tuple[str, Revision, bool, bool]]) -> None:
    engine = new_engine(runs / f"run{next(_runs)}.db")
    judging = new_judging(engine, StepClock(), np.random.default_rng(0))
    events: list[tuple[str, Event]] = []
    stages = Stages(engine, judging, lambda e, ev: events.append((e, ev)))
    ann = arrange(engine, items=ITEMS)["ann"]
    stage: Stage = "clustering"
    revision = 0
    reached: set[Stage] = {stage}
    gone_back = False

    for move, which, confirmed, judge in moves:
        to = move if move != "advance" else STAGES[min(STAGES.index(stage) + 1, len(STAGES) - 1)]
        sent = {"current": revision, "old": revision - 1, "future": revision + 1}[which]
        expected = _expected_error(stage, to, which, confirmed=confirmed, stages=stages)
        events.clear()

        if expected is None and which == "current" and stage in ("judging", "results") and to not in ("judging", "results"):
            gone_back = True
        if expected is None:
            controls = stages.move(ann, cast("Stage", to), sent, confirmed=confirmed)
            if which == "current":
                stage, revision = cast("Stage", to), revision + 1
                assert events == [(EXP, Event("stage_changed"))]
            else:
                assert events == []
        else:
            with pytest.raises(expected) as raised:
                stages.move(ann, cast("Stage", to), sent, confirmed=confirmed)
            controls = raised.value.controls
            assert events == []

        assert controls is not None
        assert (controls.stage, controls.revision) == (stage, revision) == (stages.controls(EXP).stage, stages.controls(EXP).revision)
        if stage in ("judging", "results"):
            # Exactly the Candidates of this Experiment, made once.
            assert sorted(r.candidate.name for r in judging.results(EXP)[0].ranked) == list(ITEMS)
        if stage == "judging" and judge:
            judge_once(judging, "ann", "sad", "a")
        reached.add(stage)

    # Outside Judging and Results no Candidates are left behind: one would collide with the Candidates the next Advance to Judging makes.
    advance_until(engine, judging, "judging")
    assert sorted(r.candidate.name for r in judging.results(EXP)[0].ranked) == list(ITEMS)
    event(f"reached {sorted(reached, key=STAGES.index)[-1]}")
    event("went back from Judging" if gone_back else "never went back from Judging")
    engine.dispose()
