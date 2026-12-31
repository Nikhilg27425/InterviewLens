"""Server-side rules for what a candidate may do in a session, and when."""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from app.models.session import InterviewSession, SessionStatus

RUN_GRACE_SECONDS = 5
# The browser submits automatically when its countdown hits zero, and the last
# snapshot may still be in flight — allow for slow networks.
FINAL_GRACE_SECONDS = 60


def deadline(session: InterviewSession) -> datetime | None:
    """When the candidate's time runs out; None until the clock has started."""
    if session.started_at is None:
        return None
    return session.started_at + timedelta(minutes=session.duration_minutes)


def ensure_candidate_can_work(session: InterviewSession, grace_seconds: int = RUN_GRACE_SECONDS) -> None:
    if session.status in (SessionStatus.completed, SessionStatus.cancelled):
        raise HTTPException(410, "This interview has ended")
    if session.status != SessionStatus.active or session.started_at is None:
        raise HTTPException(403, "The interview hasn't started yet")
    if datetime.now(timezone.utc) > deadline(session) + timedelta(seconds=grace_seconds):
        raise HTTPException(403, "Time is up for this interview")


def problem_ids(session: InterviewSession) -> set[uuid.UUID] | None:
    """Problems assigned to the session; None means the whole bank (nothing picked)."""
    ids = {uuid.UUID(p.strip()) for p in (session.problem_ids or "").split(",") if p.strip()}
    return ids or None


def ensure_problem_in_session(session: InterviewSession, problem_id: uuid.UUID) -> None:
    allowed = problem_ids(session)
    if allowed is not None and problem_id not in allowed:
        raise HTTPException(403, "This problem isn't part of the interview")


def trusted_elapsed(session: InterviewSession, claimed: int | None) -> int | None:
    """The browser's elapsed time, capped by the server clock. Signals are batched,
    so a claim slightly in the past is normal; one in the future never is."""
    if session.started_at is None:
        return None
    actual = max(0, int((datetime.now(timezone.utc) - session.started_at).total_seconds()))
    return actual if claimed is None else min(max(0, claimed), actual)
