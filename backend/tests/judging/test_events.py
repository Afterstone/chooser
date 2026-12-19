import pytest
from sqlalchemy import Engine

from chooser.events import Event
from chooser.judging import AlreadyJudged, Judge, Judging, JudgingError, NotJudging, SetDone, UnknownComparison
from chooser.ranking import Outcome

from ..builder import EXP, arrange, move_stage
from .builder import judge_once, shown

type Events = list[tuple[str, Event]]


@pytest.fixture
def judging_started(engine: Engine, judging: Judging) -> Judging:
    arrange(engine)
    move_stage(engine, judging, "judging")
    return judging


def test_an_a_or_b_judgement_announces_new_confidence_and_participant_status(judging_started: Judging, events: Events) -> None:
    comparison = shown(judging_started.turn(EXP, "ann", "sad"))

    judging_started.turn(EXP, "ann", "sad", Judge(comparison.served, "a"))

    assert events == [(EXP, Event("confidence_updated", axis="sad")), (EXP, Event("participant_status", participant="ann"))]


def test_a_skip_announces_only_participant_status(judging_started: Judging, events: Events) -> None:
    comparison = shown(judging_started.turn(EXP, "ann", "sad"))

    judging_started.turn(EXP, "ann", "sad", Judge(comparison.served, "skip"))

    assert events == [(EXP, Event("participant_status", participant="ann"))]


def test_marking_done_announces_participant_status(judging_started: Judging, events: Events) -> None:
    judging_started.turn(EXP, "ann", "sad", SetDone(done=True))

    assert events == [(EXP, Event("participant_status", participant="ann"))]


def test_serving_a_comparison_announces_nothing(judging_started: Judging, events: Events) -> None:
    judging_started.turn(EXP, "ann", "sad")

    assert events == []


def test_repeating_a_judgement_or_done_mark_announces_nothing(judging_started: Judging, events: Events) -> None:
    judged = judge_once(judging_started, "ann", "sad", "a")
    judging_started.turn(EXP, "ann", "sad", SetDone(done=True))
    events.clear()

    judging_started.turn(EXP, "ann", "sad", Judge(judged.served, "a"))
    judging_started.turn(EXP, "ann", "sad", SetDone(done=True))

    assert events == []


@pytest.mark.parametrize(("outcome", "served", "error"), [("b", None, AlreadyJudged), ("a", "999", UnknownComparison)], ids=["already-judged", "unknown"])
def test_a_refused_judgement_announces_nothing(
    judging_started: Judging, events: Events, outcome: Outcome, served: str | None, error: type[JudgingError]
) -> None:
    judged = judge_once(judging_started, "ann", "sad", "a")
    events.clear()

    with pytest.raises(error):
        judging_started.turn(EXP, "ann", "sad", Judge(served or judged.served, outcome))

    assert events == []


def test_a_refused_done_mark_announces_nothing(engine: Engine, judging_started: Judging, events: Events) -> None:
    move_stage(engine, judging_started, "results")

    with pytest.raises(NotJudging):
        judging_started.turn(EXP, "ann", "sad", SetDone(done=True))

    assert events == []


def test_stage_changes_announce_nothing(engine: Engine, judging: Judging, events: Events) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    judge_once(judging, "ann", "sad", "a")
    events.clear()

    for stage in ("results", "judging", "clustering"):
        move_stage(engine, judging, stage)

    assert events == []
