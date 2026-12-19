from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sqlalchemy import Engine

from chooser.judging import Judging

from .builder import EXP, StepClock, arrange, move_stage

TRIALS = 20


def test_two_participants_asking_at_the_same_moment_are_not_served_the_same_comparison(engine: Engine, judging: Judging, clock: StepClock) -> None:
    pairs = [(f"p{2 * i}", f"p{2 * i + 1}") for i in range(TRIALS)]
    arrange(engine, candidates=("w", "x", "y", "z"), participants=[p for pair in pairs for p in pair])
    move_stage(engine, judging, "judging")

    for pair in pairs:
        barrier = Barrier(len(pair))

        def ask(participant: str, barrier: Barrier = barrier) -> frozenset[str]:
            barrier.wait()
            shown = judging.turn(EXP, participant, "sad").comparison
            assert shown is not None
            return frozenset((shown.a.id, shown.b.id))

        with ThreadPoolExecutor(len(pair)) as pool:
            first, second = pool.map(ask, pair)
        assert first != second
        clock.advance(600)  # the earlier Comparisons are no longer avoided for others
