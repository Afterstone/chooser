"""Random sequences of changes from several actors, some allowed and some not, with current, old and repeated revisions, across Stage moves."""

from collections.abc import Mapping
from datetime import timedelta
from itertools import count
from pathlib import Path
from typing import cast

import numpy as np
import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from chooser.db import Decision, Stage
from chooser.events import Event
from chooser.items import (
    Change,
    Decide,
    Delete,
    Edit,
    Endorse,
    Items,
    ItemsError,
    ItemsView,
    ItemView,
    NotAllowed,
    Seen,
    StaleItem,
    Write,
    WrongStage,
    accept_all_pending,
)
from chooser.setup import Me
from chooser.stage import StageError, Stages

from ..builder import EXP, T0, arrange, new_engine
from ..judging.builder import StepClock, new_judging

NAMES = ("ann", "bob", "cat", "fay")  # Ann and Fay are Facilitators, and Fay has opted out of contributing
TEXTS = ("tea", "Tea", "coffee", "cake", "long\r\nlunches")

type Step = tuple[object, ...]  # (kind, caller, arguments…); a "move" has the Stage instead of a caller

names = st.sampled_from(NAMES)
targets = st.integers(0, 3) | st.just(9)  # an index into every Item there is; past the end means an id that doesn't exist
revisions = st.sampled_from(("current", "old"))
steps = st.lists(
    st.one_of(
        *[st.tuples(st.just("write"), names, st.sampled_from(TEXTS))] * 3,
        st.tuples(st.just("edit"), names, targets, st.sampled_from(TEXTS), revisions),
        st.tuples(st.just("delete"), names, targets),
        *[st.tuples(st.just("endorse"), names, targets, st.sampled_from((True, False, None)), revisions)] * 2,
        *[st.tuples(st.just("decide"), names, st.lists(targets, max_size=3), st.sampled_from(("accepted", "rejected", "pending")), revisions)] * 2,
        st.tuples(st.just("accept_all"), names),
        st.tuples(st.just("move"), st.sampled_from(("setup", "brainstorm", "review", "review", "clustering"))),
    ),
    min_size=5,
    max_size=50,
)
_runs = count()

type World = tuple[ItemsView, ...]  # every caller's view: everything that can be seen, by anyone


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("runs")


class Run:
    def __init__(self, path: Path) -> None:
        self.engine = new_engine(path)
        self.people: Mapping[str, Me] = arrange(self.engine, items=(), stage="brainstorm", participants=("ann", "bob", "cat"), not_contributing=("fay",))
        self.events: list[tuple[str, Event]] = []
        ids, ticks = count(), count()
        self.items = Items(
            self.engine, lambda e, ev: self.events.append((e, ev)), lambda: T0 + timedelta(seconds=next(ticks)), new_id=lambda t: f"{t}-{next(ids)}"
        )
        self.stages = Stages(self.engine, new_judging(self.engine, StepClock(), np.random.default_rng(0)), lambda _e, _ev: None)
        self.authors: dict[str, str] = {}
        self.outcomes: set[str] = set()

    def world(self) -> World:
        world = tuple(self.items.view(self.people[n]) for n in NAMES)
        for name, view in zip(NAMES, world, strict=True):
            check(view, name, self.authors)
        check_authorship_is_hidden(world, self.authors)
        return world

    def every_item(self, world: World) -> list[ItemView]:
        """Every Item there is, from whoever can see it, by id."""
        return sorted({i.id: i for view in world for i in view.items}.values(), key=lambda i: i.id)

    def move(self, to: Stage) -> None:
        try:
            self.stages.move(self.people["ann"], to, self.stages.controls(EXP).revision)
            self.outcomes.add(f"moved to {to}")
        except StageError:
            pass

    def make(self, step: Step, world: World) -> Change:
        every = self.every_item(world)

        def seen(target: int, which: object) -> Seen:
            if target >= len(every):
                return Seen(f"unknown-{target}", 0)
            return Seen(every[target].id, every[target].revision - (which == "old"))

        match step:
            case ("write", _, str(text)):
                return Write(text)
            case ("edit", _, int(target), str(text), which):
                return Edit(seen(target, which), text)
            case ("delete", _, int(target)):
                return Delete(seen(target, "current").id)
            case ("endorse", _, int(target), (bool() | None) as value, which):
                return Endorse(seen(target, which), value)
            case ("decide", _, list(chosen), str(decision), which):
                return Decide(tuple(seen(cast("int", t), which) for t in chosen), cast("Decision", decision))
            case ("accept_all", str(name)):
                return accept_all_pending(world[NAMES.index(name)])
        raise AssertionError(step)

    def change(self, name: str, change: Change) -> None:
        """Makes one change and checks every invariant around it, then repeats it and checks that the repeat does nothing."""
        me = self.people[name]
        before = self.world()
        offered = offers(before[NAMES.index(name)], change)
        stale = any(s.revision < 0 or (s.id, s.revision) not in {(i.id, i.revision) for i in self.every_item(before)} for s in seens(change))
        self.events.clear()
        try:
            result = self.items.change(me, change)
        except ItemsError as refused:
            self.outcomes.add(type(refused).__name__)
            assert offered is not True or isinstance(refused, StaleItem), "a button the view enables is refused only as stale"
            assert offered is not False or isinstance(refused, NotAllowed | WrongStage), "a button the view disables is refused"
            assert refused.view == self.items.view(me)
            assert self.events == [], "a refused change publishes nothing"
            assert self.world() == before, "a refused change writes nothing"
            return
        assert offered is not False, "a button the view disables is refused"
        assert self.items.view(me) == result
        self.learn_author(name, change, before, result)
        after = self.world()
        if after == before:
            self.outcomes.add(f"{type(change).__name__} changed nothing")
            assert self.events == [], "a change that changes nothing publishes nothing"
        else:
            assert not stale, "a stale Seen never changes anything"
            self.outcomes.add(type(change).__name__)
            quiet = isinstance(change, Edit) and result.stage == "brainstorm"
            assert self.events == ([] if quiet else [(EXP, Event("item_updated"))])

        self.events.clear()
        assert self.items.change(me, change) == result
        assert self.events == [], "a repeated change publishes nothing"
        assert self.world() == after, "a repeated change writes nothing"

    def learn_author(self, name: str, change: Change, before: World, result: ItemsView) -> None:
        if isinstance(change, Write):
            for i in result.items:
                self.authors.setdefault(i.id, name)
            assert result.total - before[0].total in {0, 1}


def seens(change: Change) -> tuple[Seen, ...]:
    match change:
        case Edit() | Endorse():
            return (change.item,)
        case Decide():
            return change.items
        case _:
            return ()


def offers(view: ItemsView, change: Change) -> bool | None:
    """Whether the caller's screen enables this change's button; None when the target isn't on their screen."""
    match change:
        case Write():
            return view.can_write
        case Decide():
            return view.can_decide if all(any(s.id == i.id for i in view.items) for s in change.items) else None
        case Endorse():
            return view.can_endorse if any(i.id == change.item.id for i in view.items) else None
    target = next((i for i in view.items if i.id == (change.item.id if isinstance(change, Edit) else change.item)), None)
    if target is None:
        return None
    return target.can_edit if isinstance(change, Edit) else target.can_delete


def check(view: ItemsView, name: str, authors: Mapping[str, str]) -> None:
    for i in view.items:
        assert i.mine == (authors[i.id] == name), "mine is True for the author and no one else"
    if view.stage in {"setup", "brainstorm"}:
        assert all(i.mine for i in view.items), "before Review, everyone sees only their own Items"
        assert all(i.endorsements is None for i in view.items)
    else:
        assert view.total == len(view.items) == view.pending + view.accepted + view.rejected
        assert [i.text.casefold() for i in view.items] == sorted(i.text.casefold() for i in view.items)


def check_authorship_is_hidden(world: World, authors: Mapping[str, str]) -> None:
    """Two people with the same role, neither of them the author, see an Item identically, but for their own Endorsement."""
    assert len({v.total for v in world}) == 1, "everyone sees the same total"
    for group in (("ann", "fay"), ("bob", "cat")):  # Facilitators, and Contributors who aren't
        for item in {i.id for n in group for i in world[NAMES.index(n)].items}:
            shown = {blank_own_endorsement(i) for n in group if authors[item] != n for i in world[NAMES.index(n)].items if i.id == item}
            assert len(shown) <= 1


def blank_own_endorsement(item: ItemView) -> ItemView:
    return item if item.endorsements is None else item.__replace__(endorsements=item.endorsements.__replace__(mine=None))


@settings(max_examples=100, deadline=None)
@given(start=st.sampled_from(("brainstorm", "review")), steps=steps)
def test_every_sequence_of_changes_keeps_authorship_hidden_and_the_concurrency_rules(runs: Path, start: Stage, steps: list[Step]) -> None:
    run = Run(runs / f"run{next(_runs)}.db")
    for name, text in (("ann", "coffee"), ("bob", "tea"), ("cat", "cake")):  # so there is something to change from the first step
        run.change(name, Write(text))
    run.move(start)

    for step in steps:
        match step:
            case ("move", str(to)):
                run.move(cast("Stage", to))
            case (_, str(name), *_):
                run.change(name, run.make(step, run.world()))

    for outcome in sorted(run.outcomes):
        event(outcome)
    run.engine.dispose()
