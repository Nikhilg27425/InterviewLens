"""Background upkeep: deletes expired photos and closes finished unattended interviews."""
import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import delete

from app.models.review import Evidence
from app.services.unattended import close_overdue

logger = logging.getLogger(__name__)

EVERY_SECONDS = 60


async def delete_expired_evidence(db) -> int:
    result = await db.execute(delete(Evidence).where(Evidence.expires_at <= datetime.now(timezone.utc)))
    await db.commit()
    return result.rowcount


async def run_once() -> None:
    import app.db.base as base   # looked up late so tests can swap the database
    async with base.AsyncSessionLocal() as db:
        deleted = await delete_expired_evidence(db)
        if deleted:
            logger.info("Deleted %d expired photos", deleted)
        closed = await close_overdue(db)
        if closed:
            logger.info("Closed %d unattended interviews", closed)


async def run_forever() -> None:
    while True:
        try:
            await run_once()
        except Exception:   # noqa: BLE001 — keep going; the next round may succeed
            logger.exception("Housekeeping failed")
        await asyncio.sleep(EVERY_SECONDS)
