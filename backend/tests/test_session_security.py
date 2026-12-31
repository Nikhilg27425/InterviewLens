"""
API tests for access control, the server-side time limit and scoring,
against a disposable PostgreSQL database.
"""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import asyncpg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from tests.conftest import PG_HOST, PG_PASS, PG_PORT, PG_USER, make_test_url

TEST_DB = "il_security_test"


async def _admin(sql: str):
    c = await asyncpg.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, database="postgres")
    await c.execute(sql)
    await c.close()


@pytest.fixture(scope="module")
def client():
    asyncio.run(_admin(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
    asyncio.run(_admin(f"CREATE DATABASE {TEST_DB}"))
    # NullPool: the app and the helpers below run on different event loops
    engine = create_async_engine(make_test_url(TEST_DB), poolclass=NullPool)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    import app.db.base as db_base
    import app.main as main
    import app.websocket.router as ws_router
    with patch.object(main, "engine", engine), \
         patch.object(db_base, "AsyncSessionLocal", Session), \
         patch.object(ws_router, "AsyncSessionLocal", Session), \
         TestClient(main.app) as c:
        c.db = Session
        yield c
    asyncio.run(_admin(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))


@pytest.fixture(autouse=True)
def judge0():
    async def run_all(code, language, cases):
        return [{"id": i + 1, "input": c["label"], "expected": c["expected"], "passed": True,
                 "status_label": "Accepted", "status_type": "success"} for i, c in enumerate(cases)]
    with patch("app.services.judge0.run_all", side_effect=run_all), \
         patch("app.api.routes.execute._run_one", AsyncMock(return_value={"passed": True})):
        yield


def auth(token):
    return {"Authorization": f"Bearer {token}"}


class Interview:
    """An interviewer, a candidate and a session with one of two problems assigned."""

    def __init__(self, client, joined=True):
        self.c = client
        tag = uuid.uuid4().hex[:8]
        self.email = f"cand_{tag}@example.com"
        r = client.post("/api/auth/register", json={
            "email": f"int_{tag}@example.com", "password": "Test1234!", "full_name": "Int"})
        assert r.status_code == 201, r.text
        self.staff = auth(client.post("/api/auth/login", json={
            "email": f"int_{tag}@example.com", "password": "Test1234!"}).json()["access_token"])
        self.assigned, self.other = (client.post("/api/problems", headers=self.staff, json={
            "title": f"{name} {tag}", "difficulty": "Easy", "description": "d",
            "test_cases": [{"label": "1", "stdin": "1", "expected": "1"}],
        }).json()["id"] for name in ("Assigned", "Other"))
        s = client.post("/api/sessions", headers=self.staff, json={
            "title": "T", "send_invite": False, "candidate_email": self.email,
            "problem_ids": [self.assigned], "duration_minutes": 60}).json()
        self.id, self.token = s["id"], s["access_token"]
        r = client.post("/api/auth/candidate/login", json={"email": self.email, "access_token": self.token})
        assert r.status_code == 200, r.text
        self.cand_jwt = r.json()["access_token"]
        self.cand = auth(self.cand_jwt)
        if joined:
            assert client.post(f"/api/sessions/{self.id}/join", headers=self.cand).status_code == 200

    def started(self, seconds_ago):
        from app.models.session import InterviewSession

        async def go():
            async with self.c.db() as db:
                s = await db.get(InterviewSession, uuid.UUID(self.id))
                s.started_at = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
                await db.commit()
        asyncio.run(go())

    def add(self, *rows):
        async def go():
            async with self.c.db() as db:
                db.add_all(rows)
                await db.commit()
        asyncio.run(go())

    def run(self, final=False, problem=None, headers=None):
        return self.c.post("/api/submissions/run", headers=headers or self.cand, json={
            "session_id": self.id, "problem_id": problem or self.assigned,
            "language": "Python", "source_code": "print(1)", "is_final": final})

    def snapshot(self, headers=None, **kw):
        return self.c.post("/api/analytics/snapshot", headers=headers or self.cand, json={
            "session_id": self.id, "problem_id": self.assigned, "language": "Python",
            "source_code": "x", "elapsed_seconds": 30, "keystroke_rate": 10, **kw})

    def signal(self, headers=None, **kw):
        return self.c.post("/api/signals", headers=headers or self.cand, json={
            "session_id": self.id, "signal_type": "tab_switch", "elapsed_seconds": 5, **kw})

    def score(self):
        r = self.c.get(f"/api/analytics/session/{self.id}/score", headers=self.staff)
        assert r.status_code == 200, r.text
        return r.json()


# ── Access control ────────────────────────────────────────────────────────────

def test_cannot_register_as_admin(client):
    r = client.post("/api/auth/register", json={
        "email": f"{uuid.uuid4().hex}@example.com", "password": "Test1234!", "full_name": "X", "role": "admin"})
    assert r.status_code == 201
    assert r.json()["role"] == "interviewer"


def test_token_lookup_reveals_only_id_and_status(client):
    iv = Interview(client, joined=False)
    assert client.get(f"/api/sessions/by-token/{iv.token}").json() == {"id": iv.id, "status": "waiting"}


def test_wrong_email_error_does_not_reveal_the_right_one(client):
    iv = Interview(client, joined=False)
    r = client.post("/api/auth/candidate/login", json={"email": "guess@example.com", "access_token": iv.token})
    assert r.status_code == 403
    assert iv.email not in r.text


def test_candidate_cannot_read_evaluation(client):
    iv = Interview(client)
    client.patch(f"/api/sessions/{iv.id}", headers=iv.staff, json={"notes": "weak", "final_score": 12})
    for r in (client.get(f"/api/sessions/{iv.id}", headers=iv.cand),
              client.post(f"/api/sessions/{iv.id}/join", headers=iv.cand)):
        assert r.status_code == 200
        assert r.json()["notes"] is None and r.json()["final_score"] is None
    staff_view = client.get(f"/api/sessions/{iv.id}", headers=iv.staff).json()
    assert (staff_view["notes"], staff_view["final_score"]) == ("weak", 12)


@pytest.mark.parametrize("path", [
    "/api/signals/session/{id}", "/api/signals/session/{id}/summary",
    "/api/analytics/session/{id}/timeline", "/api/analytics/session/{id}/similarity",
    "/api/analytics/session/{id}/score",
])
def test_monitoring_data_is_interviewer_only(client, path):
    iv = Interview(client)
    url = path.format(id=iv.id)
    assert client.get(url, headers=iv.cand).status_code == 403
    assert client.get(url, headers=iv.staff).status_code == 200


def test_candidate_sees_only_assigned_problems_once_started(client):
    iv = Interview(client, joined=False)
    url = f"/api/problems/{iv.assigned}"
    assert client.get(url, headers=iv.cand).status_code == 403
    assert client.get("/api/problems", headers=iv.cand).json() == []

    client.post(f"/api/sessions/{iv.id}/join", headers=iv.cand)
    assert client.get(url, headers=iv.cand).status_code == 200
    assert client.get(f"/api/problems/{iv.other}", headers=iv.cand).status_code == 403
    assert [p["id"] for p in client.get("/api/problems", headers=iv.cand).json()] == [iv.assigned]
    assert iv.run(problem=iv.other).status_code == 403


def test_only_the_candidate_can_record_evidence(client):
    iv = Interview(client)
    assert iv.signal(headers=iv.staff).status_code == 403
    assert iv.snapshot(headers=iv.staff).status_code == 403
    assert iv.signal().status_code == 201
    assert iv.snapshot().status_code == 201


def test_execute_requires_login_and_is_rate_limited(client):
    body = {"source_code": "print(1)", "language": "Python", "test_cases": [{"stdin": ""}]}
    assert client.post("/api/execute/run", json=body).status_code == 401
    assert client.post("/api/execute/run-custom", json=body).status_code == 401

    iv = Interview(client)
    codes = [client.post("/api/execute/run", json=body, headers=iv.cand).status_code for _ in range(31)]
    assert codes == [200] * 30 + [429]
    assert iv.run().status_code == 429
    assert iv.run(final=True).status_code == 200   # never blocks the final answer


def test_live_alerts_reach_interviewer_but_not_candidate(client):
    iv = Interview(client)
    staff_jwt = iv.staff["Authorization"].split()[1]
    with client.websocket_connect(f"/ws/{iv.id}?token={staff_jwt}") as staff, \
         client.websocket_connect(f"/ws/{iv.id}?token={iv.cand_jwt}") as cand:
        assert staff.receive_json()["type"] == "user_joined"
        iv.signal()
        iv.snapshot()
        assert [staff.receive_json()["type"] for _ in range(2)] == ["signal", "snapshot"]
        # If the candidate had been sent either, it would arrive before this pong
        cand.send_json({"type": "ping"})
        assert cand.receive_json()["type"] == "pong"


# ── Time limit ────────────────────────────────────────────────────────────────

def test_work_is_rejected_before_start_and_after_end(client):
    iv = Interview(client, joined=False)
    assert iv.run().status_code == 403
    client.post(f"/api/sessions/{iv.id}/join", headers=iv.cand)
    assert iv.run().status_code == 200
    client.post(f"/api/sessions/{iv.id}/end", headers=iv.staff)
    assert iv.run(final=True).status_code == 410
    assert iv.snapshot().status_code == 410


@pytest.mark.parametrize("overrun, run, final, snapshot", [
    (-30, 200, 200, 201),
    (30,  403, 200, 201),   # the automatic submission still gets through
    (90,  403, 403, 403),
])
def test_deadline(client, overrun, run, final, snapshot):
    iv = Interview(client)
    iv.started(3600 + overrun)
    assert iv.run().status_code == run
    assert iv.run(final=True).status_code == final
    assert iv.snapshot().status_code == snapshot


def test_extending_the_interview_moves_the_deadline(client):
    iv = Interview(client)
    iv.started(3700)
    assert iv.run().status_code == 403
    client.patch(f"/api/sessions/{iv.id}", headers=iv.staff, json={"duration_minutes": 90})
    assert iv.run().status_code == 200


def test_elapsed_time_cannot_be_in_the_future(client):
    iv = Interview(client)
    iv.started(100)
    assert iv.signal(elapsed_seconds=97).json()["elapsed_seconds"] == 97
    assert 100 <= iv.signal(elapsed_seconds=99999).json()["elapsed_seconds"] <= 110


# ── Scores ────────────────────────────────────────────────────────────────────

def _snapshots(iv, count, seconds_ago):
    from app.models.snapshot import CodeSnapshot
    start = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
    return [CodeSnapshot(session_id=uuid.UUID(iv.id), language="Python", source_code="x", keystroke_rate=10,
                         elapsed_seconds=30 * (i + 1), captured_at=start + timedelta(seconds=30 * (i + 1)))
            for i in range(count)]


def _heartbeats(iv, seconds, seconds_ago):
    """An edit log covering the first `seconds` of the interview."""
    from app.models.editlog import EditBatch
    start = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
    return [EditBatch(session_id=uuid.UUID(iv.id), stream="test-stream", seq=i + 1, events="[]",
                      made_at=start + timedelta(seconds=10 * (i + 1)))
            for i in range(seconds // 10)]


def test_blocked_monitoring_is_insufficient_not_perfect(client):
    iv = Interview(client)
    iv.started(1200)
    s = iv.score()
    assert s["integrity_score"] is None and s["data_quality"] == "insufficient"


def test_submitting_early_is_not_held_against_the_candidate(client):
    from app.models.submission import Submission
    iv = Interview(client)
    iv.started(3000)
    iv.add(*_snapshots(iv, 20, 3000), *_heartbeats(iv, 600, 3000))   # worked 10 of the 50 minutes…
    assert iv.score()["data_quality"] == "insufficient"
    iv.add(Submission(session_id=uuid.UUID(iv.id), problem_id=uuid.UUID(iv.assigned), language="Python",
                      source_code="x", is_final=True,
                      submitted_at=datetime.now(timezone.utc) - timedelta(seconds=2400)))
    s = iv.score()                      # …then submitted
    assert s["data_quality"] == "ok" and s["integrity_score"] == 100


def test_every_endpoint_reports_the_same_risk(client):
    iv = Interview(client)
    iv.started(600)
    for t in (10, 11, 200):
        iv.signal(elapsed_seconds=t)
    iv.signal(signal_type="large_paste", elapsed_seconds=300)
    summary = client.get(f"/api/signals/session/{iv.id}/summary", headers=iv.staff).json()
    timeline = client.get(f"/api/analytics/session/{iv.id}/timeline", headers=iv.staff).json()
    assert iv.score()["risk_score"] == summary["risk_score"] == timeline["risk_score"] == 8 + 8 + 25
    assert summary["by_type"] == {"tab_switch": 3, "large_paste": 1}


def test_old_starter_code_reports_are_ignored(client):
    from app.models.similarity import SimilarityReport
    iv = Interview(client)
    iv.started(600)

    def report(source):
        return SimilarityReport(session_id=uuid.UUID(iv.id), language="Python", overall_score=100,
                                matched_source=source, is_flagged=True)
    iv.add(*_snapshots(iv, 20, 600), *_heartbeats(iv, 600, 600), report("starter_Python"))
    url = f"/api/analytics/session/{iv.id}/similarity"
    assert client.get(url, headers=iv.staff).json() == []
    assert iv.score()["integrity_score"] == 100
    iv.add(report("reference"))
    assert len(client.get(url, headers=iv.staff).json()) == 1
    assert iv.score()["integrity_score"] == 60


# ── Edit log ──────────────────────────────────────────────────────────────────

def _batch(iv, seq=1, events=(), headers=None, sent=10_000, **kw):
    return iv.c.post(f"/api/edit-log/session/{iv.id}", headers=headers or iv.cand, json={
        "stream": "stream-0001", "seq": seq, "made": sent, "sent": sent, "events": list(events), **kw})


def _replay(iv):
    r = iv.c.get(f"/api/edit-log/session/{iv.id}/replay", headers=iv.staff)
    assert r.status_code == 200, r.text
    return r.json()


def test_edit_log_access(client):
    iv = Interview(client, joined=False)
    assert _batch(iv).status_code == 403                                  # not started
    client.post(f"/api/sessions/{iv.id}/join", headers=iv.cand)
    assert _batch(iv).status_code == 201
    assert _batch(iv, headers=iv.staff).status_code == 403                # can't plant evidence
    assert client.get(f"/api/edit-log/session/{iv.id}/replay", headers=iv.cand).status_code == 403
    assert _batch(iv, stream="server").status_code == 422
    foreign = {"k": "open", "t": 0, "p": iv.other, "l": "Python", "ins": ""}
    assert _batch(iv, seq=2, events=[foreign]).status_code == 403
    client.post(f"/api/sessions/{iv.id}/end", headers=iv.staff)
    assert _batch(iv, seq=3).status_code == 410


def test_edit_times_come_from_the_server_clock_and_retries_are_not_duplicated(client):
    iv = Interview(client)
    iv.started(100)
    events = [{"k": "open", "t": 4_000, "p": iv.assigned, "l": "Python", "ins": ""},
              {"k": "edit", "t": 9_000, "p": iv.assigned, "l": "Python", "pos": 0, "rm": 0, "ins": "\U0001F600", "src": "type"}]
    for _ in range(2):
        assert _batch(iv, events=events).status_code == 201
    replay = _replay(iv)
    assert replay["recorded"] and len(replay["events"]) == 2
    opened, edited = replay["events"]
    assert 94_000 <= opened["t"] <= 96_000                                # sent 6s after it happened
    assert edited["t"] - opened["t"] == pytest.approx(5000, abs=2)
    assert (edited["pos"], edited["rm"], edited["ins"], edited["src"]) == (0, 0, "\U0001F600", "type")


def test_external_paste_reaches_the_score_once(client):
    iv = Interview(client)
    iv.started(600)
    iv.add(*_snapshots(iv, 20, 600), *_heartbeats(iv, 600, 600))
    paste = "for i in range(10):\n    print(i * i, i + i, i ** i, 'copied')\n"
    _batch(iv, events=[{"k": "open", "t": 0, "p": iv.assigned, "l": "Python", "ins": ""},
                       {"k": "edit", "t": 10, "p": iv.assigned, "l": "Python", "ins": paste, "src": "paste"}])
    iv.signal(signal_type="large_paste", elapsed_seconds=300)             # the browser's own report of it
    score = iv.score()
    assert [f["type"] for f in score["findings"]] == ["external_paste"]
    assert (score["risk_score"], score["integrity_score"]) == (25, 75)
    summary = client.get(f"/api/signals/session/{iv.id}/summary", headers=iv.staff).json()
    assert summary["risk_score"] == 25


def test_blocking_only_the_edit_log_is_noticed(client):
    iv = Interview(client)
    iv.started(600)
    iv.add(*_snapshots(iv, 20, 600))
    assert iv.score()["data_quality"] == "insufficient"


def test_interviews_from_before_edit_recording_are_still_scored(client):
    from sqlalchemy import delete
    from app.models.editlog import EditBatch
    iv = Interview(client)
    iv.started(600)
    iv.add(*_snapshots(iv, 20, 600))

    async def forget():
        async with client.db() as db:
            await db.execute(delete(EditBatch).where(EditBatch.session_id == uuid.UUID(iv.id)))
            await db.commit()
    asyncio.run(forget())
    assert iv.score()["integrity_score"] == 100
    assert _replay(iv)["recorded"] is False


# ── Camera and screen signals ─────────────────────────────────────────────────

def test_camera_and_screen_signals_are_stored_and_scored(client):
    iv = Interview(client)
    iv.started(600)
    iv.add(*_snapshots(iv, 20, 600), *_heartbeats(iv, 600, 600))
    for i, kind in enumerate(("phone_detected", "camera_off", "multiple_monitors", "screen_share_stopped")):
        r = iv.signal(signal_type=kind, elapsed_seconds=60 * i)
        assert r.status_code == 201, r.text
    assert iv.score()["risk_score"] == 8 + 8 + 2 + 8


def test_startup_adds_new_signal_types_to_an_existing_database(client):
    """A database created before these types existed has an enum without them."""
    from sqlalchemy import text
    from app.models.signal import ADD_SIGNAL_TYPES_SQL, SignalType

    async def go():
        async with client.db() as db:
            await db.execute(text("ALTER TYPE signaltype RENAME TO signaltype_current"))
            await db.execute(text("CREATE TYPE signaltype AS ENUM ('tab_switch')"))
            await db.execute(text(ADD_SIGNAL_TYPES_SQL))
            values = set((await db.execute(text(
                "SELECT enumlabel FROM pg_enum WHERE enumtypid = 'signaltype'::regtype"))).scalars())
            await db.rollback()
            return values
    added = asyncio.run(go())
    assert {"phone_detected", "camera_off", "multiple_monitors", "screen_share_stopped"} <= added
    assert added <= {t.value for t in SignalType}


def test_check_status_is_stored_and_shown_live(client):
    iv = Interview(client)
    checks = {"camera": True, "detector": "unavailable", "screen": False}
    staff_jwt = iv.staff["Authorization"].split()[1]
    with client.websocket_connect(f"/ws/{iv.id}?token={staff_jwt}") as staff:
        assert _batch(iv, checks=checks).status_code == 201
        assert staff.receive_json() == {"type": "checks", **checks}
    assert _batch(iv, seq=2, checks={**checks, "detector": "fine"}).status_code == 422


def test_final_answer_survives_a_code_runner_outage(client):
    iv = Interview(client)
    with patch("app.services.judge0.run_all", side_effect=RuntimeError("down")):
        assert iv.run().status_code == 502
        r = iv.run(final=True)
    assert r.status_code == 200
    assert (r.json()["graded"], r.json()["is_accepted"], r.json()["total_cases"]) == (False, False, 1)
    [stored] = client.get(f"/api/submissions/session/{iv.id}", headers=iv.staff).json()
    assert stored["is_final"] and stored["graded"] is False and stored["source_code"] == "print(1)"
