"""Interviews without an interviewer: settings, questions, closing and the email."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.services import housekeeping
from tests.test_reviews import JPEG, review, still
from tests.test_session_security import (  # noqa: F401 — fixtures
    Interview, _batch, _heartbeats, _snapshots, auth, client, judge0,
)

CODE = "seen = {}\nfor i, n in enumerate(nums):\n    if target - n in seen:\n        print(seen[target - n], i)\n    seen[n] = i\n"


@pytest.fixture(autouse=True)
def sent():
    with patch("app.services.email.send_email", AsyncMock()) as mock:
        yield mock


def unattended(client, join=True, consent=False, **settings):
    iv = Interview(client, joined=False)
    r = client.post("/api/sessions", headers=iv.staff, json={
        "title": "Solo", "send_invite": False, "candidate_email": iv.email, "problem_ids": [iv.assigned],
        "duration_minutes": 60, "mode": "unattended", **settings})
    assert r.status_code == 201, r.text
    iv.id = r.json()["id"]
    r = client.post("/api/auth/candidate/login", json={"email": iv.email, "access_token": r.json()["access_token"]})
    iv.cand = auth(r.json()["access_token"])
    if join:
        assert client.post(f"/api/sessions/{iv.id}/join", headers=iv.cand, json={"consent": consent}).status_code == 200
    return iv


def answer_code(iv, code=CODE):
    return iv.c.post("/api/submissions/run", headers=iv.cand, json={
        "session_id": iv.id, "problem_id": iv.assigned, "language": "Python", "source_code": code, "is_final": True})


def submit(iv, headers=None):
    return iv.c.post(f"/api/sessions/{iv.id}/submit", headers=headers or iv.cand)


def nxt(iv, headers=None):
    return iv.c.get(f"/api/explanations/session/{iv.id}/next", headers=headers or iv.cand)


def reply(iv, position, text="Because lookups are constant time.", **kw):
    return iv.c.post(f"/api/explanations/session/{iv.id}/answer", headers=iv.cand,
                     json={"position": position, "answer": text, **kw}).json()


def status(iv):
    return iv.c.get(f"/api/sessions/{iv.id}", headers=iv.staff).json()["status"]


def change(iv, **values):
    from app.models.session import InterviewSession

    async def go():
        async with iv.c.db() as db:
            s = await db.get(InterviewSession, uuid.UUID(iv.id))
            for k, v in values.items():
                setattr(s, k, v)
            await db.commit()
    asyncio.run(go())


def ago(**kw):
    return datetime.now(timezone.utc) - timedelta(**kw)


# ── From submit to closed ─────────────────────────────────────────────────────

def test_whole_flow(client, sent):
    iv = unattended(client)
    assert nxt(iv).status_code == 409
    answer_code(iv)
    assert submit(iv, headers=iv.staff).status_code == 403
    assert submit(iv).json() == {"next": "explain"}
    assert submit(iv).json() == {"next": "explain"}              # pressing twice changes nothing
    assert iv.run().status_code == 410                           # no more work on the code

    q = nxt(iv).json()
    assert (q["position"], q["total"], q["done"]) == (1, 3, False) and 85 <= q["seconds_left"] <= 90
    assert q["quote"] in CODE and "listen_for" not in q
    assert nxt(iv, headers=iv.staff).status_code == 403
    assert reply(iv, 1)["position"] == 2
    assert reply(iv, 1, "too late")["position"] == 2             # a repeat doesn't overwrite
    assert reply(iv, 2, "pasted text", pasted=True)["position"] == 3
    sent.assert_not_awaited()
    assert reply(iv, 3, "  ") == {"done": True}
    assert status(iv) == "completed"
    assert nxt(iv).json() == {"done": True}

    answers = review(iv)["answers"]
    assert [a["answer"] for a in answers] == ["Because lookups are constant time.", "pasted text", None]
    assert [a["pasted"] for a in answers] == [False, True, False] and answers[0]["listen_for"]

    sent.assert_awaited_once()
    mail = sent.await_args.args[0]
    assert mail.to.startswith("int_") and iv.id in mail.text and "submitted their answers" in mail.text


def test_nothing_submitted_closes_right_away(client, sent):
    iv = unattended(client)
    assert submit(iv).json() == {"next": "done"}
    assert status(iv) == "completed"
    sent.assert_awaited_once()


def test_each_question_has_its_own_clock(client):
    from sqlalchemy import update
    from app.models.review import Explanation
    iv = unattended(client)
    answer_code(iv)
    submit(iv)
    nxt(iv)

    async def later():
        async with client.db() as db:
            await db.execute(update(Explanation).where(Explanation.session_id == uuid.UUID(iv.id), Explanation.position == 1)
                             .values(asked_at=ago(seconds=101)))
            await db.commit()
    asyncio.run(later())
    assert reply(iv, 1)["position"] == 2
    assert review(iv)["answers"][0]["answer"] is None


def test_live_interviews_are_not_closed_by_submitting(client, sent):
    iv = Interview(client)
    answer_code(iv)
    assert submit(iv).json() == {"next": "done"}
    assert status(iv) == "active" and iv.run().status_code == 200
    sent.assert_not_awaited()


# ── Closing by itself ─────────────────────────────────────────────────────────

def test_sweep_closes_only_what_is_over(client, sent):
    running, timed_out, abandoned, live = unattended(client), unattended(client), unattended(client), Interview(client)
    change(timed_out, started_at=ago(minutes=63))
    change(live, started_at=ago(minutes=63))
    answer_code(abandoned)
    submit(abandoned)
    asyncio.run(housekeeping.run_once())
    assert [status(i) for i in (running, timed_out, abandoned, live)] == ["active", "completed", "active", "active"]
    assert "ran out of time" in sent.await_args.args[0].text
    change(abandoned, submitted_at=ago(minutes=11))
    asyncio.run(housekeeping.run_once())
    asyncio.run(housekeeping.run_once())
    assert status(abandoned) == "completed" and sent.await_count == 2


def test_must_begin_in_time(client):
    iv = unattended(client, join=False, available_until=ago(minutes=1).isoformat())
    r = client.post(f"/api/sessions/{iv.id}/join", headers=iv.cand)
    assert r.status_code == 410 and "has passed" in r.json()["detail"]
    ok = unattended(client, available_until=(ago() + timedelta(hours=1)).isoformat())
    change(ok, available_until=ago(minutes=1))                   # already begun: may carry on
    assert client.post(f"/api/sessions/{ok.id}/join", headers=ok.cand).status_code == 200


# ── Checks that are switched off ──────────────────────────────────────────────

def _monitor(iv, camera, screen):
    import json
    iv.started(600)
    beats = _heartbeats(iv, 600, 600)
    for b in beats:
        b.checks = json.dumps({"camera": camera, "detector": "ok", "screen": screen})
    iv.add(*_snapshots(iv, 20, 600), *beats)


def test_a_disabled_check_is_never_held_against_anyone(client):
    iv = unattended(client, consent=True, disabled_checks=["camera"])
    assert client.get(f"/api/sessions/{iv.id}", headers=iv.cand).json()["disabled_checks"] == ["camera"]
    _monitor(iv, camera=False, screen=True)
    iv.signal(signal_type="no_face")
    iv.signal(signal_type="looking_away")
    data = review(iv)
    assert data["items"] == [] and data["scores"]["integrity_score"] == 100

    same_but_on = unattended(client, consent=True)
    _monitor(same_but_on, camera=False, screen=True)
    assert [i["type"] for i in review(same_but_on)["items"]] == ["camera_check_off"]


def test_screen_is_not_expected_without_consent_when_nobody_watches(client):
    without, with_consent = unattended(client), unattended(client, consent=True)
    for iv in (without, with_consent):
        _monitor(iv, camera=True, screen=False)
    assert review(without)["items"] == []
    assert [i["type"] for i in review(with_consent)["items"]] == ["screen_check_off"]


def test_unknown_checks_and_modes_are_rejected(client):
    iv = Interview(client)
    for bad in ({"mode": "robot"}, {"disabled_checks": ["everything"]}):
        r = client.post("/api/sessions", headers=iv.staff, json={"title": "x", "send_invite": False, **bad})
        assert r.status_code == 422


# ── Identity ──────────────────────────────────────────────────────────────────

def _identity(iv, kind, image=JPEG, **kw):
    import base64
    return iv.c.post(f"/api/evidence/session/{iv.id}/identity", headers=iv.cand, json={
        "kind": kind, "image": base64.b64encode(image).decode(), "consent": True, **kw})


def _verdict(iv, verdict, headers=None):
    return iv.c.put(f"/api/reviews/session/{iv.id}/identity", headers=headers or iv.staff, json={"verdict": verdict})


def test_identity_photos(client):
    iv = unattended(client, join=False)
    assert _identity(iv, "face", consent=False).status_code == 422
    assert _identity(iv, "face").status_code == 201
    assert _identity(iv, "id_document").status_code == 201
    first = review(iv)["identity"]
    assert _identity(iv, "id_document").status_code == 201       # retake replaces
    who = review(iv)["identity"]
    assert who["face"] == first["face"] and who["id_document"] != first["id_document"]
    client.post(f"/api/sessions/{iv.id}/join", headers=iv.cand)
    assert _identity(iv, "face").status_code == 409              # not once it has begun
    assert still(iv).status_code == 403                          # separate from consent to stills

    url = f"/api/evidence/{who['id_document']}/image"
    assert client.get(url, headers=iv.cand).status_code == 403
    assert _verdict(iv, "match", headers=iv.cand).status_code == 403
    assert _verdict(iv, "mismatch").json()["needs_review"] is True
    data = _verdict(iv, "match").json()
    assert data["identity"]["verdict"] == "match" and data["identity"]["id_document"] is None
    assert client.get(url, headers=iv.staff).status_code == 404  # the ID isn't kept


def test_identity_can_be_switched_off(client):
    iv = unattended(client, join=False, disabled_checks=["identity"])
    assert _identity(iv, "face").status_code == 409
    assert review(iv)["identity"]["asked"] is False


# ── Invitation ────────────────────────────────────────────────────────────────

def test_invitation_says_what_to_expect(client):
    solo, live = unattended(client, join=False), Interview(client, joined=False)
    def html(iv):
        return client.get(f"/api/sessions/{iv.id}/invite-preview", headers=iv.staff).json()["html"]
    assert "on your own" in html(solo) and "microphone" not in html(solo)
    assert "live technical interview" in html(live) and "microphone" in html(live)
