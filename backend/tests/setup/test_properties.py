"""Random sequences of changes from several actors, some legal and some not, with current and old revisions, and moves in and out of Setup."""

from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import cast

import numpy as np
import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from chooser.db import Stage, transaction
from chooser.events import Event
from chooser.setup import (
    AddParticipant,
    Change,
    Config,
    Configure,
    Consent,
    ExperimentSummary,
    ExperimentView,
    Join,
    Me,
    Person,
    RemoveParticipant,
    SetRole,
    Setup,
    SetupError,
    UnknownLink,
    ai_consent,
)
from chooser.stage import StageError, Stages

from ..builder import EXP, T0, new_engine
from ..judging.builder import StepClock, new_judging
from .builder import MAD, SAD

NAMES = ("Ann", "Bob", "Cat", "Dan")
CONFIGS = (Config((SAD,)), Config((SAD, MAD), minimum_quota=3), Config((MAD,), ai_clustering_allowed=True), Config())
FLIP_AI = len(CONFIGS)  # a Configure that keeps the stored Config but flips AI clustering

type Step = tuple[str | int | bool | None, ...]  # (kind, caller's name, arguments…); a "move" has the Stage instead of a caller

names = st.sampled_from(NAMES)
steps = st.lists(
    st.one_of(
        *[st.tuples(st.just("join"), names, st.sampled_from((None, True, False)))] * 3,
        st.tuples(st.just("configure"), names, st.integers(0, FLIP_AI), st.sampled_from(("current", "current", "old"))),
        *[st.tuples(st.just("add"), st.just("Ann"), names, st.booleans())] * 2,
        st.tuples(st.just("remove"), names, names),
        st.tuples(st.just("role"), names, names, st.booleans(), st.booleans()),
        st.tuples(st.just("move"), st.sampled_from(("brainstorm", "brainstorm", "setup"))),
    ),
    max_size=60,
)
_runs = count()


@dataclass(frozen=True)
class Stored:
    """Everything stored, as a Facilitator sees it, plus each live caller's own `Me` (the only place their AI Consent appears) and the counts."""

    summary: ExperimentSummary
    config: Config
    revision: int
    people: tuple[Person, ...]
    callers: tuple[Me, ...]
    consent: Consent


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("runs")


class Run:
    """One Experiment, every link ever handed out, and the last `Me` each name had, so removed callers keep trying."""

    def __init__(self, path: Path) -> None:
        self.engine = new_engine(path)
        self.events: list[tuple[str, Event]] = []
        ids = count()
        self.setup = Setup(self.engine, self._publish, lambda: T0, ai_provider="Test AI", new_id=lambda h: f"{h.lower()}-{next(ids)}")
        self.stages = Stages(self.engine, new_judging(self.engine, StepClock(), np.random.default_rng(0)), lambda _e, _ev: None)
        created = self.setup.create(EXP, "Ann")
        self.experiment = created.experiment
        self.tokens = {"Ann": created.token}
        self.callers = {"Ann": self.setup.who(created.token, self.experiment)}
        self.ids = {"Ann": self.callers["Ann"].participant}
        self.outcomes: set[str] = set()

    def _publish(self, experiment: str, published: Event) -> None:
        self.events.append((experiment, published))

    def stored(self) -> Stored:
        (summary,) = self.setup.experiments()
        assert summary.facilitators, "an Experiment always has a Facilitator"
        view = self.setup.view(self.setup.who(summary.facilitators[0][1], self.experiment))
        assert all(p.facilitator for p in view.people if not p.contributing), "only Facilitators opt out of contributing"
        callers = tuple(self.setup.who(p.token, self.experiment) for p in view.people if p.token is not None)
        with transaction(self.engine, write=False) as session:
            consent = ai_consent(session, self.experiment, "Test AI")
        return Stored(summary, view.config, view.config_revision, view.people, callers, consent)

    def move(self, to: Stage) -> None:
        if to == "brainstorm":  # everyone must have joined first, which random steps rarely achieve
            for me in self.callers.values():
                try:
                    self.setup.change(me, Join(ai_consent=True))
                except SetupError:
                    pass
        try:
            actor = next(me for me in self.stored().callers if me.facilitator)
            self.stages.move(actor, to, self.stages.controls(self.experiment).revision)
            self.outcomes.add(f"moved to {to}")
        except StageError:
            pass

    def make(self, step: Step, stored: Stored) -> Change:
        match step:
            case ("join", _, (bool() | None) as answer):
                return Join(answer)
            case ("configure", _, int(i), which):
                config = stored.config.__replace__(ai_clustering_allowed=not stored.config.ai_clustering_allowed) if i == FLIP_AI else CONFIGS[i]
                return Configure(config, stored.revision if which == "current" else stored.revision - 1)
            case ("add", _, str(name), bool(facilitator)):
                return AddParticipant(name, facilitator=facilitator)
            case ("remove", _, str(name)):
                return RemoveParticipant(self.ids.get(name, "nobody"))
            case ("role", _, str(name), bool(facilitator), bool(contributing)):
                return SetRole(self.ids.get(name, "nobody"), facilitator=facilitator, contributing=contributing)
        raise AssertionError(step)

    def learn(self, view: ExperimentView) -> None:
        """Picks up the links of anyone just added, from a Facilitator's view."""
        for p in view.people:
            if p.token is not None and self.tokens.get(p.name) != p.token:
                self.tokens[p.name] = p.token
                self.callers[p.name] = self.setup.who(p.token, self.experiment)
                self.ids[p.name] = p.id

    def change(self, name: str, change: Change) -> None:
        """Makes one change and checks every invariant around it, then repeats it and checks that the repeat does nothing."""
        caller = self.callers[name]
        before = self.stored()
        self.events.clear()
        removes_themself = change == RemoveParticipant(caller.participant) and any(p.id == caller.participant for p in before.people)
        try:
            result = self.setup.change(caller, change)
        except SetupError as refused:
            if removes_themself and isinstance(refused, UnknownLink):
                self.outcomes.add("removed themself")
                assert self.events == [(self.experiment, Event("participant_status", participant=caller.participant))]
                with pytest.raises(UnknownLink):
                    self.setup.who(self.tokens[name], self.experiment)
                return
            self.outcomes.add(type(refused).__name__)
            assert self.events == [], "a refused change publishes nothing"
            assert self.stored() == before, "a refused change writes nothing"
            if refused.view is not None:
                check(refused.view, caller)
            return
        self.outcomes.add(type(change).__name__)
        check(result, caller)
        self.learn(result)
        assert self.setup.view(self.setup.who(self.tokens[name], self.experiment)) == result

        after = self.stored()
        self.events.clear()
        try:
            assert self.setup.change(caller, change) == result
        except SetupError:
            pass
        assert self.events == [], "a repeated change publishes nothing"
        assert self.stored() == after, "a repeated change writes nothing"


def check(view: ExperimentView, caller: Me) -> None:
    assert view.me.participant == caller.participant, "a view's Me, the only place an AI Consent appears, is its caller's"
    if not view.me.facilitator:
        assert all(p.token is None for p in view.people), "links are shown only to Facilitators"
        assert view.consent is None, "the consent count is shown only to Facilitators"
    if view.stage == "setup":
        assert view.consent is None, "the consent count is never shown in Setup"


@settings(max_examples=100, deadline=None)
@given(steps=steps)
def test_every_sequence_of_changes_keeps_the_roster_links_and_consent_rules(runs: Path, steps: list[Step]) -> None:
    run = Run(runs / f"run{next(_runs)}.db")

    for step in steps:
        match step:
            case ("move", str(to)):
                run.move(cast("Stage", to))
                run.stored()
            case (_, str(name), *_) if name in run.callers:
                run.change(name, run.make(step, run.stored()))

    for outcome in sorted(run.outcomes):
        event(outcome)
    run.engine.dispose()
