"""
Interviews taken without an interviewer present.

After submitting, the candidate answers a few questions about their own code. Then, or when
they run out of time, the interview closes itself and the interviewer is told by email.
A person still reviews every one of them.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.problem import Problem
from app.models.review import Explanation
from app.models.session import InterviewSession, SessionStatus
from app.models.submission import Submission
from app.models.user import User
from app.services import email as mailer
from app.services.followups import gather_evidence, suggest
from app.services.reviews import store_result
from app.services.session_rules import deadline

logger = logging.getLogger(__name__)

ANSWER_SECONDS = 90
ANSWER_GRACE_SECONDS = 10       # for the network, and the automatic send at zero
# How long after time runs out before we close an interview nobody submitted
CLOSE_AFTER_SECONDS = 120
# …and one that was submitted but whose questions were abandoned
ABANDON_AFTER = timedelta(minutes=10)


async def prepare_questions(db: AsyncSession, session: InterviewSession) -> int:
    """Questions about the submitted answer most worth asking about. Returns how many."""
    finals = (await db.execute(
        select(Submission).where(Submission.session_id == session.id, Submission.is_final.is_(True))
        .order_by(Submission.submitted_at)
    )).scalars().all()
    latest = {s.problem_id: s for s in finals}
    choices = []
    for submission in latest.values():
        problem = await db.get(Problem, submission.problem_id)
        evidence = await gather_evidence(db, session, problem, submission.language)
        evidence.code = evidence.code or submission.source_code
        choices.append((len(evidence.findings), len(evidence.code), str(problem.id), problem, evidence))
    if not choices:
        return 0
    *_, problem, evidence = max(choices, key=lambda c: c[:3])
    questions, _ = await suggest(problem, evidence)
    db.add_all(
        Explanation(session_id=session.id, position=i + 1, problem_id=problem.id,
                    question=q.question, listen_for=q.listen_for, quote=q.quote)
        for i, q in enumerate(questions)
    )
    await db.flush()
    return len(questions)


def seconds_left(e: Explanation) -> int:
    return max(0, ANSWER_SECONDS - int((datetime.now(timezone.utc) - e.asked_at).total_seconds()))


async def current_question(db: AsyncSession, session: InterviewSession) -> tuple[Explanation | None, int]:
    """(the question to show now, how many there are). Starts its clock when first shown."""
    rows = (await db.execute(
        select(Explanation).where(Explanation.session_id == session.id).order_by(Explanation.position)
    )).scalars().all()
    now = datetime.now(timezone.utc)
    for e in rows:
        if e.answered_at:
            continue
        if e.asked_at and now - e.asked_at > timedelta(seconds=ANSWER_SECONDS + ANSWER_GRACE_SECONDS):
            e.answered_at = now      # ran out: left unanswered
            continue
        e.asked_at = e.asked_at or now
        await db.flush()
        return e, len(rows)
    await db.flush()
    return None, len(rows)


async def finish(db: AsyncSession, session_id: uuid.UUID) -> bool:
    """Close the interview once, however many requests ask for it, and tell the interviewer."""
    session = (await db.execute(
        select(InterviewSession).where(
            InterviewSession.id == session_id, InterviewSession.status == SessionStatus.active,
        ).with_for_update(skip_locked=True).execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if not session:
        return False
    session.status = SessionStatus.completed
    session.ended_at = datetime.now(timezone.utc)
    await db.flush()
    await store_result(db, session)
    interviewer = await db.get(User, session.interviewer_id)
    message = mailer.render_finished(session, interviewer.email, interviewer.full_name)
    await db.commit()
    await mailer.send_email(message)      # reports failure instead of raising
    return True


async def close_overdue(db: AsyncSession) -> int:
    """For the background sweep: interviews whose candidate ran out of time or left."""
    now = datetime.now(timezone.utc)
    running = (await db.execute(select(InterviewSession).where(
        InterviewSession.mode == "unattended",
        InterviewSession.status == SessionStatus.active,
        InterviewSession.started_at.is_not(None),
    ))).scalars().all()
    overdue = [
        s.id for s in running
        if (now > s.submitted_at + ABANDON_AFTER if s.submitted_at
            else now > deadline(s) + timedelta(seconds=CLOSE_AFTER_SECONDS))
    ]
    await db.commit()
    closed = 0
    for session_id in overdue:
        closed += await finish(db, session_id)
    return closed
