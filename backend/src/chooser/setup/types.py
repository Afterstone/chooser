from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from chooser.db import Stage
from chooser.events import AxisId, ExperimentId
from chooser.ranking import ParticipantId

type TemplateId = str
type Token = str  # the secret part of a personal link


@dataclass(frozen=True)
class AxisConfig:
    name: str
    prompt: str  # "Which made you more sad?"
    low: str  # label for the end that loses Comparisons ("Not sad")
    high: str  # label for the end the Prompt asks for ("Very sad")
    desirable: Literal["low", "high"] | None = None
    id: AxisId | None = None  # None: a new Axis. Set: keep that Axis and update it


@dataclass(frozen=True)
class Config:
    """What a Template holds, and what a Facilitator edits. Axis order is tuple order."""

    axes: tuple[AxisConfig, ...] = ()
    minimum_quota: int = 0
    ai_clustering_allowed: bool = False


@dataclass(frozen=True)
class Me:
    """The caller. Returned by `who` and embedded in every view."""

    experiment: ExperimentId
    participant: ParticipantId
    name: str
    facilitator: bool
    contributing: bool
    joined: bool
    ai_consent: bool | None  # None: never asked, or not answered yet. Only ever shown to its owner
    consent_needed: bool  # a Contributor, AI clustering is allowed, a remote provider is configured, and ai_consent is None


@dataclass(frozen=True)
class Person:
    id: ParticipantId
    name: str
    facilitator: bool
    contributing: bool
    joined: bool  # no AI Consent field, ever
    token: Token | None  # only in a Facilitator's view, so links can be handed out again


@dataclass(frozen=True)
class Consent:
    """Counts only. Never says who declined."""

    given: int  # Contributors whose AI Consent is yes
    of: int  # every current Contributor; Facilitators who opted out write no Items, so they aren't asked
    remote_allowed: bool  # AI clustering allowed, a remote provider configured, given == of, and not remote_ai_blocked


@dataclass(frozen=True)
class ExperimentView:
    """Everything the Experiment screen shows, for this caller, in any Stage."""

    id: ExperimentId
    name: str
    stage: Stage
    me: Me
    config: Config  # every AxisConfig has its id set
    config_revision: int  # sent back with Configure
    people: tuple[Person, ...]  # Facilitators first, then by name
    ai_provider: str | None  # for the consent text; None when no remote AI is configured
    consent: Consent | None  # Facilitators only, and never in Setup


@dataclass(frozen=True)
class Join:
    """The caller joins, or changes their AI Consent."""

    ai_consent: bool | None = None


@dataclass(frozen=True)
class Configure:
    config: Config
    revision: int


@dataclass(frozen=True)
class AddParticipant:
    name: str
    facilitator: bool = False


@dataclass(frozen=True)
class RemoveParticipant:
    participant: ParticipantId


@dataclass(frozen=True)
class SetRole:
    participant: ParticipantId
    facilitator: bool
    contributing: bool = True


type Change = Join | Configure | AddParticipant | RemoveParticipant | SetRole


@dataclass(frozen=True)
class Created:
    experiment: ExperimentId
    token: Token  # the creator's Facilitator link


@dataclass(frozen=True)
class ExperimentSummary:
    id: ExperimentId
    name: str
    stage: Stage
    created_at: datetime
    facilitators: tuple[tuple[str, Token], ...]  # (name, token), so the Host can open an Experiment again


@dataclass(frozen=True)
class Template:
    id: TemplateId
    name: str
    config: Config  # Axis ids are always None
    created_at: datetime


class SetupError(Exception):
    def __init__(self, view: ExperimentView | None) -> None:
        super().__init__(view)
        self.view = view  # fresh, where the caller is known, so the screen renders straight from the error body


class UnknownLink(SetupError):
    """The token is unknown, removed, or another Experiment's."""


class NotFound(SetupError):
    """Unknown Experiment or Template, or the target of RemoveParticipant or SetRole."""


class NotFacilitator(SetupError):
    """Anything but Join from a Participant who isn't a Facilitator."""


class NotSetup(SetupError):
    """A Setup-only change, or a consent change, in a later Stage."""


class StaleConfig(SetupError):
    """Configure with an old revision and a different Config."""


class LastFacilitator(SetupError):
    """The change would leave no Facilitator."""


class Invalid(SetupError):
    """Validation failed; `problems` says where and why."""

    def __init__(self, view: ExperimentView | None, problems: tuple[str, ...]) -> None:
        super().__init__(view)
        self.problems = problems  # "axes[1].name: duplicate", "name: empty", …
