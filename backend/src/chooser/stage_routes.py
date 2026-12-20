from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from chooser.db import Stage
from chooser.experiment import Actor, Forbidden, InvalidRequest, UnknownLinkOut
from chooser.inputs import Input
from chooser.setup import Me, NotFacilitator
from chooser.stage import Blocked, Controls, Stages, StaleControls, Unreachable

stage_router = APIRouter(prefix="/api/e/{eid}", responses={401: {"model": UnknownLinkOut}, 403: {"model": Forbidden}})


def facilitator(me: Actor) -> Me:
    if not me.facilitator:
        raise NotFacilitator(None)
    return me


Facilitator = Annotated[Me, Depends(facilitator)]


class MoveIn(Input):
    to: Stage
    revision: int
    confirmed: bool = False


@dataclass
class StageConflict:
    error: Literal["Blocked", "StaleControls"]
    controls: Controls


@dataclass
class UnreachableOut:
    error: Literal["Unreachable"]
    controls: Controls


_AVAILABLE: tuple[Stage, ...] = ("setup", "brainstorm")


def _visible(current: Controls) -> Controls:
    advance = current.advance
    return current.__replace__(
        advance=advance if advance and advance.to in _AVAILABLE else None,
        go_back=tuple(target for target in current.go_back if target.to in _AVAILABLE),
    )


@stage_router.get("/stage", operation_id="getStageControls")
def controls(request: Request, me: Facilitator) -> Controls:
    stages: Stages = request.app.state.stages
    return _visible(stages.controls(me.experiment))


@stage_router.post(
    "/stage", operation_id="moveStage", response_model=Controls, responses={409: {"model": StageConflict}, 422: {"model": UnreachableOut | InvalidRequest}}
)
def move(request: Request, me: Facilitator, body: MoveIn) -> Controls | JSONResponse:
    stages: Stages = request.app.state.stages
    try:
        if body.to not in _AVAILABLE:
            raise Unreachable(stages.controls(me.experiment))
        return _visible(stages.move(me, body.to, body.revision, confirmed=body.confirmed))
    except (Blocked, StaleControls, Unreachable) as exc:
        if exc.controls is None:
            raise
        status = 422 if isinstance(exc, Unreachable) else 409
        refusal = {"error": type(exc).__name__, "controls": _visible(exc.controls)}
        return JSONResponse(jsonable_encoder(refusal), status_code=status, headers={"Cache-Control": "no-store"})
