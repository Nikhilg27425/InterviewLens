import uuid
from datetime import datetime, timezone
from sqlalchemy import String, Text, ForeignKey, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import UUID
from app.db.base import Base


class ReferenceSolution(Base):
    """A known answer to a problem that candidates' code is compared with.
    Never expose these to candidates."""

    __tablename__ = "reference_solutions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    problem_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(40), nullable=False)
    label:    Mapped[str] = mapped_column(String(200), nullable=False)
    code:     Mapped[str] = mapped_column(Text, nullable=False)
    source:   Mapped[str] = mapped_column(String(20), nullable=False)   # "interviewer" | "ai"
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
