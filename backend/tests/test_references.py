"""Reference solutions, AI answers and matching against past submissions."""
import asyncio
import uuid
from unittest.mock import AsyncMock, patch

import pytest

from app.services.references import _Solution, _Solutions
from tests.test_session_security import Interview, auth, client, judge0  # noqa: F401 — fixtures
from tests.test_similarity import LONG, _rename

RENAMED = _rename(LONG, graph="adj", degree="count", ready="queue", order="result")


def refs(iv, headers=None):
    return iv.c.get(f"/api/problems/{iv.assigned}/references", headers=headers or iv.staff)


def add_ref(iv, headers=None, **kw):
    return iv.c.post(f"/api/problems/{iv.assigned}/references", headers=headers or iv.staff,
                     json={"language": "Python", "code": LONG, **kw})


def similarity(iv):
    return iv.c.get(f"/api/analytics/session/{iv.id}/similarity", headers=iv.staff).json()


def second_candidate(iv):
    """Another interview by the same interviewer for the same problem."""
    other = Interview.__new__(Interview)
    other.__dict__.update(iv.__dict__)
    other.email = f"cand_{uuid.uuid4().hex[:8]}@example.com"
    s = iv.c.post("/api/sessions", headers=iv.staff, json={
        "title": "T2", "send_invite": False, "candidate_email": other.email, "candidate_name": "Second",
        "problem_ids": [iv.assigned]}).json()
    other.id = s["id"]
    other.cand = auth(iv.c.post("/api/auth/candidate/login", json={
        "email": other.email, "access_token": s["access_token"]}).json()["access_token"])
    assert iv.c.post(f"/api/sessions/{other.id}/join", headers=other.cand).status_code == 200
    return other


def submit(iv, code, language="Python"):
    return iv.c.post("/api/submissions/run", headers=iv.cand, json={
        "session_id": iv.id, "problem_id": iv.assigned, "language": language, "source_code": code, "is_final": True})


# ── References ────────────────────────────────────────────────────────────────

def test_candidates_can_never_see_references(client):
    iv = Interview(client)
    ref = add_ref(iv).json()
    url = f"/api/problems/{iv.assigned}/references"
    assert refs(iv, iv.cand).status_code == 403
    assert add_ref(iv, iv.cand).status_code == 403
    assert client.post(f"{url}/generate", headers=iv.cand, json={"language": "Python"}).status_code == 403
    assert client.delete(f"{url}/{ref['id']}", headers=iv.cand).status_code == 403
    assert LONG.strip()[:40] not in client.get(f"/api/problems/{iv.assigned}", headers=iv.cand).text


def test_add_list_delete(client):
    iv = Interview(client)
    ref = add_ref(iv, label="Topological sort").json()
    assert [r["label"] for r in refs(iv).json()["references"]] == ["Topological sort"]
    assert add_ref(iv, language="COBOL").status_code == 422
    assert client.delete(f"/api/problems/{iv.other}/references/{ref['id']}", headers=iv.staff).status_code == 404
    assert client.delete(f"/api/problems/{iv.assigned}/references/{ref['id']}", headers=iv.staff).status_code == 204
    assert refs(iv).json()["references"] == []


def test_copying_a_reference_is_reported_once_and_keeps_the_strongest_match(client):
    iv = Interview(client)
    add_ref(iv, label="Ours")
    iv.snapshot(source_code=RENAMED)
    first = similarity(iv)
    assert len(first) == 1 and first[0]["is_flagged"]
    iv.snapshot(source_code=LONG)
    iv.snapshot(source_code="x = 1\n" * 20)       # rewriting it afterwards doesn't erase the match
    [report] = similarity(iv)
    assert report["overall_score"] > first[0]["overall_score"]
    assert (report["matched_source"], report["source_type"]) == ("Ours", "reference")


def test_other_languages_are_not_compared(client):
    iv = Interview(client)
    add_ref(iv, language="Java")
    iv.snapshot(source_code=LONG)
    assert similarity(iv) == []


# ── Past submissions ──────────────────────────────────────────────────────────

def test_final_submission_is_compared_with_other_candidates(client):
    first = Interview(client)
    assert submit(first, LONG).status_code == 200
    assert similarity(first) == []                # not compared with itself
    second = second_candidate(first)
    submit(second, RENAMED)
    [report] = similarity(second)
    assert report["is_flagged"] and report["source_type"] == "past_submission"


def test_other_interviewers_candidates_stay_private(client):
    mine, theirs = Interview(client), Interview(client)
    # Same problem, different interviewer
    from app.models.submission import Submission
    theirs.add(Submission(session_id=uuid.UUID(theirs.id), problem_id=uuid.UUID(mine.assigned), language="Python",
                          source_code=LONG, is_final=True))
    submit(mine, LONG)
    assert similarity(mine) == []


# ── AI answers ────────────────────────────────────────────────────────────────

def generate(iv):
    return iv.c.post(f"/api/problems/{iv.assigned}/references/generate", headers=iv.staff, json={"language": "Python"})


def test_generating_without_a_key_says_so(client):
    iv = Interview(client)
    assert refs(iv).json()["ai_enabled"] is False
    r = generate(iv)
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_ai_answers_are_verified_and_replaced(client):
    iv = Interview(client)
    add_ref(iv, label="Ours")
    answer = _Solutions(solutions=[_Solution(approach="Good", code=LONG), _Solution(approach="Bad", code="broken")])

    async def run_all(code, language, cases):
        return [{"passed": code != "broken"} for _ in cases]
    with patch("app.services.ai.ask", AsyncMock(return_value=answer)) as ask, \
         patch("app.services.judge0.run_all", side_effect=run_all):
        r = generate(iv)
        assert r.status_code == 201, r.text
        assert [a["label"] for a in r.json()["added"]] == ["AI answer: Good"] and r.json()["rejected"] == 1
        generate(iv)
        answer.solutions = answer.solutions[1:]
        assert generate(iv).json()["added"] == []        # nothing usable: keep the old ones
    prompt = ask.call_args.args[1]
    assert "Assigned" in prompt and iv.email not in prompt
    assert sorted(r["label"] for r in refs(iv).json()["references"]) == ["AI answer: Good", "Ours"]
    iv.snapshot(source_code=RENAMED)
    assert similarity(iv)[0]["is_flagged"]


# ── The Claude API client itself, against a stand-in server ───────────────────

@pytest.fixture
def claude():
    """A local server that answers like the Messages API; yields (set_reply, requests)."""
    pytest.importorskip("anthropic")
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    import anthropic

    from app.services import ai
    state = {"status": 200, "body": {}}
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, dict(self.headers), json.loads(self.rfile.read(int(self.headers["content-length"])))))
            data = json.dumps(state["body"]).encode()
            self.send_response(state["status"])
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a): pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def reply(text="", stop_reason="end_turn", status=200):
        state["status"] = status
        state["body"] = {"type": "error", "error": {"type": "x", "message": "secret detail"}} if status != 200 else {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
            "content": [{"type": "text", "text": text}], "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1}}

    fake = anthropic.AsyncAnthropic(api_key="test", base_url=f"http://127.0.0.1:{server.server_port}", max_retries=0)
    with patch.object(ai, "_client", fake), patch.object(ai.settings, "ANTHROPIC_API_KEY", "test"):
        yield reply, seen
    server.shutdown()


def _ask():
    from app.services import ai
    return asyncio.run(ai.ask("sys", "prompt", _Solutions, effort="low", timeout=5))


def test_claude_request_and_structured_answer(claude):
    reply, seen = claude
    reply('{"solutions": [{"approach": "A", "code": "print(1)"}]}')
    assert _ask().solutions[0].code == "print(1)"
    path, headers, body = seen[0]
    assert path.startswith("/v1/messages")
    assert body["model"] == "claude-opus-5-6" and body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "server-side-fallback-2026-07-01" in {k.lower(): v for k, v in headers.items()}["anthropic-beta"]


@pytest.mark.parametrize("kwargs, status", [
    ({"text": "", "stop_reason": "refusal"}, 502),
    ({"text": '{"solutions": [', "stop_reason": "max_tokens"}, 502),
    ({"status": 401}, 503), ({"status": 429}, 503), ({"status": 500}, 502), ({"status": 400}, 502),
])
def test_claude_failures_become_readable_errors(claude, kwargs, status):
    from fastapi import HTTPException
    claude[0](**kwargs)
    with pytest.raises(HTTPException) as e:
        _ask()
    assert e.value.status_code == status and "secret detail" not in e.value.detail
