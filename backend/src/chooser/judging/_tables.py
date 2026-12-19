"""The tables the Judging module owns. Private to it."""

from datetime import datetime

from sqlalchemy import String
from sqlmodel import Field, SQLModel

from chooser.ranking import Outcome


class ServedRow(SQLModel, table=True):
    __tablename__ = "served"

    id: int | None = Field(default=None, primary_key=True)
    axis_id: str = Field(foreign_key="axis.id", index=True)
    participant_id: str = Field(foreign_key="participant.id")
    a: str = Field(foreign_key="candidate.id")
    b: str = Field(foreign_key="candidate.id")
    strategy: str
    version: str
    served_at: datetime
    outcome: Outcome | None = Field(default=None, sa_type=String)
    judged_at: datetime | None = None


class JudgingAxisRow(SQLModel, table=True):
    __tablename__ = "judging_axis"

    axis_id: str = Field(foreign_key="axis.id", primary_key=True)
    strategy: str
    quota: int


class AxisDoneRow(SQLModel, table=True):
    __tablename__ = "axis_done"

    participant_id: str = Field(foreign_key="participant.id", primary_key=True)
    axis_id: str = Field(foreign_key="axis.id", primary_key=True)
