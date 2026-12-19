import pytest

from chooser.setup import AddParticipant, Config, Configure, ExperimentSummary, Invalid, Me, NotFound, Setup, Template

from ..builder import T0
from ..judging.builder import StepClock
from .builder import MAD, SAD, token_of


def test_experiments_are_listed_newest_first_with_every_facilitators_link(setup: Setup, clock: StepClock) -> None:
    first = setup.create("First", "Ann")
    clock.advance(60)
    second = setup.create("Second", "Dan")
    dan = setup.who(second.token, second.experiment)
    eve = token_of(setup.change(dan, AddParticipant("Eve", facilitator=True)).people, "eve")
    setup.change(dan, AddParticipant("Fay"))

    assert setup.experiments() == (
        ExperimentSummary("second", "Second", "setup", T0.replace(minute=1), (("Dan", second.token), ("Eve", eve))),
        ExperimentSummary("first", "First", "setup", T0, (("Ann", first.token),)),
    )


def test_a_template_saved_from_an_experiment_copies_its_current_config_without_axis_ids(setup: Setup, ann: Me, clock: StepClock) -> None:
    setup.change(ann, Configure(Config((SAD, MAD), minimum_quota=3, ai_clustering_allowed=True), revision=0))
    clock.advance(1)

    template = setup.save_template("Feelings", "exp")

    assert template == Template(template.id, "Feelings", Config((SAD, MAD), minimum_quota=3, ai_clustering_allowed=True), T0.replace(second=1))
    assert setup.templates() == (template,)


def test_templates_are_listed_by_name(setup: Setup) -> None:
    setup.save_template("Sad", Config((SAD,)))
    setup.save_template("Mad", Config((MAD,)))

    assert [(t.name, t.config) for t in setup.templates()] == [("Mad", Config((MAD,))), ("Sad", Config((SAD,)))]


def test_an_experiment_created_from_a_template_starts_with_a_copy_of_its_config(setup: Setup) -> None:
    template = setup.save_template("Feelings", Config((SAD, MAD), minimum_quota=3))

    created = setup.create("Exp", "Ann", template=template.id)
    view = setup.view(setup.who(created.token, created.experiment))

    assert view.config == Config((SAD.__replace__(id="sad"), MAD.__replace__(id="mad")), minimum_quota=3)
    assert (view.stage, view.config_revision) == ("setup", 0)


def test_editing_an_experiment_never_changes_a_template_either_way(setup: Setup) -> None:
    template = setup.save_template("Feelings", Config((SAD,)))
    created = setup.create("Exp", "Ann", template=template.id)
    ann = setup.who(created.token, created.experiment)
    setup.save_template("From exp", "exp")

    setup.change(ann, Configure(Config((MAD,)), revision=0))

    assert [(t.name, t.config) for t in setup.templates()] == [("Feelings", Config((SAD,))), ("From exp", Config((SAD,)))]


def test_an_unknown_template_or_experiment_is_not_found(setup: Setup) -> None:
    with pytest.raises(NotFound) as unknown_template:
        setup.create("Exp", "Ann", template="nope")
    with pytest.raises(NotFound) as unknown_experiment:
        setup.save_template("Feelings", "nope")

    assert unknown_template.value.view is unknown_experiment.value.view is None
    assert setup.experiments() == setup.templates() == ()


@pytest.mark.parametrize(
    ("name", "config", "problems"),
    [
        (" ", Config(), ("name: empty",)),
        ("feelings ", Config(), ("name: duplicate",)),
        ("Other", Config((SAD, SAD), minimum_quota=-1), ("axes[1].name: duplicate", "minimum_quota: must be from 0 to 1000")),
    ],
)
def test_a_template_needs_a_unique_name_and_a_valid_config(setup: Setup, name: str, config: Config, problems: tuple[str, ...]) -> None:
    setup.save_template("Feelings", Config())

    with pytest.raises(Invalid) as raised:
        setup.save_template(name, config)

    assert raised.value.problems == problems
    assert [t.name for t in setup.templates()] == ["Feelings"]


def test_an_experiment_needs_a_name_and_a_creator(setup: Setup) -> None:
    with pytest.raises(Invalid) as raised:
        setup.create(" ", "\t")

    assert raised.value.problems == ("name: empty", "creator: empty")
    assert setup.experiments() == ()


def test_names_on_home_are_stored_without_surrounding_whitespace(setup: Setup) -> None:
    created = setup.create(" Exp ", " Ann ")

    assert setup.experiments()[0].name == "Exp"
    assert setup.who(created.token, created.experiment).name == "Ann"
    assert setup.save_template(" Feelings ", Config()).name == "Feelings"


def test_a_template_stores_axis_text_without_surrounding_whitespace(setup: Setup) -> None:
    template = setup.save_template("Feelings", Config((SAD.__replace__(name=" sad", low="Not sad "),)))

    assert template.config == Config((SAD,)) == setup.templates()[0].config
