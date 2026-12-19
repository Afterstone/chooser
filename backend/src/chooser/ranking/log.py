import hashlib
import json
from collections.abc import Mapping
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

    @property
    def candidates(self) -> frozenset[CandidateId]:
        """The two Candidates, regardless of which was shown as a."""
        return frozenset((self.a, self.b))

    @property
    def answered(self) -> bool:
        """Judged A or B. A Skip is not an answer."""
        return self.outcome in ("a", "b")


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
        for earlier, later in zip(self.served, self.served[1:], strict=False):
            if later.served_at < earlier.served_at:
                raise ValueError(f"Comparison {later.id} is served before {earlier.id} but comes after it")

    def answered_count(self, p: ParticipantId) -> int:
        return sum(1 for s in self.put_to(p) if s.answered)

    def skip_share(self) -> Mapping[CandidateId, float]:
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

    def outstanding_for(self, p: ParticipantId) -> Served | None:
        return next((s for s in reversed(self.put_to(p)) if s.outcome is None), None)

    def put_to(self, p: ParticipantId) -> tuple[Served, ...]:
        return tuple(s for s in self.served if s.participant == p)

    def skipped_by(self, p: ParticipantId) -> tuple[Served, ...]:
        return tuple(s for s in self.put_to(p) if s.outcome == "skip")

    def judged_by_others(self, p: ParticipantId) -> tuple[Served, ...]:
        return tuple(s for s in self.served if s.participant != p and s.answered)
