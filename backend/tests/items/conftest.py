from collections.abc import Mapping
from datetime import timedelta
from itertools import count

import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.items import Items
from chooser.judging import Judging
from chooser.setup import Me
from chooser.stage import Stages

from ..builder import T0, arrange


@pytest.fixture
def items(engine: Engine, events: list[tuple[str, Event]]) -> Items:
    """Ids are the text and a counter, so two people can write the same text. Each Item is created a second after the last."""
    ids, ticks = count(), count()
    return Items(engine, lambda e, ev: events.append((e, ev)), lambda: T0 + timedelta(seconds=next(ticks)), new_id=lambda text: f"{text}-{next(ids)}")


@pytest.fixture
def people(engine: Engine) -> Mapping[str, Me]:
    """Ann (the creator) and Fay are Facilitators; Fay has opted out of contributing. Bob and Cat contribute. Brainstorm, with no Items yet."""
    return arrange(engine, items=(), stage="brainstorm", participants=("ann", "bob", "cat"), not_contributing=("fay",))


@pytest.fixture
def ann(people: Mapping[str, Me]) -> Me:
    return people["ann"]


@pytest.fixture
def bob(people: Mapping[str, Me]) -> Me:
    return people["bob"]


@pytest.fixture
def cat(people: Mapping[str, Me]) -> Me:
    return people["cat"]


@pytest.fixture
def fay(people: Mapping[str, Me]) -> Me:
    return people["fay"]


@pytest.fixture
def stages(engine: Engine, judging: Judging) -> Stages:
    return Stages(engine, judging, lambda _e, _ev: None)
