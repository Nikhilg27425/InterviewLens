"""
Behavioral analytics — the single source of truth for session scores.

Every endpoint that reports a risk or integrity number goes through this module,
so an interviewer never sees two different scores for the same session.

  - Risk: proctoring signals and edit-log findings, merged into incidents and capped per category
  - Integrity: 100 minus risk and any flagged similarity; None when too little
    monitoring data arrived to vouch for the session
  - Engagement / focus: typing rate from code snapshots

Scores are 0–100 floats and are prompts for human review, never a verdict.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.review import FindingReview
from app.models.session import InterviewSession
from app.models.signal import ProctoringSignal
from app.models.similarity import SimilarityReport
from app.models.snapshot import CodeSnapshot
from app.models.submission import Submission
from app.services.editlog import Finding, analyse_session
from app.services.session_rules import deadline, unused_checks

RISK_WEIGHTS = {
    "critical": 40,
    "high":     25,
    "medium":    8,
    "low":       2,
    "info":      0,
}

# One action often fires several events (switching tabs = tab_switch + window_blur).
# Events in the same category within this window count as a single incident.
INCIDENT_WINDOW_SECONDS = 5

# signal_type -> category
CATEGORIES = {
    "tab_switch": "focus", "window_blur": "focus", "fullscreen_exit": "focus",
    "clipboard_paste": "paste", "large_paste": "paste", "rapid_code_gain": "paste",
    "clipboard_copy": "minor", "right_click": "minor",
    "devtools_open": "devtools",
    "multiple_faces": "camera", "no_face": "camera", "phone_detected": "camera", "camera_off": "camera",
    "virtual_camera": "minor", "looking_away": "attention",
    "multiple_monitors": "screen", "screen_share_stopped": "screen",
    "code_similarity": "similarity",
    # Findings from the edit log (services/editlog.py)
    "external_paste": "paste", "bulk_insert": "paste", "rapid_typing": "paste",
    "linear_typing": "process", "absence_then_solution": "process",
    "submission_mismatch": "tampering", "unexpected_text": "tampering",
    "opened_twice": "tampering",
    "monitoring_gap": "monitoring", "missing_batches": "monitoring", "detector_off": "monitoring",
    "camera_check_off": "camera", "screen_check_off": "screen",
}
# Which signals each optional check produces
SIGNALS_OF_CHECK = {
    "camera": ("no_face", "multiple_faces", "phone_detected", "camera_off", "virtual_camera"),
    "gaze":   ("looking_away",),
    "screen": ("screen_share_stopped", "multiple_monitors"),
}
# The edit log sees these too and can tell the candidate's own code from outside text
SUPERSEDED_BY_EDIT_LOG = {"clipboard_paste", "large_paste", "rapid_code_gain"}
# The most each category can add, so weak evidence repeated many times
# can't outweigh strong evidence.
CATEGORY_CAPS = {
    "minor": 5, "devtools": 25, "focus": 40, "camera": 40, "screen": 25, "similarity": 40, "paste": 75,
    "attention": 8, "process": 35, "tampering": 40, "monitoring": 20,
}

SIMILARITY_WEIGHT = 0.4

# The browser saves a snapshot every 30s. Fewer than half of the expected ones
# means monitoring was blocked, broken or barely started.
SNAPSHOT_INTERVAL_SECONDS = 30
MIN_EXPECTED_SNAPSHOTS = 2
MIN_COVERAGE = 0.5


@dataclass
class RiskResult:
    score:         float
    level:         str     # low | medium | high | critical
    incidents:     int     # signals left after merging duplicates
    high_severity: int     # incidents rated high or critical


@dataclass
class AnalyticsScore:
    engagement_score: float | None   # None when no snapshot data available
    focus_score:      float | None   # None when fewer than 2 snapshots
    risk_score:       float
    integrity_score:  float | None   # None when monitoring data is insufficient
    data_quality:     str            # "ok" | "insufficient"
    coverage:         float          # 0-1: share of expected snapshots received
    summary:          str


def compute_risk(signals: list[dict]) -> RiskResult:
    """signals: [{signal_type, risk_level, elapsed_seconds?}]"""
    by_category: dict[str, list[tuple[int | None, int]]] = {}
    for s in signals:
        weight = RISK_WEIGHTS.get(s.get("risk_level", "info"), 0)
        category = CATEGORIES.get(s.get("signal_type"))
        if weight and category:
            by_category.setdefault(category, []).append((s.get("elapsed_seconds"), weight))

    total, incidents, high_severity = 0, 0, 0
    for category, events in by_category.items():
        # Without a time we can't tell what belongs together: keep those separate
        weights = [w for t, w in events if t is None]
        start = None
        for t, w in sorted((e for e in events if e[0] is not None), key=lambda e: e[0]):
            if start is not None and t - start <= INCIDENT_WINDOW_SECONDS:
                weights[-1] = max(weights[-1], w)
            else:
                weights.append(w)
                start = t
        incidents += len(weights)
        high_severity += sum(1 for w in weights if w >= RISK_WEIGHTS["high"])
        total += min(CATEGORY_CAPS[category], sum(weights))

    score = float(min(100, total))
    level = (
        "critical" if score >= 60 else
        "high"     if score >= 40 else
        "medium"   if score >= 20 else
        "low"
    )
    return RiskResult(score, level, incidents, high_severity)


def snapshot_coverage(snapshot_count: int, monitored_seconds: float) -> float:
    """Share of the snapshots we should have received that actually arrived."""
    expected = int(monitored_seconds // SNAPSHOT_INTERVAL_SECONDS)
    if expected < MIN_EXPECTED_SNAPSHOTS:
        return 0.0
    return min(1.0, snapshot_count / expected)


def compute_scores(
    snapshots: list[dict],            # [{elapsed_seconds, keystroke_rate, char_count}]
    signals:   list[dict],            # [{risk_level, signal_type, elapsed_seconds}]
    similarity_scores: list[float],   # overall_score (0-100) of FLAGGED reports only
    coverage:  float = 1.0,
) -> AnalyticsScore:

    # ── Engagement: average typing rate, 16.7 edits/min → 100 ─────────────────
    engagement = None
    if snapshots:
        avg_kpm = sum(s.get("keystroke_rate") or 0 for s in snapshots) / len(snapshots)
        engagement = round(min(100.0, avg_kpm * 6), 1)

    # ── Focus: share of snapshots with any typing ─────────────────────────────
    focus = None
    if len(snapshots) >= 2:
        idle = sum(1 for s in snapshots if (s.get("keystroke_rate") or 0) < 0.5)
        focus = round(100.0 - (idle / len(snapshots)) * 100, 1)

    # ── Risk + integrity ──────────────────────────────────────────────────────
    risk = compute_risk(signals)
    sufficient = coverage >= MIN_COVERAGE
    integrity = None
    if sufficient:
        penalty = max(similarity_scores, default=0.0) * SIMILARITY_WEIGHT
        integrity = round(max(0.0, 100.0 - risk.score - penalty), 1)

    # ── Summary text ──────────────────────────────────────────────────────────
    if not sufficient:
        verdict = f"not scored — only {coverage:.0%} of the expected monitoring data arrived"
    elif risk.high_severity or similarity_scores or integrity < 60:
        verdict = "review recommended"
    elif integrity >= 80:
        verdict = "no significant concerns"
    else:
        verdict = "moderate"
    typing = (
        "no data"  if engagement is None else
        "high"     if engagement >= 70 else
        "moderate" if engagement >= 40 else
        "low"
    )
    summary = (
        f"Engagement: {typing}. "
        f"Risk signals: {risk.level} ({risk.incidents} incident{'' if risk.incidents == 1 else 's'}). "
        f"Integrity: {verdict}."
    )

    return AnalyticsScore(
        engagement_score=engagement,
        focus_score=focus,
        risk_score=risk.score,
        integrity_score=integrity,
        data_quality="ok" if sufficient else "insufficient",
        coverage=round(coverage, 2),
        summary=summary,
    )


# ── Loading a session's evidence ──────────────────────────────────────────────

def signal_dicts(records) -> list[dict]:
    return [
        {"signal_type": s.signal_type.value, "risk_level": s.risk_level.value,
         "elapsed_seconds": s.elapsed_seconds}
        for s in records
    ]


def finding_signal(f: Finding) -> dict:
    return {"signal_type": f.type, "risk_level": f.risk_level, "elapsed_seconds": f.elapsed_seconds}


def genuine_reports():
    """Filter out reports from before starter code stopped being used as a reference:
    they flagged candidates for resembling the template they were given."""
    return or_(
        SimilarityReport.matched_source.is_(None),
        ~SimilarityReport.matched_source.startswith("starter_", autoescape=True),
    )


async def monitored_until(db: AsyncSession, session: InterviewSession) -> datetime:
    """When the candidate stopped working. Snapshots stop once they submit, even
    though the session stays open until the interviewer ends it."""
    end = min(datetime.now(timezone.utc), deadline(session))
    if session.ended_at:
        end = min(end, session.ended_at)
    if session.mode == "unattended" and session.submitted_at:
        return min(end, session.submitted_at)
    submitted = (await db.execute(
        select(Submission.submitted_at, Submission.is_final)
        .where(Submission.session_id == session.id)
    )).all()
    # The latest run of any kind: a stray early "final" doesn't end monitoring
    if any(is_final for _, is_final in submitted):
        end = min(end, max(at for at, _ in submitted))
    return end


@dataclass
class SessionScore:
    scores:         AnalyticsScore
    findings:       list[Finding]    # from the edit log
    signals:        list[ProctoringSignal]   # the ones that count, see SUPERSEDED_BY_EDIT_LOG
    signal_count:   int
    snapshot_count: int


async def score_session(db: AsyncSession, session: InterviewSession) -> SessionScore:
    snaps = (await db.execute(
        select(CodeSnapshot.keystroke_rate, CodeSnapshot.captured_at)
        .where(CodeSnapshot.session_id == session.id)
    )).all()
    signals = (await db.execute(
        select(ProctoringSignal).where(ProctoringSignal.session_id == session.id)
    )).scalars().all()
    explained = set((await db.execute(select(FindingReview.key).where(
        FindingReview.session_id == session.id, FindingReview.verdict == "explained",
    ))).scalars())
    similar = (await db.execute(
        select(SimilarityReport.problem_id, SimilarityReport.language, SimilarityReport.overall_score).where(
            SimilarityReport.session_id == session.id,
            SimilarityReport.is_flagged.is_(True),
            genuine_reports(),
        )
    )).all()

    coverage = 0.0
    unused = {t for check in unused_checks(session) for t in SIGNALS_OF_CHECK.get(check, ())}
    counted = [s for s in signals if s.signal_type.value not in unused]
    findings: list[Finding] = []
    if session.started_at:
        end = await monitored_until(db, session)
        # A snapshot can land just after the final submission
        received = sum(1 for s in snaps if s.captured_at <= end + timedelta(seconds=SNAPSHOT_INTERVAL_SECONDS))
        coverage = snapshot_coverage(received, (end - session.started_at).total_seconds())

        log = await analyse_session(db, session, end)
        if log:
            coverage = min(coverage, log.coverage)
            findings = log.findings
            if log.events:
                counted = [s for s in counted if s.signal_type.value not in SUPERSEDED_BY_EDIT_LOG]

    scores = compute_scores(
        snapshots=[{"keystroke_rate": s.keystroke_rate} for s in snaps],
        # What an interviewer marked "explained" no longer counts
        signals=signal_dicts(s for s in counted if f"signal:{s.signal_type.value}" not in explained)
                + [finding_signal(f) for f in findings if f.key not in explained],
        similarity_scores=[s.overall_score for s in similar
                           if f"similarity:{s.problem_id}:{s.language}" not in explained],
        coverage=coverage,
    )
    return SessionScore(scores, findings, counted, len(signals), len(snaps))
