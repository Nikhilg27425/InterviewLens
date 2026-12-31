"""Interviewers' review of what the checks found."""
import uuid
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session_for_interviewer
from app.db.base import get_db
from app.models.review import Evidence, FindingReview
from app.models.session import InterviewSession, SessionStatus
from app.models.user import User
from app.services.analytics import score_session
from app.services.reviews import answers, identity, needs_review, review_items, store_result

router = APIRouter(prefix="/reviews", tags=["reviews"])


class Decision(BaseModel):
    key: str = Field(max_length=200)
    verdict: Literal["concern", "explained"] | None      # None: undecided again
    note: str | None = Field(default=None, max_length=2000)


async def _review(db: AsyncSession, session: InterviewSession) -> dict:
    score = await score_session(db, session)
    items = await review_items(db, session, score)
    who = await identity(db, session)
    return {
        "scores":       asdict(score.scores),
        "needs_review": needs_review(score, items, who),
        "identity":     who,
        "answers":      await answers(db, session),
        "consented":    session.consented_at is not None,
        "items":        [asdict(i) for i in items],
    }


@router.get("/session/{session_id}")
async def get_review(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _review(db, await get_session_for_interviewer(session_id, db, current_user))


@router.put("/session/{session_id}")
async def decide(
    session_id: uuid.UUID,
    body: Decision,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = await get_session_for_interviewer(session_id, db, current_user)
    items = await review_items(db, session, await score_session(db, session))
    if body.key not in {i.key for i in items}:
        raise HTTPException(404, "That finding is no longer there")
    if body.verdict is None:
        await db.execute(delete(FindingReview).where(
            FindingReview.session_id == session_id, FindingReview.key == body.key))
    else:
        values = {"verdict": body.verdict, "note": body.note, "reviewed_by": current_user.id}
        await db.execute(insert(FindingReview).values(
            id=uuid.uuid4(), session_id=session_id, key=body.key, **values,
        ).on_conflict_do_update(constraint="uq_finding_reviews_session_key",
                                set_={**values, "reviewed_at": insert(FindingReview).excluded.reviewed_at}))
    await db.flush()
    if session.status == SessionStatus.completed:
        await store_result(db, session)
    return await _review(db, session)


class IdentityDecision(BaseModel):
    verdict: Literal["match", "mismatch"] | None


@router.put("/session/{session_id}/identity")
async def decide_identity(
    session_id: uuid.UUID,
    body: IdentityDecision,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = await get_session_for_interviewer(session_id, db, current_user)
    session.identity_verdict = body.verdict
    if body.verdict == "match":
        # The ID has served its purpose, so don't keep a copy
        await db.execute(delete(Evidence).where(Evidence.session_id == session_id, Evidence.kind == "id_document"))
    await db.flush()
    if session.status == SessionStatus.completed:
        await store_result(db, session)
    return await _review(db, session)
