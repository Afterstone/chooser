from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from _pytest.terminal import TerminalReporter
from sqlalchemy import Engine

from chooser.events import Event
from chooser.judging import Judging

from .builder import new_engine
from .judging.builder import StepClock, new_judging

OUTCOMES = ("passed", "failed", "error", "skipped", "xfailed", "xpassed")


def pytest_terminal_summary(terminalreporter: TerminalReporter, config: pytest.Config) -> None:
    """Under xdist the per-file progress lines are lost, so list each file's outcomes at the end instead."""
    if config.getoption("dist", "no") == "no":
        return
    by_file: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for outcome in OUTCOMES:
        for report in terminalreporter.stats.get(outcome, []):
            by_file[report.nodeid.split("::")[0]][outcome] += 1
    if not by_file:
        return
    terminalreporter.section("results by file")
    width = max(map(len, by_file))
    for path in sorted(by_file):
        counts = by_file[path]
        summary = ", ".join(f"{counts[o]} {o}" for o in OUTCOMES if counts[o])
        bad = counts["failed"] or counts["error"]
        terminalreporter.write_line(f"{path:<{width}}  {summary}", red=bool(bad), green=not bad)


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
