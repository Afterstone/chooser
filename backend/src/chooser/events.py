"""The events every module publishes to the Experiment's SSE stream."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from chooser.ranking import ParticipantId

type ExperimentId = str
type AxisId = str


@dataclass(frozen=True)
class Event:
    """A notification only: it tells clients what to refetch."""

    type: Literal["stage_changed", "confidence_updated", "participant_status", "setup_changed", "item_updated"]
    axis: AxisId | None = None
    participant: ParticipantId | None = None


type Publish = Callable[[ExperimentId, Event], None]
