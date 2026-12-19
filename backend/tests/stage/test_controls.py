import pytest
from sqlalchemy import Engine

from chooser.db import Stage
from chooser.judging import Judging
from chooser.stage import Controls, Stages, Target

from ..builder import EXP, advance_until, arrange


@pytest.mark.parametrize(
    ("stage", "targets"),
    [
        ("setup", ("brainstorm", ())),
        ("brainstorm", ("review", ("setup",))),
        ("review", ("clustering", ("brainstorm", "setup"))),
        ("clustering", ("judging", ("review", "brainstorm", "setup"))),
        ("judging", ("results", ("clustering", "review", "brainstorm"))),
        ("results", (None, ("judging", "clustering", "review", "brainstorm"))),
    ],
)
def test_advance_is_the_next_stage_and_go_back_every_earlier_one_except_setup_once_judging_has_started(
    engine: Engine, judging: Judging, stages: Stages, stage: Stage, targets: tuple[Stage | None, tuple[Stage, ...]]
) -> None:
    arrange(engine, stage="setup")
    advance_until(engine, judging, stage)

    controls = stages.controls(EXP)

    assert (controls.stage, (controls.advance and controls.advance.to, tuple(t.to for t in controls.go_back))) == (stage, targets)


def test_clustering_offers_advance_to_judging_and_every_earlier_stage_nearest_first(engine: Engine, stages: Stages) -> None:
    arrange(engine)

    assert stages.controls(EXP) == Controls(
        stage="clustering",
        revision=0,
        advance=Target(to="judging", direction="advance", blockers=(), deletes_judgements=0),
        go_back=(
            Target(to="review", direction="go_back", blockers=(), deletes_judgements=0),
            Target(to="brainstorm", direction="go_back", blockers=(), deletes_judgements=0),
            Target(to="setup", direction="go_back", blockers=(), deletes_judgements=0),
        ),
    )
