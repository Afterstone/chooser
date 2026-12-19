import secrets
from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, col, select

from chooser.db import Axis, Experiment, Item, Participant, transaction
from chooser.events import Event, ExperimentId, Publish
from chooser.ranking import ParticipantId

from ._tables import TemplateRow
from .types import (
    AddParticipant,
    AxisConfig,
    Change,
    Config,
    Configure,
    Consent,
    Created,
    ExperimentSummary,
    ExperimentView,
    Invalid,
    Join,
    LastFacilitator,
    Me,
    NotFacilitator,
    NotFound,
    NotSetup,
    Person,
    RemoveParticipant,
    SetRole,
    SetupError,
    StaleConfig,
    Template,
    TemplateId,
    Token,
    UnknownLink,
)

_MAX_QUOTA = 1000


class Setup:
    def __init__(
        self,
        engine: Engine,
        publish: Publish,
        clock: Callable[[], datetime],
        *,
        ai_provider: str | None,
        new_id: Callable[[str], str] = lambda _hint: uuid4().hex,
    ) -> None:
        self._engine = engine
        self._publish = publish
        self._clock = clock
        self._ai_provider = ai_provider
        self._new_id = new_id

    def who(self, token: Token, experiment: ExperimentId) -> Me:
        with transaction(self._engine, write=False) as session:
            actor = session.exec(select(Participant).where(Participant.token == token)).one_or_none()
            if actor is None or actor.experiment_id != experiment:
                raise UnknownLink(None)
            return _me(actor, session.get_one(Experiment, experiment), self._ai_provider)

    def view(self, me: Me) -> ExperimentView:
        with transaction(self._engine, write=False) as session:
            return self._view(session, _reload(session, me))

    def change(self, me: Me, change: Change) -> ExperimentView:
        with transaction(self._engine, write=True) as session:
            actor = _reload(session, me)
            try:
                events = self._apply(session, actor, change)
            except SetupError as refused:
                refused.view = self._view(session, actor)  # every refusal is raised before anything is written
                raise
            session.flush()
            gone = session.get(Participant, actor.id) is None
            view = None if gone else self._view(session, actor)
        for event in events:
            self._publish(actor.experiment_id, event)
        if view is None:
            raise UnknownLink(None)  # the caller removed themself: their link is dead, as on their next request
        return view

    def create(self, name: str, creator: str, *, template: TemplateId | None = None) -> Created:
        name, creator = name.strip(), creator.strip()
        if problems := tuple(f"{field}: empty" for field, value in (("name", name), ("creator", creator)) if not value):
            raise Invalid(None, problems)
        with transaction(self._engine, write=True) as session:
            config = Config() if template is None else _from_row(_get(session, TemplateRow, template)).config
            experiment = Experiment(id=self._new_id(name), name=name, created_at=self._clock())
            session.add(experiment)
            session.flush()
            self._store_config(session, experiment, config)
            facilitator = self._new_participant(experiment.id, creator, facilitator=True)
            session.add(facilitator)
            return Created(experiment.id, facilitator.token)

    def experiments(self) -> tuple[ExperimentSummary, ...]:
        with transaction(self._engine, write=False) as session:
            experiments = session.exec(select(Experiment).order_by(col(Experiment.created_at).desc(), col(Experiment.id)))
            return tuple(
                ExperimentSummary(e.id, e.name, e.stage, e.created_at, tuple((p.name, p.token) for p in _people(session, e.id) if p.facilitator))
                for e in experiments
            )

    def save_template(self, name: str, source: Config | ExperimentId) -> Template:
        name = name.strip()
        with transaction(self._engine, write=True) as session:
            config = source if isinstance(source, Config) else _config(session, _get(session, Experiment, source))
            config = _trimmed(config.__replace__(axes=tuple(a.__replace__(id=None) for a in config.axes)))
            taken = session.exec(select(TemplateRow.name))
            if problems := _name_problems("name", name, taken) + _config_problems(config):
                raise Invalid(None, problems)
            row = TemplateRow(id=self._new_id(name), name=name, created_at=self._clock(), config=asdict(config))
            session.add(row)
            return _from_row(row)

    def templates(self) -> tuple[Template, ...]:
        with transaction(self._engine, write=False) as session:
            return tuple(_from_row(t) for t in session.exec(select(TemplateRow).order_by(col(TemplateRow.name))))

    def _apply(self, session: Session, actor: Participant, change: Change) -> list[Event]:
        """Checks the change, then makes it. Returns what to publish after commit, or nothing for a change that changes nothing."""
        experiment = session.get_one(Experiment, actor.experiment_id)
        if isinstance(change, Join):
            return self._join(actor, experiment, change.ai_consent)
        if not actor.facilitator:
            raise NotFacilitator(None)
        if experiment.stage != "setup":
            raise NotSetup(None)
        match change:
            case AddParticipant():
                return self._add(session, experiment, change)
            case RemoveParticipant():
                return _remove(session, experiment, change)
            case SetRole():
                return _set_role(session, experiment, change)
            case Configure():
                return self._configure(session, experiment, change)

    def _join(self, actor: Participant, experiment: Experiment, answer: bool | None) -> list[Event]:
        """A first Join, a rejoin, or a change of AI Consent. An answer from someone who isn't asked is ignored."""
        first = actor.joined_at is None
        answer = answer if _asked(actor, experiment, self._ai_provider) else None
        changes_consent = answer is not None and answer != actor.ai_consent
        if changes_consent and experiment.stage != "setup":
            raise NotSetup(None)
        if first and answer is None and _consent_needed(actor, experiment, self._ai_provider):
            raise Invalid(None, ("ai_consent: required",))
        if changes_consent:
            actor.ai_consent = answer
        if first:
            actor.joined_at = self._clock()
        return [Event("participant_status", participant=actor.id)] if first else []

    def _add(self, session: Session, experiment: Experiment, change: AddParticipant) -> list[Event]:
        name = change.name.strip()
        if problems := _name_problems("name", name, (p.name for p in _people(session, experiment.id))):
            raise Invalid(None, problems)
        added = self._new_participant(experiment.id, name, facilitator=change.facilitator)
        session.add(added)
        return [Event("participant_status", participant=added.id)]

    def _configure(self, session: Session, experiment: Experiment, change: Configure) -> list[Event]:
        config = _trimmed(change.config)
        if problems := _config_problems(config) + _axis_id_problems(session, experiment, config):
            raise Invalid(None, problems)
        if config == _config(session, experiment):
            return []  # a double click, or two Facilitators saving the same thing
        if change.revision != experiment.config_revision:
            raise StaleConfig(None)
        self._store_config(session, experiment, config)
        experiment.config_revision += 1
        return [Event("setup_changed")]

    def _store_config(self, session: Session, experiment: Experiment, config: Config) -> None:
        """Keeps each Axis with a known id, inserts each without one, deletes the rest, and numbers them in tuple order."""
        stored = {a.id: a for a in _axes(session, experiment.id)}
        for gone in stored.keys() - {a.id for a in config.axes}:
            session.delete(stored[gone])
        session.flush()  # a new Axis may reuse a deleted one's id
        for position, axis in enumerate(config.axes):
            fields = {"position": position, "name": axis.name, "prompt": axis.prompt, "low": axis.low, "high": axis.high, "desirable": axis.desirable}
            if axis.id is None:
                session.add(Axis(id=self._new_id(axis.name), experiment_id=experiment.id, **fields))
            else:
                session.add(stored[axis.id].sqlmodel_update(fields))
        experiment.minimum_quota = config.minimum_quota
        experiment.ai_clustering_allowed = config.ai_clustering_allowed
        session.add(experiment)

    def _new_participant(self, experiment: ExperimentId, name: str, *, facilitator: bool) -> Participant:
        return Participant(id=self._new_id(name), experiment_id=experiment, name=name, token=secrets.token_urlsafe(32), facilitator=facilitator)

    def _view(self, session: Session, actor: Participant) -> ExperimentView:
        experiment = session.get_one(Experiment, actor.experiment_id)
        return ExperimentView(
            id=experiment.id,
            name=experiment.name,
            stage=experiment.stage,
            me=_me(actor, experiment, self._ai_provider),
            config=_config(session, experiment),
            config_revision=experiment.config_revision,
            people=tuple(_person(p, show_token=actor.facilitator) for p in _people(session, experiment.id)),
            ai_provider=self._ai_provider,
            consent=ai_consent(session, experiment.id, self._ai_provider) if actor.facilitator and experiment.stage != "setup" else None,
        )


def ai_consent(session: Session, experiment: ExperimentId, ai_provider: str | None) -> Consent:
    """Whether the remote AI backend may be used, and the counts behind it. Runs inside the caller's transaction and never commits."""
    stored = _get(session, Experiment, experiment)
    contributors = [p for p in _people(session, experiment) if p.contributing]
    given = sum(p.ai_consent is True for p in contributors)
    allowed = stored.ai_clustering_allowed and ai_provider is not None and given == len(contributors) and not stored.remote_ai_blocked
    return Consent(given=given, of=len(contributors), remote_allowed=allowed)


def _remove(session: Session, experiment: Experiment, change: RemoveParticipant) -> list[Event]:
    target = _roster_target(session, experiment, change.participant)
    if target is None:
        return []
    _check_facilitator_remains(session, experiment, target, still_facilitator=False)
    _block_remote_ai_if_unconsented_author(session, experiment, target)
    session.delete(target)
    return [Event("participant_status", participant=target.id)]


def _set_role(session: Session, experiment: Experiment, change: SetRole) -> list[Event]:
    if not change.facilitator and not change.contributing:
        raise Invalid(None, ("contributing: only a Facilitator may opt out",))
    target = _roster_target(session, experiment, change.participant)
    if target is None:
        raise NotFound(None)
    if (target.facilitator, target.contributing) == (change.facilitator, change.contributing):
        return []
    _check_facilitator_remains(session, experiment, target, still_facilitator=change.facilitator)
    if target.contributing and not change.contributing:
        _block_remote_ai_if_unconsented_author(session, experiment, target)
    target.facilitator, target.contributing = change.facilitator, change.contributing
    return [Event("participant_status", participant=target.id)]


def _roster_target(session: Session, experiment: Experiment, participant: ParticipantId) -> Participant | None:
    """The Participant a roster change acts on; None when they're already gone."""
    target = session.get(Participant, participant)
    if target is not None and target.experiment_id != experiment.id:
        raise NotFound(None)
    return target


def _check_facilitator_remains(session: Session, experiment: Experiment, target: Participant, *, still_facilitator: bool) -> None:
    if target.facilitator and not still_facilitator and sum(p.facilitator for p in _people(session, experiment.id)) == 1:
        raise LastFacilitator(None)


def _block_remote_ai_if_unconsented_author(session: Session, experiment: Experiment, p: Participant) -> None:
    """Called when someone's answer stops being counted: if they wrote an Item without consenting, the remote backend stays off for good."""
    if p.ai_consent is not True and session.exec(select(Item.id).where(Item.author_id == p.id).limit(1)).first() is not None:
        experiment.remote_ai_blocked = True


def _name_problems(field: str, name: str, taken: Iterable[str]) -> tuple[str, ...]:
    """A name must be non-empty and unique, ignoring case and surrounding whitespace."""
    if not name.strip():
        return (f"{field}: empty",)
    if _same_name(name) in {_same_name(t) for t in taken}:
        return (f"{field}: duplicate",)
    return ()


def _config_problems(config: Config) -> tuple[str, ...]:
    """What is wrong with a Config, for an Experiment or a Template."""
    problems: list[str] = []
    seen: set[str] = set()
    for i, axis in enumerate(config.axes):
        problems.extend(_name_problems(f"axes[{i}].name", axis.name, seen))
        seen.add(axis.name)
        problems.extend(f"axes[{i}].{field}: empty" for field in ("prompt", "low", "high") if not getattr(axis, field).strip())
    if not 0 <= config.minimum_quota <= _MAX_QUOTA:
        problems.append(f"minimum_quota: must be from 0 to {_MAX_QUOTA}")
    return tuple(problems)


def _trimmed(config: Config) -> Config:
    """The Config with no whitespace around any Axis's name, Prompt or labels."""
    axes = tuple(a.__replace__(name=a.name.strip(), prompt=a.prompt.strip(), low=a.low.strip(), high=a.high.strip()) for a in config.axes)
    return config.__replace__(axes=axes)


def _axis_id_problems(session: Session, experiment: Experiment, config: Config) -> tuple[str, ...]:
    known = {a.id for a in _axes(session, experiment.id)}
    ids = [a.id for a in config.axes]
    unknown = tuple(f"axes[{i}].id: unknown" for i, a in enumerate(ids) if a is not None and a not in known)
    repeated = tuple(f"axes[{i}].id: duplicate" for i, a in enumerate(ids) if a is not None and a in ids[:i])
    return unknown + repeated


def _same_name(name: str) -> str:
    return name.strip().casefold()


def _get[T: SQLModel](session: Session, table: type[T], id_: str) -> T:
    row = session.get(table, id_)
    if row is None:
        raise NotFound(None)
    return row


def _reload(session: Session, me: Me) -> Participant:
    actor = session.get(Participant, me.participant)
    if actor is None or actor.experiment_id != me.experiment:
        raise UnknownLink(None)
    return actor


def _me(p: Participant, experiment: Experiment, ai_provider: str | None) -> Me:
    return Me(
        experiment=p.experiment_id,
        participant=p.id,
        name=p.name,
        facilitator=p.facilitator,
        contributing=p.contributing,
        joined=p.joined_at is not None,
        ai_consent=p.ai_consent,
        consent_needed=_consent_needed(p, experiment, ai_provider),
    )


def _asked(p: Participant, experiment: Experiment, ai_provider: str | None) -> bool:
    """Whether AI Consent is asked of this Participant: only Contributors, and only when their Items could reach the remote backend."""
    return p.contributing and experiment.ai_clustering_allowed and ai_provider is not None


def _consent_needed(p: Participant, experiment: Experiment, ai_provider: str | None) -> bool:
    return _asked(p, experiment, ai_provider) and p.ai_consent is None


def _people(session: Session, experiment: ExperimentId) -> list[Participant]:
    people = session.exec(select(Participant).where(Participant.experiment_id == experiment))
    return sorted(people, key=lambda p: (not p.facilitator, p.name.casefold(), p.id))


def _person(p: Participant, *, show_token: bool) -> Person:
    return Person(p.id, p.name, p.facilitator, p.contributing, p.joined_at is not None, p.token if show_token else None)


def _axes(session: Session, experiment: ExperimentId) -> list[Axis]:
    return list(session.exec(select(Axis).where(Axis.experiment_id == experiment).order_by(col(Axis.position))))


def _config(session: Session, experiment: Experiment) -> Config:
    return Config(
        axes=tuple(AxisConfig(a.name, a.prompt, a.low, a.high, a.desirable, a.id) for a in _axes(session, experiment.id)),
        minimum_quota=experiment.minimum_quota,
        ai_clustering_allowed=experiment.ai_clustering_allowed,
    )


def _from_row(row: TemplateRow) -> Template:
    stored = row.config
    config = Config(tuple(AxisConfig(**a) for a in stored["axes"]), stored["minimum_quota"], stored["ai_clustering_allowed"])
    return Template(row.id, row.name, config, row.created_at)
