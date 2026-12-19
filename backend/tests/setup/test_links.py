import re

import pytest

from chooser.setup import Me, Setup, UnknownLink


def test_the_creator_of_an_experiment_is_a_contributing_facilitator_who_has_not_joined(setup: Setup) -> None:
    created = setup.create("Exp", "Ann")

    assert setup.who(created.token, created.experiment) == Me(
        experiment="exp", participant="ann", name="Ann", facilitator=True, contributing=True, joined=False, ai_consent=None, consent_needed=False
    )


def test_an_unknown_token_and_another_experiments_token_are_the_same_unknown_link(setup: Setup) -> None:
    ours = setup.create("Exp", "Ann")
    theirs = setup.create("Other", "Dan")

    with pytest.raises(UnknownLink) as unknown:
        setup.who("not-a-token", ours.experiment)
    with pytest.raises(UnknownLink) as foreign:
        setup.who(theirs.token, ours.experiment)
    with pytest.raises(UnknownLink) as no_experiment:
        setup.who(ours.token, "missing")

    assert unknown.value.view is foreign.value.view is no_experiment.value.view is None


def test_every_link_has_its_own_256_bit_url_safe_token(setup: Setup) -> None:
    tokens = {setup.create(f"Exp {i}", f"Ann {i}").token for i in range(20)}

    assert len(tokens) == 20
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{43}", t) for t in tokens)
