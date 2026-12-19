"""Shared tables, the SQLite engine and transactions. Only the columns some module reads exist so far.

The Stage module owns `experiment.stage`, `experiment.stage_revision` and `candidate`. The Setup module owns the rest of `experiment`, and `axis` and
`participant`. The Items module owns `item`, except `item.cluster_id`, which Clustering owns and Items only clears. The other tables belong to the
modules that write them.
"""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import Engine, String, event
from sqlmodel import Field, Session, SQLModel, create_engine

type Stage = Literal["setup", "brainstorm", "review", "clustering", "judging", "results"]
type Decision = Literal["pending", "accepted", "rejected"]

JUDGING_STAGES: tuple[Stage, ...] = ("judging", "results")


def clears_judging(before: Stage, after: Stage) -> bool:
    """Whether a move deletes every Judgement and the Candidates: from Judging or Results to Clustering or earlier."""
    return before in JUDGING_STAGES and after not in JUDGING_STAGES


class Experiment(SQLModel, table=True):
    id: str = Field(primary_key=True)
    stage: Stage = Field(default="setup", sa_type=String)
    stage_revision: int = 0
    name: str
    created_at: datetime
    minimum_quota: int = 0
    ai_clustering_allowed: bool = False
    config_revision: int = 0
    remote_ai_blocked: bool = False


class Axis(SQLModel, table=True):
    id: str = Field(primary_key=True)
    experiment_id: str = Field(foreign_key="experiment.id", index=True)
    position: int
    name: str
    prompt: str
    low: str
    high: str
    desirable: Literal["low", "high"] | None = Field(default=None, sa_type=String)


class Participant(SQLModel, table=True):
    id: str = Field(primary_key=True)
    experiment_id: str = Field(foreign_key="experiment.id", index=True)
    name: str
    token: str = Field(unique=True)
    facilitator: bool = False
    contributing: bool = True
    joined_at: datetime | None = None
    ai_consent: bool | None = None


class Cluster(SQLModel, table=True):
    id: str = Field(primary_key=True)
    experiment_id: str = Field(foreign_key="experiment.id", index=True)
    name: str


class Item(SQLModel, table=True):
    id: str = Field(primary_key=True)
    experiment_id: str = Field(foreign_key="experiment.id", index=True)
    text: str
    created_at: datetime
    decision: Decision = Field(default="pending", sa_type=String)
    cluster_id: str | None = Field(default=None, foreign_key="cluster.id")
    author_id: str | None = Field(default=None, foreign_key="participant.id", ondelete="SET NULL")
    revision: int = 0  # goes up by one each time the text changes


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


@contextmanager
def transaction(engine: Engine, *, write: bool) -> Generator[Session]:
    """A write takes SQLite's write lock before reading anything, so writes run one at a time; a read sees one snapshot.

    BEGIN is issued here rather than trusting the engine's configuration, so this holds for any engine.
    """
    with engine.connect() as connection:
        connection.execution_options(isolation_level="AUTOCOMMIT")  # stops the driver from issuing its own BEGIN
        connection.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
        with Session(bind=connection) as session:
            yield session
            session.flush()
        connection.commit()
