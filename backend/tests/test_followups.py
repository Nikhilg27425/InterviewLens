"""Live findings and follow-up questions."""
import uuid
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.db.starter_code import STARTER_CODE
from app.services import editlog
from app.services.followups import Evidence, Question, _prompt, _Questions, template_questions
from tests.test_session_security import Interview, _batch, client, judge0  # noqa: F401 — fixtures
from tests.test_similarity import LONG

STARTER = STARTER_CODE["two-sum"]["Python"]


def questions(code, pasted=(), language="Python", starter=""):
    return template_questions(Evidence(code, language, list(pasted), []), starter)


# ── Templates ─────────────────────────────────────────────────────────────────

def test_untouched_template_asks_about_the_plan():
    qs = questions(STARTER, starter=STARTER)
    assert len(qs) == 3 and "plan" in qs[0].question
    assert all(q.quote == "" for q in qs)


def test_questions_quote_the_candidates_code():
    qs = questions(LONG)
    assert len(qs) == 3
    assert all(q.quote in LONG for q in qs) and qs[0].quote


def test_pasted_code_is_asked_about_first():
    pasted = "best = heapq.nlargest(3, scores)"
    qs = questions(LONG + pasted, pasted=[pasted])
    assert qs[0].quote == pasted and "heap" in qs[0].question


def test_pasted_code_that_was_deleted_again_is_ignored():
    assert "heap" not in questions(LONG, pasted=["heapq.nlargest(3, scores)"])[0].question


def test_recursion_is_recognised_only_when_it_is_recursion():
    recursive = "def depth(node):\n    if not node:\n        return 0\n    return 1 + max(depth(node.left), depth(node.right))\n"
    assert "recursion" in questions(recursive)[0].question
    called_once = "def total(xs):\n    result = 0\n    for x in xs:\n        result += x\n    return result\n\nprint(total([1, 2]))\n"
    assert not any("recursion" in q.question for q in questions(called_once))


def test_works_for_every_language():
    for templates in STARTER_CODE.values():
        for language, starter in templates.items():
            assert len(questions(starter + "\nx = compute(a, b, c)\ny = x + 1", language=language, starter=starter)) >= 2


# ── API ───────────────────────────────────────────────────────────────────────

PASTE = "\nfor i, n in enumerate(nums):\n    if target - n in seen:\n        print(seen[target - n], i)\n    seen[n] = i\n"


def paste(iv, seq=1):
    return _batch(iv, seq=seq, events=[
        {"k": "open", "t": 0, "p": iv.assigned, "l": "Python", "ins": ""},
        {"k": "edit", "t": 10, "p": iv.assigned, "l": "Python", "ins": PASTE, "src": "paste"}])


def ask(iv, headers=None, problem=None):
    return iv.c.post(f"/api/follow-ups/session/{iv.id}", headers=headers or iv.staff,
                     json={"problem_id": problem or iv.assigned, "language": "Python"})


def test_only_the_interviewer_can_ask(client):
    iv = Interview(client)
    assert ask(iv, headers=iv.cand).status_code == 403
    assert ask(iv, problem=iv.other).status_code == 403


def test_uses_the_live_code(client):
    iv = Interview(client)
    paste(iv)
    r = ask(iv).json()
    assert r["source"] == "template"
    assert r["questions"][0]["quote"] and r["questions"][0]["quote"] in PASTE


def test_falls_back_to_the_last_snapshot(client):
    iv = Interview(client)
    iv.snapshot(source_code=LONG)
    assert ask(iv).json()["questions"][0]["quote"] in LONG


def test_ai_questions(client):
    iv = Interview(client)
    paste(iv)
    answer = _Questions(questions=[
        Question(question="Why?", listen_for="x", quote="seen[n] = i"),
        Question(question="Invented", listen_for="x", quote="not in the code")])
    with patch("app.services.ai.enabled", return_value=True):
        with patch("app.services.ai.ask", AsyncMock(return_value=answer)) as call:
            r = ask(iv).json()
        assert r["source"] == "ai"
        assert [q["quote"] for q in r["questions"]] == ["seen[n] = i", ""]
        prompt = call.call_args.args[1]
        assert "<worth_asking_about>" in prompt and "seen[n] = i" in prompt
        assert iv.email not in prompt
        # The interview goes on when the AI service doesn't
        with patch("app.services.ai.ask", AsyncMock(side_effect=HTTPException(502, "down"))):
            r = ask(iv)
    assert r.status_code == 200 and r.json()["source"] == "template"


def test_interviewer_hears_about_a_paste_once_and_the_candidate_never(client):
    iv = Interview(client)
    staff_jwt = iv.staff["Authorization"].split()[1]
    with patch.object(editlog, "LIVE_CHECK_SECONDS", 0), \
         client.websocket_connect(f"/ws/{iv.id}?token={staff_jwt}") as staff, \
         client.websocket_connect(f"/ws/{iv.id}?token={iv.cand_jwt}") as cand:
        assert staff.receive_json()["type"] == "user_joined"
        paste(iv)
        msg = staff.receive_json()
        assert (msg["type"], msg["finding"], msg["problem_id"]) == ("finding", "external_paste", iv.assigned)
        _batch(iv, seq=2)
        for ws in (staff, cand):
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"
