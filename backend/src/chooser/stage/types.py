from dataclasses import dataclass
from typing import Literal, Protocol

from sqlmodel import Session

from chooser.db import Stage
from chooser.events import ExperimentId

type BlockReason = Literal[
    "no_axis",  # Setup → Brainstorm: have 0 Axes, need 1
    "no_contributor",  # Setup → Brainstorm: have 0 contributing Participants, need 1
    "not_joined",  # Setup → Brainstorm: have = added Participants who haven't joined, need 0
    "pending_items",  # Review → Clustering: have = Pending Items, need 0
    "too_few_accepted",  # Review → Clustering: have = Accepted Items, need 2
    "too_few_candidates",  # Clustering → Judging: have = the Candidates there would be, need 2
]


@dataclass(frozen=True)
class Blocker:
    reason: BlockReason
    have: int
    need: int


@dataclass(frozen=True)
class Target:
    """One button."""

    to: Stage
    direction: Literal["advance", "go_back"]
    blockers: tuple[Blocker, ...]
    deletes_judgements: int


@dataclass(frozen=True)
class Controls:
    """Everything the Stage button bar shows."""

    stage: Stage
    revision: int
    advance: Target | None
    go_back: tuple[Target, ...]


class StageHook(Protocol):
    """What the Stage module needs from Judging. Runs inside the Stage module's transaction and never commits."""

    def stage_changed(self, session: Session, experiment: ExperimentId, before: Stage, after: Stage) -> None: ...
    def judgement_count(self, session: Session, experiment: ExperimentId) -> int: ...


class StageError(Exception):
    def __init__(self, controls: Controls | None) -> None:
        super().__init__(controls)
        self.controls = controls


class NotFound(StageError):
    """Unknown Experiment."""


class Unreachable(StageError):
    """`to` is neither the next Stage nor an earlier one that can be reached."""


class Blocked(StageError):
    """An Advance with blockers; `controls.advance.blockers` says why."""


class ConfirmationRequired(StageError):
    """A Go back that deletes Judgements, sent without `confirmed=True`."""


class StaleControls(StageError):
    """`revision` is out of date and the Experiment isn't already at `to`."""
