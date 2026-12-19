import numpy as np
import pytest
from sqlalchemy import Engine
from sqlmodel import Session

from chooser.db import Experiment, Participant, Stage
from chooser.judging import AlreadyJudged, Judge, Judging, NotContributing, NotFound, NotJudging, SetDone, UnknownComparison

from ..builder import EXP, arrange, move_stage
from .builder import PerHead, StepClock, judge_once, new_judging, shown


def test_a_participant_is_served_a_comparison_of_two_candidates_with_the_axis_prompt(engine: Engine, judging: Judging) -> None:
    arrange(engine, items=("x", "y", "z"), axes=(("sad", "Which made you more sad?"),))
    move_stage(engine, judging, "judging")

    turn = judging.turn(EXP, "ann", "sad")

    assert turn.prompt == "Which made you more sad?"
    comparison = shown(turn)
    assert comparison.a.name != comparison.b.name
    assert {comparison.a.name, comparison.b.name} <= {"x", "y", "z"}


def test_asking_again_without_judging_shows_the_same_comparison(engine: Engine, judging: Judging, clock: StepClock) -> None:
    arrange(engine, items=("w", "x", "y", "z"))
    move_stage(engine, judging, "judging")
    first = judging.turn(EXP, "ann", "sad")
    clock.advance(600)

    again = judging.turn(EXP, "ann", "sad")

    assert again.comparison == first.comparison


def test_a_judgement_is_followed_by_the_next_comparison_straight_away(engine: Engine, judging: Judging) -> None:
    arrange(engine, items=("w", "x", "y", "z"))
    move_stage(engine, judging, "judging")
    first = shown(judging.turn(EXP, "ann", "sad"))

    after = judging.turn(EXP, "ann", "sad", Judge(first.served, "a"))

    assert shown(after).served != first.served


def test_tabs_show_answered_judgements_against_the_quota_on_every_axis(engine: Engine, judging: Judging) -> None:
    arrange(engine, items=("w", "x", "y", "z"), axes=(("sad", "Sadder?"), ("mad", "Madder?")))
    move_stage(engine, judging, "judging")
    first = shown(judging.turn(EXP, "ann", "sad"))

    after = judging.turn(EXP, "ann", "sad", Judge(first.served, "a"))

    assert [(t.axis, t.answered, t.quota) for t in after.tabs] == [("sad", 1, 3), ("mad", 0, 3)]


def test_the_facilitator_minimum_wins_when_it_is_above_the_suggested_quota(engine: Engine, judging: Judging) -> None:
    arrange(engine, items=("w", "x", "y", "z"), minimum_quota=5)
    move_stage(engine, judging, "judging")

    turn = judging.turn(EXP, "ann", "sad")

    assert [t.quota for t in turn.tabs] == [5]


def test_only_contributing_participants_count_towards_the_suggested_quota(engine: Engine, clock: StepClock) -> None:
    judging = new_judging(engine, clock, np.random.default_rng(0), default_strategy=PerHead.name)
    arrange(engine, participants=("ann", "bob"), not_contributing=("fay",))
    move_stage(engine, judging, "judging")

    turn = judging.turn(EXP, "ann", "sad")

    assert [t.quota for t in turn.tabs] == [20]


def test_the_quota_stays_fixed_once_judging_has_started(engine: Engine, clock: StepClock) -> None:
    judging = new_judging(engine, clock, np.random.default_rng(0), default_strategy=PerHead.name)
    arrange(engine, participants=("ann", "bob"))
    move_stage(engine, judging, "judging")
    with Session(engine) as s:
        s.add(Participant(id="cat", experiment_id=EXP, name="Cat", token="cat-token"))  # nosec B106 - a test token, written directly because Setup refuses this after Setup
        s.commit()
    move_stage(engine, judging, "results")
    move_stage(engine, judging, "judging")

    turn = judging.turn(EXP, "ann", "sad")

    assert [t.quota for t in turn.tabs] == [20]


def test_a_skip_does_not_count_towards_the_quota(engine: Engine, judging: Judging) -> None:
    arrange(engine, items=("w", "x", "y", "z"))
    move_stage(engine, judging, "judging")
    first = shown(judging.turn(EXP, "ann", "sad"))

    after = judging.turn(EXP, "ann", "sad", Judge(first.served, "skip"))

    assert [t.answered for t in after.tabs] == [0]


def test_a_different_outcome_for_a_judged_comparison_is_refused(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    judged = judge_once(judging, "ann", "sad", "a")

    with pytest.raises(AlreadyJudged):
        judging.turn(EXP, "ann", "sad", Judge(judged.served, "b"))


def test_an_outcome_that_is_not_a_b_or_skip_is_refused(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    comparison = shown(judging.turn(EXP, "ann", "sad"))

    with pytest.raises(ValueError, match="Judgement"):
        judging.turn(EXP, "ann", "sad", Judge(comparison.served, "tie"))  # ty: ignore[invalid-argument-type] - deliberately invalid


@pytest.mark.parametrize(
    ("served_to", "served_on", "judged_id"),
    [("bob", "sad", None), ("ann", "mad", None), ("ann", "sad", "999"), ("ann", "sad", "not-an-id")],
    ids=["someone-else's", "another-axis", "unknown", "malformed"],
)
def test_only_a_comparison_served_to_this_participant_on_this_axis_can_be_judged(
    engine: Engine, judging: Judging, served_to: str, served_on: str, judged_id: str | None
) -> None:
    arrange(engine, axes=(("sad", "Sadder?"), ("mad", "Madder?")))
    move_stage(engine, judging, "judging")
    served = shown(judging.turn(EXP, served_to, served_on)).served

    with pytest.raises(UnknownComparison):
        judging.turn(EXP, "ann", "sad", Judge(judged_id or served, "a"))


@pytest.mark.parametrize("stages", [(), ("judging", "results")], ids=["clustering", "results"])
def test_nothing_is_served_outside_judging(engine: Engine, judging: Judging, stages: tuple[Stage, ...]) -> None:
    arrange(engine)
    for stage in stages:
        move_stage(engine, judging, stage)

    with pytest.raises(NotJudging):
        judging.turn(EXP, "ann", "sad")


def test_nothing_is_served_when_judging_was_never_started(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    with Session(engine) as s:
        s.get_one(Experiment, EXP).stage = "judging"  # without telling Judging
        s.commit()

    with pytest.raises(NotJudging):
        judging.turn(EXP, "ann", "sad")


@pytest.mark.parametrize(
    ("experiment", "participant", "axis"),
    [("nope", "ann", "sad"), (EXP, "zed", "sad"), (EXP, "ann", "nope"), (EXP, "dan", "sad"), (EXP, "ann", "mad")],
    ids=["unknown-experiment", "unknown-participant", "unknown-axis", "participant-of-another-experiment", "axis-of-another-experiment"],
)
def test_turn_refuses_what_is_not_part_of_the_experiment(engine: Engine, judging: Judging, experiment: str, participant: str, axis: str) -> None:
    arrange(engine)
    arrange(engine, experiment="other", items=("p", "q"), axes=(("mad", "Madder?"),), participants=("dan",))
    move_stage(engine, judging, "judging")

    with pytest.raises(NotFound):
        judging.turn(experiment, participant, axis)


def test_a_facilitator_who_opted_out_of_contributing_is_not_served(engine: Engine, judging: Judging) -> None:
    arrange(engine, participants=("ann",), not_contributing=("fay",))
    move_stage(engine, judging, "judging")

    with pytest.raises(NotContributing):
        judging.turn(EXP, "fay", "sad")


def test_marking_done_shows_in_the_tabs_and_comparisons_are_still_served(engine: Engine, judging: Judging) -> None:
    arrange(engine, axes=(("sad", "Sadder?"), ("mad", "Madder?")))
    move_stage(engine, judging, "judging")

    turn = judging.turn(EXP, "ann", "sad", SetDone(done=True))

    assert [(t.axis, t.done) for t in turn.tabs] == [("sad", True), ("mad", False)]
    assert turn.comparison is not None


def test_done_can_be_cleared(engine: Engine, judging: Judging) -> None:
    arrange(engine)
    move_stage(engine, judging, "judging")
    judging.turn(EXP, "ann", "sad", SetDone(done=True))

    turn = judging.turn(EXP, "ann", "sad", SetDone(done=False))

    assert [t.done for t in turn.tabs] == [False]


def test_a_cluster_is_shown_with_its_items_and_a_single_item_alone(engine: Engine, judging: Judging) -> None:
    arrange(engine, items=("coffee",), clusters={"Meetings": ("standups", "retros")})
    move_stage(engine, judging, "judging")

    comparison = shown(judging.turn(EXP, "ann", "sad"))

    assert {(v.name, v.items) for v in (comparison.a, comparison.b)} == {("coffee", ()), ("Meetings", ("standups", "retros"))}


def test_a_cluster_is_shown_with_only_its_accepted_items(engine: Engine, judging: Judging) -> None:
    arrange(engine, items=("coffee",), clusters={"Meetings": ("standups", "retros", "demos", "1:1s")}, decisions={"demos": "rejected", "1:1s": "pending"})
    move_stage(engine, judging, "judging")

    comparison = shown(judging.turn(EXP, "ann", "sad"))

    assert {(v.name, v.items) for v in (comparison.a, comparison.b)} == {("coffee", ()), ("Meetings", ("standups", "retros"))}
