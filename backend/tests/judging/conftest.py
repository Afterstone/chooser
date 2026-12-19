from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import Engine
from sqlmodel import SQLModel

from chooser.db import make_engine
from chooser.judging import Event, Judging
from chooser.ranking import BayesianBradleyTerry, RankingStrategy, UniformRandom

from .builder import StepClock

REGISTRY: dict[str, RankingStrategy] = {s.name: s for s in (BayesianBradleyTerry(), UniformRandom())}


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = make_engine(f"sqlite:///{tmp_path / 'chooser.db'}")
    SQLModel.metadata.create_all(engine)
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
    return Judging(engine, REGISTRY, lambda e, ev: events.append((e, ev)), clock, np.random.default_rng(0))
