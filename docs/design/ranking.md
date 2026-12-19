# Ranking strategy module

The interface of the ranking module described in [SPEC.md § Ranking](../../SPEC.md#ranking) and [ADR 0001](../adr/0001-pluggable-ranking-over-stored-judgements.md). Terms follow [GLOSSARY.md](../../GLOSSARY.md).

The design combines four drafts. It takes the single fitted object from the "minimal" draft and puts the facts every strategy shares on the log, as the "pure function" draft did.

## Callers

1. **Judging request handler:** gives Participant P the next Comparison on Axis X, and shows P's Quota progress and the Axis's Confidence.
2. **Results:** shows each Candidate's mean and variance per Axis, for the 1D lists and the uncertainty ellipses, and fades Candidates that were mostly Skipped.
3. **Simulation harness:** uses synthetic true scores and noisy simulated Participants. It also replays real Experiments.

## Interface

```python
CandidateId = ParticipantId = ServedId = str
Outcome = Literal["a", "b", "skip"]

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
    outcome: Outcome | None = None      # None means served but not answered yet (outstanding)
    judged_at: datetime | None = None   # None if and only if outcome is None
    candidates: frozenset[CandidateId]  # property: the two Candidates, whichever was shown as a
    answered: bool                      # property: judged A or B (a Skip is not an answer)

@dataclass(frozen=True)
class AxisLog:
    """Everything stored for one Axis. Belongs to no strategy."""
    candidates: tuple[CandidateId, ...]
    served: tuple[Served, ...]          # ordered by served_at

    def as_of(self, t: datetime) -> "AxisLog": ...          # the log as it was at time t (replay)
    def fingerprint(self) -> str: ...                       # stable hash of the contents
    def skip_share(self) -> Mapping[CandidateId, float]: ...  # Skips ÷ Judgements involving the Candidate
    def answered_count(self, p: ParticipantId) -> int: ...  # A/B Judgements by p; Skips excluded (Quota progress)
    def outstanding(self, now: datetime, ttl: timedelta) -> tuple[Served, ...]: ...
    def outstanding_for(self, p: ParticipantId) -> Served | None: ...  # p's own, whatever its age
    def put_to(self, p: ParticipantId) -> tuple[Served, ...]: ...
    def skipped_by(self, p: ParticipantId) -> tuple[Served, ...]: ...
    def judged_by_others(self, p: ParticipantId) -> tuple[Served, ...]: ...  # A/B Judgements by anyone but p

@dataclass(frozen=True)
class Score:
    mean: float
    variance: float

@dataclass(frozen=True)
class Pick:
    a: CandidateId
    b: CandidateId
    strategy: str                       # stamped by the strategy, stored as given
    version: str
    reuse: ServedId | None = None       # set: show this outstanding Comparison again, insert nothing

class Fit(Protocol):
    """One Axis, fitted. Never persisted."""
    scores: Mapping[CandidateId, Score]
    confidence: float                   # expected Kendall-τ, 0..1, computed lazily
    def next_comparison(self, p: ParticipantId, now: datetime,
                        rng: np.random.Generator) -> Pick | None: ...

class RankingStrategy(Protocol):
    name: str
    version: str
    accepts_foreign_data: bool
    def suggested_quota(self, n_candidates: int, n_participants: int) -> int: ...
    def fit(self, log: AxisLog) -> Fit: ...

class ForeignDataError(Exception): ...
```

### Invariants

- **One Axis per log.** A strategy never sees two Axes at once.
- **`fit` is pure.** The same `AxisLog` always gives the same `scores` and `confidence`. Posterior sampling for Confidence is seeded from `log.fingerprint()`, so Confidence doesn't move between refetches unless the log has changed. Callers can cache a `Fit` by fingerprint.
- **`next_comparison` is pure in `(log, p, now, rng)`.** The randomness source is passed in so the harness and replays are deterministic.
- **Skips** never affect `scores`. They show up only in `skip_share`, and they don't count toward the Quota (`answered_count`).
- **Outstanding Comparisons:**
  - If `p` already has an outstanding Comparison on this Axis, `next_comparison` returns it again via `Pick.reuse`, however old it is. This handles reloads and rejoins. If there are several (only possible when the ordering constraint below is broken), the latest is returned.
  - The TTL applies only to other Participants: Comparisons outstanding for someone else are avoided while they are younger than the strategy's TTL.
- **Fallback order:** both strategies choose from the first of these sets that isn't empty, relaxing one rule at a time:
  1. two Candidates that are not outstanding for someone else, not already put to `p`, and not Skipped by `p`;
  2. then also those outstanding for someone else;
  3. then also those already put to `p`;
  4. then also those `p` Skipped.

  Serving the same two Candidates to two people at once is harmless. Putting them to the same person twice mostly repeats that person's opinion, and serving them again after a Skip is what annoys people.
- **Overlap:** on a deliberate share of picks (`overlap_rate`, default 0.1), the strategy chooses from the step-1 set restricted to two Candidates that another Participant has already judged, so disagreement can be measured later. If that set is empty, for example early in a meeting, the pick is made as usual. Overlap counts Judgements, not serves: Candidates served to someone who never answered give no disagreement data. Active selection alone gives no overlap when there are more possible Comparisons than Judgements (for example 10 Candidates and 3 Participants).
- **Group model:** every Participant's Judgements feed one group model, which is used to choose everyone's next Comparison.
- **Returns `None`** only when there are fewer than 2 Candidates. Comparisons are otherwise served without limit.
- **Quota:** `suggested_quota` depends only on its arguments. The caller fixes the Quota when Judging starts as `max(suggested_quota(n, m), facilitator_minimum)`. The suggestion is a floor, not tuned to a τ target: Comparisons are served without limit, Confidence is shown separately, and the Facilitator can raise the minimum.

### Ordering constraint

For a given Axis, the caller runs "build `AxisLog` → `fit` → `next_comparison` → insert `Served` (unless `reuse` is set)" as one serialised step, using a lock per (Experiment, Axis) or `BEGIN IMMEDIATE`. Without it, two Participants asking at the same moment can be served the same Comparison. The module documents this rule but can't enforce it. The [Judging module](judging.md) enforces it.

### Error modes

- `ValueError` if the log references a Candidate that is not in `candidates`, if `a == b`, if `outcome` and `judged_at` disagree, or if `served` is not ordered by `served_at` (`fingerprint` depends on the order).
- `ForeignDataError` from `fit` if `accepts_foreign_data` is False and the log contains Comparisons chosen by another strategy. Both v1 strategies accept foreign data.
- An empty log is valid. It gives prior scores and a Confidence near 0. With fewer than 2 Candidates, Confidence is 1.0.

### Performance

The expected scale is n ≤ 50 Candidates, fewer than 10 Participants and a few thousand Judgements.
- `fit`: a few ms (Newton steps on an n×n Hessian).
- `confidence`: about 200 posterior draws, roughly 10 ms, paid only when read.
- `next_comparison`: scores at most about 1,225 possible Comparisons, a few ms.

Refitting on every request is intended. Nothing is updated incrementally.

## Usage

```python
# Judging request handler
async with axis_lock(experiment.id, axis.id):
    log = repo.axis_log(axis.id)
    fit = strategy.fit(log)
    pick = fit.next_comparison(participant.id, now, rng)
    if pick and not pick.reuse:
        repo.insert_served(axis.id, participant.id, pick, served_at=now)
progress = log.answered_count(participant.id)     # compared with experiment.quota
confidence = fit.confidence

# Results
log = repo.axis_log(axis.id)
scores = strategy.fit(log).scores                 # 1D list, ellipse radii from sqrt(variance)
faded = {c for c, s in log.skip_share().items() if s > 0.5}

# Simulation harness (chooser.ranking.simulation)
log = simulate(strategy, true_scores, participants, judgements_each=10, rng=rng)
scores = strategy.fit(log).scores  # compared with true_scores by Kendall-τ

# Replay: refit any strategy that accepts the log, at any point in time
strategy.fit(real_log.as_of(t))
```

## Hidden behind the interface

- **The model:** Bradley-Terry likelihood with a Gaussian prior, fitted to a MAP estimate by Newton's method. The Laplace posterior comes from the inverse Hessian, and the prior fixes the overall offset of the scores.
- **Confidence:** posterior sampling and expected Kendall-τ against the MAP ordering.
- **Active selection:**
  - expected information gain, roughly p(1−p)·Var(difference), under the group posterior;
  - the fallback order and the overlap policy;
  - randomising which Candidate is shown as a and which as b.
- **The default Quota formula:** ⌈√(n(n−1)/2)⌉.

The TTL (default 2 minutes) and `overlap_rate` (default 0.1) are constructor parameters on each strategy, not arguments to the calls.

## Adapters

| Strategy | Picks Comparisons | Scores | `accepts_foreign_data` | Role |
|---|---|---|---|---|
| `BayesianBradleyTerry` | The most informative under the group posterior, within the fallback order | Bayesian Bradley-Terry | True | Production |
| `UniformRandom` | Uniformly at random, within the same fallback order | The same Bradley-Terry fit | True | Harness baseline, and a fallback during a meeting |

Both strategies use the same scoring, fallback order and overlap policy, so the harness compares only the final choice. Every production strategy must recover the true order better than every baseline does with the same number of Judgements. Baselines may reach the τ target, but nothing expects them to. Which strategies count as production and which as baselines is decided in the harness, not on the interface. A registry `Mapping[str, RankingStrategy]` turns stored strategy names back into strategies for replay. It is wiring and not part of the interface.

## Testing

- Tests go through `fit`, `Fit`, `AxisLog` and `suggested_quota` only. The internal pieces (MAP fit, sampling, selection) are not tested directly.
- Hypothesis generates `AxisLog`s to check the invariants: determinism of `scores` and `confidence`, Skips not moving scores, reuse of outstanding Comparisons, the fallback order, and Confidence staying in 0..1.
- The error modes are specific invalid inputs, so they are tested by example.
- The overlap policy is tested by example: with `overlap_rate=1.0` every pick comes from the overlap set when it isn't empty, and is made as usual when it is empty.
- The simulation harness keeps lists of production strategies and baselines. Participants answer by Bradley-Terry odds. It checks that:
  - every production strategy reaches a mean τ ≥ 0.8 over 20 seeds within 10 Judgements per Participant, for 10 Candidates 0.44 logits apart and 6 Participants. At the √ Quota (7 each) `BayesianBradleyTerry` reaches about 0.75, because Candidates this close are hard to tell apart.
  - every production strategy beats every baseline at the Quota, over 200 runs that use the same seed for both.
  - for 5, 10 and 20 Candidates with 3, 6 and 9 Participants at the Quota, on average over 20 seeds per setup at least 8% of Judgements are on two Candidates another Participant has also judged. This is slightly below `overlap_rate`, because nothing can overlap before anyone has judged.

## Left out on purpose

| Left out | Why |
|---|---|
| `Posterior.sample()`, anchor priors, per-Participant fits | They serve anchor Candidates and disagreement measures, which are out of scope for v1. With only one use each, nothing varies across those seams yet. |
| Separate `assess(log)` and `choose(log, …)` | Two fits per Judging request. `fit(log.as_of(t))` already covers "what would this strategy have picked here?". |
| A module-level default `rank(log)` | It saves the caller one line and hides which strategy is running. |
| `suggested_quota` on `Fit` | It would mean fitting an empty log just to read a number. |
| Skip counting, outstanding tracking and per-Participant history on each strategy | Every strategy would compute them identically, so they live once on `AxisLog`. |
| Cross-Axis correlation in ellipses | Each Axis is fitted on its own, as the spec requires. |
| Spreading Candidates across each Participant's Comparisons | Active selection on the group model already spreads Candidates across the group. Balancing them for each person is revisited if Participants see the same Candidate too often. |
