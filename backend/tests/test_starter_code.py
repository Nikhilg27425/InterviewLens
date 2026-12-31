"""The seeded problems must never hand candidates a working solution."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.db.replace_leaked_starters import is_leaked
from app.db.seed import PROBLEMS
from app.db.starter_code import STARTER_CODE

FRONTEND = Path(__file__).resolve().parents[2] / "src" / "data" / "problems.js"


@pytest.mark.parametrize("problem", PROBLEMS, ids=lambda p: p["slug"])
def test_python_template_runs_but_does_not_solve_the_problem(problem):
    code = STARTER_CODE[problem["slug"]]["Python"]
    passed = 0
    for tc in problem["test_cases"]:
        r = subprocess.run([sys.executable, "-c", code], input=tc["stdin"], capture_output=True, text=True, timeout=20)
        assert r.returncode == 0, r.stderr
        passed += r.stdout.strip() == tc["expected"]
    assert passed < len(problem["test_cases"])


def test_every_template_is_an_empty_stub():
    for slug, languages in STARTER_CODE.items():
        assert set(languages) == {"JavaScript", "Python", "TypeScript", "Java", "C++"}, slug
        for code in languages.values():
            assert code.count("Write your solution here") == 1


@pytest.mark.skipif(not FRONTEND.exists(), reason="frontend not present")
def test_frontend_copy_matches():
    in_js = re.findall(r"(?:'?([\w+]+)'?): `(.*?)`,", FRONTEND.read_text(encoding="utf-8").replace("description: `", "description:: `"), re.S)
    in_js = [(lang, code.replace("\\\\", "\\")) for lang, code in in_js if lang in STARTER_CODE["two-sum"]]
    ours = [(lang, code) for p in ("two-sum", "valid-parentheses", "lru-cache") for lang, code in STARTER_CODE[p].items()]
    assert in_js == ours


def test_replacement_leaves_edited_problems_alone():
    assert not is_leaked("two-sum", json.dumps(STARTER_CODE["two-sum"]))
    assert not is_leaked("two-sum", '{"Python": "print(1)"}')
    assert not is_leaked("two-sum", None)
