# Judging module

The interface of the module that runs the **Judging** Stage on top of the [ranking module](ranking.md), described in [SPEC.md § Judging](../../SPEC.md#5-judging). Terms follow [GLOSSARY.md](../../GLOSSARY.md).

The ranking module is pure. It leaves two jobs to its caller: the [ordering constraint](ranking.md#ordering-constraint), and fixing the Quota when Judging starts. Judging is that caller. It owns the stored Comparisons and Judgements, so neither job leaks any further.

The design combines four drafts. It takes the single `turn` call from the "minimal" and "common caller" drafts, `stage_changed` from the "minimal" draft, the `Publish` port from the "ports and adapters" draft, and keeps the dashboard and Results reads separate because different people may see them.

## Callers

1. **Judging request handlers:** for Participant P on Axis X, show P's Outstanding Comparison or a new one, record P's Judgement, and set or clear P's Done mark. Every response also carries P's Quota progress and the Confidence of every Axis, for the tabs.
2. **Facilitator dashboard:** each Participant's Quota progress and Done state, and each Axis's Confidence.
3. **Results:** each Candidate's score and skip share per Axis, for the 1D lists and Matrices.
4. **[Stage module](stage.md):** tells Judging when the Stage changes, inside the same transaction, and asks how many Judgements a Go back would delete, for its warning.
5. **Simulation harness:** drives the whole stack on real storage, with a stepped clock and a seeded random source.

## Interface

```python
ExperimentId = AxisId = str
Stage = Literal["setup", "brainstorm", "review", "clustering", "judging", "results"]

# chooser.events, shared with the Stage module
@dataclass(frozen=True)
class Event:
    """A notification only: it tells clients what to refetch."""
    type: Literal["stage_changed", "confidence_updated", "participant_status"]
    axis: AxisId | None = None
    participant: ParticipantId | None = None

Publish = Callable[[ExperimentId, Event], None]

@dataclass(frozen=True)
class Judge:
    served: ServedId
    outcome: Outcome                    # "a" | "b" | "skip"

@dataclass(frozen=True)
class SetDone:
    done: bool

@dataclass(frozen=True)
class CandidateView:
    id: CandidateId
    name: str                           # the Cluster's name, or the Item's text
    items: tuple[str, ...]              # a Cluster's Accepted Items; () for a single Item

@dataclass(frozen=True)
class Shown:
    served: ServedId
    a: CandidateView
    b: CandidateView

@dataclass(frozen=True)
class AxisStatus:
    """One Participant on one Axis."""
    axis: AxisId
    name: str
    answered: int                       # A/B Judgements; Skips excluded
    quota: int
    done: bool
    confidence: float

@dataclass(frozen=True)
class Turn:
    """Everything the Judging screen shows after one call."""
    axis: AxisId
    prompt: str
    comparison: Shown | None            # None only when the Axis has fewer than 2 Candidates
    tabs: tuple[AxisStatus, ...]        # every Axis, for this Participant

@dataclass(frozen=True)
class AxisSummary:
    axis: AxisId
    name: str
    quota: int
    confidence: float

@dataclass(frozen=True)
class AxisProgress:
    answered: int
    done: bool

@dataclass(frozen=True)
class ParticipantProgress:
    participant: ParticipantId
    name: str
    per_axis: Mapping[AxisId, AxisProgress]

@dataclass(frozen=True)
class Dashboard:
    axes: tuple[AxisSummary, ...]
    participants: tuple[ParticipantProgress, ...]   # contributing Participants only

@dataclass(frozen=True)
class CandidateResult:
    candidate: CandidateView
    score: Score
    skip_share: float
    faded: bool                         # skip_share > 0.5

@dataclass(frozen=True)
class AxisResult:
    axis: AxisId
    confidence: float
    ranked: tuple[CandidateResult, ...]  # by score mean, highest first

class Judging:
    def __init__(self, engine: Engine, strategies: Mapping[str, RankingStrategy], publish: Publish,
                 clock: Callable[[], datetime], rng: np.random.Generator,
                 default_strategy: str = "bayesian_bradley_terry"): ...

    def turn(self, experiment: ExperimentId, participant: ParticipantId, axis: AxisId,
             move: Judge | SetDone | None = None) -> Turn: ...
    def dashboard(self, experiment: ExperimentId) -> Dashboard: ...
    def results(self, experiment: ExperimentId) -> tuple[AxisResult, ...]: ...
    def stage_changed(self, session: Session, experiment: ExperimentId, before: Stage, after: Stage) -> None: ...
    def judgement_count(self, session: Session, experiment: ExperimentId) -> int: ...   # A, B and Skip, every Axis

class JudgingError(Exception): ...
class NotFound(JudgingError): ...           # unknown Experiment, Participant or Axis, or an Axis of another Experiment
class NotJudging(JudgingError): ...         # the Stage doesn't allow this call
class NotContributing(JudgingError): ...    # a Facilitator who opted out of contributing
class UnknownComparison(JudgingError): ...  # not served to this Participant on this Axis
class AlreadyJudged(JudgingError): ...      # a different outcome is already recorded
```

### Invariants

- **`turn` is one serialised step.** Each call runs in a single `BEGIN IMMEDIATE` transaction, which Judging issues itself on its own connection, whatever engine it is given. In order, it:
  1. checks that the Stage is Judging and that the Participant contributes;
  2. applies `move`, if there is one;
  3. builds the `AxisLog`;
  4. fits it;
  5. calls `next_comparison`;
  6. inserts the `Served` row, unless the `Pick` is a reuse.

  This satisfies the ranking module's ordering constraint, and no caller can break it. `dashboard` and `results` read inside a plain `BEGIN`, so they see one consistent snapshot without taking the write lock.
- **Reloads are safe.** `turn` with no `move` returns the Participant's Outstanding Comparison on that Axis if there is one, so reloading, rejoining and switching tabs show the same Comparison again. It writes only when it serves a new Comparison, so its route is a POST.
- **Judgements are final.**
  - Sending the same `Judge` again changes nothing and returns the next `Turn`, so retries and double-clicks are harmless.
  - Sending a different outcome for an answered Comparison raises `AlreadyJudged`. History is never rewritten, so `AxisLog.as_of` replays stay true.
  - A Comparison that wasn't served to this Participant on this Axis raises `UnknownComparison`. The error is the same whether the Comparison belongs to someone else or doesn't exist, so nothing is revealed about other Participants.
- **Done is only a flag.** It is stored per (Participant, Axis). It doesn't stop serving, and answering doesn't clear it. A Participant can set or clear it as often as they like during Judging. It is shown on `AxisStatus` and the dashboard.
- **Quota.** On Clustering → Judging, `stage_changed` fixes the Quota for each Axis as `max(strategy.suggested_quota(n_candidates, n_contributing), facilitator_minimum)` and stores it together with the strategy name. It never changes after that. Only contributing Participants are counted.
- **The Stage rules** that apply to Judging, from [SPEC.md § Going back](../../SPEC.md#going-back), all live in `stage_changed`:

  | `before` → `after` | Effect |
  |---|---|
  | Clustering → Judging | Fix the Quota and strategy for each Axis. |
  | Judging ↔ Results | Nothing. |
  | Judging or Results → Clustering or earlier | Delete every served Comparison, Judgement, Done mark, Quota and strategy for the Experiment. |
  | Any other change | Nothing. |

  Which moves delete is `chooser.db.clears_judging`, shared with the Stage module so both delete on exactly the same moves. `stage_changed` runs inside the caller's session and never commits. The Stage change and its effect on Judging commit together, or not at all.
- **Which calls work in which Stage:**
  - `turn` works only in Judging.
  - `dashboard` and `results` work in Judging and Results.
  - Otherwise they raise `NotJudging`. The Stage check is made in the same transaction as the work, so no Judgement can land after a Stage change has committed.
- **Events are published only after commit**, and never after a rollback:
  - An A or B Judgement publishes `confidence_updated(axis)` and `participant_status(participant)`.
  - A Skip publishes only `participant_status`, because Skips don't change scores.
  - `SetDone` publishes `participant_status`.
  - A move that changes nothing publishes nothing: repeating a Judgement, or setting Done to what it already is.
  - Serving a Comparison publishes nothing.
  - `stage_changed` publishes nothing, because the Stage module sends `stage_changed` itself.
- **Strategy.** Each Axis uses the strategy fixed when Judging started, looked up by its stored name in `strategies`. Each `Served` row records the strategy and version that chose it, as the ranking module requires.
- **No authorship.** `CandidateView` carries Item text only, never who wrote it ([ADR 0002](../adr/0002-authorship-is-never-revealed.md)).

### Error modes

| Error | When | HTTP |
|---|---|---|
| `NotFound` | Unknown Experiment, Participant or Axis, or an Axis of another Experiment | 404 |
| `NotJudging` | The Stage doesn't allow the call, or the Axis was never started (the Stage was set to Judging without `stage_changed`) | 409 |
| `NotContributing` | A Facilitator who opted out calls `turn` | 403 |
| `UnknownComparison` | `Judge.served` wasn't served to this Participant on this Axis | 404 |
| `AlreadyJudged` | A different outcome is already recorded | 409 |

`turn` also raises `ValueError` if `Judge.outcome` isn't `"a"`, `"b"` or `"skip"`. Judgements are final, so a bad value is refused before anything is stored. The request handlers should already have rejected it.

The mapping to HTTP lives in the request handlers, not in this module.

### Performance

The scale is the same as the ranking module's: n ≤ 50 Candidates, fewer than 10 Participants and a few thousand Judgements.

- **`turn`** holds the write lock for one fit and one pick of the current Axis, a few ms. Confidence for `tabs` is read after commit.
- **Caching.** Every `Fit` is cached in memory under `(strategy, version, log.fingerprint())`. Axes that haven't changed cost almost nothing in `tabs`, `dashboard` and `results`. A changed Axis costs about 10 ms for Confidence.
- **Lock scope.** `BEGIN IMMEDIATE` serialises every writer in the database, not only those on one Axis. This is invisible at v1 scale. A finer lock can replace it inside the module without changing the interface.
- **The random source** is not thread-safe, so it is used only while the write lock is held.

## Usage

```python
# Judging request handlers
@router.post("/e/{eid}/axes/{aid}/turn")
def show(eid, aid, me=Depends(participant)) -> Turn:
    return judging.turn(eid, me.id, aid)

@router.post("/e/{eid}/axes/{aid}/judgements")
def judge(eid, aid, body: JudgementIn, me=Depends(participant)) -> Turn:
    return judging.turn(eid, me.id, aid, Judge(body.served, body.outcome))   # the next Comparison comes straight back

@router.put("/e/{eid}/axes/{aid}/done")
def done(eid, aid, body: DoneIn, me=Depends(participant)) -> Turn:
    return judging.turn(eid, me.id, aid, SetDone(body.done))

# Facilitator dashboard
@router.get("/e/{eid}/dashboard")
def dashboard(eid, me=Depends(facilitator)) -> Dashboard:
    return judging.dashboard(eid)

# Results: ellipse radii come from sqrt(score.variance); faded is already decided
@router.get("/e/{eid}/results")
def results(eid, me=Depends(participant)) -> tuple[AxisResult, ...]:
    return judging.results(eid)

# Stage module: Judging is its hook, called inside the Stage module's transaction
stages = Stages(engine, hook=judging, publish=broadcaster.publish)

# Simulation harness: the whole stack on real SQLite, deterministic
events: list[Event] = []
clock = StepClock(T0, step=timedelta(seconds=3))
j = Judging(tmp_engine, REGISTRY, lambda _, e: events.append(e), clock, np.random.default_rng(seed))
for _ in range(rounds):
    for p in sim_participants:
        c = j.turn(eid, p.id, aid).comparison
        j.turn(eid, p.id, aid, Judge(c.served, p.answer(c.a.id, c.b.id)))
```

## Hidden behind the interface

- **The tables Judging owns:**
  - `served`: the ranking module's `Served` columns, plus `axis_id`.
  - `judging_axis`: (axis, strategy name, quota), written on Clustering → Judging.
  - `axis_done`: (participant, axis).
- **What it only reads:** the Experiment (Stage, Facilitator minimum Quota), Axis (name, Prompt), Candidate with its Cluster and Items, and Participant (name, whether they contribute). It never writes them.
- **Turning rows into an `AxisLog`** ordered by `served_at`, and a `Pick` into a row.
- **Transactions:** `BEGIN IMMEDIATE` for `turn`, and a plain `BEGIN` for reads, through `chooser.db.transaction`, shared with the Stage module. The engine only adds WAL mode and the busy timeout (`chooser.db.make_engine`).
- **Checks:** the Stage, ownership, contributing, and idempotency.
- **The Quota formula** and counting only contributing Participants.
- **Building each `CandidateView`,** listing only a Cluster's Accepted Items, so it shows what the Stage module made the Candidate from.
- **Results rules:** the 0.5 fade threshold, and ranking Candidates by mean.
- **The `Fit` cache,** and publishing events only after commit.

## Adapters

| Dependency | Category | Handling |
|---|---|---|
| SQLite via SQLModel | Local-substitutable | The real engine in production. A real SQLite file in a temporary directory in tests. There's no repository port. |
| `chooser.ranking` | In-process | Used directly. `RankingStrategy` is the ranking module's own seam and already has two adapters. |
| `Publish` | Port | The in-memory SSE broadcaster in production. In tests, a recorder that appends to a list, or a no-op in the harness. Postgres LISTEN/NOTIFY or Redis can replace it later without touching Judging. |
| Clock, random source | Injected values | `datetime.now(UTC)` and an unseeded `Generator` in production. A stepped clock and a seeded `Generator` in tests. |

## Testing

- Tests go through `turn`, `dashboard`, `results`, `stage_changed` and `judgement_count` only, on a real SQLite file. Table contents are never asserted on directly.
- Stages are moved only through the real Stage module, with `move_stage` and `advance_until` in `tests/builder.py`, so every Experiment is in a state the app can reach. `stage_changed` is called directly only to check that a rolled-back change deletes nothing.
- **Hypothesis** generates interleavings of moves by several Participants across several Axes, including repeated and changed Judgements, and checks that:
  - no Participant ever has two Outstanding Comparisons on one Axis: what `turn` shows is either the Comparison it showed last, or one never shown before;
  - `turn` without a move, repeated, returns the same Comparison;
  - `answered` equals the number of the Participant's A/B Judgements, so Skips never count;
  - `confidence` and `skip_share` stay in 0..1.
- **Concurrency:** two threads calling `turn` for different Participants at the same moment never both get the same new Comparison while the first step of the ranking module's fallback order still has choices. This holds on `make_engine` and on a plain SQLAlchemy engine alike.
- **By example:**
  - every error mode;
  - each row of the Stage table, including that Results → Judging keeps everything;
  - the Quota formula, and that it stays fixed;
  - Done set and cleared, and that serving continues while Done;
  - the exact events published for each move, and nothing published after a rollback.
- **Simulation:** the harness above runs a few dozen seeded runs through the whole stack. Statistical claims about strategies at thousands of runs stay in `chooser.ranking.simulation`, below this seam.

## Left out on purpose

| Left out | Why |
|---|---|
| Separate `next_comparison` and `judge` calls | Two round trips and two locks for one screen update, and one more way to get the order wrong. `turn` with a `Judge` move does both in one step. |
| `start` and `clear` called by the Stage module | The Stage module would have to know Judging's rows of the "Going back" table. `stage_changed` keeps them here. |
| One `overview` for both the dashboard and Results | Results is shown to every Participant, while per-Participant progress is a Facilitator view. Different audiences justify two entry points. |
| `log()`, `use_strategy`, `results(strategy=…)` | Replay and switching strategy mid-meeting have no v1 caller. Add them when one exists. |
| Done pausing serving | The spec serves Comparisons without limit, and Done is a status for the Facilitator, not a gate. |
| Changing an answered Judgement | It would rewrite the history that replay depends on. A misclick can be followed by more Judgements. |
| An in-memory log store | It wouldn't make the harness faster, because the fit dominates each step. It would also have to copy transactions, deletions and the Stage check, so tests would check a fake. |
| A lock per (Experiment, Axis) | `BEGIN IMMEDIATE` is simpler and enough at v1 scale. It can be replaced inside the module. |
| A port for the broadcaster's subscribe side | Judging only publishes. Subscribing belongs to the SSE handler. |
