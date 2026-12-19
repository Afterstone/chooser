from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import numpy as np
import pytest
from sqlalchemy import Engine, create_engine
from sqlmodel import SQLModel

from chooser.db import make_engine

from ..builder import EXP, arrange, move_stage
from .builder import StepClock, new_judging, shown

TRIALS = 20

ENGINES: dict[str, Callable[[str], Engine]] = {
    "make_engine": make_engine,
    "plain": lambda url: create_engine(url, connect_args={"check_same_thread": False}),
}


@pytest.mark.parametrize("make", ENGINES.values(), ids=ENGINES.keys())
def test_two_participants_asking_at_the_same_moment_are_not_served_the_same_comparison(tmp_path: Path, make: Callable[[str], Engine]) -> None:
    engine = make(f"sqlite:///{tmp_path / 'chooser.db'}")
    SQLModel.metadata.create_all(engine)
    clock = StepClock()
    judging = new_judging(engine, clock, np.random.default_rng(0))
    pairs = [(f"p{2 * i}", f"p{2 * i + 1}") for i in range(TRIALS)]
    arrange(engine, items=("w", "x", "y", "z"), participants=[p for pair in pairs for p in pair])
    move_stage(engine, judging, "judging")

    for pair in pairs:
        barrier = Barrier(len(pair))

        def ask(participant: str, barrier: Barrier = barrier) -> frozenset[str]:
            barrier.wait()
            comparison = shown(judging.turn(EXP, participant, "sad"))
            return frozenset((comparison.a.id, comparison.b.id))

        with ThreadPoolExecutor(len(pair)) as pool:
            first, second = pool.map(ask, pair)
        assert first != second
        clock.advance(600)  # the earlier Comparisons are no longer avoided for others
    engine.dispose()
