from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from chooser.events import Event
from chooser.setup import Config, Configure, ExperimentView, LastFacilitator, Me, RemoveParticipant, Setup, SetupError, StaleConfig

from .builder import MAD, SAD, add


def at_once(*changes: Callable[[], ExperimentView]) -> list[ExperimentView | SetupError]:
    start = Barrier(len(changes))

    def run(change: Callable[[], ExperimentView]) -> ExperimentView | SetupError:
        start.wait()
        try:
            return change()
        except SetupError as e:
            return e

    with ThreadPoolExecutor(len(changes)) as pool:
        return list(pool.map(run, changes))


@pytest.mark.parametrize("run", range(5))
def test_two_facilitators_saving_different_configs_from_the_same_revision_save_one(setup: Setup, ann: Me, events: list[tuple[str, Event]], run: int) -> None:
    cat = add(setup, ann, "Cat", as_facilitator=True)
    events.clear()

    results = at_once(lambda: setup.change(ann, Configure(Config((SAD,)), revision=0)), lambda: setup.change(cat, Configure(Config((MAD,)), revision=0)))

    saved = [r for r in results if isinstance(r, ExperimentView)]
    assert len(saved) == 1
    assert [type(r) for r in results if not isinstance(r, ExperimentView)] == [StaleConfig]
    assert setup.view(ann).config == saved[0].config
    assert events == [("exp", Event("setup_changed"))]


@pytest.mark.parametrize("run", range(5))
def test_the_last_two_facilitators_removing_themselves_at_once_leave_one(setup: Setup, ann: Me, run: int) -> None:
    cat = add(setup, ann, "Cat", as_facilitator=True)

    results = at_once(lambda: setup.change(ann, RemoveParticipant("ann")), lambda: setup.change(cat, RemoveParticipant("cat")))

    assert sorted(type(r).__name__ for r in results) == ["LastFacilitator", "UnknownLink"]  # whoever removed themself lost their link
    (refused,) = (r for r in results if isinstance(r, LastFacilitator))
    assert refused.view is not None
    assert len(setup.experiments()[0].facilitators) == 1 == len(refused.view.people)
