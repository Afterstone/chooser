"""Shared tables and the SQLite engine. Only the columns the Judging module reads exist so far; the Stage module will own them."""

from typing import Any, Literal

from sqlalchemy import Engine, String, event
from sqlmodel import Field, SQLModel, create_engine

type Stage = Literal["setup", "brainstorm", "review", "clustering", "judging", "results"]


class Experiment(SQLModel, table=True):
    id: str = Field(primary_key=True)
    stage: Stage = Field(default="setup", sa_type=String)
    minimum_quota: int = 0


class Axis(SQLModel, table=True):
    id: str = Field(primary_key=True)
    experiment_id: str = Field(foreign_key="experiment.id", index=True)
    position: int
    name: str
    prompt: str


class Participant(SQLModel, table=True):
    id: str = Field(primary_key=True)
    experiment_id: str = Field(foreign_key="experiment.id", index=True)
    name: str
    contributing: bool = True


class Cluster(SQLModel, table=True):
    id: str = Field(primary_key=True)
    experiment_id: str = Field(foreign_key="experiment.id", index=True)
    name: str


class Item(SQLModel, table=True):
    id: str = Field(primary_key=True)
    experiment_id: str = Field(foreign_key="experiment.id", index=True)
    text: str
    cluster_id: str | None = Field(default=None, foreign_key="cluster.id")


class Candidate(SQLModel, table=True):
    """A Cluster or a single unclustered Item, fixed when Judging starts. Exactly one of `cluster_id` and `item_id` is set."""

    id: str = Field(primary_key=True)
    experiment_id: str = Field(foreign_key="experiment.id", index=True)
    position: int
    cluster_id: str | None = Field(default=None, foreign_key="cluster.id")
    item_id: str | None = Field(default=None, foreign_key="item.id")


def make_engine(url: str) -> Engine:
    """A SQLite engine in WAL mode, waiting up to 5 s for the write lock."""
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _connect(dbapi_connection: Any, _record: object) -> None:  # noqa: ANN401 - the DB-API connection is untyped
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine
