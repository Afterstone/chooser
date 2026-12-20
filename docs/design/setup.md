# Setup module

The interface of the module that owns an **Experiment**'s configuration, its **Participants**, their links and **AI Consent**, and the **Templates**, described in [SPEC.md § People and access](../../SPEC.md#people-and-access), [§ 1. Setup](../../SPEC.md#1-setup-lobby) and [§ Data and configuration](../../SPEC.md#data-and-configuration). Terms follow [GLOSSARY.md](../../GLOSSARY.md).

Setup owns everything on the Experiment except its Stage, plus the Axes, the Participants and the Templates. Every request handler in every module finds out who is calling through it. Stage and Judging keep reading its columns directly, as they do today.

The design combines four drafts. It takes the `who`, `view` and `change` calls, the injected id hook and the `remote_ai_blocked` flag from the "common caller" draft, the in-transaction consent read from the "minimal" draft, and the link in the URL fragment from the "ports and adapters" draft. The "flexible" draft's role and credential tables, and the "ports and adapters" draft's `SetupFacts` read port, were left out: v1 has one role and one kind of credential, and Stage and Judging gain nothing testable from reading through a port.

## Callers

Most frequent first:

1. **`Depends(participant)` and `Depends(facilitator)`:** run on every request in every module. They turn a link token into the caller.
2. **The Experiment screen, in every Stage:** every client refetches it after `participant_status` or `setup_changed`.
   - In Setup it is the lobby: Facilitators edit the configuration and the roster, and everyone joins and gives AI Consent.
   - In later Stages it gives the Axis tabs and end labels, and the Facilitator's consent count.
3. **Home (localhost):** creates and lists Experiments and Templates, and shows a Facilitator link again when the **Host**'s tab was closed.
4. **Clustering (not built yet):** whether the remote AI backend may be used, inside its own transaction.
5. **Tests:** `arrange` in `tests/builder.py` makes the Setup part of an Experiment through the real module.

## Interface

```python
ExperimentId = AxisId = TemplateId = str
ParticipantId = str                    # chooser.ranking.ParticipantId
Token = str                            # the secret part of a personal link

@dataclass(frozen=True)
class AxisConfig:
    name: str
    prompt: str                        # "Which made you more sad?"
    low: str                           # label for the end that loses Comparisons ("Not sad")
    high: str                          # label for the end the Prompt asks for ("Very sad")
    desirable: Literal["low", "high"] | None = None
    id: AxisId | None = None           # None: a new Axis. Set: keep that Axis and update it

@dataclass(frozen=True)
class Config:
    """What a Template holds, and what a Facilitator edits. Axis order is tuple order."""
    axes: tuple[AxisConfig, ...] = ()
    minimum_quota: int = 0
    ai_clustering_allowed: bool = False

@dataclass(frozen=True)
class Me:
    """The caller. Returned by `who` and embedded in every view."""
    experiment: ExperimentId
    participant: ParticipantId
    name: str
    facilitator: bool
    contributing: bool
    joined: bool
    ai_consent: bool | None            # None: never asked, or not answered yet. Only ever shown to its owner
    consent_needed: bool               # a Contributor, AI clustering is allowed, a remote provider is configured, and ai_consent is None

@dataclass(frozen=True)
class Person:
    id: ParticipantId
    name: str
    facilitator: bool
    contributing: bool
    joined: bool                       # no AI Consent field, ever
    token: Token | None                # only in a Facilitator's view, so links can be handed out again

@dataclass(frozen=True)
class Consent:
    """Counts only. Never says who declined."""
    given: int                         # Contributors whose AI Consent is yes
    of: int                            # every current Contributor; Facilitators who opted out write no Items, so they aren't asked
    remote_allowed: bool               # AI clustering allowed, a remote provider configured, given == of, and not remote_ai_blocked

@dataclass(frozen=True)
class ExperimentView:
    """Everything the Experiment screen shows, for this caller, in any Stage."""
    id: ExperimentId
    name: str
    stage: Stage
    me: Me
    config: Config                     # every AxisConfig has its id set
    config_revision: int               # sent back with Configure
    people: tuple[Person, ...]         # Facilitators first, then by name
    ai_provider: str | None            # for the consent text, e.g. "OpenRouter (anthropic/claude-…)"; None when no remote AI is configured
    consent: Consent | None            # Facilitators only, and never in Setup

# Writes, all through `change`
@dataclass(frozen=True)
class Join:              ai_consent: bool | None = None      # the caller themself
@dataclass(frozen=True)
class Configure:         config: Config; revision: int
@dataclass(frozen=True)
class AddParticipant:    name: str; facilitator: bool = False
@dataclass(frozen=True)
class RemoveParticipant: participant: ParticipantId
@dataclass(frozen=True)
class SetRole:           participant: ParticipantId; facilitator: bool; contributing: bool = True
Change = Join | Configure | AddParticipant | RemoveParticipant | SetRole

@dataclass(frozen=True)
class Created:
    experiment: ExperimentId
    token: Token                       # the creator's Facilitator link

@dataclass(frozen=True)
class ExperimentSummary:
    id: ExperimentId
    name: str
    stage: Stage
    created_at: datetime
    facilitators: tuple[tuple[str, Token], ...]   # (name, token), so the Host can open an Experiment again

@dataclass(frozen=True)
class Template:
    id: TemplateId
    name: str
    config: Config                     # Axis ids are always None
    created_at: datetime

class Setup:
    def __init__(self, engine: Engine, publish: Publish, clock: Callable[[], datetime], *,
                 ai_provider: str | None, new_id: Callable[[str], str] = lambda _hint: uuid4().hex): ...

    # Every request, every module
    def who(self, token: Token, experiment: ExperimentId) -> Me: ...
    # The Experiment screen
    def view(self, me: Me) -> ExperimentView: ...
    def change(self, me: Me, change: Change) -> ExperimentView: ...
    # Home
    def create(self, name: str, creator: str, *, template: TemplateId | None = None) -> Created: ...
    def experiments(self) -> tuple[ExperimentSummary, ...]: ...                  # newest first
    def save_template(self, name: str, source: Config | ExperimentId) -> Template: ...
    def templates(self) -> tuple[Template, ...]: ...                             # by name

# Clustering: runs inside the caller's transaction and never commits. The same function fills ExperimentView.consent.
def ai_consent(session: Session, experiment: ExperimentId, ai_provider: str | None) -> Consent: ...

class SetupError(Exception):
    view: ExperimentView | None        # fresh, where the caller is known, so the screen renders straight from the error body
class UnknownLink(SetupError): ...     # the token is unknown, removed, or another Experiment's
class NotFound(SetupError): ...        # unknown Experiment or Template, or the target of RemoveParticipant or SetRole
class NotFacilitator(SetupError): ...  # anything but Join from a Participant who isn't a Facilitator
class NotSetup(SetupError): ...        # a Setup-only change in a later Stage
class StaleConfig(SetupError): ...     # Configure with an old revision and a different Config
class LastFacilitator(SetupError): ... # the change would leave no Facilitator
class Invalid(SetupError):
    problems: tuple[str, ...]          # "axes[1].name: duplicate", "name: empty", …
```

Three calls serve the frequent callers, four serve Home, and one function serves Clustering. `change` returns the same `ExperimentView` as `view`, so the screen renders whatever comes back, whether it is a success or a 409.

### Invariants

- **`who` is the only way in.**
  - It is one indexed read on `participant.token`, in a plain `BEGIN`, and it never writes. There is no cache, so a removal takes effect on the next request.
  - An unknown token, a removed Participant's token and another Experiment's token all raise the same `UnknownLink`, which reveals nothing.
  - It doesn't require the Participant to have joined, because someone who hasn't joined needs `view` and `Join`. Outside Setup everyone has joined, because the Stage module blocks Setup → Brainstorm until they have.
- **`change` takes the actor.** As with [Stage moves](./stage.md#invariants), it reloads the actor under the write lock. The role in `Me` can change after `who` returns.
- **`change` is one serialised step.** It runs in a single `BEGIN IMMEDIATE` through `chooser.db.transaction`. In order, it:
  1. reloads the actor, or raises `UnknownLink`;
  2. checks the role: everything except `Join` needs a Facilitator, or it raises `NotFacilitator`;
  3. checks the Stage, or raises `NotSetup`;
  4. validates, or raises `Invalid`;
  5. for Configure, compares the revision;
  6. applies the change, or finds that it changes nothing;
  7. builds the view;
  8. commits, then publishes, unless nothing changed.

  Any exception rolls everything back and publishes nothing.
- **Which Stage allows what:**
  - `Configure`, `AddParticipant`, `RemoveParticipant` and `SetRole` work only in Setup, including after a Go back to Setup.
  - `Join` works in every Stage. Outside Setup it is only a rejoin: no consent, or the same consent, returns the view. A different consent raises `NotSetup`.
  - `who`, `view`, `ai_consent` and the Home calls work in every Stage.
- **Joining:**
  - The first `Join` sets `joined_at`, which is never cleared.
  - Dropping out stores nothing. Rejoining is opening the link again: `who` succeeds, and `view` shows the current Stage.
  - When `consent_needed`, a first `Join` without `ai_consent` raises `Invalid("ai_consent: required")`. When it isn't needed, `ai_consent` is ignored and stays `None`.
  - In Setup, `Join(ai_consent=…)` with a different value changes it. If AI clustering is turned on after someone has joined, or a Facilitator who had opted out becomes a Contributor again, their `consent_needed` becomes true and the lobby asks them. A Facilitator who opts out keeps any stored answer, but it isn't counted.
  - A repeated `Join` changes nothing and publishes nothing.
- **AI Consent is never shown per person** ([ADR 0005](../adr/0005-ai-consent-is-counted-only-after-setup.md)):
  - `Me.ai_consent` reaches only its owner. `Person` has no consent field.
  - `Consent` is counts only, for Facilitators only, and never in Setup. Joins and consent changes happen in Setup, so a Facilitator can't watch the count move as each person answers. After Setup the count is fixed.
  - `None` counts as no.
  - A known leak remains: going back to Setup, adding exactly one Participant, and comparing the count after Advance reveals that person's answer. It is accepted rather than hidden behind noise.
- **Configure replaces the whole `Config`, guarded by a revision.**
  - The submitted `Config` replaces the Axes, the minimum Quota and the AI clustering flag together.
  - An `AxisConfig` with a known `id` keeps it, one with `id=None` is inserted, and an Axis left out is deleted. Positions follow tuple order. An unknown id, another Experiment's, or an id given twice raises `Invalid`.
  - A stale `revision` returns the view, writing and publishing nothing, when the stored `Config` already equals the submitted one: a double click, or two Facilitators saving the same thing. Otherwise it raises `StaleConfig` with the fresh view.
  - A Configure that changes something adds one to `config_revision`.
  - Roster changes and joins don't touch `config_revision`, so they never invalidate another Facilitator's form.
  - Deleting Axes is safe: Setup can't be reached from Judging or Results, so Judging has no rows that point at them.
- **Validation**, shared by Configure, `create(template=…)` and `save_template`:
  - names, Prompts and both labels are non-empty after trimming, and are stored trimmed;
  - Axis names are unique within the `Config`, ignoring case;
  - `0 ≤ minimum_quota ≤ 1000`;
  - Participant names are non-empty and unique within the Experiment, ignoring case and surrounding whitespace, because the Facilitator dashboard tells people apart by name;
  - Template names are unique.

  Zero Axes is valid. The Stage module's `no_axis` blocker reports it.
- **The roster:**
  - An Experiment always has at least one Facilitator. Removing or demoting the last one raises `LastFacilitator`. A Facilitator may remove or demote themself while another remains.
  - A Facilitator who removes themself gets `UnknownLink` instead of a view, after the removal is committed and published: their link is dead, and the view would list every link.
  - Only Facilitators may opt out of contributing. `SetRole(facilitator=False, contributing=False)` raises `Invalid`.
  - Removing a Participant who is already gone, and setting a role to the one it already is, change nothing and publish nothing.
- **Removing a Participant** deletes their row, so their link stops working at once.
  - Their Items stay, without an author (`item.author_id` is `ON DELETE SET NULL`). After that only Facilitators can edit them.
  - Their Endorsements are deleted (`ON DELETE CASCADE`, declared by the Review module on its own table).
  - Nothing reports how many Items they had ([ADR 0002](../adr/0002-authorship-is-never-revealed.md)).
  - If they had any Items and their AI Consent wasn't yes, `remote_ai_blocked` is set on the Experiment, and `remote_allowed` stays false for good. Their Items must never reach the remote backend. The same applies when a Facilitator with Items whose AI Consent wasn't yes opts out of contributing, because their answer then stops being counted. A Facilitator may infer from "5 of 5 consented, remote unavailable" that someone who was removed declined and wrote something. That leaks less than any alternative.
- **Links:**
  - A token is `secrets.token_urlsafe(32)`: 43 characters, 256 bits, unique across Experiments.
  - It is stored in plain text, because Facilitators hand links out again and the Host gets them back from Home. The database sits on the Host's laptop.
  - Tokens appear only in `Created`, in a Facilitator's `Person.token`, and on Home. They never appear in an id, an event, a log or a URL path.
- **Creating an Experiment:**
  - It inserts the Experiment in Setup with `config_revision = 0`, the copied `Config` of the Template if one is named, and the creator as a contributing Facilitator who hasn't joined. The creator joins through the link like everyone else ([ADR 0004](../adr/0004-localhost-home-and-link-based-access.md)).
  - The defaults are `minimum_quota = 0` and `ai_clustering_allowed = False`. Sending Items to an outside service is switched on deliberately.
- **Templates are copies.** `create(template=…)` copies the Template's `Config`. `save_template(name, experiment)` copies the Experiment's current `Config`, in any Stage, with Axis ids dropped, and never copies Participants. Templates are never edited or deleted.
- **Events**, published only after commit:

  | Change | Event |
  |---|---|
  | A first `Join`, `AddParticipant`, `RemoveParticipant`, `SetRole` | `participant_status(participant=<target>)` |
  | `Configure` that changes something | `setup_changed` (a new type in `chooser.events.Event`) |
  | A consent change, a rejoin, any no-op | Nothing |
  | `create`, `save_template` | Nothing: Home has no stream |

  The Facilitator's Stage controls refetch on both events, because their blockers count Axes, contributors and joins.

### Error modes

| Error | When | HTTP |
|---|---|---|
| `UnknownLink` | A bad, removed or other-Experiment token, from `who` or from the actor reload in `change`; also a Facilitator who has just removed themself | 401 |
| `NotFound` | Unknown Experiment or Template on Home, or the target of `RemoveParticipant` or `SetRole` in another Experiment | 404 |
| `NotFacilitator` | Anything but `Join` from a Participant who isn't a Facilitator; also raised by `Depends(facilitator)` | 403 |
| `NotSetup` | A Setup-only change, or a consent change, in a later Stage | 409 |
| `StaleConfig` | Another Facilitator saved a different `Config` first | 409 |
| `LastFacilitator` | The change would leave no Facilitator | 409 |
| `Invalid` | Validation failed, with `problems` | 422 |

409 and 422 bodies carry `view`. The mapping to HTTP lives in the request handlers, not in this module.

### Performance

`who` is one lookup through a unique index, about 0.1 ms, on every request. `view` is four small queries. `change` holds the write lock for a few rows, at most 20 Participants and 10 Axes.

## Usage

```python
# Wiring
broadcaster = SseBroadcaster()
setup = Setup(engine, broadcaster.publish, lambda: datetime.now(UTC), ai_provider=settings.ai_provider_name())
judging = Judging(engine, REGISTRY, broadcaster.publish, clock, rng)
stages = Stages(engine, hook=judging, publish=broadcaster.publish)

# Identity, used by every module's handlers
def participant(eid: str, authorization: Annotated[str, Header()]) -> Me:
    return setup.who(authorization.removeprefix("Bearer "), eid)

def facilitator(me: Annotated[Me, Depends(participant)]) -> Me:
    if not me.facilitator:
        raise NotFacilitator(None)
    return me

# Domain calls shown before the HTTP adapter projects ExperimentView to ExperimentOut.
@router.get("/e/{eid}")
def experiment(me=Depends(participant)) -> ExperimentView:
    return setup.view(me)

@router.post("/e/{eid}/join")
def join(body: JoinIn, me=Depends(participant)) -> ExperimentView:
    return setup.change(me, Join(body.ai_consent))

@router.put("/e/{eid}/config")
def configure(body: ConfigIn, me=Depends(participant)) -> ExperimentView:   # the role is checked under the lock
    return setup.change(me, Configure(body.config, body.revision))

@router.delete("/e/{eid}/participants/{pid}")
def remove(pid: str, me=Depends(participant)) -> ExperimentView:
    return setup.change(me, RemoveParticipant(pid))

# Home: the localhost check belongs to the handler
@home.post("/experiments", dependencies=[Depends(localhost_only)])
def create(body: CreateIn) -> CreatedOut:
    c = setup.create(body.name, body.creator, template=body.template)
    return CreatedOut(experiment=c.experiment, link=link(c.experiment, c.token))

def link(eid: str, token: str) -> str:
    return f"{settings.share_url}/e/{eid}#k={token}"

@app.exception_handler(SetupError)
def setup_error(request, e: SetupError) -> JSONResponse:
    status = {UnknownLink: 401, NotFound: 404, NotFacilitator: 403, Invalid: 422}.get(type(e), 409)
    return JSONResponse(setup_error_body(e), status_code=status)  # project views as on success

# Clustering, later, inside its own write transaction
if not ai_consent(session, eid, settings.ai_provider_name()).remote_allowed:
    backend = local   # or by hand
```

The link is `<share_url>/e/<eid>#k=<token>`:

- The fragment is never sent to the server, so the token stays out of server logs and Referer headers.
- The SPA stores the token in `sessionStorage`, keyed by Experiment, and immediately strips the fragment with `history.replaceState`. Reloads retain the identity. Opening a different link in another tab leaves the first tab unchanged. After closing the tab, a Participant may need their link again.
- Every API call sends `Authorization: Bearer <token>`. The SSE stream uses a fetch-based EventSource so it can send the header too.
- The [HTTP adapter](./application.md#experiment) converts `Person.token` to a personal link or null in success and error views. The "hide controls" toggle hides links too. The same design describes draft recovery and identity changes.

```python
# tests/builder.py: the Setup part of `arrange` goes through the real module.
# Items, Clusters, decisions and the Stage column stay direct writes until their modules exist.
def arrange(engine, *, axes=(("sad", "Which made you more sad?"),), participants=("ann", "bob"),
            not_contributing=(), not_joined=(), minimum_quota=0, consent=True, stage="clustering",
            experiment=EXP, items=..., clusters=None, decisions=None) -> Mapping[str, Me]:
    setup = Setup(engine, lambda _e, _ev: None, lambda: T0, ai_provider="Test AI", new_id=str.lower)
    creator, *others = (*participants, *not_contributing)
    first = setup.who(setup.create(experiment, creator.title()).token, experiment)   # ids "exp", "ann"
    view = setup.change(first, Configure(Config(tuple(AxisConfig(n, p, "less", "more") for n, p in axes), minimum_quota), revision=0))
    for p in others:
        view = setup.change(first, AddParticipant(p.title(), facilitator=p in not_contributing))
    for p in not_contributing:
        view = setup.change(first, SetRole(p, facilitator=True, contributing=False))
    people = {p.id: setup.who(p.token, experiment) for p in view.people}
    for p, me in people.items():
        if p not in not_joined:
            setup.change(me, Join(ai_consent=consent))
    ...  # Items, Clusters and the Stage as today
    return people
```

`new_id` gets a hint: the Experiment's, Axis's or Participant's name. `str.lower` keeps today's ids (`"exp"`, `"ann"`, `"sad"`), so the existing Judging and Stage tests keep working. The one visible change is that the first Participant becomes a Facilitator, which no current test depends on. Tokens always come from `secrets` and are read from the views.

## Hidden behind the interface

- **Turning a `Config` into Axis rows:** the diff by id, renumbering positions, and the equality check that detects a duplicate save.
- **One validation function** for Experiments and Templates.
- **The roster rules:** at least one Facilitator, opting out of contributing only as a Facilitator, unique names.
- **Tokens:** generating them, looking them up, and the one error for every kind of bad link.
- **Consent:** when it is needed, `None` counting as no, when it may change, `remote_ai_blocked`, and that no type outside the module carries one person's answer, except to that person.
- **Shaping the view per caller:** tokens and `Consent` only for Facilitators, `ai_consent` only for its owner, and `Consent` never in Setup.
- **Transactions:** `BEGIN IMMEDIATE` for writes and a plain `BEGIN` for reads. The Stage and the actor's role are both checked under the lock. Nothing is published until after commit.
- **No-op detection**, so retries and double clicks write nothing and publish nothing.

## Adapters

| Dependency | Category | Handling |
|---|---|---|
| SQLite via SQLModel | Local-substitutable | The real engine in production, and a real SQLite file in a temporary directory in tests. There's no repository port, because the rules live in transactions and foreign keys that a fake would have to copy. |
| `Publish` | Port | The SSE broadcaster in production, shared with Stage and Judging. A recorder or no-op in tests. |
| Clock | Injected value | `datetime.now(UTC)` in production, `lambda: T0` or a stepping clock in tests. Used for `created_at` and `joined_at`. |
| `new_id(hint)` | Injected value | `uuid4().hex` in production, `str.lower` in tests. It exists for readable test ids. |
| Token generation | Not injected | Always `secrets.token_urlsafe(32)`. Tests read tokens from the views, and an injectable generator would invite a weak token into production. |
| `ai_provider` | Injected configuration | A display name derived from `CHOOSER_LLM_REMOTE_MODEL` by the settings loader, or `None`. Setup never reads the environment. The local Ollama backend needs no consent, so it isn't passed. |

No hook runs between Setup and the Stage module. Stage reads Setup's columns, and Setup reads `experiment.stage`.

## Tables

| Table or column | Owner | What Setup does |
|---|---|---|
| `experiment`: `name`, `created_at`, `minimum_quota`, `ai_clustering_allowed`, `config_revision`, `remote_ai_blocked` (new except `minimum_quota`) | **Setup** | The only writer. |
| `experiment.stage`, `experiment.stage_revision` | Stage | Reads `stage` inside every write and view. |
| `axis`: adds `low`, `high`, `desirable` | **Setup** | The only writer. Judging and Stage read it. |
| `participant`: adds `token` (unique), `facilitator`, `ai_consent` (nullable); `joined_at`, `contributing` | **Setup** | The only writer. Stage reads `contributing` and `joined_at`. |
| `template`: `id`, `name` (unique), `created_at`, `config` (JSON) | **Setup** | The only writer and reader, so it lives in `chooser/setup/_tables.py`. Nothing references a Template's Axes, so they don't get their own rows. |
| `item.author_id` (new, nullable, `ON DELETE SET NULL`) | Brainstorm | Added with this module so removal is safe, and read only by the `EXISTS` check behind `remote_ai_blocked`. Brainstorm writes it. |

## Testing

- Tests go through `who`, `view`, `change`, the Home calls and `ai_consent`, on a real SQLite file. Table contents are never asserted on directly.
- **Hypothesis** generates sequences of changes from several actors, legal and illegal, with stale and repeated revisions, and checks that:
  - there is always at least one Facilitator;
  - every Participant who doesn't contribute is a Facilitator;
  - no view carries another person's `ai_consent`, a token for a non-Facilitator, or `Consent` in Setup;
  - a repeated change writes nothing and publishes nothing;
  - `view(who(token))` after a change equals what `change` returned.
- **By example:**
  - every error mode, and the same `UnknownLink` for unknown, removed and other-Experiment tokens;
  - the Axis diff: ids kept, new Axes, deleted Axes, positions, and a duplicate save against a stale revision;
  - consent: asked only of Contributors and only when needed, required on the first `Join` then, changeable only in Setup, counts only, and `remote_ai_blocked` after removing someone, or opting out a Facilitator, who wrote an Item without consenting;
  - removal: the link dies, Items stay without an author;
  - Templates copied both ways, and later edits not propagating;
  - with the real `Stages`: the `no_axis`, `no_contributor` and `not_joined` blockers see what Setup wrote.
- **Concurrency:** two Facilitators saving different Configs with the same revision: one succeeds, one gets `StaleConfig`. Two removals of the last two Facilitators: one succeeds, one gets `LastFacilitator`.

## Left out on purpose

| Left out | Why |
|---|---|
| Hashed tokens, links shown once, Reissue | Facilitators hand links out again during the meeting, and the Host recovers them from Home. The database sits on the Host's laptop. |
| Changing AI Consent after Setup | The count is visible from Clustering onwards. Letting it move would show who changed their mind, and could change under a running Clustering job. |
| Storing drop-out | `joined_at` is set once, and rejoining is opening the link. Live presence, if ever wanted, comes from the SSE subscriber list. |
| A role table and a credential table | v1 has one role and one kind of credential. Accounts replace `who` and the token column later ([ADR 0004](../adr/0004-localhost-home-and-link-based-access.md)). |
| A `SetupFacts` read port for Stage and Judging | They already read the columns in their own transactions. A port would have one production adapter and make nothing easier to test. |
| Changing roles or contributing after Setup | The Quota and the Stage blockers depend on them. |
| Renaming or deleting Experiments, and editing or deleting Templates | No caller in the spec. |
| A data payload on events | Events are notifications only. Clients refetch. |
