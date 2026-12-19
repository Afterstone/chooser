from collections.abc import Callable

import pytest
from sqlalchemy import Engine

from chooser.db import Stage
from chooser.judging import AxisProgress, Judge, Judging, NotFound, NotJudging, SetDone

from .builder import EXP, arrange, move_stage


def test_the_dashboard_shows_every_contributing_participants_progress_and_done_on_each_axis(engine: Engine, judging: Judging) -> None:
    arrange(engine, axes=(("sad", "Sadder?"), ("mad", "Madder?")), participants=("ann", "bob"), not_contributing=("fay",))
    move_stage(engine, judging, "judging")
    served = judging.turn(EXP, "ann", "sad").comparison
    assert served is not None
    judging.turn(EXP, "ann", "sad", Judge(served.served, "a"))
    judging.turn(EXP, "bob", "mad", SetDone(done=True))

    dashboard = judging.dashboard(EXP)

    assert [(p.participant, p.name, dict(p.per_axis)) for p in dashboard.participants] == [
        ("ann", "Ann", {"sad": AxisProgress(answered=1, done=False), "mad": AxisProgress(answered=0, done=False)}),
        ("bob", "Bob", {"sad": AxisProgress(answered=0, done=False), "mad": AxisProgress(answered=0, done=True)}),
    ]
    assert [(a.axis, a.name, a.quota) for a in dashboard.axes] == [("sad", "sad", 2), ("mad", "mad", 2)]


READS: dict[str, Callable[[Judging, str], object]] = {"dashboard": Judging.dashboard, "results": Judging.results}


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
@pytest.mark.parametrize("stages", [("judging",), ("judging", "results")], ids=["judging", "results"])
def test_reads_work_during_judging_and_results(engine: Engine, judging: Judging, read: Callable[[Judging, str], object], stages: tuple[Stage, ...]) -> None:
    arrange(engine)
    for stage in stages:
        move_stage(engine, judging, stage)

    assert read(judging, EXP)


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
def test_reads_are_refused_before_judging(engine: Engine, judging: Judging, read: Callable[[Judging, str], object]) -> None:
    arrange(engine)

    with pytest.raises(NotJudging):
        read(judging, EXP)


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
def test_reads_of_an_unknown_experiment_are_not_found(engine: Engine, judging: Judging, read: Callable[[Judging, str], object]) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")

    with pytest.raises(NotFound):
        read(judging, "nope")
