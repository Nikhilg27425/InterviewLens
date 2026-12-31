"""Follow-up questions for the interviewer to ask about the candidate's code."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session_for_interviewer
from app.core.ratelimit import ai_requests
from app.db.base import get_db
from app.models.problem import Problem
from app.models.user import User
from app.services.followups import Question, gather_evidence, suggest
from app.services.session_rules import ensure_problem_in_session

router = APIRouter(prefix="/follow-ups", tags=["follow-ups"])


class FollowUpRequest(BaseModel):
    problem_id: uuid.UUID
    language: str = Field(max_length=40)


class FollowUps(BaseModel):
    questions: list[Question]
    source: str       # "ai" | "template"


@router.post("/session/{session_id}", response_model=FollowUps)
async def suggest_follow_ups(
    session_id: uuid.UUID,
    body: FollowUpRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = await get_session_for_interviewer(session_id, db, current_user)
    ensure_problem_in_session(session, body.problem_id)
    problem = await db.get(Problem, body.problem_id)
    if not problem:
        raise HTTPException(404, "Problem not found")
    ai_requests.check(current_user.id)

    evidence = await gather_evidence(db, session, problem, body.language)
    questions, source = await suggest(problem, evidence)
    return {"questions": questions, "source": source}
