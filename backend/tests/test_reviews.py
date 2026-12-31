"""Evidence photos, review decisions, retention and the numbers on the dashboard."""
import asyncio
import base64
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.review import Evidence
from tests.test_session_security import (  # noqa: F401 — fixtures
    Interview, _batch, _heartbeats, _snapshots, client, judge0,
)

JPEG = b"\xff\xd8\xff\xe0" + b"x" * 200 + b"\xff\xd9"


def consented(client, **kw):
    iv = Interview(client, joined=False)
    r = client.post(f"/api/sessions/{iv.id}/join", headers=iv.cand, json={"consent": True})
    assert r.status_code == 200 and r.json()["status"] == "active"
    return iv


def still(iv, image=JPEG, headers=None, **kw):
    return iv.c.post(f"/api/evidence/session/{iv.id}", headers=headers or iv.cand, json={
        "kind": "camera", "signal_type": "phone_detected", "image": base64.b64encode(image).decode(),
        "elapsed_seconds": 5, **kw})


def review(iv, headers=None):
    r = iv.c.get(f"/api/reviews/session/{iv.id}", headers=headers or iv.staff)
    return r if headers else r.json()


def decide(iv, key, verdict, note=None, headers=None):
    return iv.c.put(f"/api/reviews/session/{iv.id}", headers=headers or iv.staff,
                    json={"key": key, "verdict": verdict, "note": note})


def monitored(iv):
    iv.started(600)
    iv.add(*_snapshots(iv, 20, 600), *_heartbeats(iv, 600, 600))


# ── Photos ────────────────────────────────────────────────────────────────────

def test_nothing_is_saved_without_consent(client):
    iv = Interview(client)
    assert still(iv).status_code == 403
    assert review(iv)["consented"] is False


def test_only_the_interviewer_sees_photos(client):
    iv, stranger = consented(client), Interview(client)
    iv.signal(signal_type="phone_detected")
    assert still(iv, headers=iv.staff).status_code == 403
    assert still(iv).status_code == 201
    [item] = review(iv)["items"]
    url = f"/api/evidence/{item['evidence'][0]['id']}"
    for headers in (iv.cand, stranger.staff, stranger.cand):
        assert client.get(f"{url}/image", headers=headers).status_code == 403
        assert client.delete(url, headers=headers).status_code == 403
    r = client.get(f"{url}/image", headers=iv.staff)
    assert r.content == JPEG and r.headers["content-type"] == "image/jpeg" and r.headers["cache-control"] == "no-store"
    assert client.delete(url, headers=iv.staff).status_code == 204
    assert client.get(f"{url}/image", headers=iv.staff).status_code == 404


def test_only_reasonable_jpegs_and_only_so_many(client):
    iv = consented(client)
    assert still(iv, image=b"<svg onload=alert(1)>").status_code == 422
    assert still(iv, image=JPEG[:-2]).status_code == 422
    assert still(iv, image=JPEG[:-2] + b"x" * 400_000 + JPEG[-2:]).status_code == 422
    assert still(iv, signal_type="right_click").status_code == 422
    codes = [still(iv, kind="screen", signal_type="tab_switch").status_code for _ in range(16)]
    assert codes == [201] * 15 + [409]
    assert still(iv).status_code == 201


def test_photos_expire(client):
    from app.services import housekeeping
    iv = consented(client)
    iv.signal(signal_type="phone_detected")
    still(iv)
    still(iv)

    async def ids_and_expire_one():
        async with client.db() as db:
            rows = (await db.execute(select(Evidence).where(Evidence.session_id == uuid.UUID(iv.id)))).scalars().all()
            assert all(timedelta(days=29) < r.expires_at - r.created_at <= timedelta(days=30) for r in rows)
            rows[0].expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await db.commit()
            return str(rows[0].id), str(rows[1].id)
    old, new = asyncio.run(ids_and_expire_one())
    assert client.get(f"/api/evidence/{old}/image", headers=iv.staff).status_code == 404    # even before cleanup
    asyncio.run(housekeeping.run_once())
    assert [e["id"] for e in review(iv)["items"][0]["evidence"]] == [new]


# ── Decisions ─────────────────────────────────────────────────────────────────

def test_candidates_cannot_see_or_change_the_review(client):
    iv = Interview(client)
    iv.signal()
    assert review(iv, headers=iv.cand).status_code == 403
    assert decide(iv, "signal:tab_switch", "explained", headers=iv.cand).status_code == 403


def test_explained_findings_stop_counting(client):
    iv = Interview(client)
    monitored(iv)
    paste = "for i in range(10):\n    print(i * i, i + i, i ** i, 'copied')\n"
    _batch(iv, events=[{"k": "open", "t": 0, "p": iv.assigned, "l": "Python", "ins": ""},
                       {"k": "edit", "t": 10, "p": iv.assigned, "l": "Python", "ins": paste, "src": "paste"}])
    for t in (10, 100):
        iv.signal(elapsed_seconds=t)
    data = review(iv)
    assert data["needs_review"] and data["scores"]["risk_score"] == 25 + 16
    paste_item, tabs = data["items"]
    assert (paste_item["type"], tabs["type"], tabs["count"]) == ("external_paste", "tab_switch", 2)

    data = decide(iv, paste_item["key"], "explained", "Their own notes").json()
    assert data["scores"]["risk_score"] == 16 and not data["needs_review"]
    assert (data["items"][0]["verdict"], data["items"][0]["note"]) == ("explained", "Their own notes")
    assert decide(iv, tabs["key"], "concern").json()["scores"]["risk_score"] == 16
    assert decide(iv, paste_item["key"], None).json()["scores"]["risk_score"] == 41
    assert decide(iv, "signal:phone_detected", "explained").status_code == 404
    assert iv.score()["risk_score"] == 41


def test_dashboard_shows_the_same_result_as_the_interview(client):
    iv = Interview(client)
    monitored(iv)
    iv.signal(signal_type="multiple_faces", elapsed_seconds=30)

    def overview():
        return client.get("/api/analytics/overview", headers=iv.staff).json()
    client.post(f"/api/sessions/{iv.id}/end", headers=iv.staff)
    assert overview()["per_session"][iv.id] == {"high": 1, "medium": 0, "low": 0, "needs_review": True}
    assert overview()["flagged_sessions"] == 1
    decide(iv, "signal:multiple_faces", "explained", "Flatmate walked past")
    assert overview()["per_session"][iv.id] == {"high": 0, "medium": 0, "low": 0, "needs_review": False}
    assert overview()["flagged_sessions"] == 0


def test_unscored_interviews_need_review(client):
    iv = Interview(client)
    iv.started(1200)
    client.post(f"/api/sessions/{iv.id}/end", headers=iv.staff)
    row = client.get("/api/analytics/overview", headers=iv.staff).json()["per_session"][iv.id]
    assert row["needs_review"] and row["high"] == 0
