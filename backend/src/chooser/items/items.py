from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import datetime
from typing import Literal
from uuid import uuid4

from sqlalchemy import Engine, func
from sqlmodel import Session, col, delete, select

from chooser.db import Decision, Experiment, Item, Participant, Stage, transaction
from chooser.events import Event, Publish
from chooser.setup import Me, UnknownLink

from ._tables import EndorsementRow
from .types import (
    MAX_TEXT,
    Change,
    Decide,
    Delete,
    Edit,
    Endorse,
    Invalid,
    ItemId,
    ItemsError,
    ItemsView,
    ItemView,
    NotAllowed,
    NotFound,
    Seen,
    StaleItem,
    Tally,
    Write,
    WrongStage,
)

type _Kind = Literal["write", "edit", "delete", "endorse", "decide"]

_STAGES: dict[_Kind, tuple[Stage, ...]] = {
    "write": ("brainstorm",),
    "edit": ("brainstorm", "review"),
    "delete": ("brainstorm",),
    "endorse": ("review",),
    "decide": ("review",),
}
_KINDS: dict[type[Change], _Kind] = {Write: "write", Edit: "edit", Delete: "delete", Endorse: "endorse", Decide: "decide"}
_PRIVATE: tuple[Stage, ...] = ("setup", "brainstorm")  # each person sees only their own Items
_NO_ENDORSEMENTS = Tally(0, 0, None)


class _Refused(Exception):
    def __init__(self, error: type[ItemsError], problems: tuple[str, ...] = ()) -> None:
        super().__init__(error)
        self.error = error
        self.problems = problems


class Items:
    def __init__(self, engine: Engine, publish: Publish, clock: Callable[[], datetime], *, new_id: Callable[[str], str] = lambda _hint: uuid4().hex) -> None:
        self._engine = engine
        self._publish = publish
        self._clock = clock
        self._new_id = new_id

    def view(self, me: Me) -> ItemsView:
        with transaction(self._engine, write=False) as session:
            return _view(session, _reload(session, me))

    def change(self, me: Me, change: Change) -> ItemsView:
        with transaction(self._engine, write=True) as session:
            actor = _reload(session, me)
            try:
                publish = self._apply(session, actor, change)
            except _Refused as refused:  # every refusal is raised before anything is written
                view = _view(session, actor)
                raise (Invalid(view, refused.problems) if refused.error is Invalid else refused.error(view)) from None
            session.flush()
            view = _view(session, actor)
        if publish:
            self._publish(actor.experiment_id, Event("item_updated"))
        return view

    def _apply(self, session: Session, actor: Participant, change: Change) -> bool:
        """Checks the change, then makes it. Returns whether to publish after commit: False for a change that changes nothing."""
        stage = session.get_one(Experiment, actor.experiment_id).stage
        if stage not in _STAGES[_KINDS[type(change)]]:
            raise _Refused(WrongStage)
        match change:
            case Write():
                return self._write(session, actor, stage, change)
            case Edit():
                return _edit(session, actor, stage, change)
            case Delete():
                return _delete(session, actor, stage, change)
            case Endorse():
                return _endorse(session, actor, stage, change)
            case Decide():
                return _decide(session, actor, stage, change)

    def _write(self, session: Session, actor: Participant, stage: Stage, change: Write) -> bool:
        _check("write", stage, actor)
        text = _normalised(change.text)
        if text.casefold() in {i.text.casefold() for i in _items(session, actor.experiment_id) if i.author_id == actor.id}:
            return False  # a double click or a retry
        session.add(Item(id=self._new_id(text), experiment_id=actor.experiment_id, text=text, created_at=self._clock(), author_id=actor.id))
        return True


def _edit(session: Session, actor: Participant, stage: Stage, change: Edit) -> bool:
    """New text makes a new Item as far as anyone's opinion goes: Pending, with no Endorsements, unclustered."""
    item = _target(session, actor, change.item.id)
    _check("edit", stage, actor, item)
    text = _normalised(change.text)
    if text == item.text:
        return False  # a double click, even one sent from an old revision
    _check_fresh(item, change.item)
    item.text = text
    item.revision += 1
    item.decision = "pending"
    item.cluster_id = None
    session.add(item)
    session.exec(delete(EndorsementRow).where(col(EndorsementRow.item_id) == item.id))
    return stage == "review"  # in Brainstorm no one else sees anything change


def _delete(session: Session, actor: Participant, stage: Stage, change: Delete) -> bool:
    item = session.get(Item, change.item)
    if item is not None and item.experiment_id != actor.experiment_id:
        raise _Refused(NotFound)
    if item is None or _refusal("delete", stage, actor, item) is not None:
        return False  # already gone, or someone else's: in Brainstorm the two look the same
    session.delete(item)  # its Endorsements go by cascade
    return True


def _endorse(session: Session, actor: Participant, stage: Stage, change: Endorse) -> bool:
    item = _target(session, actor, change.item.id)
    _check("endorse", stage, actor, item)
    stored = session.get(EndorsementRow, (item.id, actor.id))
    if (None if stored is None else stored.value) == change.value:
        return False
    _check_fresh(item, change.item)
    if change.value is None:
        session.delete(stored)
    else:
        session.merge(EndorsementRow(item_id=item.id, participant_id=actor.id, value=change.value))
    return True


def _decide(session: Session, actor: Participant, stage: Stage, change: Decide) -> bool:
    targets = {i: _target(session, actor, i) for i in {s.id for s in change.items}}  # an id given twice counts once
    _check("decide", stage, actor)
    changing = [i for i in targets.values() if i.decision != change.decision]
    if not changing:
        return False  # nothing listed, or another Facilitator got there first
    for seen in change.items:  # all or nothing: one stale Item and nothing is decided
        _check_fresh(targets[seen.id], seen)
    for item in changing:
        item.decision = change.decision
        session.add(item)
    return True


def _refusal(kind: _Kind, stage: Stage, actor: Participant, item: Item | None = None) -> type[ItemsError] | None:
    """The one rule: whether `actor` may make a change of this kind, to `item` if it has one, in `stage`. Checks the change and sets every `can_*`.

    Visibility comes before authorship, so a refusal never confirms that a hidden Item exists.
    """
    if stage not in _STAGES[kind]:
        return WrongStage
    if item is not None and stage in _PRIVATE and item.author_id != actor.id:
        return NotFound
    mine = item is not None and item.author_id == actor.id
    allowed = {
        "write": actor.contributing,
        "endorse": actor.contributing,
        "decide": actor.facilitator,
        "edit": mine or actor.facilitator,
        "delete": mine,
    }[kind]
    return None if allowed else NotAllowed


def _check(kind: _Kind, stage: Stage, actor: Participant, item: Item | None = None) -> None:
    if (error := _refusal(kind, stage, actor, item)) is not None:
        raise _Refused(error)


def _target(session: Session, actor: Participant, item: ItemId) -> Item:
    stored = session.get(Item, item)
    if stored is None or stored.experiment_id != actor.experiment_id:
        raise _Refused(NotFound)
    return stored


def _check_fresh(item: Item, seen: Seen) -> None:
    if item.revision != seen.revision:
        raise _Refused(StaleItem)


def _normalised(text: str) -> str:
    """Line breaks as `\\n`, and no whitespace around the text. Raises Invalid for an empty or too long text."""
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise _Refused(Invalid, ("text: empty",))
    if len(text) > MAX_TEXT:
        raise _Refused(Invalid, (f"text: longer than {MAX_TEXT}",))
    return text


def _view(session: Session, actor: Participant) -> ItemsView:
    stage = session.get_one(Experiment, actor.experiment_id).stage
    every = _items(session, actor.experiment_id)
    if stage in _PRIVATE:
        shown = sorted((i for i in every if i.author_id == actor.id), key=lambda i: (i.created_at, i.id))
        tallies: dict[ItemId, Tally] | None = None
    else:
        shown = sorted(every, key=lambda i: (i.text.casefold(), i.id))  # creation order would group Items by author
        tallies = _tallies(session, actor)
    decided = Counter[Decision]() if stage in _PRIVATE else Counter(i.decision for i in every)
    return ItemsView(
        stage=stage,
        items=tuple(_item_view(i, stage, actor, None if tallies is None else tallies.get(i.id, _NO_ENDORSEMENTS)) for i in shown),
        total=len(every),
        pending=decided["pending"],
        accepted=decided["accepted"],
        rejected=decided["rejected"],
        can_write=_refusal("write", stage, actor) is None,
        can_endorse=_refusal("endorse", stage, actor) is None,
        can_decide=_refusal("decide", stage, actor) is None,
    )


def _tallies(session: Session, actor: Participant) -> dict[ItemId, Tally]:
    """The ✅ and ❌ counts of every Item that has any, and the caller's own Endorsement. Never who gave the others."""
    counts = session.exec(
        select(EndorsementRow.item_id, EndorsementRow.value, func.count())
        .join(Item, col(Item.id) == EndorsementRow.item_id)
        .where(col(Item.experiment_id) == actor.experiment_id)
        .group_by(col(EndorsementRow.item_id), col(EndorsementRow.value))
    )
    by_item: defaultdict[ItemId, dict[bool, int]] = defaultdict(dict)
    for item, value, n in counts:
        by_item[item][value] = n
    mine = dict(session.exec(select(EndorsementRow.item_id, EndorsementRow.value).where(EndorsementRow.participant_id == actor.id)).all())
    return {item: Tally(yes=n.get(True, 0), no=n.get(False, 0), mine=mine.get(item)) for item, n in by_item.items()}


def _item_view(item: Item, stage: Stage, actor: Participant, endorsements: Tally | None) -> ItemView:
    return ItemView(
        id=item.id,
        text=item.text,
        revision=item.revision,
        decision=item.decision,
        mine=item.author_id == actor.id,
        can_edit=_refusal("edit", stage, actor, item) is None,
        can_delete=_refusal("delete", stage, actor, item) is None,
        endorsements=endorsements,
    )


def _items(session: Session, experiment: str) -> list[Item]:
    return list(session.exec(select(Item).where(col(Item.experiment_id) == experiment)))


def _reload(session: Session, me: Me) -> Participant:
    actor = session.get(Participant, me.participant)
    if actor is None or actor.experiment_id != me.experiment:
        raise UnknownLink(None)
    return actor
