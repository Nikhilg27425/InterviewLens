import base64
import hashlib
import hmac
import time
from unittest.mock import patch

from app.core.config import settings
from tests.test_session_security import Interview, client, judge0  # noqa: F401 — fixtures


def get(iv, headers=None):
    return iv.c.get("/api/ice-servers", headers=headers or iv.cand)


def test_needs_a_login_and_defaults_to_stun(client):
    assert client.get("/api/ice-servers").status_code == 401
    [server] = get(Interview(client)).json()["ice_servers"]
    assert all(u.startswith("stun:") for u in server["urls"])


def test_short_lived_turn_credentials(client):
    iv = Interview(client)
    with patch.multiple(settings, TURN_URLS="turn:a:3478, turns:a:443", TURN_SECRET="s3cret"):
        r = get(iv)
    turn = r.json()["ice_servers"][1]
    assert turn["urls"] == ["turn:a:3478", "turns:a:443"]
    assert time.time() < int(turn["username"].split(":")[0]) < time.time() + 13 * 3600
    expected = hmac.new(b"s3cret", turn["username"].encode(), hashlib.sha1).digest()
    assert base64.b64decode(turn["credential"]) == expected
    assert "s3cret" not in r.text


def test_fixed_turn_credentials(client):
    with patch.multiple(settings, TURN_URLS="turn:a", TURN_USERNAME="u", TURN_CREDENTIAL="p"):
        assert get(Interview(client)).json()["ice_servers"][1] == {"urls": ["turn:a"], "username": "u", "credential": "p"}
