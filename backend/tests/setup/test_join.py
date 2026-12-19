from chooser.events import Event
from chooser.setup import Join, Setup


def test_joining_marks_the_caller_joined_and_tells_everyone(setup: Setup, events: list[tuple[str, Event]]) -> None:
    created = setup.create("Exp", "Ann")
    me = setup.who(created.token, created.experiment)

    view = setup.change(me, Join())

    assert view.me.joined
    assert [p.joined for p in view.people] == [True]
    assert view == setup.view(setup.who(created.token, created.experiment))
    assert events == [("exp", Event("participant_status", participant="ann"))]


def test_joining_again_changes_nothing_and_tells_no_one(setup: Setup, events: list[tuple[str, Event]]) -> None:
    created = setup.create("Exp", "Ann")
    me = setup.who(created.token, created.experiment)
    first = setup.change(me, Join())
    events.clear()

    assert setup.change(me, Join()) == first
    assert events == []
