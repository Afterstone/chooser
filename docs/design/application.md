# FastAPI application and REST interface

The first HTTP release covers [Home and Setup](./setup.md), [Stage controls](./stage.md)
and the [Experiment stream](../../SPEC.md#backend). The bundled React app is
the only supported client. It ships with the backend and uses unversioned `/api`.

The first meeting flow ends on a Brainstorm holding screen. The Facilitator
can Go back to Setup. The HTTP adapter exposes only Setup ↔ Brainstorm:
filter targets on every controls response (including errors), set `advance`
to null in Brainstorm and reject later targets with 422 `Unreachable` and
filtered controls. Apply the same limit to direct requests. The Stage module
retains the full sequence. Items and later actions arrive with their screens.

## Callers and seam

The Host opens `/` on the laptop. A Participant opens `/e/{eid}#k={token}`
on the shared origin. Both pages use `/api` on their own origin. This also
works through the existing Vite proxy during local development.

The browser and HTTP tests use the same interface. A screen reads one view,
submits an action, and renders the returned view. A Facilitator also reads
Stage controls: they have their own revision, blockers and refresh cycle.
Keeping those reads separate lets the controls change without replacing an
unsaved configuration form. Never render controls for a different Stage than
the current Experiment view; refetch both if they disagree.

FastAPI is the HTTP adapter. It owns access to Home, bearer parsing, JSON
validation, personal link formatting, HTTP errors and stream connections.
Handlers call Setup and Stages directly. Those modules own transactions,
role-dependent views, business rules and publication after commit. A second
Python interface mirroring every route would duplicate those calls.

## REST

Paths below are relative to `/api`. Operation IDs are stable names for the
generated client. JSON uses `snake_case`, arrays for tuples and UTC timestamps
with an explicit offset. Reject unknown request fields and implicit conversions
such as a string for a boolean. The domain modules validate business rules.

### Home (Host only)

| Operation ID | Request | Success |
|---|---|---|
| `listExperiments` | `GET /experiments` | 200 `ExperimentSummaryOut[]` |
| `createExperiment` | `POST /experiments` `{name, creator, template?}` | 201 `{experiment, link}` |
| `listTemplates` | `GET /templates` | 200 `Template[]` |
| `createTemplate` | `POST /templates` `{name, config}` or `{name, experiment}` | 201 `Template` |

`template` is a Template id; omitting it creates an empty configuration.
Exactly one Template source is required. `ExperimentSummaryOut` has `id`,
`name`, `stage`, `created_at` and `facilitators: [{name, link}]`. Creating
an Experiment leaves the creator unjoined. Opening their link takes them
through the same Join flow as any other Participant.

Apply one localhost guard to `/` and the entire Home router, including reads.
Require a loopback socket peer and a local Host (`localhost`, `127.0.0.1` or
`[::1]`, with the serving port). Reject foreign browser origins and serve
Home writes only as JSON. Return 404 outside Home's allowed scope. Disable
forwarded-header processing, keep Vite loopback-only and never put a shared
proxy in front of Home ([ADR 0004](../adr/0004-localhost-home-and-link-based-access.md)).
The shared origin serves the Experiment shell and assets independently.

### Experiment

Prefix all these paths with `/e/{eid}`. All require `Authorization: Bearer <token>`,
including the stream. Resolve the caller with `Setup.who(token, eid)`
on each request. A valid link works before Join. Localhost grants no role here.

| Operation ID | Request | Access | Success |
|---|---|---|---|
| `getExperiment` | `GET` at the prefix | Participant | 200 `ExperimentOut` |
| `joinExperiment` | `POST /join` `{ai_consent?}` | Participant | 200 `ExperimentOut` |
| `configureExperiment` | `PUT /config` `{config, revision}` | Facilitator | 200 `ExperimentOut` |
| `addParticipant` | `POST /participants` `{name, facilitator?}` | Facilitator | 200 `ExperimentOut` |
| `setRole` | `PUT /participants/{pid}/role` `{facilitator, contributing}` | Facilitator | 200 `ExperimentOut` |
| `removeParticipant` | `DELETE /participants/{pid}` | Facilitator | 200 `ExperimentOut` |
| `getStageControls` | `GET /stage` | Facilitator | 200 `Controls` |
| `moveStage` | `POST /stage` `{to, revision, confirmed?}` | Facilitator | 200 `Controls` |
| `streamEvents` | `GET /events` | Participant | 200 `text/event-stream` |

`ExperimentOut` follows [ExperimentView](../../backend/src/chooser/setup/types.py)
with `people[].token` replaced by `link`, null wherever Setup withheld the
token. Use the same projection on errors. Format every link from the trusted
LAN share URL and the Experiment id, never the incoming Host header. Keep
tokens out of paths, query strings, logs, query keys and event payloads.
Send `Cache-Control: no-store` on API responses. Follow the [Setup link
flow](./setup.md#usage) to strip the fragment. Clear caller-specific cached
data on link replacement or 401, including any old Facilitator controls.
Keep the active token in `sessionStorage` per Experiment. A new link replaces
the identity in that tab only. Cancel its old stream and requests and ignore
late responses for the previous identity.

`config` replaces the whole [Config](../../backend/src/chooser/setup/types.py);
require `axes`, `minimum_quota` and `ai_clustering_allowed`. Send the
`config_revision` that the editor started from. A new Participant defaults
to a non-Facilitator. `confirmed` defaults to false. A move uses the revision
from [Controls](../../backend/src/chooser/stage/types.py), independent of
configuration edits. Ask for confirmation before sending a destructive move.
Never automatically retry a create or resubmit a conflict with a new revision.

If a write response is lost, show that its outcome is unknown and refresh
the relevant list or view before offering a manual retry. A retry can duplicate
a creation; there is no persisted request identifier.

Keep an unsaved configuration and its original revision in memory across
refetches and a trip to Brainstorm. Compare revisions again on Go back. On
conflict show the latest configuration alongside the draft. Offer discard
or explicit replacement against the revision just reviewed. A further change
requires another review. Clear drafts on demotion, removal or identity change.
Warn before reload or tab close when the browser permits it.

### Errors

Declare typed error responses in OpenAPI. Use a stable `error` code, with
`problems: string[]` for validation, `view: ExperimentOut` for Setup change
conflicts and domain validation failures, and `controls: Controls` for Stage
refusals. Omit fields that don't apply. Never serialize exceptions or echo raw
request inputs. Home errors carry no Experiment view.

| Status | Codes and client action |
|---|---|
| 401 | `UnknownLink` for missing, malformed, unknown, removed or other-Experiment credentials. Send `WWW-Authenticate: Bearer`. Stop reconnecting. Self-removal commits before returning this error. |
| 403 | `NotFacilitator`. Drop privileged views and refetch the Experiment. |
| 404 | `NotFound` for an unavailable Home route or missing resource. |
| 409 | `StaleConfig`, `LastFacilitator`, `NotSetup`: render the fresh view and preserve the user's draft. `Blocked`, `StaleControls`, `ConfirmationRequired`: render fresh controls. |
| 422 | `Invalid` for domain validation, `Unreachable` for an illegal Stage target. `InvalidRequest` for malformed JSON or schema errors, with field problems only. |
| 500 | `InternalError`. Log a sanitized diagnostic server-side. |

For example, after `GET /api/e/abc/stage` returns revision 0, a Facilitator
posts `{"to":"brainstorm","revision":0}` to the same URL. If someone has yet
to join, the response is 409:

```json
{
  "error": "Blocked",
  "controls": {
    "stage": "setup", "revision": 0, "go_back": [],
    "advance": {
      "to": "brainstorm", "direction": "advance",
      "blockers": [{"reason": "not_joined", "have": 1, "need": 0}],
      "deletes_judgements": 0
    }
  }
}
```

## Live updates

One authenticated fetch stream per open Experiment screen. Register the
subscriber before sending a `ready` event with `{}`. On every `ready`,
including reconnects, refetch active views. This covers changes missed
between loading the page and subscribing, without a replay log. While the
stream is down, show a reconnecting indicator, retry automatically and keep
HTTP actions available. Stop on 401.

Send each [Event](../../backend/src/chooser/events.py) as JSON in an SSE
`data:` frame. `setup_changed`, `participant_status` and `stage_changed`
invalidate the Experiment and visible controls. A Stage change also replaces
the active Stage screen. `item_updated` refreshes controls during Review.
The initiating tab renders its mutation response even when no event fires,
as with a consent change. Refetch after overlapping writes and invalidations
so a late response cannot leave the screen stale.

Use the existing synchronous `Publish` seam. Schedule delivery from worker
threads onto the application event loop; keep a bounded queue per subscriber.
Disconnect slow readers on overflow and let `ready` recover. Send heartbeat
comments, unregister on disconnect and close subscriptions for the affected
Participant on roster changes so reconnection checks their link again.
Recheck identity after registration to cover removal during connection setup.
Never hold a database transaction open while waiting for events.

## Wiring and verification

`create_app(settings) -> FastAPI` builds routes without opening SQLite.
At lifespan startup create the data directory, initialize `chooser.db` via
`make_engine` and Alembic migrations, then wire Setup, Judging (the Stage
hook) and Stages to one in-memory broadcaster. Use synchronous handlers for
blocking domain calls. On shutdown close streams and dispose the engine.
Run one Uvicorn worker. Before launch, resolve one share URL for the run:

1. Use an explicit override if supplied. Otherwise select the sole usable LAN address.
2. For multiple candidates, prompt the Host in the terminal. Without an
   interactive terminal require an explicit URL before starting.
3. With no LAN address, announce localhost-only mode and bind `127.0.0.1`.
   Shared runs bind `0.0.0.0`. Print the chosen URL at startup.

If the address changes, restart with the same data directory and redistribute
links from Home. Tokens survive; tabs at the old origin cannot find the new one.

Production serves the built React assets and the two
explicit shell paths; unknown API paths must never return the SPA.

- Export `app.openapi()` to `backend/openapi.json` without starting a server
  or touching meeting data. Generate the client using the existing
  [Hey API configuration](../../frontend/openapi-ts.config.ts). One command
  generates both artifacts from typed FastAPI routes. Ignore both in Git.
  Run generation before frontend checks locally and in CI, including on a
  clean checkout. Type-check success and error handling.
- Exercise the app through HTTP against a migrated temporary SQLite file.
  Cover Home access from loopback and LAN, create → open link → configure →
  join → blocked Advance → last Join → successful Advance → Go back, and restart.
  Verify that Review is absent from controls and rejected on direct submission.
- With two callers, check serialized success and error bodies for link and
  consent privacy, stale edits, demotion, self-removal and invalid links.
- Exercise streaming over a real connection: isolation by Experiment,
  readiness, reconnect, revocation and cleanup. Keep domain rule permutations
  in the existing module tests.

## Stage authorization

Pass the actor from `Setup.who` to [Stages.move](./stage.md#invariants).
The write lock determines the order of a move and a concurrent roster change.
If removal or demotion commits first, return 401 or 403 respectively, without
moving, returning controls or publishing. Test with an actor resolved before
a second Facilitator changes the roster.
