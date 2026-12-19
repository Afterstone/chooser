import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.judging import Judging
from chooser.stage import Stages


@pytest.fixture
def stages(engine: Engine, judging: Judging, events: list[tuple[str, Event]]) -> Stages:
    return Stages(engine, judging, lambda e, ev: events.append((e, ev)))
