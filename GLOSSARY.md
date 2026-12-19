# Chooser

A tool for a group to rank a set of things on several criteria at once, by answering repeated "A or B?" questions, and to see the combined result plotted as 2D matrices.

## Language

### Setup

**Experiment**:
One self-contained ranking exercise: its **Items**, **Axes**, **Participants** and the **Judgements** collected for them.
_Avoid_: Session, board, retro

**Template**:
A saved **Experiment** configuration that a **Facilitator** can start new **Experiments** from.
_Avoid_: Preset, blueprint

**Item**:
One thing written for an **Experiment** by a **Contributor**, such as a single retro note.
_Avoid_: Entry, card, submission, answer

**Cluster**:
A named group of two or more similar **Items** that is ranked as a single **Candidate**.
_Avoid_: Group, category, bucket

**Candidate**:
A thing that is compared during **Judging** and placed on a **Matrix**: either a **Cluster** or a single unclustered **Item**.
_Avoid_: Option, contender, entry

**Axis**:
One criterion along which the **Candidates** of an **Experiment** are ranked, with a label for each end and a statement of which end is desirable.
_Avoid_: Dimension, variable, criteria

**Prompt**:
The question shown to a **Participant** for an **Axis**, e.g. "Which made you more sad?".
_Avoid_: Question text, label

### People

**Participant**:
A person added to an **Experiment** by a **Facilitator** during **Setup**, who **Joins** through their **Link**.
_Avoid_: User, voter, member

**Contributor**:
A **Participant** who writes **Items**, gives **Endorsements** and makes **Judgements**: every **Participant** except a **Facilitator** who has opted out of contributing.
_Avoid_: Voter, active participant

**Link**:
A **Participant**'s personal secret URL, which is the only thing that identifies them in an **Experiment**; whoever holds it has that **Participant**'s powers.
_Avoid_: Invite, token, login

**Join**:
A **Participant** opening their **Link** for the first time and giving their **AI Consent**, if it is asked; coming back later through the same **Link** is not a new Join.
_Avoid_: Register, sign up, check in

**AI Consent**:
A **Contributor**'s yes or no to their **Items** being sent to an external AI service during **Clustering**, given when they **Join** and fixed once **Setup** ends.
_Avoid_: Opt-in, permission

**Facilitator**:
A **Participant** who also runs the **Experiment**, with the final say on **Items**, **Clusters** and moving between **Stages**; an **Experiment** may have several, and each is a **Contributor** unless they opt out.
_Avoid_: Admin, owner, moderator

**Host**:
The person running Chooser on their own machine, the only one who can create and list **Experiments** and **Templates**; inside an **Experiment** they are just a **Participant** holding a **Link**.
_Avoid_: Admin, server owner

### Lifecycle

**Stage**:
The step of its lifecycle an **Experiment** is currently in: **Setup**, **Brainstorm**, **Review**, **Clustering**, **Judging** or **Results**.
_Avoid_: Phase, step, status

**Setup**:
The **Stage** in which **Facilitators** configure **Axes** and add **Participants**, who **Join** and, if they are **Contributors**, give their **AI Consent**.

**Brainstorm**:
The **Stage** in which everyone writes **Items** privately, seeing only their own.

**Review**:
The **Stage** in which all **Items** are visible, **Participants** give **Endorsements**, and the **Facilitator** marks each **Item** **Accepted** or **Rejected**.

**Clustering**:
The **Stage** in which **Accepted** **Items** are grouped into **Clusters**, producing the **Candidates**.

**Judging**:
The **Stage** in which **Participants** answer **Comparisons**; the set of **Candidates** is locked.

**Results**:
The **Stage** in which the combined ranking is shown as **Matrices**.

**Advance**:
A **Facilitator** moving an **Experiment** from its **Stage** to the next one.
_Avoid_: Proceed, next, continue

**Go back**:
A **Facilitator** moving an **Experiment** to an earlier **Stage**. Setup can't be reached from Judging or Results.
_Avoid_: Rewind, revert, undo

### Review

**Endorsement**:
A **Participant**'s ✅ or ❌ on an **Item** during **Review**, advising the **Facilitator**.
_Avoid_: Vote, approval, like

**Pending**:
An **Item** that is neither **Accepted** nor **Rejected**.
_Avoid_: Undecided, open, new

**Accepted**:
The **Facilitator**'s final decision that an **Item** goes on to **Clustering**; editing the **Item** revokes it.

**Rejected**:
The **Facilitator**'s final decision that an **Item** is left out of the rest of the **Experiment**.

### Judging

**Comparison**:
A single "A or B?" question about two **Candidates** on one **Axis**, put to one **Participant**.
_Avoid_: Matchup, pair, duel

**Outstanding**:
A **Comparison** that has been put to a **Participant** but not yet answered.
_Avoid_: Open, pending, unanswered

**Judgement**:
A **Participant**'s answer to a **Comparison**: A, B, or **Skip**.
_Avoid_: Vote, answer, response

**Skip**:
A **Judgement** stating that the **Comparison** can't be meaningfully answered.
_Avoid_: Pass, abstain, tie

**Quota**:
The minimum number of answered **Judgements** (A or B; a **Skip** does not count) each **Participant** must give on each **Axis**, fixed when **Judging** starts: suggested by the ranking method, but never below the minimum set by the **Facilitator**.
_Avoid_: Target, budget, limit

**Done**:
A **Participant**'s own mark that they have finished with an **Axis** for now, which they can clear until **Results**. It is independent of whether their **Quota** has been met.
_Avoid_: Finished, complete, submitted

**Confidence**:
How settled the group's ordering of **Candidates** on an **Axis** is, from 0 to 1. It is independent of whether any **Quota** has been met.
_Avoid_: Certainty, convergence, agreement

### Results

**Matrix**:
A 2D plot placing every **Candidate** by its relative position on two **Axes**, split into quadrants, with its uncertainty shown.
_Avoid_: Chart, quadrant plot, grid
