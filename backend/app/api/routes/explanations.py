"""Questions the candidate answers about their own code after an unattended interview."""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session_for_candidate
from app.db.base import get_db
from app.models.session import InterviewSession, SessionStatus
from app.models.user import User
from app.services.unattended import (
    ANSWER_GRACE_SECONDS, ANSWER_SECONDS, current_question, finish, seconds_left,
)

router = APIRouter(prefix="/explanations", tags=["explanations"])


class Answer(BaseModel):
    position: int
    answer: str = Field(max_length=5000)
    pasted: bool = False


async def _open_session(session_id: uuid.UUID, db: AsyncSession, user: User) -> InterviewSession:
    session = await get_session_for_candidate(session_id, db, user)
    if not session.submitted_at:
        raise HTTPException(409, "Submit your interview first")
    return session


async def _next(db: AsyncSession, session: InterviewSession) -> dict:
    if session.status != SessionStatus.active:
        return {"done": True}
    e, total = await current_question(db, session)
    if e is None:
        await finish(db, session.id)
        return {"done": True}
    # `listen_for` is for the interviewer and never leaves the server here
    return {"done": False, "position": e.position, "total": total, "question": e.question,
            "quote": e.quote, "seconds_left": seconds_left(e)}


@router.get("/session/{session_id}/next")
async def next_question(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _next(db, await _open_session(session_id, db, current_user))


@router.post("/session/{session_id}/answer")
async def answer_question(
    session_id: uuid.UUID,
    body: Answer,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Save the answer to the question being shown, and return the next one."""
    session = await _open_session(session_id, db, current_user)
    if session.status == SessionStatus.active:
        e, _ = await current_question(db, session)
        now = datetime.now(timezone.utc)
        # An answer to an earlier question arrived twice or too late: just move on
        if e and e.position == body.position and \
                now - e.asked_at <= timedelta(seconds=ANSWER_SECONDS + ANSWER_GRACE_SECONDS):
            e.answer = body.answer.strip() or None
            e.pasted = body.pasted
            e.answered_at = now
            await db.flush()
    return await _next(db, session)
