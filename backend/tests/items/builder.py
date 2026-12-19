"""Drives Items in tests: moving between Stages through the real Stage module, and finding an Item on screen by its text."""

from chooser.db import Stage
from chooser.items import ItemsView, ItemView
from chooser.stage import Stages

from ..builder import EXP


def move(stages: Stages, to: Stage) -> None:
    stages.move(EXP, to, stages.controls(EXP).revision, confirmed=True)


def row(view: ItemsView, text: str) -> ItemView:
    """The one Item on screen with this text."""
    (found,) = (i for i in view.items if i.text == text)
    return found


def texts(view: ItemsView) -> list[str]:
    return [i.text for i in view.items]
