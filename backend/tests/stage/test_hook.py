import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.stage import Stages

from ..builder import arrange
from .probes import Exploding, Recording


def test_the_hook_sees_the_new_stage_and_the_candidates_both_when_judging_starts_and_when_it_is_cleared(engine: Engine) -> None:
    ann = arrange(engine, items=("x", "y", "z"))["ann"]
    hook = Recording()
    stages = Stages(engine, hook, lambda _e, _ev: None)

    stages.move(ann, "judging", 0)
    stages.move(ann, "clustering", 1)
    stages.move(ann, "review", 2)

    assert hook.calls == [("clustering", "judging", "judging", 3), ("judging", "clustering", "clustering", 3), ("clustering", "review", "review", 0)]


def test_a_hook_that_raises_rolls_back_the_stage_and_the_candidates_and_publishes_nothing(engine: Engine) -> None:
    ann = arrange(engine, items=("x", "y", "z"))["ann"]
    events: list[tuple[str, Event]] = []

    with pytest.raises(RuntimeError):
        Stages(engine, Exploding(), lambda e, ev: events.append((e, ev))).move(ann, "judging", 0)

    retry = Recording()
    controls = Stages(engine, retry, lambda _e, _ev: None).move(ann, "judging", 0)
    assert events == []
    assert controls.revision == 1
    assert retry.calls == [("clustering", "judging", "judging", 3)]
