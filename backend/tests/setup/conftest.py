import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.judging import Judging
from chooser.setup import Me, Setup
from chooser.stage import Stages

from ..judging.builder import StepClock


@pytest.fixture
def setup(engine: Engine, events: list[tuple[str, Event]], clock: StepClock) -> Setup:
    return Setup(engine, lambda e, ev: events.append((e, ev)), clock, ai_provider="Test AI", new_id=str.lower)


@pytest.fixture
def ann(setup: Setup) -> Me:
    """The creator of Experiment "exp", a Facilitator called Ann who hasn't joined."""
    created = setup.create("Exp", "Ann")
    return setup.who(created.token, created.experiment)


@pytest.fixture
def stages(engine: Engine, judging: Judging) -> Stages:
    return Stages(engine, judging, lambda _e, _ev: None)
