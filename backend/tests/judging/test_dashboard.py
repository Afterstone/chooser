from collections.abc import Callable

import pytest
from sqlalchemy import Engine

from chooser.db import Stage
from chooser.judging import AxisProgress, Judging, NotFound, NotJudging, SetDone

from ..builder import EXP, arrange, move_stage
from .builder import judge_once


def test_the_dashboard_shows_every_contributing_participants_progress_and_done_on_each_axis(engine: Engine, judging: Judging) -> None:
    arrange(engine, axes=(("sad", "Sadder?"), ("mad", "Madder?")), participants=("ann", "bob"), not_contributing=("fay",))
    move_stage(engine, judging, "judging")
    judge_once(judging, "ann", "sad", "a")
    judging.turn(EXP, "bob", "mad", SetDone(done=True))

    dashboard = judging.dashboard(EXP)

    assert [(p.participant, p.name, dict(p.per_axis)) for p in dashboard.participants] == [
        ("ann", "Ann", {"sad": AxisProgress(answered=1, done=False), "mad": AxisProgress(answered=0, done=False)}),
        ("bob", "Bob", {"sad": AxisProgress(answered=0, done=False), "mad": AxisProgress(answered=0, done=True)}),
    ]
    assert [(a.axis, a.name, a.quota) for a in dashboard.axes] == [("sad", "sad", 2), ("mad", "mad", 2)]


type Read = Callable[[Judging, str], list[str]]

READS: dict[str, Read] = {
    "dashboard": lambda judging, experiment: [a.axis for a in judging.dashboard(experiment).axes],
    "results": lambda judging, experiment: [r.axis for r in judging.results(experiment)],
}


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
@pytest.mark.parametrize("stages", [("judging",), ("judging", "results")], ids=["judging", "results"])
def test_reads_cover_every_axis_during_judging_and_results(engine: Engine, judging: Judging, read: Read, stages: tuple[Stage, ...]) -> None:
    arrange(engine, axes=(("sad", "Sadder?"), ("mad", "Madder?")))
    for stage in stages:
        move_stage(engine, judging, stage)

    assert read(judging, EXP) == ["sad", "mad"]


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
def test_reads_are_refused_before_judging(engine: Engine, judging: Judging, read: Read) -> None:
    arrange(engine)

    with pytest.raises(NotJudging):
        read(judging, EXP)


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
def test_reads_of_an_unknown_experiment_are_not_found(engine: Engine, judging: Judging, read: Read) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")

    with pytest.raises(NotFound):
        read(judging, "nope")
