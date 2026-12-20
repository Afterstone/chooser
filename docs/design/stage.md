# Stage module

The interface of the module that moves an **Experiment** between **Stages**, described in [SPEC.md § Stages](../../SPEC.md#stages) and [§ Going back](../../SPEC.md#going-back). Terms follow [GLOSSARY.md](../../GLOSSARY.md).

The Stage module owns two things: the Experiment's Stage, and the **Candidates**, which exist only in Judging and Results. Everything else it needs, it reads from the tables of the modules that own them. Judging is told about every move through its existing `stage_changed`, inside the same transaction.

The design combines four drafts. It takes one read and one write that share a single rule function from the "minimal" and "ports and adapters" drafts, the revision counter and the `Controls` returned on every response from the "common caller" draft, and the single hook from the "ports and adapters" draft. The "flexible" draft's hooks, in which each module supplies its own requirements and effects, were left out: no module other than Judging does anything when the Stage changes.

## Callers

1. **Facilitator Stage controls:** a button bar with one Advance button, either enabled or showing why it is blocked, and one Go back target for each earlier Stage that can be reached, with a warning where Judgements would be deleted. It reads the controls, the Facilitator clicks, and the response is the new controls.
2. **Every client, after an SSE `stage_changed`:** refetches the Experiment to choose its screen. The current Stage is read from the Experiment, not from this module.
3. **Judging:** told about every move through `stage_changed(session, experiment, before, after)`, and asked how many Judgements a Go back would delete.
4. **Tests and the simulation harness:** move Experiments through real Stages on real SQLite. `move_stage` and `advance_until` in `tests/builder.py` go through `Stages`, and `arrange` makes no Candidates.

## Interface

```python
ExperimentId = str
Stage = Literal["setup", "brainstorm", "review", "clustering", "judging", "results"]   # chooser.db.Stage

BlockReason = Literal[
    "no_axis",             # Setup → Brainstorm: have 0 Axes, need 1
    "no_contributor",      # Setup → Brainstorm: have 0 contributing Participants, need 1
    "not_joined",          # Setup → Brainstorm: have = added Participants who haven't joined, need 0
    "pending_items",       # Review → Clustering: have = Pending Items, need 0
    "too_few_accepted",    # Review → Clustering: have = Accepted Items, need 2
    "too_few_candidates",  # Clustering → Judging: have = the Candidates there would be, need 2
]

@dataclass(frozen=True)
class Blocker:
    reason: BlockReason
    have: int
    need: int

@dataclass(frozen=True)
class Target:
    """One button."""
    to: Stage
    direction: Literal["advance", "go_back"]
    blockers: tuple[Blocker, ...]       # always () for go_back; () for advance means it is allowed
    deletes_judgements: int             # how many Judgements the move deletes; above 0, warn and send confirmed=True

@dataclass(frozen=True)
class Controls:
    """Everything the Stage button bar shows."""
    stage: Stage
    revision: int                       # sent back with `move`; it goes up by one with every move
    advance: Target | None              # None in Results
    go_back: tuple[Target, ...]         # nearest Stage first; () in Setup

class StageHook(Protocol):
    """What the Stage module needs from Judging. Runs inside the Stage module's transaction and never commits."""
    def stage_changed(self, session: Session, experiment: ExperimentId, before: Stage, after: Stage) -> None: ...
    def judgement_count(self, session: Session, experiment: ExperimentId) -> int: ...

# chooser.events, shared with Judging
@dataclass(frozen=True)
class Event:
    """A notification only: it tells clients what to refetch."""
    type: Literal["stage_changed", "confidence_updated", "participant_status"]
    axis: AxisId | None = None
    participant: ParticipantId | None = None

Publish = Callable[[ExperimentId, Event], None]

class Stages:
    def __init__(self, engine: Engine, hook: StageHook, publish: Publish): ...

    def controls(self, experiment: ExperimentId) -> Controls: ...
    def move(self, actor: Me, to: Stage, revision: int, *, confirmed: bool = False) -> Controls: ...

class StageError(Exception):
    controls: Controls | None           # fresh controls, so the UI can render straight from the error body; None for NotFound
class NotFound(StageError): ...             # unknown Experiment
class Unreachable(StageError): ...          # `to` is neither the next Stage nor an earlier one that can be reached
class Blocked(StageError): ...              # an Advance with blockers; controls.advance.blockers says why
class ConfirmationRequired(StageError): ... # a Go back that deletes Judgements, sent without confirmed=True
class StaleControls(StageError): ...        # `revision` is out of date and the Experiment isn't already at `to`
```

One read and one write, and both return `Controls`. The frontend renders `Controls`, posts `{to, revision, confirmed}`, and renders whatever comes back, whether it is a success or a 409.

### Invariants

- **`controls` and `move` share one rule function.** Whatever `controls` shows as allowed, `move` accepts, unless something changed in between, in which case `move` sees the change under the write lock. The frontend repeats none of the rules.
- **Targets:**
  - Advance is exactly the next Stage. Results has none.
  - Go back is every earlier Stage, except that Setup is left out from Judging and Results.
  - A move **clears Judging** exactly when it goes from Judging or Results to Clustering or earlier. Results → Judging never deletes anything.
  - `deletes_judgements` is `hook.judgement_count` for a move that clears Judging, and 0 for every other move. It counts every Judgement: A, B and Skip.
- **Advance requirements:**
  - Setup → Brainstorm: at least one Axis, at least one contributing Participant, and every Participant has joined, Facilitators included. Removed Participants no longer exist, so they are not counted.
  - Review → Clustering: no Item is Pending, and at least two are Accepted.
  - Clustering → Judging: at least two Candidates.
  - Brainstorm → Review and Judging → Results have none. Advancing to Review with no Items is allowed, and is blocked at Review → Clustering.
- **`move` is one serialised step.** It runs in a single `BEGIN IMMEDIATE` transaction, which the module issues on its own connection, the same way Judging does. In order, it:
   1. reloads the Participant for `actor.participant` in `actor.experiment`, verifies membership and Facilitator status, then loads that Experiment;
  2. compares `revision` with the stored one. If they differ:
     - if the Stage is already `to`, it is a duplicate click, or two Facilitators clicking the same button: return `controls`, write nothing and publish nothing;
     - otherwise raise `StaleControls`;
  3. checks that `to` is a Target, or raises `Unreachable`;
  4. for an Advance, works out the blockers inside this transaction, and raises `Blocked` if there are any;
  5. for a Go back that clears Judging, raises `ConfirmationRequired` when `deletes_judgements > 0` and `confirmed` is not set;
  6. on Clustering → Judging, inserts the Candidates;
  7. sets `stage = to`, adds one to `revision`, and flushes;
  8. calls `hook.stage_changed(session, experiment, before, to)`;
  9. on a move that clears Judging, deletes the Candidates;
  10. commits, then publishes `Event("stage_changed")`.

  Any exception rolls the whole move back and publishes nothing.
- **What the hook sees.** On Clustering → Judging the Candidates already exist, so Judging can count them for the Quota. On Judging or Results → earlier they still exist, so Judging deletes its `served` rows before the Candidates they reference. The Stage column already holds `to`.
- **The revision, not the Stage, makes retries safe.** With a "Stage I saw" check, this can happen: Facilitator 1 goes back from Judging to Clustering, Facilitator 2 advances again, and Facilitator 1's delayed retry then deletes the new Judgements. The revision only ever goes up, so the retry raises `StaleControls`.
- **Confirmation needs a count above 0.** A Go back from Judging with no Judgements yet still clears the Quota, which is fixed again when Judging starts, so nothing the Facilitator would miss is lost. It moves without `confirmed`.
- **`confirmed` means all Judgements.** Judgements don't change the revision, so more may arrive between the warning and the click. They are deleted too: the warning is "all Judgements are deleted", and checking the count would only add a retry during the meeting.
- **Making Candidates:**
  - Each Cluster with two or more Accepted Items becomes one Candidate.
  - Every other Accepted Item becomes its own Candidate, including the only Accepted Item of a Cluster that has fewer than two. Clustering should already have dissolved such a Cluster; the Stage module doesn't rely on it.
  - Pending and Rejected Items never become Candidates.
  - A Candidate's id is its Cluster's id or its Item's id. Ids therefore stay the same over a Go back and a new Advance, but no caller may rely on it.
  - Positions follow Clusters by `(name, id)`, then single Items by `(created_at, id)`.
  - The same function gives the `too_few_candidates` count, so the blocker and the result always agree.
- **Candidates exist only in Judging and Results.** In earlier Stages Clustering can change Clusters freely, without foreign keys from Candidates.
- **`controls` is a snapshot read** inside a plain `BEGIN`, and writes nothing. It shows counts only, never names or who wrote what ([ADR 0002](../adr/0002-authorship-is-never-revealed.md)).
- **Who may move.** Only Facilitators. The handler passes Setup's `Me` to `move`. Recheck the current role under the write lock before even handling duplicate moves. A removal or demotion that commits first denies the move. The [HTTP release limit](./application.md) applies separately to exposed targets.
- **What other modules must do.** Every write that depends on the Stage, such as Item edits, decisions, Endorsements, Cluster edits, joins and Judgements, checks the Stage inside its own write transaction, as Judging's `turn` does. Otherwise a write can land just after a move commits, for example a Cluster drag after the Candidates were made.

### Error modes

| Error | When | HTTP |
|---|---|---|
| `setup.UnknownLink` | Actor removed or outside the Experiment | 401 |
| `setup.NotFacilitator` | Actor lacks the role under the write lock | 403 |
| `NotFound` | Unknown Experiment | 404 |
| `Unreachable` | `to` is the current Stage, a later Stage than the next one, Setup from Judging or Results, or not a Stage at all | 422 |
| `Blocked` | An Advance whose requirements aren't met | 409 |
| `ConfirmationRequired` | A Go back that deletes Judgements, without `confirmed=True` | 409 |
| `StaleControls` | Someone else moved the Stage since these controls were rendered | 409 |

Authorization failures and `NotFound` carry no controls. Other Stage refusals carry fresh `Controls`. Errors raised by the hook roll back the move and surface as 500. The request handlers map errors to HTTP.

### Performance

Each read is a handful of `COUNT` queries plus `judgement_count`, a few ms at v1 scale. `move` holds the write lock for the same, plus the Candidate inserts or deletes and the hook. `BEGIN IMMEDIATE` serialises every writer, Judging included, which is invisible at v1 scale.

## Usage

```python
# Wiring: one broadcaster for every module
broadcaster = SseBroadcaster()
judging = Judging(engine, REGISTRY, broadcaster.publish, clock, rng)
stages = Stages(engine, hook=judging, publish=broadcaster.publish)

# Facilitator Stage controls. The HTTP adapter filters release targets on reads,
# writes and errors; these examples show the underlying domain calls.
@router.get("/e/{eid}/stage")
def controls(eid, me=Depends(facilitator)) -> Controls:
    return stages.controls(eid)

@router.post("/e/{eid}/stage")
def move(eid, body: MoveIn, me=Depends(facilitator)) -> Controls:   # MoveIn: to, revision, confirmed=False
    return stages.move(me, body.to, body.revision, confirmed=body.confirmed)

@app.exception_handler(StageError)
def stage_error(request, e: StageError) -> JSONResponse:
    status = 404 if isinstance(e, NotFound) else 422 if isinstance(e, Unreachable) else 409
    return JSONResponse({"error": type(e).__name__, "controls": e.controls}, status_code=status)
```

```ts
// The frontend renders c.advance, disabled with c.advance.blockers as reasons, and one button per c.go_back
async function click(t: Target) {
  const confirmed = t.deletes_judgements > 0
  if (confirmed && !window.confirm(`This deletes ${t.deletes_judgements} Judgements.`)) return
  render(await post(`/e/${eid}/stage`, { to: t.to, revision: c.revision, confirmed }))   // 409 bodies carry controls too
}
```

```python
# Tests (tests/builder.py): `arrange` makes Accepted Items and Clusters, and no Candidate rows
def move_stage(engine, judging, actor: Me, to: Stage) -> Controls:
    stages = Stages(engine, judging, lambda _e, _ev: None)
    return stages.move(actor, to, stages.controls(actor.experiment).revision, confirmed=True)

# Atomicity, with a probe hook
class Exploding:
    def stage_changed(self, session, experiment, before, after): raise RuntimeError
    def judgement_count(self, session, experiment): return 0

with pytest.raises(RuntimeError):
    Stages(engine, Exploding(), lambda e, ev: events.append((e, ev))).move(actor, "judging", revision)
assert stages.controls(EXP).stage == "clustering" and events == []
```

## Hidden behind the interface

- **The Stage order**, which moves can be made, and when a move needs confirmation. Which moves clear Judging is `chooser.db.clears_judging`, shared with Judging's `stage_changed`, so the two never disagree.
- **The Advance requirements**, one private function over facts read in one snapshot: how "joined", "contributing", Pending and Accepted are read from the columns.
- **Making and deleting Candidates:** which Clusters qualify, single Accepted Items, positions and ids, and the order around the hook that the foreign keys need.
- **Transactions:** `BEGIN IMMEDIATE` for `move` and a plain `BEGIN` for `controls`, on the module's own connection. The helper is shared with Judging, moved into `chooser.db`.
- **The revision check** and duplicate-click handling.
- **Publishing only after commit**, and never after a rollback, a duplicate or an error.

## Adapters

| Dependency | Category | Handling |
|---|---|---|
| SQLite via SQLModel | Local-substitutable | The real engine in production. A real SQLite file in a temporary directory in tests. There's no repository port: an in-memory fake couldn't run Judging's hook, which needs a real `Session`, and would have to copy the transactions and foreign keys. |
| `StageHook` | Port | `Judging` in production. In tests, the real `Judging` where the foreign-key order matters, and a probe that records calls, checks which Candidates it can see, or raises. One hook, not a list: a list would make the order between listeners part of the interface, and no second module needs one. |
| `Publish` | Port | The in-memory SSE broadcaster in production, shared with Judging. A recorder or no-op in tests. |

No clock and no random source: the module stores no times and makes no random choices.

## Tables

| Table or column | Owner | What the Stage module does |
|---|---|---|
| `experiment.stage`, `experiment.stage_revision` (new) | **Stage** | The only writer. Every other module reads `stage` in its own transaction. |
| `candidate` | **Stage** | The only writer. Judging reads it. |
| `axis` | Setup | Counts them. |
| `participant`: `id`, `experiment_id`, `facilitator`, `contributing`, `joined_at` | Setup | Rechecks membership and role, counts Contributors and Participants yet to join. |
| `item`: `decision` (new: `pending` by default, `accepted`, `rejected`), `created_at` (new, required), `cluster_id` | Brainstorm, Review and Clustering | Reads `decision`, `created_at` and `cluster_id`. |
| `cluster` | Clustering | Reads names and members. |
| `served`, `judging_axis`, `axis_done` | Judging | Never touched. They are changed and counted only through the hook. |

Only the columns the Stage module reads are added now. `participant.ai_consent`, `participant.facilitator`, `item.author_id` and the `endorsement` table are planned, and arrive with the Setup and Review modules that write them.

The `chooser.db` docstring, which says the Stage module will own all the shared tables, is narrowed to this.

## Testing

- Tests go through `controls` and `move` only, on a real SQLite file. Table contents are never asserted on directly; Candidates are checked through Judging's `turn` and `results`.
- **Hypothesis** generates sequences of moves, some legal and some not, with stale and repeated revisions, over arranged Experiments, and checks that:
  - every legal `move` gives the Stage it named, and the revision goes up by exactly one;
  - a Target `controls` shows as allowed is accepted by an immediate `move`;
  - a repeated move with the old revision changes nothing and publishes nothing;
  - Candidates exist exactly when the Stage is Judging or Results.
- **By example:**
  - every Blocker, its `have` and `need`, and that a move with blockers is refused;
  - every error mode;
  - the delayed-retry case: going back, advancing again, and then the old Go back raising `StaleControls`;
  - `deletes_judgements` and confirmation, including a Go back from Judging with no Judgements moving without `confirmed`;
  - making Candidates: Clusters, single Items, a Cluster with one Accepted Item, Pending and Rejected Items left out, positions;
  - with the real `Judging`: the Quota sees the Candidates, and a Go back deletes everything without a foreign-key error;
  - with a probe hook: a hook that raises rolls back the Stage and the Candidates, and nothing is published.
- **Concurrency:** two threads making the same move with the same revision move once, call the hook once and publish once.
- Resolve an actor, then remove or demote them through Setup before `move`. Expect `UnknownLink` or `NotFacilitator` respectively, no controls, no hook call and no Stage event.

## Left out on purpose

| Left out | Why |
|---|---|
| Separate `advance` and `go_back` calls | `to` with the revision already says which it is, and both share the same steps. |
| A list of hooks, with requirements and effects supplied by each module | Review and Clustering do nothing when the Stage changes. Their rules fire when an Item is edited or Rejected. The core would only orchestrate, and the order between hooks would become part of the interface. |
| Checking "the Stage I saw" instead of a revision | A delayed retry of a Go back could delete Judgements twice. |
| Confirming each loss by name | There is one kind of loss, Judgements. Revisit when a second appears. |
| A `current()` read | The Stage is a column on the Experiment, which every client already reads. |
| A data payload on `stage_changed` | Events are notifications only. Clients refetch. |
| Counting Judgements in the Stage module | `served` is private to Judging. `judgement_count` keeps it there. |
