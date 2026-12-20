from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from chooser.db import Stage
from chooser.inputs import ConfigIn, Input
from chooser.setup import (
    AddParticipant,
    Change,
    Config,
    Configure,
    Consent,
    ExperimentView,
    Invalid,
    Join,
    LastFacilitator,
    Me,
    NotFacilitator,
    NotSetup,
    RemoveParticipant,
    SetRole,
    Setup,
    StaleConfig,
    UnknownLink,
)


class JoinIn(Input):
    ai_consent: bool | None = None


class ConfigureIn(Input):
    config: ConfigIn
    revision: int


class AddParticipantIn(Input):
    name: str
    facilitator: bool = False


class RoleIn(Input):
    facilitator: bool
    contributing: bool


@dataclass
class PersonOut:
    id: str
    name: str
    facilitator: bool
    contributing: bool
    joined: bool
    link: str | None


@dataclass
class ExperimentOut:
    id: str
    name: str
    stage: Stage
    me: Me
    config: Config
    config_revision: int
    people: list[PersonOut]
    ai_provider: str | None
    consent: Consent | None


@dataclass
class Conflict:
    error: Literal["StaleConfig", "NotSetup", "LastFacilitator"]
    view: ExperimentOut


@dataclass
class InvalidChange:
    error: Literal["Invalid"]
    problems: list[str]
    view: ExperimentOut


@dataclass
class InvalidRequest:
    error: Literal["InvalidRequest"]
    problems: list[str]


@dataclass
class Forbidden:
    error: Literal["NotFacilitator"]


class Missing(BaseModel):
    error: Literal["NotFound"] = "NotFound"


@dataclass
class UnknownLinkOut:
    error: Literal["UnknownLink"]


async def forbidden(_request: Request, _exc: NotFacilitator) -> JSONResponse:
    return JSONResponse({"error": "NotFacilitator"}, status_code=403, headers={"Cache-Control": "no-store"})


async def unknown_link(_request: Request, _exc: UnknownLink) -> JSONResponse:
    return JSONResponse({"error": "UnknownLink"}, status_code=401, headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})


def participant(
    eid: str, request: Request, response: Response, auth: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]
) -> Me:
    if auth is None:
        raise UnknownLink(None)
    response.headers["Cache-Control"] = "no-store"
    setup: Setup = request.app.state.setup
    return setup.who(auth.credentials, eid)


Actor = Annotated[Me, Depends(participant)]


def _change(request: Request, me: Me, action: Change, project: Callable[[ExperimentView], ExperimentOut]) -> ExperimentOut | JSONResponse:
    setup: Setup = request.app.state.setup
    try:
        return project(setup.change(me, action))
    except (StaleConfig, NotSetup, LastFacilitator, Invalid) as exc:
        if exc.view is None:
            raise
        body: dict[str, object] = {"error": type(exc).__name__, "view": project(exc.view)}
        status = 409
        if isinstance(exc, Invalid):
            body["problems"] = exc.problems
            status = 422
        return JSONResponse(jsonable_encoder(body), status_code=status, headers={"Cache-Control": "no-store"})


def experiment_router(link: Callable[[str, str], str]) -> APIRouter:
    router = APIRouter(prefix="/api/e/{eid}", responses={401: {"model": UnknownLinkOut}})

    def project(view: ExperimentView) -> ExperimentOut:
        people = [PersonOut(p.id, p.name, p.facilitator, p.contributing, p.joined, link(view.id, p.token) if p.token else None) for p in view.people]
        return ExperimentOut(view.id, view.name, view.stage, view.me, view.config, view.config_revision, people, view.ai_provider, view.consent)

    @router.get("", operation_id="getExperiment")
    def experiment(request: Request, me: Actor) -> ExperimentOut:
        setup: Setup = request.app.state.setup
        return project(setup.view(me))

    mutations = APIRouter(responses={403: {"model": Forbidden}, 409: {"model": Conflict}, 422: {"model": InvalidChange | InvalidRequest}})

    @mutations.post("/join", operation_id="joinExperiment", response_model=ExperimentOut)
    def join(request: Request, me: Actor, body: JoinIn) -> ExperimentOut | JSONResponse:
        return _change(request, me, Join(body.ai_consent), project)

    @mutations.put("/config", operation_id="configureExperiment", response_model=ExperimentOut)
    def configure(request: Request, me: Actor, body: ConfigureIn) -> ExperimentOut | JSONResponse:
        return _change(request, me, Configure(body.config.to_domain(), body.revision), project)

    @mutations.post("/participants", operation_id="addParticipant", response_model=ExperimentOut)
    def add(request: Request, me: Actor, body: AddParticipantIn) -> ExperimentOut | JSONResponse:
        return _change(request, me, AddParticipant(body.name, body.facilitator), project)

    @mutations.put("/participants/{pid}/role", operation_id="setRole", response_model=ExperimentOut, responses={404: {"model": Missing}})
    def set_role(request: Request, me: Actor, pid: str, body: RoleIn) -> ExperimentOut | JSONResponse:
        return _change(request, me, SetRole(pid, body.facilitator, body.contributing), project)

    @mutations.delete("/participants/{pid}", operation_id="removeParticipant", response_model=ExperimentOut, responses={404: {"model": Missing}})
    def remove(request: Request, me: Actor, pid: str) -> ExperimentOut | JSONResponse:
        return _change(request, me, RemoveParticipant(pid), project)

    router.include_router(mutations)
    return router
