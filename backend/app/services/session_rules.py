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
    if session.mode == "unattended" and session.submitted_at:
        raise HTTPException(410, "You have already submitted this interview")
    if session.status != SessionStatus.active or session.started_at is None:
        raise HTTPException(403, "The interview hasn't started yet")
    if datetime.now(timezone.utc) > deadline(session) + timedelta(seconds=grace_seconds):
        raise HTTPException(403, "Time is up for this interview")


def problem_ids(session: InterviewSession) -> set[uuid.UUID] | None:
    """Problems assigned to the session; None means the whole bank (nothing picked)."""
    ids = {uuid.UUID(p.strip()) for p in (session.problem_ids or "").split(",") if p.strip()}
    return ids or None


# What an interviewer can switch off for one interview, for example as an adjustment for a
# disability. A check that is off is never counted as missing.
CHECKS = ("camera", "screen", "gaze", "identity")


def disabled_checks(session: InterviewSession) -> set[str]:
    return {c for c in (session.disabled_checks or "").split(",") if c}


def unused_checks(session: InterviewSession) -> set[str]:
    """Checks that aren't running and so can't be missing. With nobody watching, the shared
    screen only serves the photos, so it isn't asked for without consent to those."""
    off = disabled_checks(session)
    if session.mode == "unattended" and not session.consented_at:
        off.add("screen")
    if "camera" in off:
        off.add("gaze")
    return off


def ensure_can_begin(session: InterviewSession) -> None:
    if session.available_until and not session.started_at and datetime.now(timezone.utc) > session.available_until:
        raise HTTPException(410, "The time to take this interview has passed. Ask the hiring team for a new invitation.")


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
