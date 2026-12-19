import pytest

from chooser.events import Event
from chooser.setup import AddParticipant, AxisConfig, Config, Configure, Invalid, Join, Me, Setup, StaleConfig

from .builder import MAD, SAD


def test_saving_a_config_adds_its_axes_in_order_and_moves_the_revision_on(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    view = setup.change(ann, Configure(Config((SAD, MAD), minimum_quota=5, ai_clustering_allowed=True), revision=0))

    assert view.config == Config((SAD.__replace__(id="sad"), MAD.__replace__(id="mad")), minimum_quota=5, ai_clustering_allowed=True)
    assert view.config_revision == 1
    assert view == setup.view(ann)
    assert events == [("exp", Event("setup_changed"))]


def test_saving_again_keeps_named_axes_adds_new_ones_deletes_the_rest_and_follows_the_new_order(setup: Setup, ann: Me) -> None:
    first = setup.change(ann, Configure(Config((SAD, MAD)), revision=0))
    sad, _mad = first.config.axes
    glad = AxisConfig("glad", "Which made you more glad?", "Not glad", "Very glad", desirable="high")

    view = setup.change(ann, Configure(Config((glad, sad.__replace__(prompt="Sadder?"))), revision=1))

    assert view.config.axes == (glad.__replace__(id="glad"), sad.__replace__(prompt="Sadder?"))
    assert view.config_revision == 2


def test_saving_the_stored_config_again_changes_nothing_and_tells_no_one_even_from_an_old_revision(
    setup: Setup, ann: Me, events: list[tuple[str, Event]]
) -> None:
    setup.change(ann, Configure(Config((SAD,)), revision=0))
    saved = setup.change(ann, Configure(Config((MAD,)), revision=1))
    events.clear()

    assert setup.change(ann, Configure(saved.config, revision=2)) == saved
    assert setup.change(ann, Configure(saved.config, revision=1)) == saved
    assert events == []


def test_saving_a_different_config_from_an_old_revision_is_stale_and_keeps_the_newer_one(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    newer = setup.change(ann, Configure(Config((SAD,)), revision=0))
    events.clear()

    with pytest.raises(StaleConfig) as raised:
        setup.change(ann, Configure(Config((MAD,)), revision=0))

    assert raised.value.view == newer == setup.view(ann)
    assert events == []


def test_a_double_click_that_adds_an_axis_is_stale_because_the_first_save_gave_it_an_id(setup: Setup, ann: Me) -> None:
    setup.change(ann, Configure(Config((SAD,)), revision=0))

    with pytest.raises(StaleConfig):
        setup.change(ann, Configure(Config((SAD,)), revision=0))


def test_an_invalid_config_lists_every_problem_and_changes_nothing(setup: Setup, ann: Me, events: list[tuple[str, Event]]) -> None:
    before = setup.view(ann)
    config = Config((SAD, AxisConfig(" Sad ", " ", "", "\t"), MAD.__replace__(id="nope")), minimum_quota=1001)

    with pytest.raises(Invalid) as raised:
        setup.change(ann, Configure(config, revision=0))

    assert raised.value.problems == (
        "axes[1].name: duplicate",
        "axes[1].prompt: empty",
        "axes[1].low: empty",
        "axes[1].high: empty",
        "minimum_quota: must be from 0 to 1000",
        "axes[2].id: unknown",
    )
    assert raised.value.view == before == setup.view(ann)
    assert events == []


@pytest.mark.parametrize("minimum_quota", [-1, 1001])
def test_the_minimum_quota_is_from_0_to_1000(setup: Setup, ann: Me, minimum_quota: int) -> None:
    with pytest.raises(Invalid) as raised:
        setup.change(ann, Configure(Config(minimum_quota=minimum_quota), revision=0))

    assert raised.value.problems == ("minimum_quota: must be from 0 to 1000",)


def test_an_axis_of_another_experiment_is_unknown(setup: Setup, ann: Me) -> None:
    other = setup.create("Other", "Dan")
    dan = setup.who(other.token, other.experiment)
    setup.change(dan, Configure(Config((MAD,)), revision=0))

    with pytest.raises(Invalid) as raised:
        setup.change(ann, Configure(Config((MAD.__replace__(id="mad"),)), revision=0))

    assert raised.value.problems == ("axes[0].id: unknown",)


def test_an_empty_axis_name_is_reported_as_empty(setup: Setup, ann: Me) -> None:
    with pytest.raises(Invalid) as raised:
        setup.change(ann, Configure(Config((SAD.__replace__(name=" "),)), revision=0))

    assert raised.value.problems == ("axes[0].name: empty",)


def test_zero_axes_is_a_valid_config(setup: Setup, ann: Me) -> None:
    setup.change(ann, Configure(Config((SAD,)), revision=0))

    assert setup.change(ann, Configure(Config(), revision=1)).config == Config()


def test_roster_changes_and_joins_do_not_make_an_open_config_form_stale(setup: Setup, ann: Me) -> None:
    setup.change(ann, AddParticipant("Bob"))
    setup.change(ann, Join())

    assert setup.change(ann, Configure(Config((SAD,)), revision=0)).config_revision == 1


def test_an_axis_id_given_twice_is_a_duplicate(setup: Setup, ann: Me) -> None:
    (sad,) = setup.change(ann, Configure(Config((SAD,)), revision=0)).config.axes

    with pytest.raises(Invalid) as raised:
        setup.change(ann, Configure(Config((sad, sad.__replace__(name="other"))), revision=1))

    assert raised.value.problems == ("axes[1].id: duplicate",)


def test_axis_text_is_stored_without_surrounding_whitespace_and_resending_it_untrimmed_changes_nothing(
    setup: Setup, ann: Me, events: list[tuple[str, Event]]
) -> None:
    padded = AxisConfig(" sad ", " Which made you more sad? ", " Not sad", "Very sad\t")
    saved = setup.change(ann, Configure(Config((padded,)), revision=0))
    events.clear()

    assert saved.config.axes == (SAD.__replace__(id="sad"),)
    assert setup.change(ann, Configure(Config((padded.__replace__(id="sad"),)), revision=1)) == saved
    assert events == []
