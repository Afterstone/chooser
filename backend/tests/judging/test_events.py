import pytest
from sqlalchemy import Engine

from chooser.judging import AlreadyJudged, Event, Judge, Judging, SetDone

from .builder import EXP, arrange, move_stage

type Events = list[tuple[str, Event]]


@pytest.fixture
def judging_started(engine: Engine, judging: Judging) -> Judging:
    arrange(engine)
    move_stage(engine, judging, "judging")
    return judging


def test_an_answer_announces_new_confidence_and_participant_status(judging_started: Judging, events: Events) -> None:
    served = judging_started.turn(EXP, "ann", "sad").comparison
    assert served is not None
    events.clear()

    judging_started.turn(EXP, "ann", "sad", Judge(served.served, "a"))

    assert events == [(EXP, Event("confidence_updated", axis="sad")), (EXP, Event("participant_status", participant="ann"))]


def test_a_skip_announces_only_participant_status(judging_started: Judging, events: Events) -> None:
    served = judging_started.turn(EXP, "ann", "sad").comparison
    assert served is not None
    events.clear()

    judging_started.turn(EXP, "ann", "sad", Judge(served.served, "skip"))

    assert events == [(EXP, Event("participant_status", participant="ann"))]


def test_marking_done_announces_participant_status(judging_started: Judging, events: Events) -> None:
    judging_started.turn(EXP, "ann", "sad", SetDone(done=True))

    assert events == [(EXP, Event("participant_status", participant="ann"))]


def test_serving_a_comparison_announces_nothing(judging_started: Judging, events: Events) -> None:
    judging_started.turn(EXP, "ann", "sad")

    assert events == []


def test_repeating_an_answer_announces_nothing(judging_started: Judging, events: Events) -> None:
    served = judging_started.turn(EXP, "ann", "sad").comparison
    assert served is not None
    judging_started.turn(EXP, "ann", "sad", Judge(served.served, "a"))
    events.clear()

    judging_started.turn(EXP, "ann", "sad", Judge(served.served, "a"))

    assert events == []


def test_a_refused_answer_announces_nothing(judging_started: Judging, events: Events) -> None:
    served = judging_started.turn(EXP, "ann", "sad").comparison
    assert served is not None
    judging_started.turn(EXP, "ann", "sad", Judge(served.served, "a"))
    events.clear()

    with pytest.raises(AlreadyJudged):
        judging_started.turn(EXP, "ann", "sad", Judge(served.served, "b"))

    assert events == []
