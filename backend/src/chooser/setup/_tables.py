"""The tables the Setup module owns that no other module reads. Private to it."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON
from sqlmodel import Field, SQLModel


class TemplateRow(SQLModel, table=True):
    __tablename__ = "template"

    id: str = Field(primary_key=True)
    name: str = Field(unique=True)
    created_at: datetime
    config: dict[str, Any] = Field(sa_type=JSON)  # a Config with no Axis ids; nothing references a Template's Axes, so they get no rows
