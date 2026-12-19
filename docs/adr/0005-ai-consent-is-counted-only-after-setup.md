# AI Consent is fixed after Setup and shown only as a count

Only **Contributors** are asked for AI Consent, because only their Items can be sent. They can change it during Setup, and it is fixed once Setup ends. Facilitators see the count of yeses from Brainstorm onwards, never during Setup. If the Items of someone who didn't consent can no longer be counted, because that person was removed or opted out of contributing, the Experiment can never use the remote AI backend again. Together these stop a Facilitator from working out who declined by watching the count change, and guarantee that no Item reaches the remote AI without its author's consent.

## Considered Options

- **Showing the count during Setup**: rejected. People join one at a time, so each change in the count would reveal one person's answer.
- **Consent that can change in any Stage**: rejected. The count is visible from Brainstorm onwards, so a change would show who changed their mind, and it could change under a running Clustering job.
- **Consent fixed at the first Join**: rejected. A Participant who misclicks, or a Facilitator who turns AI clustering on after people have joined, needs a way to answer again during Setup.
- **Asking every Participant, Facilitators who opted out included**: rejected. They write no Items, so a no from them would block the remote AI for nothing.

## Consequences

- A small leak is accepted. Going back to Setup, adding exactly one Participant and comparing the count after Advance reveals that person's answer. It is documented rather than hidden behind added noise.
- "5 of 5 consented, remote unavailable" lets a Facilitator infer that someone was removed or opted out after declining and writing an Item. This leaks less than sending their Items anyway, or refusing the removal.
