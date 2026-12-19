from datetime import UTC, datetime, timedelta
from itertools import count

from chooser.ranking import Outcome, Served

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

_ids = count()


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def served(  # noqa: PLR0913 - test-data builder; everything after outcome is an optional keyword
    participant: str,
    a: str,
    b: str,
    outcome: Outcome | None,
    *,
    served_s: float = 0,
    judged_s: float | None = None,
    strategy: str = "test",
    version: str = "1",
    id: str | None = None,
) -> Served:
    served_at = at(served_s)
    judged_at = None if outcome is None else at(served_s + 1 if judged_s is None else judged_s)
    return Served(
        id=f"s{next(_ids)}" if id is None else id,
        participant=participant,
        a=a,
        b=b,
        strategy=strategy,
        version=version,
        served_at=served_at,
        outcome=outcome,
        judged_at=judged_at,
    )
