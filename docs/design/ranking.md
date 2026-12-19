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
    reuse: ServedId | None              # set: show this outstanding Comparison again, insert nothing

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
```

### Invariants

- **One Axis per log.** A strategy never sees two Axes at once.
- **`fit` is pure.** The same `AxisLog` always gives the same `scores` and `confidence`. Posterior sampling for Confidence is seeded from `log.fingerprint()`, so Confidence doesn't move between refetches unless the log has changed. Callers can cache a `Fit` by fingerprint.
- **`next_comparison` is pure in `(log, p, now, rng)`.** The randomness source is passed in so the harness and replays are deterministic.
- **Skips** never affect `scores`. They show up only in `skip_share`, and they don't count toward the Quota (`answered_count`).
- **Outstanding Comparisons:**
  - If `p` already has an outstanding Comparison on this Axis, `next_comparison` returns it again via `Pick.reuse`. This handles reloads and rejoins.
  - It avoids Comparisons that are outstanding for other Participants and younger than the strategy's TTL.
  - It doesn't serve `p` a Comparison that `p` has already Skipped.
- **Overlap:** at least about 10% of Comparisons are also put to another Participant, so disagreement can be measured later. Active selection already does this on its own (about 16% at the Quota in the simulation harness), so there is no separate overlap mechanism. A harness test keeps it from regressing.
- **Group model:** every Participant's Judgements feed one group model, which is used to choose everyone's next Comparison.
- **Returns `None`** only when there are fewer than 2 Candidates. Comparisons are otherwise served without limit.
- **Quota:** `suggested_quota` depends only on its arguments. The caller fixes the Quota when Judging starts as `max(suggested_quota(n, m), facilitator_minimum)`.

### Ordering constraint

For a given Axis, the caller runs "build `AxisLog` → `fit` → `next_comparison` → insert `Served` (unless `reuse` is set)" as one serialised step, using a lock per (Experiment, Axis) or `BEGIN IMMEDIATE`. Without it, two Participants asking at the same moment can be served the same Comparison. The module documents this rule but can't enforce it.

### Error modes

- `ValueError` if the log references a Candidate that is not in `candidates`, if `a == b`, or if `outcome` and `judged_at` disagree.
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
  - leaving out Comparisons that are outstanding for someone else, and Comparisons the Participant has Skipped, unless nothing else is left;
  - randomising which Candidate is shown as a and which as b.
- **The default Quota formula:** ⌈√(n(n−1)/2)⌉.

The TTL (default 2 minutes) is a constructor parameter on each strategy, not an argument to the calls.

## Adapters

| Strategy | Picks Comparisons | Scores | `accepts_foreign_data` | Role |
|---|---|---|---|---|
| `BayesianBradleyTerry` | Active selection on the group posterior | Bayesian Bradley-Terry | True | Production |
| `UniformRandom` | Uniformly at random, avoiding outstanding and repeated Comparisons | The same Bradley-Terry fit | True | Harness baseline, and a fallback during a meeting |

Both strategies use the same scoring, so the harness compares only the Comparison picking. Active selection must recover the true order better than `UniformRandom` does with the same number of Judgements. A registry `Mapping[str, RankingStrategy]` turns stored strategy names back into strategies for replay. It is wiring and not part of the interface.

## Testing

- Tests go through `fit`, `Fit` and `AxisLog` only. The internal pieces (MAP fit, sampling, selection) are not tested directly.
- Hypothesis generates `AxisLog`s to check the invariants: determinism, Skips not moving scores, reuse of outstanding Comparisons, Confidence staying in 0..1, and the error modes.
- The simulation harness uses 10 Candidates 0.44 logits apart and 6 Participants who answer by Bradley-Terry odds. It checks that:
  - `BayesianBradleyTerry` reaches a mean τ ≥ 0.8 over 20 seeds within 10 Judgements per Participant. At the √ Quota (7 each) it reaches about 0.75, because Candidates this close are hard to tell apart.
  - `BayesianBradleyTerry` beats `UniformRandom` at the Quota, over 200 runs that use the same seed for both.
  - at least 10% of Comparisons are also put to another Participant.

## Left out on purpose

| Left out | Why |
|---|---|
| `Posterior.sample()`, anchor priors, per-Participant fits | They serve anchor Candidates and disagreement measures, which are out of scope for v1. With only one use each, nothing varies across those seams yet. |
| Separate `assess(log)` and `choose(log, …)` | Two fits per Judging request. `fit(log.as_of(t))` already covers "what would this strategy have picked here?". |
| A module-level default `rank(log)` | It saves the caller one line and hides which strategy is running. |
| `suggested_quota` on `Fit` | It would mean fitting an empty log just to read a number. |
| Skip counting and outstanding tracking on each strategy | Every strategy would compute them identically, so they live once on `AxisLog`. |
| Cross-Axis correlation in ellipses | Each Axis is fitted on its own, as the spec requires. |
