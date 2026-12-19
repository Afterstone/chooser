from chooser.setup import Config, Person, Setup


def test_a_new_experiment_is_in_setup_with_an_empty_config_and_only_its_creator(setup: Setup) -> None:
    created = setup.create("Exp", "Ann")
    me = setup.who(created.token, created.experiment)

    view = setup.view(me)

    assert (view.id, view.name, view.stage, view.me) == ("exp", "Exp", "setup", me)
    assert (view.config, view.config_revision) == (Config(), 0)
    assert view.people == (Person("ann", "Ann", facilitator=True, contributing=True, joined=False, token=created.token),)
    assert (view.ai_provider, view.consent) == ("Test AI", None)
