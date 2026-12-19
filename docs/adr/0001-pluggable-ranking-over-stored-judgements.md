# Pluggable ranking strategies over a strategy-neutral Judgement log

Ranking is done by an interchangeable **ranking strategy** behind one interface: given the stored Judgements for an Axis it fits a model, returns each Candidate's score with uncertainty and a confidence measure for the Axis, and picks the next Comparison to put to a Participant. The first strategy is a Bayesian Bradley-Terry model (Gaussian prior, so it gives sensible scores and uncertainty after few Judgements) with active pair selection, chosen over plain maximum-likelihood Bradley-Terry and Elo because results must settle quickly with fewer than ten Participants.

Every Comparison served and every Judgement given is stored as raw data that belongs to no particular strategy. Each Comparison records which strategy (and version) chose it and when. That way any strategy can be refitted on any Experiment's history, and pair selection can be replayed offline.

## Consequences

- Adaptive pair selection means the pairs are not a random sample. Likelihood-based models (Bradley-Terry, Thurstone, TrueSkill-style) are still valid on data picked by another strategy, because the choice of pair depends only on Judgements already observed. Counting-based methods (win rates, Borda counts) are biased by it. A strategy has to declare whether it can be fitted on data it didn't select itself, and the offline evaluation has to take this into account.
- Comparisons that were served but never answered stay in the log, so a strategy can tell an unanswered pair apart from one that was never asked.
