"""Follow-up questions for the interviewer to ask about the candidate's code."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session_for_interviewer
from app.core.ratelimit import ai_requests
from app.db.base import get_db
from app.models.problem import Problem
from app.models.snapshot import CodeSnapshot
from app.models.user import User
from app.services.analytics import monitored_until
from app.services.editlog import analyse_session
from app.services.followups import Evidence, Question, suggest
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

    key = (str(body.problem_id), body.language)
    log = session.started_at and await analyse_session(db, session, await monitored_until(db, session))
    code = log.code.get(key) if log else None
    if code is None:
        code = (await db.execute(
            select(CodeSnapshot.source_code).where(
                CodeSnapshot.session_id == session_id, CodeSnapshot.problem_id == body.problem_id,
                CodeSnapshot.language == body.language,
            ).order_by(CodeSnapshot.captured_at.desc()).limit(1)
        )).scalar_one_or_none() or ""

    evidence = Evidence(
        code=code,
        language=body.language,
        pasted=[e["ins"] for e in reversed(log.events)
                if e.get("origin") == "external" and (e["p"], e["l"]) == key] if log else [],
        findings=[f for f in log.findings if (f.problem_id, f.language) == key] if log else [],
    )
    questions, source = await suggest(problem, evidence)
    return {"questions": questions, "source": source}
