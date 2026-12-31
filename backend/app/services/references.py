"""
What a candidate's code is compared with:
  - reference solutions saved by interviewers
  - answers an AI assistant gives to the same problem
  - what other candidates submitted to the same interviewer
"""
import asyncio
import json
import re

from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.problem import Problem
from app.models.reference import ReferenceSolution
from app.models.session import InterviewSession
from app.models.submission import Submission
from app.services import ai
from app.services import judge0 as j0

MAX_PAST_SESSIONS = 200


async def load_corpus(db: AsyncSession, session: InterviewSession, problem: Problem, language: str) -> list[dict]:
    """[{"label", "code", "source"}]"""
    references = (await db.execute(
        select(ReferenceSolution).where(
            ReferenceSolution.problem_id == problem.id, ReferenceSolution.language == language)
    )).scalars().all()
    corpus = [{"label": r.label, "code": r.code, "source": "ai" if r.source == "ai" else "reference"}
              for r in references]

    # Only this interviewer's own sessions: a match shows the other candidate's code.
    # One answer per interview, the last one that was final or passed.
    past = (await db.execute(
        select(Submission.source_code, InterviewSession.candidate_name, Submission.submitted_at)
        .join(InterviewSession, InterviewSession.id == Submission.session_id)
        .where(
            InterviewSession.interviewer_id == session.interviewer_id,
            InterviewSession.id != session.id,
            InterviewSession.candidate_id.is_not(None),
            InterviewSession.candidate_id != session.candidate_id,
            Submission.problem_id == problem.id,
            Submission.language == language,
            or_(Submission.is_final.is_(True), Submission.is_accepted.is_(True)),
        )
        .distinct(Submission.session_id)
        .order_by(Submission.session_id, Submission.submitted_at.desc())
        .limit(MAX_PAST_SESSIONS)
    )).all()
    return corpus + [
        {"label": f"{p.candidate_name or 'Another candidate'}, {p.submitted_at:%d %b %Y}",
         "code": p.source_code, "source": "past_submission"}
        for p in past
    ]


# ── AI-generated answers ──────────────────────────────────────────────────────

class _Solution(BaseModel):
    approach: str = Field(description="Two to five words naming the approach, e.g. 'Hash map, one pass'")
    code: str = Field(description="The complete program")


class _Solutions(BaseModel):
    solutions: list[_Solution]


_SYSTEM = """You write solutions to programming interview problems. They are used as a reference set: \
an interviewer compares a candidate's code with them to see whether it was copied from an AI assistant.

Write each solution the way an AI assistant would when a candidate pastes in the problem and asks for \
the answer: idiomatic, with the names, structure and comments you would naturally choose. \
Give three solutions, starting with the one you would most likely give. The others should be ones an \
assistant would plausibly give instead: a different approach where a sensible one exists, otherwise a \
different style.

Each solution is a complete program that reads standard input and prints exactly the expected output. \
When starter code is given, keep its input and output handling and fill in the rest."""


def _plain(html: str) -> str:
    return re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "\n", html or "")).strip()


def describe(problem: Problem) -> str:
    return "\n\n".join([
        f"# {problem.title}", _plain(problem.description),
        f"Examples: {problem.examples}", f"Constraints: {problem.constraints}",
    ])


def starter_code(problem: Problem, language: str) -> str:
    try:
        return json.loads(problem.starter_code or "{}").get(language) or ""
    except (ValueError, AttributeError):
        return ""


async def generate_ai_solutions(problem: Problem, language: str) -> tuple[list[tuple[str, str]], int]:
    """Returns ([(approach, code)] that pass every test, how many were rejected)."""
    cases = [{"label": t.label, "stdin": t.stdin, "expected": t.expected} for t in problem.test_cases]
    sample = "\n\n".join(f"Input:\n{t['stdin']}\nOutput:\n{t['expected']}" for t in cases[:3])
    answer = await ai.ask(
        _SYSTEM,
        f"{describe(problem)}\n\nSample runs:\n\n{sample}\n\nLanguage: {language}\n\n"
        f"Starter code:\n{starter_code(problem, language) or '(none)'}",
        _Solutions, effort="medium", timeout=80,
    )

    async def passes(code: str) -> bool:
        try:
            return all(r["passed"] for r in await j0.run_all(code, language, cases))
        except Exception:   # noqa: BLE001 — judge unavailable: don't store unverified code
            return False

    solutions = answer.solutions[:3]
    ok = await asyncio.gather(*[passes(s.code) for s in solutions])
    good = [(s.approach[:150], s.code) for s, passed in zip(solutions, ok) if passed]
    return good, len(solutions) - len(good)
