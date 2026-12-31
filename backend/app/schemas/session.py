import uuid
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field, field_validator
from app.models.session import SessionStatus

Check = Literal["camera", "screen", "gaze", "identity"]     # session_rules.CHECKS


class SessionCreate(BaseModel):
    title: str
    duration_minutes: int = 60
    problem_ids: list[str] = []          # list of problem UUID strings
    candidate_name: str | None = None
    candidate_email: str | None = None   # Email for validation
    candidate_role: str | None = None
    scheduled_at: datetime | None = None
    send_invite: bool = True             # email the candidate their access details
    mode: Literal["live", "unattended"] = "live"
    available_until: datetime | None = None    # last moment to begin
    disabled_checks: list[Check] = []


class InviteStatus(BaseModel):
    sent: bool
    mode: str                            # "smtp" | "outbox"
    detail: str = ""


class SessionUpdate(BaseModel):
    title: str | None = None
    status: SessionStatus | None = None
    notes: str | None = None
    ai_summary: str | None = None
    final_score: int | None = None
    candidate_name: str | None = None
    candidate_email: str | None = None
    candidate_role: str | None = None
    scheduled_at: datetime | None = None
    duration_minutes: int | None = None


class SessionOut(BaseModel):
    id: uuid.UUID
    access_token: str
    title: str
    status: SessionStatus
    interviewer_id: uuid.UUID
    candidate_id: uuid.UUID | None
    problem_ids: str | None
    duration_minutes: int
    started_at: datetime | None
    ended_at: datetime | None
    scheduled_at: datetime | None
    created_at: datetime
    candidate_name: str | None
    candidate_email: str | None
    candidate_role: str | None
    notes: str | None
    ai_summary: str | None
    final_score: int | None
    invite_sent_at: datetime | None = None
    invite: InviteStatus | None = None   # set on responses that just (re)sent an invite
    mode: str = "live"
    available_until: datetime | None = None
    disabled_checks: list[str] = []
    consented_at: datetime | None = None
    submitted_at: datetime | None = None
    # Lets the browser correct for a wrong local clock when counting down
    server_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = {"from_attributes": True}

    @field_validator("disabled_checks", mode="before")
    @classmethod
    def from_column(cls, v):
        return [c for c in v.split(",") if c] if isinstance(v, str) else v or []


class JoinRequest(BaseModel):
    consent: bool = False     # to photos being saved when something is flagged


class SessionPublic(BaseModel):
    """All that an unauthenticated token lookup may reveal."""
    id: uuid.UUID
    status: SessionStatus

    model_config = {"from_attributes": True}


class InvitePreview(BaseModel):
    to: str
    subject: str
    html: str
    login_link: str


class SessionSummary(BaseModel):
    id: uuid.UUID
    title: str
    status: SessionStatus
    candidate_name: str | None
    candidate_email: str | None
    candidate_role: str | None
    duration_minutes: int
    started_at: datetime | None
    ended_at: datetime | None
    scheduled_at: datetime | None
    created_at: datetime
    final_score: int | None
    invite_sent_at: datetime | None = None
    problem_ids: str | None = None
    mode: str = "live"

    model_config = {"from_attributes": True}
