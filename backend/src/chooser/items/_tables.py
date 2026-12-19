"""The tables the Items module owns that no other module reads. Private to it."""

from sqlmodel import Field, SQLModel


class EndorsementRow(SQLModel, table=True):
    """One Participant's ✅ or ❌ on one Item. No timestamp, so nothing can be matched to when someone clicked."""

    __tablename__ = "endorsement"

    item_id: str = Field(foreign_key="item.id", primary_key=True, ondelete="CASCADE")
    participant_id: str = Field(foreign_key="participant.id", primary_key=True, ondelete="CASCADE")
    value: bool
