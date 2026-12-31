import uuid
from collections import Counter
from fastapi import APIRouter, Depends, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db.base import get_db
from app.models.signal import ProctoringSignal, RISK_MAP, RiskLevel
from app.models.session import InterviewSession
from app.models.user import User
from app.schemas.signal import SignalCreate, SignalOut, SignalBatch
from app.api.deps import get_current_user, get_session_for_candidate, get_session_for_interviewer
from app.services.analytics import score_session
from app.services.session_rules import trusted_elapsed
from app.websocket.manager import manager

router = APIRouter(prefix="/signals", tags=["signals"])


async def _save_signal(db: AsyncSession, sig: SignalCreate, session: InterviewSession) -> ProctoringSignal:
    risk = RISK_MAP.get(sig.signal_type, RiskLevel.info)
    record = ProctoringSignal(
        session_id=sig.session_id,
        candidate_id=session.candidate_id,
        signal_type=sig.signal_type,
        risk_level=risk,
        detail=sig.detail,
        elapsed_seconds=trusted_elapsed(session, sig.elapsed_seconds),
    )
    db.add(record)
    return record


@router.post("", response_model=SignalOut, status_code=201)
async def record_signal(
    body: SignalCreate,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = await get_session_for_candidate(body.session_id, db, current_user)

    record = await _save_signal(db, body, session)
    await db.flush()
    await db.refresh(record)

    # Broadcast to interviewer room in background
    background.add_task(
        manager.broadcast_to_session,
        str(body.session_id),
        {
            "type":            "signal",
            "signal_type":     record.signal_type,
            "risk_level":      record.risk_level,
            "detail":          record.detail,
            "elapsed_seconds": record.elapsed_seconds,
            "timestamp":       record.timestamp.isoformat(),
        },
        staff_only=True,
    )

    return record


@router.post("/batch", status_code=201)
async def record_signals_batch(
    body: SignalBatch,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Accept multiple signals at once (frontend batches every 5s)."""
    sessions = {
        sid: await get_session_for_candidate(sid, db, current_user)
        for sid in {sig.session_id for sig in body.signals}
    }
    records = []
    for sig in body.signals:
        r = await _save_signal(db, sig, sessions[sig.session_id])
        records.append(r)

    await db.flush()

    # Batch broadcast
    for r in records:
        await db.refresh(r)
        background.add_task(
            manager.broadcast_to_session,
            str(r.session_id),
            {
                "type":            "signal",
                "signal_type":     r.signal_type,
                "risk_level":      r.risk_level,
                "detail":          r.detail,
                "elapsed_seconds": r.elapsed_seconds,
                "timestamp":       r.timestamp.isoformat(),
            },
            staff_only=True,
        )

    return {"saved": len(records)}


@router.get("/session/{session_id}", response_model=list[SignalOut])
async def get_session_signals(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await get_session_for_interviewer(session_id, db, current_user)
    result = await db.execute(
        select(ProctoringSignal)
        .where(ProctoringSignal.session_id == session_id)
        .order_by(ProctoringSignal.timestamp)
    )
    return result.scalars().all()


@router.get("/session/{session_id}/summary")
async def get_signal_summary(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return counts per signal type + per risk level."""
    session = await get_session_for_interviewer(session_id, db, current_user)
    records = (await db.execute(
        select(ProctoringSignal).where(ProctoringSignal.session_id == session_id)
    )).scalars().all()

    return {
        "by_type":          Counter(r.signal_type.value for r in records),
        "by_risk":          Counter(r.risk_level.value for r in records),
        "total_signals":    len(records),
        "risk_score":       (await score_session(db, session)).scores.risk_score,
    }
