"""Drives Setup in tests: two Axes, and adding a Participant and finding them through their link."""

from chooser.setup import AddParticipant, AxisConfig, Configure, Me, Person, Setup

SAD = AxisConfig("sad", "Which made you more sad?", "Not sad", "Very sad")
MAD = AxisConfig("mad", "Which made you more mad?", "Calm", "Furious", desirable="low")


def token_of(people: tuple[Person, ...], participant: str) -> str:
    """A link from a Facilitator's view."""
    token = next(p.token for p in people if p.id == participant)
    if token is None:
        raise AssertionError(f"{participant}'s link is hidden: this view isn't a Facilitator's")
    return token


def add(setup: Setup, facilitator: Me, name: str, *, as_facilitator: bool = False) -> Me:
    """Adds a Participant and opens their link. Their id is their lowercased name."""
    view = setup.change(facilitator, AddParticipant(name, facilitator=as_facilitator))
    return setup.who(token_of(view.people, name.lower()), facilitator.experiment)


def allow_ai(setup: Setup, facilitator: Me) -> None:
    """Turns AI clustering on, keeping the rest of the Config."""
    view = setup.view(facilitator)
    setup.change(facilitator, Configure(view.config.__replace__(ai_clustering_allowed=True), revision=view.config_revision))
