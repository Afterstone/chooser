import pytest
from sqlalchemy import Engine

from chooser.db import transaction
from chooser.events import Event
from chooser.setup import Config, Configure, Consent, Invalid, Join, Me, NotFound, NotSetup, RemoveParticipant, SetRole, Setup, ai_consent
from chooser.stage import Stages

from ..builder import T0, add_item
from .builder import SAD, add, allow_ai


def test_a_contributor_must_answer_when_ai_clustering_is_allowed_and_a_remote_provider_is_configured(
    setup: Setup, ann: Me, events: list[tuple[str, Event]]
) -> None:
    allow_ai(setup, ann)
    bob = add(setup, ann, "Bob")
    assert setup.view(bob).me.consent_needed
    events.clear()

    with pytest.raises(Invalid) as raised:
        setup.change(bob, Join())

    assert raised.value.problems == ("ai_consent: required",)
    assert raised.value.view is not None
    assert not raised.value.view.me.joined
    assert events == []
    me = setup.change(bob, Join(ai_consent=False)).me
    assert (me.joined, me.ai_consent, me.consent_needed) == (True, False, False)


def test_no_one_is_asked_while_ai_clustering_is_not_allowed(setup: Setup, ann: Me) -> None:
    me = setup.change(ann, Join(ai_consent=True)).me

    assert (me.joined, me.ai_consent, me.consent_needed) == (True, None, False)


def test_no_one_is_asked_without_a_remote_provider(engine: Engine, ann: Me) -> None:
    local = Setup(engine, lambda _e, _ev: None, lambda: T0, ai_provider=None)
    allow_ai(local, ann)

    view = local.change(ann, Join(ai_consent=True))

    assert (view.me.ai_consent, view.me.consent_needed, view.ai_provider) == (None, False, None)


def test_a_facilitator_who_opted_out_of_contributing_is_not_asked(setup: Setup, ann: Me) -> None:
    allow_ai(setup, ann)
    setup.change(ann, SetRole("ann", facilitator=True, contributing=False))

    me = setup.change(ann, Join(ai_consent=True)).me

    assert (me.joined, me.ai_consent, me.consent_needed) == (True, None, False)


def test_someone_who_joined_before_ai_clustering_was_allowed_is_asked_then(setup: Setup, ann: Me) -> None:
    setup.change(ann, Configure(Config((SAD,)), revision=0))
    setup.change(ann, Join())

    allow_ai(setup, ann)

    assert setup.view(ann).me.consent_needed
    assert setup.change(ann, Join(ai_consent=True)).me.ai_consent is True


def test_a_contributor_may_change_their_answer_in_setup_without_telling_anyone(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    allow_ai(setup, ann)
    setup.change(ann, Join(ai_consent=True))
    events.clear()

    assert setup.change(ann, Join(ai_consent=False)).me.ai_consent is False
    assert events == []


def in_brainstorm_having_consented(setup: Setup, stages: Stages, ann: Me) -> None:
    setup.change(ann, Configure(Config((SAD,), ai_clustering_allowed=True), revision=0))
    setup.change(ann, Join(ai_consent=True))
    stages.move("exp", "brainstorm", 0)


@pytest.mark.parametrize("answer", [None, True])
def test_after_setup_a_rejoin_with_no_answer_or_the_same_one_keeps_the_answer(
    setup: Setup, stages: Stages, ann: Me, events: list[tuple[str, Event]], answer: bool | None
) -> None:
    in_brainstorm_having_consented(setup, stages, ann)
    events.clear()

    assert setup.change(ann, Join(ai_consent=answer)).me.ai_consent is True
    assert events == []


def test_after_setup_a_different_answer_is_refused(setup: Setup, stages: Stages, ann: Me, events: list[tuple[str, Event]]) -> None:
    in_brainstorm_having_consented(setup, stages, ann)
    events.clear()

    with pytest.raises(NotSetup) as raised:
        setup.change(ann, Join(ai_consent=False))

    assert raised.value.view == setup.view(ann)
    assert setup.view(ann).me.ai_consent is True
    assert events == []


def lobby_with_answers(setup: Setup, ann: Me, answers: dict[str, bool | None]) -> dict[str, Me]:
    """Ann and one Contributor per answer; None leaves that one joined without answering, before AI clustering was allowed."""
    setup.change(ann, Configure(Config((SAD,)), revision=0))
    people = {name: add(setup, ann, name) for name in answers}
    for name, answer in answers.items():
        if answer is None:
            setup.change(people[name], Join())
    allow_ai(setup, ann)
    setup.change(ann, Join(ai_consent=True))
    for name, answer in answers.items():
        if answer is not None:
            setup.change(people[name], Join(ai_consent=answer))
    return people


def test_facilitators_see_only_how_many_contributors_consented_and_only_after_setup(setup: Setup, stages: Stages, ann: Me) -> None:
    people = lobby_with_answers(setup, ann, {"Bob": True, "Cat": False, "Dan": None})
    assert setup.view(ann).consent is None

    stages.move("exp", "brainstorm", 0)

    assert setup.view(ann).consent == Consent(given=2, of=4, remote_allowed=False)
    assert setup.view(people["Bob"]).consent is None


def test_the_remote_backend_is_allowed_once_every_contributor_consented(setup: Setup, stages: Stages, ann: Me) -> None:
    lobby_with_answers(setup, ann, {"Bob": True})
    stages.move("exp", "brainstorm", 0)

    assert setup.view(ann).consent == Consent(given=2, of=2, remote_allowed=True)


def test_a_facilitator_who_opted_out_is_not_counted(setup: Setup, stages: Stages, ann: Me) -> None:
    lobby_with_answers(setup, ann, {"Bob": True})
    setup.change(ann, SetRole("ann", facilitator=True, contributing=False))
    stages.move("exp", "brainstorm", 0)

    assert setup.view(ann).consent == Consent(given=1, of=1, remote_allowed=True)


def test_the_remote_backend_is_not_allowed_without_a_remote_provider_even_with_everyones_consent(engine: Engine, setup: Setup, stages: Stages, ann: Me) -> None:
    lobby_with_answers(setup, ann, {"Bob": True})
    stages.move("exp", "brainstorm", 0)
    local = Setup(engine, lambda _e, _ev: None, lambda: T0, ai_provider=None)

    assert local.view(ann).consent == Consent(given=2, of=2, remote_allowed=False)


@pytest.mark.parametrize(
    ("answer", "wrote", "remote_allowed"),
    [(False, True, False), (None, True, False), (True, True, True), (False, False, True)],
    ids=["declined-author", "unanswered-author", "consenting-author", "declined-non-author"],
)
def test_removing_an_author_who_did_not_consent_blocks_the_remote_backend_for_good(  # noqa: PLR0913 - four fixtures and three parameters
    engine: Engine, setup: Setup, stages: Stages, ann: Me, answer: bool | None, *, wrote: bool, remote_allowed: bool
) -> None:
    lobby_with_answers(setup, ann, {"Bob": answer})
    if wrote:
        add_item(engine, "coffee", author="bob")

    setup.change(ann, RemoveParticipant("bob"))
    stages.move("exp", "brainstorm", 0)

    assert setup.view(ann).consent == Consent(given=1, of=1, remote_allowed=remote_allowed)


def test_opting_out_a_facilitator_who_wrote_without_consenting_blocks_the_remote_backend(engine: Engine, setup: Setup, stages: Stages, ann: Me) -> None:
    people = lobby_with_answers(setup, ann, {"Bob": True})
    cat = add(setup, ann, "Cat", as_facilitator=True)
    setup.change(cat, Join(ai_consent=False))
    add_item(engine, "coffee", author="cat")

    setup.change(ann, SetRole("cat", facilitator=True, contributing=False))
    stages.move("exp", "brainstorm", 0)

    assert setup.view(ann).consent == Consent(given=2, of=2, remote_allowed=False)
    assert setup.view(people["Bob"]).consent is None


def test_clustering_reads_the_counts_inside_its_own_transaction(engine: Engine, setup: Setup, stages: Stages, ann: Me) -> None:
    lobby_with_answers(setup, ann, {"Bob": True, "Cat": False})
    stages.move("exp", "brainstorm", 0)

    with transaction(engine, write=True) as session:
        assert ai_consent(session, "exp", "Test AI") == Consent(given=2, of=3, remote_allowed=False) == setup.view(ann).consent
        with pytest.raises(NotFound):
            ai_consent(session, "missing", "Test AI")
