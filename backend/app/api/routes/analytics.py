"""
Analytics API — behavioral timeline, code snapshots, similarity analysis.
"""
import asyncio
import uuid
import json
from dataclasses import asdict
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.db.base import get_db
from app.models.snapshot import CodeSnapshot
from app.models.similarity import SimilarityReport
from app.models.problem import Problem
from app.models.user import User
from app.models.signal import ProctoringSignal, RiskLevel
from app.models.session import InterviewSession, SessionStatus
from app.schemas.analytics import (
    SnapshotCreate, BehavioralTimeline, EngagementPoint, SimilarityReportOut,
)
from app.services.analytics import genuine_reports, score_session
from app.services.session_rules import (
    FINAL_GRACE_SECONDS, ensure_candidate_can_work, ensure_problem_in_session, trusted_elapsed,
)
from app.services.references import load_corpus, starter_code
from app.services.similarity import compare_against_corpus
from app.api.deps import (
    get_current_user, get_session_for_candidate, get_session_for_interviewer, require_interviewer,
)
from app.websocket.manager import manager

router = APIRouter(prefix="/analytics", tags=["analytics"])


# ── Code snapshots ────────────────────────────────────────────────────────────

@router.post("/snapshot", status_code=201)
async def save_snapshot(
    body: SnapshotCreate,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Called from the frontend every 30s or on significant code change."""
    session = await get_session_for_candidate(body.session_id, db, current_user)
    ensure_candidate_can_work(session, FINAL_GRACE_SECONDS)
    if body.problem_id:
        ensure_problem_in_session(session, body.problem_id)
    elapsed = trusted_elapsed(session, body.elapsed_seconds)
    # Get previous snapshot to compute delta
    prev_result = await db.execute(
        select(CodeSnapshot)
        .where(
            CodeSnapshot.session_id == body.session_id,
            CodeSnapshot.problem_id == body.problem_id,
        )
        .order_by(CodeSnapshot.captured_at.desc())
        .limit(1)
    )
    prev = prev_result.scalar_one_or_none()

    prev_code  = prev.source_code if prev else ""
    chars_added   = max(0, len(body.source_code) - len(prev_code))
    chars_removed = max(0, len(prev_code) - len(body.source_code))

    snap = CodeSnapshot(
        session_id=body.session_id,
        problem_id=body.problem_id,
        language=body.language,
        source_code=body.source_code,
        char_count=len(body.source_code),
        chars_added=chars_added,
        chars_removed=chars_removed,
        keystroke_rate=body.keystroke_rate,
        elapsed_seconds=elapsed,
    )
    db.add(snap)
    await db.flush()

    # Similarity check, off the request path; pointless if nothing changed since the last one
    if body.problem_id and not (prev and prev.source_code == body.source_code and prev.language == body.language):
        background.add_task(
            run_similarity_check,
            body.session_id,
            body.problem_id,
            body.language,
            body.source_code,
        )

    # Broadcast updated engagement to interviewer
    background.add_task(
        manager.broadcast_to_session,
        str(body.session_id),
        {
            "type":           "snapshot",
            "elapsed_seconds": elapsed,
            "char_count":      len(body.source_code),
            "chars_added":     chars_added,
            "keystroke_rate":  body.keystroke_rate,
            "language":        body.language,
        },
        staff_only=True,
    )

    return {"saved": True}


async def _check_similarity(
    db: AsyncSession, session: InterviewSession, problem: Problem, language: str, source_code: str,
) -> tuple[SimilarityReport | None, bool]:
    """Compare code with everything we know about this problem.

    Keeps one report per problem and language: the strongest match seen so far.
    Returns (report, whether it has just become flagged).
    """
    corpus = await load_corpus(db, session, problem, language)
    if not corpus:
        return None, False
    # CPU-bound: keep it off the event loop that serves the live WebSockets
    match = await asyncio.to_thread(
        compare_against_corpus, source_code, language, corpus, starter_code(problem, language))
    if not match:
        return None, False

    report = (await db.execute(
        select(SimilarityReport).where(
            SimilarityReport.session_id == session.id,
            SimilarityReport.problem_id == problem.id,
            SimilarityReport.language == language,
            genuine_reports(),
        ).order_by(SimilarityReport.is_flagged.desc(), SimilarityReport.overall_score.desc()).limit(1)
    )).scalar_one_or_none()

    r = match.result
    if report and (report.is_flagged, report.overall_score) >= (r.is_flagged, r.overall_score * 100):
        return report, False
    newly_flagged = r.is_flagged and not (report and report.is_flagged)
    if not report:
        report = SimilarityReport(session_id=session.id, problem_id=problem.id, language=language)
        db.add(report)
    report.overall_score = r.overall_score * 100
    report.structural_score = r.structural_score * 100
    report.token_score = r.token_score * 100
    report.literal_score = r.literal_score * 100
    report.matched_source = match.label
    report.source_type = match.source
    report.is_flagged = r.is_flagged
    report.diff_json = r.diff_json
    report.analyzed_at = datetime.now(timezone.utc)
    await db.flush()
    return report, newly_flagged


async def run_similarity_check(session_id, problem_id, language, source_code):
    """Background task for snapshots and final submissions."""
    from app.db.base import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        session = await db.get(InterviewSession, session_id)
        problem = await db.get(Problem, problem_id)
        if not session or not problem:
            return
        report, newly_flagged = await _check_similarity(db, session, problem, language, source_code)
        await db.commit()
        if not newly_flagged:
            return
        await manager.broadcast_to_session(
            str(session_id),
            {
                "type":           "similarity_alert",
                "problem_id":     str(problem_id),
                "overall_score":  report.overall_score,
                "is_flagged":     True,
                "language":       language,
                "matched_source": report.matched_source,
                "source_type":    report.source_type,
            },
            staff_only=True,
        )


# ── Behavioral timeline ───────────────────────────────────────────────────────

@router.get("/session/{session_id}/timeline", response_model=BehavioralTimeline)
async def get_behavioral_timeline(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = await get_session_for_interviewer(session_id, db, current_user)
    # Engagement from snapshots
    snaps_result = await db.execute(
        select(CodeSnapshot)
        .where(CodeSnapshot.session_id == session_id)
        .order_by(CodeSnapshot.elapsed_seconds)
    )
    snaps = snaps_result.scalars().all()

    engagement = [
        EngagementPoint(
            elapsed_seconds=s.elapsed_seconds or 0,
            keystroke_rate=s.keystroke_rate or 0.0,
            char_count=s.char_count,
        )
        for s in snaps
    ]

    # Signals
    sigs_result = await db.execute(
        select(ProctoringSignal)
        .where(ProctoringSignal.session_id == session_id)
        .order_by(ProctoringSignal.elapsed_seconds)
    )
    signals = [
        {
            "type":             s.signal_type,
            "risk_level":       s.risk_level,
            "elapsed_seconds":  s.elapsed_seconds,
            "timestamp":        s.timestamp.isoformat(),
            "detail":           s.detail,
        }
        for s in sigs_result.scalars().all()
    ]

    scores = (await score_session(db, session)).scores

    return BehavioralTimeline(
        session_id=session_id,
        engagement=engagement,
        signals=signals,
        risk_score=scores.risk_score,
        focus_score=scores.focus_score,
    )


# ── Similarity reports ────────────────────────────────────────────────────────

@router.get("/session/{session_id}/similarity", response_model=list[SimilarityReportOut])
async def get_similarity_reports(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await get_session_for_interviewer(session_id, db, current_user)
    result = await db.execute(
        select(SimilarityReport)
        .where(SimilarityReport.session_id == session_id, genuine_reports())
        .order_by(SimilarityReport.overall_score.desc())
    )
    return result.scalars().all()


@router.post("/session/{session_id}/similarity/run")
async def run_similarity_now(
    session_id: uuid.UUID,
    problem_id: uuid.UUID,
    language: str,
    source_code: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """On-demand similarity scan (triggered by interviewer)."""
    session = await get_session_for_interviewer(session_id, db, current_user)
    ensure_problem_in_session(session, problem_id)
    problem = await db.get(Problem, problem_id)
    if not problem:
        raise HTTPException(404, "Problem not found")

    report, _ = await _check_similarity(db, session, problem, language, source_code)
    return report or {"message": "Nothing to compare against"}


# ── Computed behavioral score ─────────────────────────────────────────────────

@router.get("/session/{session_id}/score")
async def get_session_score(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return computed engagement/focus/risk/integrity scores for a session."""
    session = await get_session_for_interviewer(session_id, db, current_user)
    result = await score_session(db, session)
    return {
        "session_id":     str(session_id),
        **asdict(result.scores),
        "findings":       [asdict(f) for f in result.findings],
        "signal_count":   result.signal_count,
        "snapshot_count": result.snapshot_count,
    }


# ── Interviewer-wide overview (dashboard + insights) ──────────────────────────

PASS_SCORE = 70


@router.get("/overview")
async def get_overview(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_interviewer),
):
    """Aggregates across all of the current interviewer's sessions."""
    sessions = (await db.execute(
        select(InterviewSession).where(InterviewSession.interviewer_id == current_user.id)
    )).scalars().all()
    ids = [s.id for s in sessions]

    # Signal counts per session per risk level
    per_session: dict[str, dict] = {str(i): {"high": 0, "medium": 0, "low": 0, "needs_review": False} for i in ids}
    if ids:
        rows = (await db.execute(
            select(ProctoringSignal.session_id, ProctoringSignal.risk_level, func.count())
            .where(ProctoringSignal.session_id.in_(ids))
            .group_by(ProctoringSignal.session_id, ProctoringSignal.risk_level)
        )).all()
        for sid, risk, count in rows:
            bucket = "high" if risk in (RiskLevel.high, RiskLevel.critical) else risk.value
            if bucket in per_session[str(sid)]:
                per_session[str(sid)][bucket] += count

    # Finished interviews carry their result, which also covers the edit log, similarity and
    # review decisions. Raw signal counts are only for ones still running or older ones.
    for s in sessions:
        if s.result_json:
            result = json.loads(s.result_json)
            per_session[str(s.id)] = {**result["counts"], "needs_review": result["needs_review"]}
        else:
            per_session[str(s.id)]["needs_review"] = per_session[str(s.id)]["high"] > 0

    scored = [s.final_score for s in sessions if s.final_score is not None]
    flagged_ids = {sid for sid, c in per_session.items() if c["needs_review"]}

    # Last 6 calendar months, oldest first
    now = datetime.now(timezone.utc)
    months = []
    y, m = now.year, now.month
    for _ in range(6):
        months.append((y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    months.reverse()
    monthly = []
    for y, m in months:
        in_month = [s for s in sessions if s.created_at.year == y and s.created_at.month == m]
        monthly.append({
            "month": datetime(y, m, 1).strftime("%b"),
            "interviews": len(in_month),
            "passed": sum(1 for s in in_month if (s.final_score or 0) >= PASS_SCORE),
            "flagged": sum(1 for s in in_month if str(s.id) in flagged_ids),
        })

    buckets = [(0, 20), (21, 40), (41, 60), (61, 80), (81, 100)]
    distribution = [
        {"range": f"{lo}-{hi}", "count": sum(1 for sc in scored if lo <= sc <= hi)}
        for lo, hi in buckets
    ]

    return {
        "total_interviews": len(sessions),
        "completed": sum(1 for s in sessions if s.status == SessionStatus.completed),
        "avg_score": round(sum(scored) / len(scored), 1) if scored else None,
        "pass_rate": round(100 * sum(1 for sc in scored if sc >= PASS_SCORE) / len(scored)) if scored else None,
        "high_risk_signals": sum(c["high"] for c in per_session.values()),
        "flagged_sessions": len(flagged_ids),
        "per_session": per_session,
        "monthly": monthly,
        "score_distribution": distribution,
    }
