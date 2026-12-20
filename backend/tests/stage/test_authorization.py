import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.setup import NotFacilitator, RemoveParticipant, SetRole, Setup, SetupError, UnknownLink
from chooser.stage import Stages

from ..builder import EXP, T0, arrange
from .probes import Recording


@pytest.mark.parametrize(("change", "error"), [(SetRole("fay", facilitator=False), NotFacilitator), (RemoveParticipant("fay"), UnknownLink)])
def test_demoted_or_removed_facilitator_cannot_advance(
    engine: Engine, events: list[tuple[str, Event]], change: SetRole | RemoveParticipant, error: type[SetupError]
) -> None:
    people = arrange(engine, stage="setup", items=(), not_contributing=("fay",))
    setup = Setup(engine, lambda _e, _ev: None, lambda: T0, ai_provider=None)
    hook = Recording()
    stages = Stages(engine, hook, lambda e, ev: events.append((e, ev)))
    before = stages.controls(EXP)
    setup.change(people["ann"], change)

    with pytest.raises(error) as refused:
        stages.move(people["fay"], "brainstorm", before.revision)

    assert refused.value.view is None
    assert stages.controls(EXP) == before
    assert hook.calls == []
    assert events == []
