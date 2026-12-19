"""Arranges Experiments in the shared tables, the way the Stage and Clustering modules will once they exist."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine
from sqlmodel import Session

from chooser.db import Axis, Candidate, Cluster, Experiment, Item, Participant, Stage
from chooser.judging import Judging

EXP = "exp"
T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


class StepClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def arrange(  # noqa: PLR0913 - test-data builder; every argument is an optional keyword
    engine: Engine,
    *,
    candidates: Sequence[str] = ("x", "y", "z"),
    clusters: Mapping[str, Sequence[str]] | None = None,
    axes: Sequence[tuple[str, str]] = (("sad", "Which made you more sad?"),),
    participants: Sequence[str] = ("ann", "bob"),
    not_contributing: Sequence[str] = (),
    minimum_quota: int = 0,
    experiment: str = EXP,
) -> None:
    """An Experiment in Clustering. Each name in `candidates` is a single Item; each Cluster becomes one Candidate."""
    with Session(engine) as s:
        s.add(Experiment(id=experiment, name="Retro", stage="clustering", minimum_quota=minimum_quota))
        s.flush()
        for i, (name, prompt) in enumerate(axes):
            s.add(Axis(id=name, experiment_id=experiment, position=i, name=name, prompt=prompt))
        for p in (*participants, *not_contributing):
            s.add(Participant(id=p, experiment_id=experiment, name=p.title(), contributing=p not in not_contributing))
        position = 0
        for text in candidates:
            s.add(Item(id=f"i-{text}", experiment_id=experiment, text=text))
            s.flush()
            s.add(Candidate(id=text, experiment_id=experiment, position=position, item_id=f"i-{text}"))
            position += 1
        for name, texts in (clusters or {}).items():
            s.add(Cluster(id=f"k-{name}", experiment_id=experiment, name=name))
            s.flush()
            for text in texts:
                s.add(Item(id=f"i-{text}", experiment_id=experiment, text=text, cluster_id=f"k-{name}"))
            s.flush()
            s.add(Candidate(id=name, experiment_id=experiment, position=position, cluster_id=f"k-{name}"))
            position += 1
        s.commit()


def move_stage(engine: Engine, judging: Judging, to: Stage) -> None:
    """What the Stage module does: change the Stage and tell Judging, in one transaction."""
    with Session(engine) as s:
        experiment = s.get_one(Experiment, EXP)
        before = experiment.stage
        experiment.stage = to
        s.add(experiment)
        judging.stage_changed(s, EXP, before, to)  # ty: ignore[invalid-argument-type] - stored as str, always a Stage
        s.commit()
