from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.judging import Judging

from .builder import new_engine
from .judging.builder import StepClock, new_judging


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = new_engine(tmp_path / "chooser.db")
    yield engine
    engine.dispose()


@pytest.fixture
def events() -> list[tuple[str, Event]]:
    return []


@pytest.fixture
def clock() -> StepClock:
    return StepClock()


@pytest.fixture
def judging(engine: Engine, events: list[tuple[str, Event]], clock: StepClock) -> Judging:
    return new_judging(engine, clock, np.random.default_rng(0), publish=lambda e, ev: events.append((e, ev)))
