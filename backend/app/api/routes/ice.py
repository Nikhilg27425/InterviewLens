"""Servers that help two browsers reach each other for live video and audio."""
import base64
import hashlib
import hmac
import secrets
import time

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.core.config import settings
from app.models.user import User

router = APIRouter(prefix="/ice-servers", tags=["webrtc"])

STUN = {"urls": ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"]}
TURN_LIFETIME_SECONDS = 12 * 3600


@router.get("")
async def ice_servers(_: User = Depends(get_current_user)):
    servers = [STUN]
    urls = [u.strip() for u in settings.TURN_URLS.split(",") if u.strip()]
    if urls and settings.TURN_SECRET:
        # Short-lived credentials (coturn's use-auth-secret); the name is random, not the user's
        username = f"{int(time.time()) + TURN_LIFETIME_SECONDS}:{secrets.token_hex(8)}"
        digest = hmac.new(settings.TURN_SECRET.encode(), username.encode(), hashlib.sha1).digest()
        servers.append({"urls": urls, "username": username, "credential": base64.b64encode(digest).decode()})
    elif urls and settings.TURN_USERNAME:
        servers.append({"urls": urls, "username": settings.TURN_USERNAME, "credential": settings.TURN_CREDENTIAL})
    return {"ice_servers": servers}
