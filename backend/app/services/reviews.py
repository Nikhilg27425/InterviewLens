"""
Everything worth a person's attention in one interview, and what they decided about it.

Scores only decide what to look at first. A finding someone marks "explained" stops
counting; nothing here ever rejects a candidate.
"""
import json
from dataclasses import asdict, dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.review import Evidence, Explanation, FindingReview
from app.models.session import InterviewSession
from app.models.similarity import SimilarityReport
from app.services.analytics import SessionScore, genuine_reports, score_session
from app.services.session_rules import disabled_checks

SEVERITY = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


@dataclass
class ReviewItem:
    key:             str
    source:          str                 # signal | recording | similarity
    type:            str
    risk_level:      str
    detail:          str | None
    count:           int = 1
    t:               int | None = None   # ms into the interview, first time
    problem_id:      str | None = None
    language:        str | None = None
    evidence:        list[dict] = field(default_factory=list)
    verdict:         str | None = None   # concern | explained
    note:            str | None = None


async def review_items(db: AsyncSession, session: InterviewSession, score: SessionScore) -> list[ReviewItem]:
    """Most serious first. Repeated signals of one type are a single item."""
    items: dict[str, ReviewItem] = {}
    for f in score.findings:
        items[f.key] = ReviewItem(f.key, "recording", f.type, f.risk_level, f.detail, t=f.t,
                                  problem_id=f.problem_id, language=f.language)
    for s in score.signals:
        if SEVERITY[s.risk_level.value] == 0:
            continue
        key = f"signal:{s.signal_type.value}"
        t = s.elapsed_seconds * 1000 if s.elapsed_seconds is not None else None
        if key in items:
            items[key].count += 1
        else:
            items[key] = ReviewItem(key, "signal", s.signal_type.value, s.risk_level.value, s.detail, t=t)

    reports = (await db.execute(select(SimilarityReport).where(
        SimilarityReport.session_id == session.id, SimilarityReport.is_flagged.is_(True), genuine_reports(),
    ))).scalars().all()
    for r in reports:
        key = similarity_key(r.problem_id, r.language)
        items[key] = ReviewItem(key, "similarity", "code_similarity", "high",
                                f"{r.overall_score:.0f}% similar to {r.matched_source or 'another solution'}",
                                problem_id=str(r.problem_id) if r.problem_id else None, language=r.language)

    stills = (await db.execute(
        select(Evidence).where(Evidence.session_id == session.id, Evidence.signal_type.is_not(None))
        .order_by(Evidence.created_at)
    )).scalars().all()
    for e in stills:
        item = items.get(f"signal:{e.signal_type}")
        if item:
            item.evidence.append({"id": str(e.id), "kind": e.kind, "elapsed_seconds": e.elapsed_seconds})

    for review in (await db.execute(
        select(FindingReview).where(FindingReview.session_id == session.id)
    )).scalars().all():
        if review.key in items:
            items[review.key].verdict = review.verdict
            items[review.key].note = review.note
    return sorted(items.values(), key=lambda i: (-SEVERITY[i.risk_level], i.t or 0))


async def identity(db: AsyncSession, session: InterviewSession) -> dict:
    """Ids of the identity photos that still exist, and the interviewer's decision."""
    photos = dict((await db.execute(
        select(Evidence.kind, Evidence.id).where(
            Evidence.session_id == session.id, Evidence.kind.in_(("face", "id_document")))
    )).all())
    return {
        "asked":       "identity" not in disabled_checks(session),
        "face":        photos.get("face"),
        "id_document": photos.get("id_document"),
        "verdict":     session.identity_verdict,
    }


async def answers(db: AsyncSession, session: InterviewSession) -> list[dict]:
    rows = (await db.execute(
        select(Explanation).where(Explanation.session_id == session.id).order_by(Explanation.position)
    )).scalars().all()
    return [{"question": e.question, "listen_for": e.listen_for, "quote": e.quote, "answer": e.answer,
             "pasted": e.pasted, "seconds": int((e.answered_at - e.asked_at).total_seconds())
             if e.answered_at and e.asked_at else None} for e in rows]


def similarity_key(problem_id, language: str) -> str:
    return f"similarity:{problem_id}:{language}"


def needs_review(score: SessionScore, items: list[ReviewItem], who: dict) -> bool:
    if who["verdict"] == "mismatch" or (who["id_document"] and not who["verdict"]):
        return True
    if score.scores.data_quality != "ok":
        return True
    undecided = [i for i in items if i.verdict is None and SEVERITY[i.risk_level] >= SEVERITY["medium"]]
    serious = any(SEVERITY[i.risk_level] >= SEVERITY["high"] for i in undecided)
    return bool(undecided) and (serious or score.scores.risk_score >= 20)


async def store_result(db: AsyncSession, session: InterviewSession) -> dict:
    """Save the outcome on the interview, so lists and dashboards show the same numbers
    as the interview page. Called when it ends and after every review decision."""
    score = await score_session(db, session)
    items = await review_items(db, session, score)
    open_items = [i for i in items if i.verdict != "explained"]
    result = {
        **asdict(score.scores),
        "needs_review": needs_review(score, items, await identity(db, session)),
        "counts": {
            "high":   sum(1 for i in open_items if i.risk_level in ("high", "critical")),
            "medium": sum(1 for i in open_items if i.risk_level == "medium"),
            "low":    sum(1 for i in open_items if i.risk_level == "low"),
        },
    }
    session.result_json = json.dumps(result)
    await db.flush()
    return result
