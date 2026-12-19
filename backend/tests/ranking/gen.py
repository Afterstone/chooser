"""Hypothesis generators for ranking inputs."""

from hypothesis import strategies as st

from chooser.ranking import AxisLog, Outcome

from .factories import served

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
        rows.append(served(draw(st.sampled_from(PARTICIPANTS)), a, b, draw(outcomes), served_s=10 * i, judged_s=10 * i + 5, id=f"s{i}"))
    return AxisLog(candidates=candidates, served=tuple(rows))
