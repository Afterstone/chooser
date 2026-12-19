# Items module

The interface of the module that owns the **Items** and their **Endorsements**, described in [SPEC.md § 2. Brainstorm](../../SPEC.md#2-brainstorm) and [§ 3. Review](../../SPEC.md#3-review). Terms follow [GLOSSARY.md](../../GLOSSARY.md).

Items owns writing, editing and deleting Items, Endorsements, and the **Facilitator**'s **Accepted** or **Rejected** decision. Authorship enters the module through `item.author_id` and never leaves it, except as `mine` to the author ([ADR 0002](../adr/0002-authorship-is-never-revealed.md)). Stage and, later, Clustering keep reading `item.decision`, `item.cluster_id` and `item.created_at` directly, as they do today.

The design combines four drafts:

- From the "minimal" draft: one `Decide` over the Items the Facilitator saw, which serves a single Accept, a single Reject and "accept all Pending" with one staleness rule; and a revision that only text changes move.
- From the "common caller" draft: the `can_*` flags and decision counts in the view, ordering Review by text, and a repeated Write being a no-op.
- From the "ports and adapters" draft: Cluster membership is left to Clustering, because Rejection already shrinks Clusters without touching `cluster_id`.
- From the "flexible" draft, nothing was taken. Its `ItemsListener` port had no production adapter and would have handled only one of the two ways a Cluster shrinks. Its authorship-free `item_records` read has no caller yet, and arrives with Clustering or Export if they need it.

## Callers

Most frequent first:

1. **The Brainstorm screen:** my own Items and the total count. Write, Edit, Delete. It refetches on `item_updated`.
2. **The Review screen:** every Item with its decision, the Endorsement counts, my own Endorsement and `mine`. Endorse, Edit. It refetches on `item_updated`.
3. **The Facilitator's Review controls**, on the same screen and view: Accept, Reject, undo, and "accept all Pending". The Stage controls also refetch on `item_updated`, because the `pending_items` and `too_few_accepted` blockers count decisions.
4. **Stage, and later Clustering:** they read the `item` columns in their own transactions. This module gives them no API.
5. **Tests:** `arrange` in `tests/builder.py` writes and decides Items through the real module.

## Interface

```python
ItemId = str
Decision = Literal["pending", "accepted", "rejected"]   # chooser.db.Decision
MAX_TEXT = 500                                           # characters, after normalising

@dataclass(frozen=True)
class Seen:
    """An Item as the caller last saw it. Every change to an existing Item, except Delete, sends one back."""
    id: ItemId
    revision: int                      # goes up by one each time the text changes, and on nothing else

@dataclass(frozen=True)
class Tally:
    yes: int                           # ✅
    no: int                            # ❌
    mine: bool | None                  # the caller's own Endorsement; None if they gave none. Never anyone else's

@dataclass(frozen=True)
class ItemView:
    id: ItemId
    text: str
    revision: int
    decision: Decision
    mine: bool                         # True only for the author. False for everyone when the author was removed
    can_edit: bool
    can_delete: bool
    endorsements: Tally | None         # None in Setup and Brainstorm
    @property
    def seen(self) -> Seen: return Seen(self.id, self.revision)

@dataclass(frozen=True)
class ItemsView:
    """Everything the Brainstorm and Review screens show, for this caller, in any Stage."""
    stage: Stage
    items: tuple[ItemView, ...]        # Setup and Brainstorm: only mine, oldest first. Review and later: all, by text
    total: int                         # every Item in the Experiment: the only number Brainstorm shows about others
    pending: int                       # Review and later; 0 before
    accepted: int
    rejected: int
    can_write: bool                    # Brainstorm, and the caller contributes
    can_endorse: bool                  # Review, and the caller contributes
    can_decide: bool                   # Review, and the caller is a Facilitator

# Writes, all through `change`
@dataclass(frozen=True)
class Write:   text: str
@dataclass(frozen=True)
class Edit:    item: Seen; text: str
@dataclass(frozen=True)
class Delete:  item: ItemId
@dataclass(frozen=True)
class Endorse: item: Seen; value: bool | None                 # True ✅, False ❌, None withdraws
@dataclass(frozen=True)
class Decide:  items: tuple[Seen, ...]; decision: Decision    # one Item, or "accept all Pending"; "pending" undoes
Change = Write | Edit | Delete | Endorse | Decide

def accept_all_pending(view: ItemsView) -> Decide:            # the button: exactly the Pending Items on screen
    return Decide(tuple(i.seen for i in view.items if i.decision == "pending"), "accepted")

class Items:
    def __init__(self, engine: Engine, publish: Publish, clock: Callable[[], datetime], *,
                 new_id: Callable[[str], str] = lambda _hint: uuid4().hex): ...

    def view(self, me: Me) -> ItemsView: ...
    def change(self, me: Me, change: Change) -> ItemsView: ...

class ItemsError(Exception):
    view: ItemsView                    # fresh, so the screen renders straight from the error body
class NotFound(ItemsError): ...        # an unknown Item, another Experiment's, or one the caller can't see in this Stage; for Delete, only another Experiment's
class NotAllowed(ItemsError): ...      # the caller's role or authorship doesn't allow it
class WrongStage(ItemsError): ...      # the change isn't allowed in the current Stage
class StaleItem(ItemsError): ...       # an Item's revision has moved past the one sent
class Invalid(ItemsError):
    problems: tuple[str, ...]          # "text: empty", "text: longer than 500"
# A caller who was removed gets chooser.setup.UnknownLink, the same 401 every module uses.
```

The module has two calls and one helper. `change` returns the same `ItemsView` as `view`, so the screen renders whatever comes back, whether it is a success or a 4xx. `Seen` is the one new idea a caller has to learn: send back the `seen` of whatever was clicked.

### Who may do what, and when

| Change | Stage | Who | Effect |
|---|---|---|---|
| `Write` | Brainstorm | Contributors | A new Pending Item, unclustered, at revision 0, with `author_id` = the caller |
| `Edit` | Brainstorm, Review | The author, or any Facilitator. An Item whose author was removed: Facilitators only | New text, revision + 1, Pending, its Endorsements deleted, `cluster_id = NULL` |
| `Delete` | Brainstorm | The author | The row is deleted, and its Endorsements go with it by cascade |
| `Endorse` | Review | Contributors, on any Item, their own and Rejected ones included | Inserts, replaces or deletes the caller's Endorsement |
| `Decide` | Review | Facilitators, whether or not they contribute | Sets the decision on every Item listed |

The `can_*` flags are computed by the same function that `change` checks, so a button the view enables is never refused for role or Stage. It can still be refused as stale.

### Invariants

- **`change` is one serialised step.** It runs in a single `BEGIN IMMEDIATE` through `chooser.db.transaction`. In order, it:
  1. reloads the actor, or raises `UnknownLink`. The role comes from this row, not from `Me`;
  2. checks the Stage for the kind of change, or raises `WrongStage`;
  3. loads the target Items, or raises `NotFound`;
  4. checks the role and authorship, or raises `NotAllowed`;
  5. validates, or raises `Invalid`;
  6. finds whether the change changes nothing;
  7. compares revisions, or raises `StaleItem`;
  8. applies the change;
  9. builds the view;
  10. commits, then publishes, unless nothing changed.

  Every refusal is raised before anything is written, and carries a view built in the same transaction. Any exception rolls everything back and publishes nothing.
- **Visibility comes before authorship.** In Setup and Brainstorm, another person's Item, or one whose author was removed, is treated exactly like an Item that doesn't exist: an `Edit` raises `NotFound`, and a `Delete` is a no-op, as for an Item already gone. A response therefore never confirms that a hidden Item exists. A Facilitator can't edit an author-less Item until Review.
- **`view` works in every Stage.** From Review onwards it shows every Item. After Review every `can_*` is false, and the Clustering screen can still use the view read-only.
- **"What you saw" is the concurrency rule.** `Edit`, `Endorse` and `Decide` carry a `Seen`. If a stored revision differs, the change raises `StaleItem` with the fresh view, which shows the new text. So:
  - a Facilitator never Accepts or Rejects text they haven't seen;
  - no one endorses text they haven't seen. An Endorsement given to the old text would have been deleted by the edit anyway;
  - two editors never overwrite each other blindly.

  Only text changes move the revision. Endorsements and decisions don't, so other people's ✅ never make a Facilitator's click stale. Two Facilitators deciding the same Item differently get last write wins, as Cluster edits do. Ids are random, so a deleted Item's revision can't be reused by a new one.
- **`Decide` is all or nothing.**
  - Every listed id must be an Item of this Experiment, or it raises `NotFound`.
  - If any listed Item is stale, nothing is decided, and `StaleItem` brings the fresh view. The Facilitator reads the edited Item and clicks again. Single and bulk decisions follow the same rule.
  - "Accept all Pending" sends exactly the Pending Items on screen, through `accept_all_pending`. No Pending Item can appear unseen during Review, because Items are written only in Brainstorm.
  - An id given twice counts once.
- **No-ops** return the view, and write and publish nothing:
  - an `Edit` whose normalised text equals the stored text, even with a stale revision: a double click;
  - a `Write` whose text equals, ignoring case, one of the caller's own Items: a double click or a retry, with no idempotency key;
  - an `Endorse` with the value already stored, or a withdrawal with none stored;
  - a `Decide` with no Items, or where every Item already has the decision, even with stale revisions;
  - a `Delete` of an Item that is already gone, or that the caller can't see, which in Brainstorm looks the same. A `Delete` of another Experiment's Item still raises `NotFound`.
- **Validation:** text has `\r\n` turned into `\n`, is trimmed, must be 1 to `MAX_TEXT` characters, and is stored that way. Line breaks inside the text are kept.
- **Authorship never leaves the module** ([ADR 0002](../adr/0002-authorship-is-never-revealed.md)):
  - `author_id` is read only to compute `mine`, `can_edit`, `can_delete`, visibility, and the authorship checks.
  - No view, event or error has an author field, a per-person count or `created_at`.
  - A Contributor sees the same flags on an Item whose author was removed as on anyone else's, so nothing reveals that a removed Participant wrote something.
  - Review and later Stages order Items by `(text.casefold(), id)`. Creation order would group Items by author, because people write in bursts. Ordering by text also puts duplicates next to each other, ready for Clustering. Brainstorm lists the caller's own Items by `(created_at, id)`, which reveals nothing.
- **Endorsements are counts, plus the caller's own.** Nobody, Facilitators included, sees who endorsed what. Endorsements store no timestamp.
- **Clusters belong to Clustering.**
  - Items only ever sets `cluster_id` to NULL, on an Edit that changes the text, so edited Items come back unclustered.
  - It never reads, writes or deletes `cluster` rows, and never dissolves a Cluster that drops below two Items. A Rejection or a Delete also shrinks a Cluster, so Clustering has to treat a Cluster's members as its Accepted Items with that `cluster_id` anyway. Stage's Candidate rule already does.
  - A Rejected Item keeps its `cluster_id`, so Accepting it again restores it to its Cluster.
- **Going back keeps everything.** The module has no Stage hook. Decisions, Endorsements and `cluster_id` on unchanged Items survive every move. Only an Edit resets them. After a Go back to Brainstorm, an author sees their own Items' decisions but not their Endorsements.
- **Authors who are removed:** Setup deletes their row. Their Items stay with `author_id = NULL`, and their Endorsements go by cascade. Setup's `remote_ai_blocked` check reads `item.author_id`, which this module writes.
- **Events**, published only after commit. `item_updated` is a new type in `chooser.events.Event`, published with no Item and no Participant:

  | Change | Event |
  |---|---|
  | `Write`, `Delete` | `item_updated`: the public total changed. Its timing is accepted, because the total is public anyway |
  | `Edit` in Brainstorm | Nothing: no one else sees anything that changed, and an event would only announce that someone is active |
  | `Edit`, `Endorse`, `Decide` in Review | `item_updated` |
  | A no-op or an error | Nothing |

  An Item id is never sent: an id seen during Brainstorm could later be matched to its Item in Review. People in the room can still match an Endorsement to the moment the counts change. That is inherent to live counts and is accepted.

### Error modes

| Error | When | HTTP |
|---|---|---|
| `UnknownLink` (Setup's) | The actor is gone when reloaded | 401 |
| `NotAllowed` | `Write` or `Endorse` from someone who doesn't contribute; `Decide` from someone who isn't a Facilitator; `Edit` by someone who is neither the author nor a Facilitator. `Delete` never raises it: in Brainstorm, the only Items a caller can see are their own | 403 |
| `NotFound` | An unknown Item, another Experiment's, or one the caller can't see in this Stage. For `Delete`, only another Experiment's | 404 |
| `WrongStage` | A change outside the Stages in the table above, such as `Write` or `Delete` in Review | 409 |
| `StaleItem` | A `Seen` revision is out of date | 409 |
| `Invalid` | Text is empty or too long, with `problems` | 422 |

Every error except `UnknownLink` carries `view`. The mapping to HTTP lives in the request handlers, not in this module.

### Performance

`view` is three queries: the Items, the Endorsement counts (`GROUP BY item_id`), and the caller's own Endorsements. That is about 1 ms for 200 Items and 20 Participants. `change` holds the write lock for a handful of rows, or for one `UPDATE … WHERE id IN (…)` for "accept all Pending".

## Usage

```python
# Wiring
items = Items(engine, broadcaster.publish, lambda: datetime.now(UTC))

@router.get("/e/{eid}/items")
def view(me: Me = Depends(participant)) -> ItemsView:
    return items.view(me)

@router.post("/e/{eid}/items")
def write(body: TextIn, me: Me = Depends(participant)) -> ItemsView:
    return items.change(me, Write(body.text))

@router.put("/e/{eid}/items/{iid}")
def edit(iid: str, body: EditIn, me: Me = Depends(participant)) -> ItemsView:          # EditIn: text, revision
    return items.change(me, Edit(Seen(iid, body.revision), body.text))

@router.delete("/e/{eid}/items/{iid}")
def delete(iid: str, me: Me = Depends(participant)) -> ItemsView:
    return items.change(me, Delete(iid))

@router.put("/e/{eid}/items/{iid}/endorsement")
def endorse(iid: str, body: EndorseIn, me: Me = Depends(participant)) -> ItemsView:   # EndorseIn: value, revision
    return items.change(me, Endorse(Seen(iid, body.revision), body.value))

@router.post("/e/{eid}/decisions")          # Accept, Reject, undo and "accept all Pending"; the role is checked under the lock
def decide(body: DecideIn, me: Me = Depends(participant)) -> ItemsView:
    return items.change(me, Decide(tuple(Seen(s.id, s.revision) for s in body.items), body.decision))

@app.exception_handler(ItemsError)
def items_error(request, e: ItemsError) -> JSONResponse:
    status = {NotAllowed: 403, NotFound: 404, Invalid: 422}.get(type(e), 409)
    return JSONResponse({"error": type(e).__name__, "view": e.view, "problems": getattr(e, "problems", ())}, status_code=status)
```

```ts
// Each row renders text, decision and endorsements, with buttons gated by can_*. Clicks echo row.revision.
// "Accept all Pending" posts the Pending rows on screen; a 409 body carries the fresh view.
const acceptAll = () => post(`/e/${eid}/decisions`, {
  decision: "accepted",
  items: view.items.filter(i => i.decision === "pending").map(i => ({ id: i.id, revision: i.revision })),
}).then(render)
```

```python
# tests/builder.py: Items are written and decided through the real module.
# Clusters and the Stage column stay direct writes until Clustering exists.
def arrange(engine, *, items=("x", "y", "z"), clusters=None, decisions=None, authors=None, stage="clustering", ...) -> Mapping[str, Me]:
    people = ...                                                   # the Setup part, as today
    by_id = sorted(people.values(), key=lambda me: me.participant)
    seconds = count()
    module = Items(engine, lambda _e, _ev: None, lambda: T0 + timedelta(seconds=next(seconds)),
                   new_id=lambda text: f"i-{text}")                # keeps today's ids, and Items one second apart
    writer = next(me for me in by_id if me.contributing)           # the first Contributor by id. With none, there are no Items
    facilitator = next(me for me in by_id if me.facilitator)       # Items doesn't check who has joined
    _set_stage(engine, experiment, "brainstorm")                   # direct: not_joined would block a real Advance
    for text in (*items, *(t for ts in (clusters or {}).values() for t in ts)):
        module.change(people.get((authors or {}).get(text, ""), writer), Write(text))
    _set_stage(engine, experiment, "review")
    view = module.view(facilitator)
    for decision in ("accepted", "rejected"):
        chosen = tuple(i.seen for i in view.items if (decisions or {}).get(i.text, "accepted") == decision)
        module.change(facilitator, Decide(chosen, decision))
    _put_in_clusters(engine, experiment, clusters)                 # direct Cluster rows and cluster_id
    _set_stage(engine, experiment, stage)
    return people
```

`new_id` gets the Item's text as its hint, so `i-<text>` keeps today's ids and the existing Judging and Stage tests keep working. An Experiment arranged with no Contributor, such as Stage's `no_contributor` blocker case, has no Items, because no one could write them. `add_item(engine, text, author=…)` uses the same steps: Brainstorm, `Write`, Review, `Decide`, then back to the saved Stage. Its Item is created at `T0`, as before. Tests that need an author-less Item write it and then remove its author through Setup.

## Hidden behind the interface

- **The Stage × role × authorship rules**, in one function that both checks changes and sets the `can_*` flags, including the check order that keeps refusals from revealing hidden Items.
- **Shaping the view per caller:** only my own Items before Review, `mine`, the counts plus my own Endorsement, the order by text, and that `author_id` and `created_at` never leave the module.
- **The edit cascade:** revision + 1, Pending, Endorsements deleted, `cluster_id` cleared, all in one step so callers can't forget one.
- **Revision checks**, all-or-nothing `Decide`, and no-op detection that runs before staleness, so double clicks never get a 409.
- **Text normalisation**, shared by `Write` and `Edit`, and by both no-op checks.
- **The `endorsement` table**, insert, replace and withdraw, and the counting query.
- **Choosing events:** none for a Brainstorm edit, never an id.
- **Transactions:** `BEGIN IMMEDIATE` for writes and a plain `BEGIN` for reads. The actor and the Stage are both checked under the lock. Nothing is published until after commit.

## Adapters

| Dependency | Category | Handling |
|---|---|---|
| SQLite via SQLModel | Local-substitutable | The real engine in production, and a real SQLite file in a temporary directory in tests. There's no repository port: the cascade on `endorsement`, the `SET NULL` on `item.author_id` and the write lock are the rules, and a fake would have to copy them. |
| `Publish` | Port | The SSE broadcaster in production, shared with the other modules. A recorder in tests, which checks there is no event for a Brainstorm edit or a no-op. |
| Clock | Injected value | `datetime.now(UTC)` in production, and a stepping clock in tests. Used for `created_at` only, which Stage uses to order Candidates. |
| `new_id(hint)` | Injected value | `uuid4().hex` in production. Its randomness is why ids reveal nothing. In tests, `f"i-{text}"`. |
| Identity | Setup's `Me` | From `setup.who`, reloaded under the lock from `participant`. No port: `who` is the only way in, and a fake would still need real `participant` rows for the foreign keys. |

No hook runs between Items and Stage or Clustering. They read the `item` columns, and Items reads `experiment.stage`.

## Tables

| Table or column | Owner | What Items does |
|---|---|---|
| `item`: `text`, `author_id`, `decision`, `created_at`, `revision` (new) | **Items** | The only writer. Stage reads `decision` and `created_at`. Setup reads `author_id` for `remote_ai_blocked`. |
| `item.cluster_id` | Clustering | Sets it to NULL on an Edit that changes the text, and never otherwise. |
| `endorsement`: `item_id` and `participant_id` (both `ON DELETE CASCADE`, together the primary key), `value` | **Items** | The only writer and reader, so it lives in `chooser/items/_tables.py`. Setup relies on the cascade when it removes a Participant. |
| `experiment.stage` | Stage | Reads it inside every write and view. |
| `participant` | Setup | Reloads the actor. Never writes. |
| `cluster` | Clustering | Never touched. |

The `chooser.db` docstring, which says `item.author_id` was added early for Brainstorm, is updated to name the Items module as owner of `item`.

## Testing

- Tests go through `view`, `change` and `accept_all_pending`, on a real SQLite file. Table contents are never asserted on directly.
- **Hypothesis** generates sequences of changes from several actors, including Facilitators who opted out, across Stage moves, legal and illegal, with stale and repeated revisions, and checks that:
  - no view for anyone but the author has `mine=True`, and two non-authors' views are identical whoever wrote each Item;
  - a Brainstorm or Setup view holds only the caller's own Items, while `total` counts everyone's;
  - a stale `Seen` never changes anything;
  - a repeated change writes nothing and publishes nothing;
  - every `can_*` flag the view shows as true is accepted by an immediate `change`, apart from staleness;
  - `view(me)` after a change equals what `change` returned.
- **By example:**
  - every error mode, and, for another person's Item in Brainstorm, an `Edit` raising `NotFound` and a `Delete` changing nothing, the same as for an unknown id;
  - the edit cascade: revision, Pending, Endorsements gone, `cluster_id` cleared; and a Rejected Item keeping its `cluster_id`;
  - "accept all Pending" with an Item edited between render and click: nothing decided, and the fresh view shows the new text;
  - Endorsement counts, withdrawing, and endorsing after an edit raising `StaleItem`;
  - removing an author through Setup: their Items stay, `mine` is false for everyone, only Facilitators can edit them, and their Endorsements are gone;
  - Review order by text; events per the table, and none for a Brainstorm edit;
  - with the real `Stages`: the `pending_items` and `too_few_accepted` blockers see what Items wrote, and a Go back to Brainstorm keeps decisions and Endorsements.
- **Concurrency:** an author editing while a Facilitator accepts the same Item: either the Accept lands on the old text and the edit makes it Pending again, or the Accept raises `StaleItem`. Two Facilitators pressing "accept all Pending" at once: one decides, and the other is a no-op.

## Left out on purpose

| Left out | Why |
|---|---|
| Partial "accept all Pending", accepting only what is still unchanged | Single and bulk decisions would follow different rules. A visible 409 is the safer surprise than Pending Items left behind the Facilitator's back. |
| A revision moved by decisions, or one counter for the whole Experiment | A decision or one author's edit would make every other click stale during a live meeting. |
| Facilitators deleting Items, including author-less ones | They can't see them in Brainstorm, and Reject keeps an Item visible and out of later Stages. Deleting other people's Items would be a quiet way to censor them. |
| Writing Items in Review | The spec writes Items in Brainstorm. Go back to add more. |
| Ordering by creation time | People write in bursts, so it would group Items by author. |
| An `ItemsListener` port for Clustering | It would have no production adapter, and Rejections shrink Clusters without it. Clustering works out membership from Accepted Items. |
| An authorship-free `item_records` read for other modules | No caller yet. Clustering and Export add it if they need it. |
| Idempotency keys on `Write` | The same-text no-op covers double clicks. |
| Per-person counts, including "you wrote 3 of 17", and Endorsement timestamps | Less to correlate with who was seen typing or clicking. |
| An Item id or other payload on events | Events are notifications only, and an id seen in Brainstorm could later be matched to its Item in Review. |
