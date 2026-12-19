"""Probe hooks that stand in for Judging, to see what the Stage module shows its hook."""

from sqlalchemy import func
from sqlmodel import Session, select

from chooser.db import Candidate, Experiment, Stage
from chooser.events import ExperimentId


class Recording:
    """Records every call, with the Stage and the number of Candidates it could see."""

    def __init__(self) -> None:
        self.calls: list[tuple[Stage, Stage, Stage, int]] = []

    def stage_changed(self, session: Session, experiment: ExperimentId, before: Stage, after: Stage) -> None:
        stored = session.get_one(Experiment, experiment).stage
        candidates = session.exec(select(func.count()).select_from(Candidate).where(Candidate.experiment_id == experiment)).one()
        self.calls.append((before, after, stored, candidates))

    def judgement_count(self, session: Session, experiment: ExperimentId) -> int:
        return 0


class Exploding(Recording):
    def stage_changed(self, session: Session, experiment: ExperimentId, before: Stage, after: Stage) -> None:
        super().stage_changed(session, experiment, before, after)
        raise RuntimeError
