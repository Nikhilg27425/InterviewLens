import uuid
from datetime import datetime, timezone
from sqlalchemy import BigInteger, String, Text, ForeignKey, DateTime, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import UUID
from app.db.base import Base

# Row written by the server when an interview goes live: "a recording should exist".
# Tells a blocked recorder apart from an interview that predates edit recording.
SERVER_STREAM = "server"


class EditBatch(Base):
    """A few seconds of the candidate's edits. A batch with no events is a heartbeat.

    `stream` identifies one page load and `seq` counts up within it, so a hole in the
    numbers means data was withheld or lost.
    """

    __tablename__ = "edit_batches"
    __table_args__ = (UniqueConstraint("session_id", "stream", "seq", name="uq_edit_batches_session_stream_seq"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False)
    stream: Mapped[str] = mapped_column(String(64), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)

    # JSON list, see EditEvent in schemas/editlog.py; `t` is ms since the interview started
    events: Mapped[str] = mapped_column(Text, nullable=False, default="[]")

    # JSON: what the browser says about its own checks at this moment (see CheckStatus)
    checks: Mapped[str | None] = mapped_column(Text, nullable=True)

    made_at:     Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)   # server clock
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
