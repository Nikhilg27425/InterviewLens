import uuid
import secrets
import string
from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update

from app.db.base import get_db, AsyncSessionLocal
from app.models.session import InterviewSession, SessionStatus
from app.models.problem import Problem
from app.models.user import User, UserRole
from app.schemas.session import (
    SessionCreate, SessionUpdate, SessionOut, SessionSummary, SessionPublic, JoinRequest, InviteStatus, InvitePreview,
)
from app.services import email as mailer
from app.services.editlog import expect_recording
from app.services.reviews import store_result
from app.services.session_rules import ensure_can_begin
from app.services.unattended import finish, prepare_questions
from app.services.entitlement import (
    consume_quota_and_create_session, refund_quota, QuotaExceededError,
)
from app.api.deps import get_current_user, require_interviewer

router = APIRouter(prefix="/sessions", tags=["sessions"])

CLOSED = (SessionStatus.completed, SessionStatus.cancelled)


def _generate_token() -> str:
    """Generate a human-readable 4-part access token like ABCD-1234-EFGH-5678."""
    parts = []
    for i in range(4):
        alphabet = string.ascii_uppercase if i % 2 == 0 else string.digits
        parts.append("".join(secrets.choice(alphabet) for _ in range(4)))
    return "-".join(parts)


async def _owned_session(session_id: uuid.UUID, db: AsyncSession, user: User) -> InterviewSession:
    session = (await db.execute(
        select(InterviewSession).where(InterviewSession.id == session_id)
    )).scalar_one_or_none()
    if not session:
        raise HTTPException(404, "Session not found")
    if session.interviewer_id != user.id and user.role != UserRole.admin:
        raise HTTPException(403, "Not your session")
    return session


def _problem_count(session: InterviewSession) -> int:
    return len([p for p in (session.problem_ids or "").split(",") if p])


def _render_invite(session: InterviewSession, interviewer: User) -> mailer.RenderedEmail:
    return mailer.render_invite(session, interviewer.full_name, interviewer.company, _problem_count(session))


async def _send_invite(session: InterviewSession, interviewer: User) -> InviteStatus:
    result = await mailer.send_email(_render_invite(session, interviewer))
    if result.sent or result.mode == "outbox":
        session.invite_sent_at = datetime.now(timezone.utc)
    return InviteStatus(sent=result.sent, mode=result.mode, detail=result.detail)


async def _send_invite_background(
    session_id: uuid.UUID,
    interviewer_id: uuid.UUID,
) -> None:
    """
    Runs as a FastAPI BackgroundTask — AFTER the DB transaction has committed.
    Opens its own session to avoid holding quota lock during SMTP/outbox write.
    Best-effort: if email fails, session is still created and quota consumed.
    """
    import logging as _logging
    _log = _logging.getLogger(__name__)
    try:
        async with AsyncSessionLocal() as db:
            session = (await db.execute(
                select(InterviewSession).where(InterviewSession.id == session_id)
            )).scalar_one_or_none()
            interviewer = (await db.execute(
                select(User).where(User.id == interviewer_id)
            )).scalar_one_or_none()
            if not session or not interviewer:
                return
            result = await mailer.send_email(_render_invite(session, interviewer))
            if result.sent or result.mode == "outbox":
                session.invite_sent_at = datetime.now(timezone.utc)
                await db.commit()
    except Exception as exc:  # noqa: BLE001
        # Best-effort — session and quota are already committed; log and continue
        _log.warning(f"Background invite send failed for session {session_id}: {exc}")


def _out(session: InterviewSession, invite: InviteStatus | None = None) -> SessionOut:
    out = SessionOut.model_validate(session)
    out.invite = invite
    return out


def _for_viewer(session: InterviewSession, user: User) -> SessionOut:
    """Candidates never see the interviewer's evaluation of them."""
    out = _out(session)
    if user.role == UserRole.candidate:
        out.notes = out.ai_summary = out.final_score = None
    return out


@router.get("", response_model=list[SessionSummary])
async def list_sessions(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
):
    result = await db.execute(
        select(InterviewSession)
        .where(InterviewSession.interviewer_id == current_user.id)
        .order_by(InterviewSession.created_at.desc())
    )
    return result.scalars().all()


@router.post("", response_model=SessionOut, status_code=201)
async def create_session(
    body: SessionCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
):
    # Validate problem IDs (existing logic unchanged)
    problem_ids: list[str] = []
    if body.problem_ids:
        try:
            wanted = [uuid.UUID(p) for p in body.problem_ids]
        except ValueError:
            raise HTTPException(422, "Invalid problem id")
        found = set((await db.execute(select(Problem.id).where(Problem.id.in_(wanted)))).scalars().all())
        missing = [str(p) for p in wanted if p not in found]
        if missing:
            raise HTTPException(422, f"Unknown problem(s): {', '.join(missing)}")
        problem_ids = [str(p) for p in wanted]

    token = _generate_token()
    while (await db.execute(select(InterviewSession).where(InterviewSession.access_token == token))).scalar_one_or_none():
        token = _generate_token()

    # Build session object — NOT added to DB yet
    session = InterviewSession(
        access_token=token,
        title=body.title,
        interviewer_id=current_user.id,
        duration_minutes=body.duration_minutes,
        problem_ids=",".join(problem_ids) if problem_ids else None,
        candidate_name=body.candidate_name,
        candidate_email=body.candidate_email.strip().lower() if body.candidate_email else None,
        candidate_role=body.candidate_role,
        scheduled_at=body.scheduled_at,
        status=SessionStatus.scheduled,
        quota_consumed=False,
        mode=body.mode,
        available_until=body.available_until,
        disabled_checks=",".join(sorted(set(body.disabled_checks))) or None,
    )

    # Phase 1: atomic quota check + session creation (single transaction)
    # consume_quota_and_create_session uses SELECT FOR UPDATE, increments
    # interviews_used, adds session to DB, and flushes — all within the
    # current get_db transaction. get_db commits when this route returns.
    try:
        session = await consume_quota_and_create_session(current_user.id, session, db)
    except QuotaExceededError as exc:
        raise HTTPException(
            status_code=402,
            detail={
                "code": "interview_limit_reached",
                "tier": exc.tier,
                "used": exc.used,
                "limit": exc.limit,
            },
        )

    # Phase 2: invite email — scheduled as BackgroundTask so it runs AFTER
    # the DB transaction commits (get_db commits on route return).
    # This guarantees the invite is never sent while holding a quota lock.
    if body.send_invite and session.candidate_email:
        background_tasks.add_task(
            _send_invite_background,
            session_id=session.id,
            interviewer_id=current_user.id,
        )

    await db.refresh(session)
    return _out(session, invite=None)


@router.get("/by-token/{access_token}", response_model=SessionPublic)
async def get_session_by_token(
    access_token: str,
    db: AsyncSession = Depends(get_db),
):
    """Public endpoint — used by candidate login page to validate the token."""
    result = await db.execute(
        select(InterviewSession).where(InterviewSession.access_token == access_token.strip().upper())
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(404, "Invalid access token")
    return session


@router.get("/{session_id}", response_model=SessionOut)
async def get_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(InterviewSession).where(InterviewSession.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(404, "Session not found")
    # Interviewers can only see their own; candidates can see their assigned session
    if current_user.role == UserRole.interviewer and session.interviewer_id != current_user.id:
        raise HTTPException(403, "Not your session")
    if current_user.role == UserRole.candidate and session.candidate_id != current_user.id:
        raise HTTPException(403, "Not your session")
    return _for_viewer(session, current_user)


@router.patch("/{session_id}", response_model=SessionOut)
async def update_session(
    session_id: uuid.UUID,
    body: SessionUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
):
    session = await _owned_session(session_id, db, current_user)
    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "candidate_email" and value:
            value = value.strip().lower()
        setattr(session, field, value)

    await db.flush()
    await db.refresh(session)
    return session


@router.post("/{session_id}/start", response_model=SessionOut)
async def start_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
):
    session = await _owned_session(session_id, db, current_user)
    if session.status in CLOSED:
        raise HTTPException(409, "Session is no longer active")
    if session.status == SessionStatus.active:
        return session  # idempotent
    session.status = SessionStatus.active
    session.started_at = session.started_at or datetime.now(timezone.utc)
    await expect_recording(db, session.id)
    await db.flush()
    await db.refresh(session)
    return session


@router.post("/{session_id}/end", response_model=SessionOut)
async def end_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
):
    session = await _owned_session(session_id, db, current_user)
    session.status = SessionStatus.completed
    session.ended_at = datetime.now(timezone.utc)
    await db.flush()
    await store_result(db, session)
    await db.refresh(session)
    return session


@router.post("/{session_id}/cancel", response_model=SessionOut)
async def cancel_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
):
    """Withdraw an interview; its access token stops working.
    Returns one interview credit to the interviewer (idempotent)."""
    session = await _owned_session(session_id, db, current_user)
    if session.status == SessionStatus.completed:
        raise HTTPException(409, "Completed sessions can't be cancelled")
    if session.status == SessionStatus.cancelled:
        return session  # Already cancelled — idempotent, no quota change
    session.status = SessionStatus.cancelled
    session.ended_at = session.ended_at or datetime.now(timezone.utc)
    await db.flush()

    # Atomic quota refund: SELECT FOR UPDATE on subscription then session.
    # Consistent lock ordering (sub first, then session) prevents deadlock
    # with concurrent consume_quota_and_create_session calls.
    # Idempotent: no-op if session.quota_consumed is already False.
    await refund_quota(current_user.id, session_id, db)

    await db.refresh(session)
    return session
    # get_db commits both the status change and quota refund atomically


@router.post("/{session_id}/invite", response_model=SessionOut)
async def resend_invite(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
):
    session = await _owned_session(session_id, db, current_user)
    if not session.candidate_email:
        raise HTTPException(400, "Add a candidate email before sending an invite")
    if session.status in CLOSED:
        raise HTTPException(409, "Session is no longer active")
    invite = await _send_invite(session, current_user)
    await db.flush()
    await db.refresh(session)
    return _out(session, invite)


@router.get("/{session_id}/invite-preview", response_model=InvitePreview)
async def invite_preview(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
):
    """The exact invite the candidate receives — shown in-app, and the only way
    to see it locally when SMTP isn't configured."""
    session = await _owned_session(session_id, db, current_user)
    if not session.candidate_email:
        raise HTTPException(400, "This session has no candidate email")
    rendered = _render_invite(session, current_user)
    return InvitePreview(
        to=rendered.to, subject=rendered.subject, html=rendered.html,
        login_link=mailer.candidate_login_link(session.candidate_email, session.access_token),
    )


@router.post("/{session_id}/join", response_model=SessionOut)
async def join_session(
    session_id: uuid.UUID,
    body: JoinRequest | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Candidate clicks "Begin Interview" — the session goes live and the clock starts."""
    result = await db.execute(select(InterviewSession).where(InterviewSession.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(404, "Session not found")
    if session.candidate_id != current_user.id:
        raise HTTPException(403, "Not your session")
    if session.status in CLOSED:
        raise HTTPException(410, "Session is no longer active")
    ensure_can_begin(session)
    if body and body.consent and not session.consented_at:
        session.consented_at = datetime.now(timezone.utc)
        await db.flush()
    if session.status != SessionStatus.active:
        session.status = SessionStatus.active
        session.started_at = session.started_at or datetime.now(timezone.utc)
        await expect_recording(db, session.id)
        await db.flush()
        await db.refresh(session)
    return _for_viewer(session, current_user)


@router.post("/{session_id}/submit")
async def submit_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The candidate is done. An unattended interview goes on to questions about their code
    ("explain") or, if there is nothing to ask about, closes right away ("done")."""
    session = (await db.execute(
        select(InterviewSession).where(InterviewSession.id == session_id).with_for_update()
    )).scalar_one_or_none()
    if not session:
        raise HTTPException(404, "Session not found")
    if session.candidate_id != current_user.id:
        raise HTTPException(403, "Not your session")
    if session.status != SessionStatus.active:
        return {"next": "done"}
    first_time = session.submitted_at is None
    session.submitted_at = session.submitted_at or datetime.now(timezone.utc)
    await db.flush()
    if session.mode != "unattended":
        return {"next": "done"}
    if first_time and not await prepare_questions(db, session):
        await finish(db, session.id)
        return {"next": "done"}
    return {"next": "explain"}
