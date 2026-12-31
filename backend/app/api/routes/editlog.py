"""
Edit log API — records how the candidate's code was written, and replays it.
"""
import json
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session_for_candidate, get_session_for_interviewer
from app.core.ratelimit import edit_batches
from app.db.base import get_db
from app.models.editlog import EditBatch
from app.models.submission import Submission
from app.models.user import User
from app.schemas.editlog import EditBatchIn
from app.services.analytics import monitored_until
from app.services.editlog import analyse_session, announce_findings
from app.services.session_rules import FINAL_GRACE_SECONDS, ensure_candidate_can_work, ensure_problem_in_session
from app.websocket.manager import manager

router = APIRouter(prefix="/edit-log", tags=["edit-log"])


@router.post("/session/{session_id}", status_code=201)
async def record_edits(
    session_id: uuid.UUID,
    body: EditBatchIn,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = await get_session_for_candidate(session_id, db, current_user)
    ensure_candidate_can_work(session, FINAL_GRACE_SECONDS)
    edit_batches.check(current_user.id)
    for problem_id in {e.p for e in body.events if e.p}:
        ensure_problem_in_session(session, problem_id)

    now = datetime.now(timezone.utc)

    def server_time(browser_ms: float) -> datetime:
        """The browser only tells us how long ago something happened."""
        age = timedelta(milliseconds=min(max(0.0, body.sent - browser_ms), 86_400_000))
        return max(session.started_at, now - age)

    events = []
    for e in body.events:
        item = e.model_dump(mode="json", exclude_defaults=True)
        item["k"] = e.k
        item["t"] = int((server_time(e.t) - session.started_at).total_seconds() * 1000)
        if e.k == "edit":
            item["pos"], item["rm"] = e.pos, e.rm
        events.append(item)

    # A retry of a batch we already have is a success, not a second copy
    await db.execute(insert(EditBatch).values(
        session_id=session_id, stream=body.stream, seq=body.seq,
        events=json.dumps(events, separators=(",", ":")), made_at=server_time(body.made), received_at=now,
        checks=body.checks and body.checks.model_dump_json(),
    ).on_conflict_do_nothing())
    background.add_task(announce_findings, session_id)
    if body.checks:
        background.add_task(manager.broadcast_to_session, str(session_id),
                            {"type": "checks", **body.checks.model_dump()}, None, True)
    return {"saved": body.seq}


@router.get("/session/{session_id}/replay")
async def get_replay(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Everything needed to play the session back, with the findings to jump to."""
    session = await get_session_for_interviewer(session_id, db, current_user)
    analysis = session.started_at and await analyse_session(db, session, await monitored_until(db, session))
    if not analysis:
        return {"recorded": False, "events": [], "runs": [], "findings": [], "coverage": 0}

    runs = (await db.execute(
        select(Submission).where(Submission.session_id == session_id).order_by(Submission.submitted_at)
    )).scalars().all()
    return {
        "recorded": bool(analysis.events),
        "events":   analysis.events,
        "runs": [{
            "t":          max(0, int((r.submitted_at - session.started_at).total_seconds() * 1000)),
            "problem_id": str(r.problem_id),
            "language":   r.language,
            "passed":     r.passed_cases,
            "total":      r.total_cases,
            "is_final":   r.is_final,
        } for r in runs],
        "findings": [asdict(f) for f in analysis.findings],
        "coverage": round(analysis.coverage, 2),
    }
