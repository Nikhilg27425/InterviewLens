"""Reference solutions — known answers that candidates' code is compared with. Interviewers only."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import require_interviewer
from app.core.ratelimit import ai_requests
from app.db.base import get_db
from app.models.problem import Problem
from app.models.reference import ReferenceSolution
from app.models.user import User
from app.schemas.reference import GenerateResult, ReferenceCreate, ReferenceGenerate, ReferenceList, ReferenceOut
from app.services import ai
from app.services.references import generate_ai_solutions

router = APIRouter(prefix="/problems/{problem_id}/references", tags=["references"])


async def _problem(problem_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Problem:
    problem = (await db.execute(
        select(Problem).options(selectinload(Problem.test_cases)).where(Problem.id == problem_id)
    )).scalar_one_or_none()
    if not problem:
        raise HTTPException(404, "Problem not found")
    return problem


@router.get("", response_model=ReferenceList)
async def list_references(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_interviewer),
    problem: Problem = Depends(_problem),
):
    rows = (await db.execute(
        select(ReferenceSolution).where(ReferenceSolution.problem_id == problem.id)
        .order_by(ReferenceSolution.language, ReferenceSolution.created_at)
    )).scalars().all()
    return {"ai_enabled": ai.enabled(), "references": rows}


@router.post("", response_model=ReferenceOut, status_code=201)
async def add_reference(
    body: ReferenceCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
    problem: Problem = Depends(_problem),
):
    ref = ReferenceSolution(problem_id=problem.id, source="interviewer", created_by=current_user.id, **body.model_dump())
    db.add(ref)
    await db.flush()
    return ref


@router.post("/generate", response_model=GenerateResult, status_code=201)
async def generate_references(
    body: ReferenceGenerate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
    problem: Problem = Depends(_problem),
):
    """Replace the AI answers for one language with fresh ones that pass every test."""
    ai_requests.check(current_user.id)
    solutions, rejected = await generate_ai_solutions(problem, body.language)
    if solutions:
        await db.execute(delete(ReferenceSolution).where(
            ReferenceSolution.problem_id == problem.id,
            ReferenceSolution.language == body.language,
            ReferenceSolution.source == "ai",
        ))
    added = [
        ReferenceSolution(problem_id=problem.id, language=body.language, label=f"AI answer: {approach}",
                          code=code, source="ai", created_by=current_user.id)
        for approach, code in solutions
    ]
    db.add_all(added)
    await db.flush()
    return {"added": added, "rejected": rejected}


@router.delete("/{reference_id}", status_code=204)
async def delete_reference(
    reference_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_interviewer),
    problem: Problem = Depends(_problem),
):
    ref = await db.get(ReferenceSolution, reference_id)
    if not ref or ref.problem_id != problem.id:
        raise HTTPException(404, "Reference solution not found")
    await db.delete(ref)
