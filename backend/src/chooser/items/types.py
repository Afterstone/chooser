from dataclasses import dataclass

from chooser.db import Decision, Stage

type ItemId = str

MAX_TEXT = 500  # characters, after normalising


@dataclass(frozen=True)
class Seen:
    """An Item as the caller last saw it. Every change to an existing Item, except Delete, sends one back."""

    id: ItemId
    revision: int  # goes up by one each time the text changes, and on nothing else


@dataclass(frozen=True)
class Tally:
    yes: int  # ✅
    no: int  # ❌
    mine: bool | None  # the caller's own Endorsement; None if they gave none. Never anyone else's


@dataclass(frozen=True)
class ItemView:
    id: ItemId
    text: str
    revision: int
    decision: Decision
    mine: bool  # True only for the author. False for everyone when the author was removed
    can_edit: bool
    can_delete: bool
    endorsements: Tally | None  # None in Setup and Brainstorm

    @property
    def seen(self) -> Seen:
        return Seen(self.id, self.revision)


@dataclass(frozen=True)
class ItemsView:
    """Everything the Brainstorm and Review screens show, for this caller, in any Stage."""

    stage: Stage
    items: tuple[ItemView, ...]  # Setup and Brainstorm: only mine, oldest first. Review and later: all, by text
    total: int  # every Item in the Experiment: the only number Brainstorm shows about others
    pending: int  # Review and later; 0 before
    accepted: int
    rejected: int
    can_write: bool  # Brainstorm, and the caller contributes
    can_endorse: bool  # Review, and the caller contributes
    can_decide: bool  # Review, and the caller is a Facilitator


@dataclass(frozen=True)
class Write:
    text: str


@dataclass(frozen=True)
class Edit:
    item: Seen
    text: str


@dataclass(frozen=True)
class Delete:
    item: ItemId


@dataclass(frozen=True)
class Endorse:
    item: Seen
    value: bool | None  # True ✅, False ❌, None withdraws


@dataclass(frozen=True)
class Decide:
    items: tuple[Seen, ...]  # one Item, or "accept all Pending"
    decision: Decision  # "pending" undoes


type Change = Write | Edit | Delete | Endorse | Decide


def accept_all_pending(view: ItemsView) -> Decide:
    """The button: exactly the Pending Items on screen."""
    return Decide(tuple(i.seen for i in view.items if i.decision == "pending"), "accepted")


class ItemsError(Exception):
    def __init__(self, view: ItemsView) -> None:
        super().__init__(view)
        self.view = view  # fresh, so the screen renders straight from the error body


class NotFound(ItemsError):
    """An unknown Item, another Experiment's, or one the caller can't see in this Stage."""


class NotAllowed(ItemsError):
    """The caller's role or authorship doesn't allow it."""


class WrongStage(ItemsError):
    """The change isn't allowed in the current Stage."""


class StaleItem(ItemsError):
    """An Item's revision has moved past the one sent."""


class Invalid(ItemsError):
    """The text is empty or too long; `problems` says which."""

    def __init__(self, view: ItemsView, problems: tuple[str, ...]) -> None:
        super().__init__(view)
        self.problems = problems  # "text: empty", "text: longer than 500"
