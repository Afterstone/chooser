# Chooser v1 Specification

Terminology follows [GLOSSARY.md](./GLOSSARY.md). Key decisions are recorded in [docs/adr/](./docs/adr/).

## Purpose

A generic tool where a group ranks **Candidates** on several **Axes** at once by answering repeated A-or-B **Comparisons**, and sees the combined group result as 1D rankings and 2D **Matrices**. v1 is designed for **live meetings**, run from one laptop and shared over the company network.

## People and access

- No accounts. Every person in an **Experiment** has one personal, secret link.
- **Facilitator** is a role on a **Participant**. An Experiment may have several Facilitators. Facilitators are **Contributors** by default and can opt out of contributing: a Facilitator who opts out writes no Items, gives no Endorsements, makes no Judgements and is not asked for AI Consent.
- A home page ([ADR 0004](./docs/adr/0004-localhost-home-and-link-based-access.md)), which only answers on localhost, is used by the **Host** to create and list Experiments and **Templates**. Creating an Experiment returns its creator's Facilitator link. The Host also joins through a link.
- Participants are added, and can be removed, only during **Setup**. They can drop out and rejoin with their link at any time, in any Stage.
- Item authorship is stored only so authors can see and edit their own Items. It is never shown to anyone, including Facilitators, and never exported ([ADR 0002](./docs/adr/0002-authorship-is-never-revealed.md)).

## Stages

### 1. Setup (lobby)
The interface of the Setup module is defined in [docs/design/setup.md](./docs/design/setup.md).

- The Facilitator configures Axes: name, **Prompt**, a label for each end, and an optional desirable end.
- The Facilitator sets the minimum **Quota** and whether AI clustering is allowed, and adds Participants, which generates their links.
- Participants join, and Contributors record their **AI Consent**. The consent text names the configured AI provider.
- Advancing to Brainstorm is blocked until there is at least one Axis, at least one Participant contributes, and every added Participant, Facilitators included, has joined or been removed.

### 2. Brainstorm
The interface of the Items module, which covers Brainstorm and Review, is defined in [docs/design/items.md](./docs/design/items.md).

- Everyone writes Items privately and sees only their own, plus the total number of Items written so far.
- Authors can delete their own Items, only during Brainstorm.

### 3. Review
- All Items are visible to everyone, along with their status, ordered by text.
- Participants give ✅/❌ **Endorsements**. Everyone sees the counts for each Item and their own Endorsement, never who gave which. The Facilitator marks each Item **Accepted** or **Rejected**.
- Authors and Facilitators can edit an Item. Editing clears its Endorsements and makes it pending again.
- Rejected Items stay visible but greyed out and are left out of later Stages.
- Advancing requires that no Item is Pending and that at least two Items are Accepted. The Facilitator has an "accept all Pending" button.

### 4. Clustering
- The Facilitator can run AI clustering on Accepted Items:
  - The remote backend can be used only if every Contributor gave AI Consent.
  - The local backend can always be used, if one is configured.
  - Otherwise clustering is done by hand.
  - The Facilitator sees the consent count, never who declined.
- Everyone can create, delete and rename **Clusters**, and drag Items between them. Concurrent edits are resolved by last write wins, and changes are pushed live.
- Deleting a Cluster releases its Items. A Cluster that drops below two Items stops being a Cluster, and its remaining Item becomes standalone again.
- An AI-suggested name stays until someone renames the Cluster. The Facilitator can re-run the AI.
- When the Facilitator advances, the Clusters and the unclustered Items become the **Candidates**. Advancing requires at least two Candidates.

### 5. Judging
The interface of the Judging module is defined in [docs/design/judging.md](./docs/design/judging.md).

- The set of Candidates is locked.
- Participants switch freely between tabs, one per Axis. The current Axis and its Prompt are always shown clearly.
- Each Comparison is answered with A, B or **Skip**. A Cluster is shown as its name, with its Items in a collapsed list that can be expanded.
- Comparisons are served without limit. Participants can mark themselves Done for an Axis, and can come back to it until Results.
- The Quota is fixed when Judging starts: the larger of the ranking strategy's suggestion (default ⌈√(n(n−1)/2)⌉ for n Candidates) and the Facilitator's minimum. Not meeting the Quota does not block advancing.
- **Confidence** is calculated per Axis and is separate from the Quota.
- Only A and B Judgements count toward the Quota. Skips do not.
- Participants see, for each Axis, their own count of answered Judgements against the Quota and the group's Confidence.
- Facilitators see each Participant's Quota progress and Done state, and the Confidence for each Axis.
- Moving to Results is always done by hand.

### 6. Results
- Tab 1 shows a ranked 1D list for each Axis. Tab 2 shows a grid with one Matrix for every pair of Axes. Any view can be enlarged.
- Each Candidate on a Matrix is drawn as a colored point with an uncertainty ellipse.
- Quadrant lines sit at the median, labeled as relative to the other Candidates.
- When both Axes of a Matrix have a desirable end, quadrants are shaded: green where both ends are good, yellow/orange where they're mixed, red where both are bad.
- A Candidate that was Skipped in more than about 50% of its Comparisons on an Axis is drawn faded on views that use that Axis.

### Going back
The interface of the Stage module is defined in [docs/design/stage.md](./docs/design/stage.md).

Only a Facilitator can move an Experiment between Stages. **Advance** always moves exactly one Stage forward. **Go back** can jump to any earlier Stage, except that Setup can't be reached from Judging or Results.

| From → to | Effect |
|---|---|
| Results → Judging | Safe, nothing is lost: Judgements, Done marks and the Quota are kept. |
| Judging or Results → Clustering or earlier | **All Judgements are deleted**, after an explicit warning. Done marks and the Quota are cleared, and the Quota is fixed again when Judging starts. |
| Clustering → Review / Brainstorm / Setup | Safe. Clusters are kept, and new or edited Items come back unclustered. |
| Review → Brainstorm / Setup | Safe. Endorsements and decisions on unchanged Items are kept. |
| Brainstorm → Setup | Safe. Participants can be added or removed again, and new Participants must join before advancing. |

## Ranking

See [ADR 0001](./docs/adr/0001-pluggable-ranking-over-stored-judgements.md).

- Strategies can be swapped behind a Python `Protocol`. The interface is defined in [docs/design/ranking.md](./docs/design/ranking.md).
- The first strategy is **Bayesian Bradley-Terry** (Gaussian prior) with active Comparison selection. A second strategy, **Uniform random** (random Comparisons, the same Bradley-Terry scoring), is the baseline for the simulation harness.
  - Work is shared across Participants: each person's next Comparison is chosen using the group model.
  - A small amount of deliberate overlap is kept so disagreement can be measured later.
- Each Axis is fitted independently. The model is refitted from the stored Judgements after every Judgement, and no model state is persisted.
- Confidence is the expected Kendall-τ between the current ordering and orderings sampled from the model's posterior, from 0 to 1.
- Skips add no ranking information but are counted per Candidate and Axis.
- Every served Comparison and every Judgement is stored, with the strategy and version that chose the Comparison and timestamps, so history can be refitted and replayed offline. Going back from Judging or Results to Clustering or earlier deletes them, because they were chosen for a set of Candidates that may change. The history that is kept is the one that reaches Results.

## AI clustering

- DSPy 3.5, one typed `Signature`, `dspy.Predict`.
  - Inputs: the Experiment name, its Axes, and the Items with their IDs.
  - Output: Clusters (name and Item IDs) plus the IDs of unclustered Items.
- The output is checked so that every Accepted Item appears exactly once. If the check fails, the result is no Clusters.
- Remote backend: OpenRouter, sending `reasoning_effort=medium` and `provider={"data_collection": "deny"}` with each request.
- Optional local backend: Ollama, via `ollama_chat/<model>`.
- Tests use a fake LM. Prompt optimization comes later.

## Technical setup

### Repository
One GitHub repo containing `backend/` and `frontend/`.

### Backend
- Python, managed with uv: FastAPI, SQLModel, Alembic, SQLite (WAL mode), numpy/scipy, DSPy, python-dotenv.
- One Uvicorn process serves the built React app and prints the selected URL. Shared runs bind `0.0.0.0`; localhost-only runs bind `127.0.0.1`. The [application design](./docs/design/application.md#wiring-and-verification) covers address selection and restart after a network change.
- The [first HTTP release](./docs/design/application.md) covers Home, Setup and a Brainstorm holding screen with Go back to Setup. The full v1 Stage sequence above remains the target.
- REST JSON API plus one SSE stream per Experiment.
  - Events are notifications only, telling clients what to refetch: `stage_changed`, `item_updated`, `cluster_updated`, `participant_status`, `confidence_updated`, …
  - SSE subscribers are kept in memory, behind a broadcast interface so they can later be moved to Postgres LISTEN/NOTIFY or Redis.

### Frontend
- Vite, React, strict TypeScript, managed with pnpm.
- The bundled app ships with the backend and uses unversioned `/api`. Generate OpenAPI and the [Hey API](https://heyapi.dev) TypeScript client with TanStack Query options before frontend checks. Both generated artifacts stay outside Git.
- [Personal links](./docs/design/setup.md#usage) establish a tab-scoped identity in `sessionStorage`. During stream interruptions the app shows reconnecting, keeps HTTP actions available and refreshes active views on reconnect.
- dnd-kit for dragging in Clustering, D3 drawing to SVG for the charts.
- Facilitator screens have a "hide controls" toggle for projecting.

### Data and configuration
- `CHOOSER_DATA_DIR` (default `./data`) holds `chooser.db` and `exports/`.
- Environment variables, loaded from `.env` (git-ignored):
  - `OPENROUTER_API_KEY`
  - `CHOOSER_LLM_REMOTE_MODEL` (e.g. `openrouter/<vendor>/<model>`)
  - `CHOOSER_LLM_REASONING_EFFORT` (default `medium`)
  - `CHOOSER_LLM_LOCAL_MODEL`, `CHOOSER_LLM_LOCAL_API_BASE` (optional)
- A **Template** holds Axes, the default minimum Quota and whether AI clustering is allowed. Templates are stored in SQLite and can be created from scratch or from an existing Experiment. No templates are built in.

### Export
See [ADR 0003](./docs/adr/0003-exports-rendered-in-browser.md).

- Created only when a Facilitator presses Export.
- The browser serializes the SVGs it has drawn and sends them to the backend, which writes `exports/<experiment>/<timestamp>/` containing:
  - a self-contained `report.html`
  - the individual `*.svg` files
  - `scores.csv`

### Quality
- **Git hooks**, run with [prek](https://github.com/j178/prek) (a dev dependency in `backend/`) from `.pre-commit-config.yaml`: ruff (lint and format), ty, Bandit, oxlint (type-aware), Prettier, `tsc --noEmit`.
- **GitHub Actions** (on pull requests and pushes to main):
  - `uv run --project backend prek run --all-files`
  - pytest with Hypothesis, with a 90% backend coverage gate
  - Vitest; frontend coverage is reported but not enforced
  - Playwright end-to-end tests, including a full multi-person meeting (one Facilitator and several Participants through every Stage)
  - Dependency audit with both `uvx pip-audit` and `uv audit` (preview). pip-audit is dropped once `uv audit` is stable.
- A ranking simulation harness (made-up true scores and noisy simulated Participants) checks that each production strategy recovers the true order and beats the baseline strategies, for example a mean τ ≥ 0.8 within 10 Judgements per Participant for 10 closely spaced Candidates (see [docs/design/ranking.md](./docs/design/ranking.md#testing)). The same harness can later replay real Experiments.

## Out of scope for v1

Accounts, asynchronous mode, anchor Candidates, disagreement measures, per-person result views, prompt optimization, a dedicated Presenter view, mobile-first design, mutmut, Schemathesis.
