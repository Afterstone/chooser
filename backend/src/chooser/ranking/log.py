import hashlib
import json
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

type CandidateId = str
type ParticipantId = str
type ServedId = str
type Outcome = Literal["a", "b", "skip"]


@dataclass(frozen=True)
class Served:
    """One served Comparison on one Axis, with its Judgement if one was given."""

    id: ServedId
    participant: ParticipantId
    a: CandidateId
    b: CandidateId
    strategy: str
    version: str
    served_at: datetime
    outcome: Outcome | None = None
    judged_at: datetime | None = None


@dataclass(frozen=True)
class AxisLog:
    """Everything stored for one Axis. Belongs to no strategy."""

    candidates: tuple[CandidateId, ...]
    served: tuple[Served, ...]

    def __post_init__(self) -> None:
        known = set(self.candidates)
        for s in self.served:
            if s.a not in known or s.b not in known:
                raise ValueError(f"Comparison {s.id} references a Candidate outside this Axis")
            if s.a == s.b:
                raise ValueError(f"Comparison {s.id} compares a Candidate with itself")
            if (s.outcome is None) != (s.judged_at is None):
                raise ValueError(f"Comparison {s.id} must have both an outcome and judged_at, or neither")

    def answered_count(self, p: ParticipantId) -> int:
        return sum(1 for s in self.served if s.participant == p and s.outcome in ("a", "b"))

    def skip_share(self) -> dict[CandidateId, float]:
        judged = dict.fromkeys(self.candidates, 0)
        skipped = dict.fromkeys(self.candidates, 0)
        for s in self.served:
            if s.outcome is None:
                continue
            for c in (s.a, s.b):
                judged[c] += 1
                if s.outcome == "skip":
                    skipped[c] += 1
        return {c: skipped[c] / judged[c] if judged[c] else 0.0 for c in self.candidates}

    def as_of(self, t: datetime) -> AxisLog:
        return AxisLog(
            candidates=self.candidates,
            served=tuple(s if s.judged_at is None or s.judged_at <= t else replace(s, outcome=None, judged_at=None) for s in self.served if s.served_at <= t),
        )

    def fingerprint(self) -> str:
        rows = [
            [s.id, s.participant, s.a, s.b, s.strategy, s.version, s.served_at.isoformat(), s.outcome, None if s.judged_at is None else s.judged_at.isoformat()]
            for s in self.served
        ]
        payload = json.dumps([list(self.candidates), rows], separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()

    def outstanding(self, now: datetime, ttl: timedelta) -> tuple[Served, ...]:
        return tuple(s for s in self.served if s.outcome is None and now - s.served_at < ttl)
