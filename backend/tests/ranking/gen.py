"""Hypothesis generators for ranking inputs."""

from datetime import timedelta

from hypothesis import strategies as st

from chooser.ranking import AxisLog, Outcome, Served

from .factories import T0

PARTICIPANTS = ("ann", "bob", "cat")
_OUTCOMES: tuple[Outcome | None, ...] = ("a", "b", "skip", None)
outcomes = st.sampled_from(_OUTCOMES)


@st.composite
def axis_logs(draw: st.DrawFn, min_candidates: int = 2, max_candidates: int = 6, max_served: int = 30) -> AxisLog:
    n = draw(st.integers(min_candidates, max_candidates))
    candidates = tuple(f"c{i}" for i in range(n))
    count = draw(st.integers(0, max_served)) if n >= 2 else 0
    rows = []
    for i in range(count):
        a, b = draw(st.lists(st.sampled_from(candidates), min_size=2, max_size=2, unique=True))
        outcome = draw(outcomes)
        served_at = T0 + timedelta(seconds=10 * i)
        rows.append(
            Served(
                id=f"s{i}",
                participant=draw(st.sampled_from(PARTICIPANTS)),
                a=a,
                b=b,
                strategy="test",
                version="1",
                served_at=served_at,
                outcome=outcome,
                judged_at=None if outcome is None else served_at + timedelta(seconds=5),
            )
        )
    return AxisLog(candidates=candidates, served=tuple(rows))
