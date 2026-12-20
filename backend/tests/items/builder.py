"""Drives Items in tests: moving between Stages through the real Stage module, and finding an Item on screen by its text."""

from chooser.db import Stage
from chooser.items import ItemsView, ItemView
from chooser.setup import Me
from chooser.stage import Stages


def move(stages: Stages, actor: Me, to: Stage) -> None:
    stages.move(actor, to, stages.controls(actor.experiment).revision, confirmed=True)


def row(view: ItemsView, text: str) -> ItemView:
    """The one Item on screen with this text."""
    (found,) = (i for i in view.items if i.text == text)
    return found


def texts(view: ItemsView) -> list[str]:
    return [i.text for i in view.items]
