"""Still images behind flags. Written by the candidate's browser with their consent,
read by the interviewer, deleted automatically (services/housekeeping.py)."""
import base64
import binascii
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.api.deps import get_current_user, get_session_for_candidate, get_session_for_interviewer
from app.core.config import settings
from app.db.base import get_db
from app.models.review import Evidence
from app.models.session import SessionStatus
from app.models.user import User
from app.services.session_rules import (
    FINAL_GRACE_SECONDS, disabled_checks, ensure_candidate_can_work, trusted_elapsed,
)

router = APIRouter(prefix="/evidence", tags=["evidence"])

MAX_IMAGE_BYTES = 300_000
MAX_PER_KIND = {"camera": 25, "screen": 15}


class StillIn(BaseModel):
    kind: Literal["camera", "screen"]
    signal_type: Literal["no_face", "multiple_faces", "phone_detected", "looking_away", "tab_switch", "window_blur"]
    image: str = Field(max_length=MAX_IMAGE_BYTES * 4 // 3 + 4)     # base64 JPEG
    elapsed_seconds: int | None = None


class IdentityIn(BaseModel):
    kind: Literal["face", "id_document"]
    image: str = Field(max_length=MAX_IMAGE_BYTES * 4 // 3 + 4)
    consent: Literal[True]


def decode_jpeg(data: str) -> bytes:
    try:
        image = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "The image isn't valid base64")
    if not (image.startswith(b"\xff\xd8\xff") and image.rstrip(b"\0").endswith(b"\xff\xd9")):
        raise HTTPException(422, "The image isn't a JPEG")
    if len(image) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "The image is too large")
    return image


def expiry() -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=settings.EVIDENCE_DAYS)


@router.post("/session/{session_id}", status_code=201)
async def add_still(
    session_id: uuid.UUID,
    body: StillIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = await get_session_for_candidate(session_id, db, current_user)
    ensure_candidate_can_work(session, FINAL_GRACE_SECONDS)
    if not session.consented_at:
        raise HTTPException(403, "The candidate hasn't agreed to photos being saved")
    count = (await db.execute(select(func.count()).select_from(Evidence).where(
        Evidence.session_id == session_id, Evidence.kind == body.kind))).scalar()
    if count >= MAX_PER_KIND[body.kind]:
        raise HTTPException(409, "Enough photos have been saved for this interview")
    db.add(Evidence(
        session_id=session_id, kind=body.kind, signal_type=body.signal_type, image=decode_jpeg(body.image),
        elapsed_seconds=trusted_elapsed(session, body.elapsed_seconds), expires_at=expiry(),
    ))
    return {"saved": True}


@router.post("/session/{session_id}/identity", status_code=201)
async def add_identity_photo(
    session_id: uuid.UUID,
    body: IdentityIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The candidate's own photo or their ID, before they begin. A retake replaces it."""
    session = await get_session_for_candidate(session_id, db, current_user)
    if session.started_at or session.status in (SessionStatus.completed, SessionStatus.cancelled):
        raise HTTPException(409, "Identity photos are taken before the interview begins")
    if "identity" in disabled_checks(session):
        raise HTTPException(409, "This interview doesn't ask for identity photos")
    image = decode_jpeg(body.image)
    await db.execute(delete(Evidence).where(Evidence.session_id == session_id, Evidence.kind == body.kind))
    db.add(Evidence(session_id=session_id, kind=body.kind, image=image, expires_at=expiry()))
    return {"saved": True}


async def _for_interviewer(evidence_id: uuid.UUID, db: AsyncSession, user: User, *options) -> Evidence:
    item = (await db.execute(select(Evidence).options(*options).where(
        Evidence.id == evidence_id, Evidence.expires_at > datetime.now(timezone.utc),
    ))).scalar_one_or_none()
    if not item:
        raise HTTPException(404, "This photo has been deleted")
    await get_session_for_interviewer(item.session_id, db, user)
    return item


@router.get("/{evidence_id}/image")
async def get_image(
    evidence_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = await _for_interviewer(evidence_id, db, current_user, undefer(Evidence.image))
    return Response(item.image, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.delete("/{evidence_id}", status_code=204)
async def delete_evidence(
    evidence_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await db.delete(await _for_interviewer(evidence_id, db, current_user))
