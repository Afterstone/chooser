from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTP_PORT
from ipaddress import ip_address
from pathlib import Path
from typing import Literal

import numpy as np
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from chooser.db import Stage, make_engine
from chooser.events import Event
from chooser.experiment import Missing, experiment_router, forbidden, unknown_link
from chooser.inputs import ConfigIn, Input
from chooser.judging import Judging
from chooser.ranking import BayesianBradleyTerry
from chooser.setup import Invalid, NotFacilitator, NotFound, Setup, Template, UnknownLink
from chooser.stage import Stages
from chooser.stage_routes import stage_router


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    share_url: str
    ai_provider: str | None = None


class TemplateFromConfig(Input):
    name: str
    config: ConfigIn


class TemplateFromExperiment(Input):
    name: str
    experiment: str


class CreateExperiment(Input):
    name: str
    creator: str
    template: str | None = None


@dataclass
class CreatedOut:
    experiment: str
    link: str


@dataclass
class FacilitatorOut:
    name: str
    link: str


@dataclass
class ExperimentSummaryOut:
    id: str
    name: str
    stage: Stage
    created_at: datetime
    facilitators: list[FacilitatorOut]


class ValidationFailure(BaseModel):
    error: Literal["Invalid", "InvalidRequest"]
    problems: list[str]


def localhost_only(request: Request, response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    host = request.headers.get("host", "").lower()
    port = request.scope["server"][1]
    suffix = "" if port == HTTP_PORT else f":{port}"
    if (
        request.client is None
        or not ip_address(request.client.host).is_loopback
        or host not in {name + suffix for name in ("localhost", "127.0.0.1", "[::1]")}
        or request.headers.get("origin", f"http://{host}") != f"http://{host}"
    ):
        raise NotFound(None)


def _clock() -> datetime:
    return datetime.now(UTC)


def _publish(_eid: str, _event: Event) -> None:
    """No subscribers until the Experiment stream is wired in."""


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        engine = make_engine(f"sqlite:///{settings.data_dir / 'chooser.db'}")
        try:
            config = AlembicConfig()
            config.set_main_option("script_location", "chooser:migrations")
            with engine.begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
            app.state.setup = Setup(engine, _publish, _clock, ai_provider=settings.ai_provider)
            strategy = BayesianBradleyTerry()
            judging = Judging(engine, {strategy.name: strategy}, _publish, _clock, np.random.default_rng())
            app.state.stages = Stages(engine, judging, _publish)
            yield
        finally:
            engine.dispose()

    app = FastAPI(lifespan=lifespan)

    home = APIRouter(prefix="/api", dependencies=[Depends(localhost_only)], responses={404: {"model": Missing}})

    app.exception_handler(UnknownLink)(unknown_link)
    app.exception_handler(NotFacilitator)(forbidden)

    @app.exception_handler(NotFound)
    async def missing(_request: Request, _exc: NotFound) -> JSONResponse:
        return JSONResponse(Missing().model_dump(), status_code=404, headers={"Cache-Control": "no-store"})

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(Invalid)
    async def invalid(_request: Request, exc: Invalid | RequestValidationError) -> JSONResponse:
        if isinstance(exc, Invalid):
            failure = ValidationFailure(error="Invalid", problems=list(exc.problems))
        else:
            problems = [f"{'.'.join(map(str, e['loc']))}: {e['type']}" for e in exc.errors()]
            failure = ValidationFailure(error="InvalidRequest", problems=problems)
        return JSONResponse(failure.model_dump(), status_code=422, headers={"Cache-Control": "no-store"})

    def link(experiment: str, token: str) -> str:
        return f"{settings.share_url}/e/{experiment}#k={token}"

    @home.get("/experiments", operation_id="listExperiments")
    def experiments(request: Request) -> list[ExperimentSummaryOut]:
        setup: Setup = request.app.state.setup
        return [
            ExperimentSummaryOut(e.id, e.name, e.stage, e.created_at, [FacilitatorOut(name, link(e.id, token)) for name, token in e.facilitators])
            for e in setup.experiments()
        ]

    @home.post("/experiments", operation_id="createExperiment", status_code=201, responses={422: {"model": ValidationFailure}})
    def create(request: Request, body: CreateExperiment) -> CreatedOut:
        setup: Setup = request.app.state.setup
        created = setup.create(body.name, body.creator, template=body.template)
        return CreatedOut(created.experiment, link(created.experiment, created.token))

    @home.get("/templates", operation_id="listTemplates")
    def templates(request: Request) -> tuple[Template, ...]:
        setup: Setup = request.app.state.setup
        return setup.templates()

    @home.post("/templates", operation_id="createTemplate", status_code=201, responses={422: {"model": ValidationFailure}})
    def save_template(request: Request, body: TemplateFromConfig | TemplateFromExperiment) -> Template:
        setup: Setup = request.app.state.setup
        source = body.config.to_domain() if isinstance(body, TemplateFromConfig) else body.experiment
        return setup.save_template(body.name, source)

    app.include_router(home)
    app.include_router(experiment_router(link))
    app.include_router(stage_router)
    return app
