from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.stage import Controls, Stages

from ..builder import EXP, arrange
from .probes import Recording


@pytest.mark.parametrize("run", range(5))
def test_two_facilitators_making_the_same_move_at_once_move_it_once(engine: Engine, run: int) -> None:
    people = arrange(engine, not_contributing=("fay",))
    hook = Recording()
    events: list[tuple[str, Event]] = []
    stages = Stages(engine, hook, lambda e, ev: events.append((e, ev)))
    start = Barrier(2)

    def click(name: str) -> Controls:
        start.wait()
        return stages.move(people[name], "judging", 0)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(click, ("ann", "fay")))

    assert [(c.stage, c.revision) for c in results] == [("judging", 1), ("judging", 1)]
    assert len(hook.calls) == 1
    assert events == [(EXP, Event("stage_changed"))]
