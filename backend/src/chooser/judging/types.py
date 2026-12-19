from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from chooser.ranking import CandidateId, Outcome, ParticipantId, Score, ServedId

type ExperimentId = str
type AxisId = str


@dataclass(frozen=True)
class Event:
    """A notification only: it tells clients what to refetch."""

    type: Literal["confidence_updated", "participant_status"]
    axis: AxisId | None = None
    participant: ParticipantId | None = None


type Publish = Callable[[ExperimentId, Event], None]


@dataclass(frozen=True)
class Judge:
    served: ServedId
    outcome: Outcome


@dataclass(frozen=True)
class SetDone:
    done: bool


@dataclass(frozen=True)
class CandidateView:
    id: CandidateId
    name: str
    items: tuple[str, ...]


@dataclass(frozen=True)
class Shown:
    served: ServedId
    a: CandidateView
    b: CandidateView


@dataclass(frozen=True)
class AxisStatus:
    """One Participant on one Axis."""

    axis: AxisId
    name: str
    answered: int
    quota: int
    done: bool
    confidence: float


@dataclass(frozen=True)
class Turn:
    """Everything the Judging screen shows after one call."""

    axis: AxisId
    prompt: str
    comparison: Shown | None
    tabs: tuple[AxisStatus, ...]


@dataclass(frozen=True)
class AxisSummary:
    axis: AxisId
    name: str
    quota: int
    confidence: float


@dataclass(frozen=True)
class AxisProgress:
    answered: int
    done: bool


@dataclass(frozen=True)
class ParticipantProgress:
    participant: ParticipantId
    name: str
    per_axis: Mapping[AxisId, AxisProgress]


@dataclass(frozen=True)
class Dashboard:
    axes: tuple[AxisSummary, ...]
    participants: tuple[ParticipantProgress, ...]


@dataclass(frozen=True)
class CandidateResult:
    candidate: CandidateView
    score: Score
    skip_share: float
    faded: bool


@dataclass(frozen=True)
class AxisResult:
    axis: AxisId
    confidence: float
    ranked: tuple[CandidateResult, ...]


class JudgingError(Exception): ...


class NotFound(JudgingError):
    """Unknown Experiment, Participant or Axis, or an Axis of another Experiment."""


class NotJudging(JudgingError):
    """The Stage doesn't allow this call."""


class NotContributing(JudgingError):
    """A Facilitator who opted out of contributing."""


class UnknownComparison(JudgingError):
    """Not served to this Participant on this Axis."""


class AlreadyJudged(JudgingError):
    """A different outcome is already recorded."""
