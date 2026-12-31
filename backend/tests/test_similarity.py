"""
Unit tests for the similarity engine.
Run with: cd backend && .venv/bin/python -m pytest tests/ -v
"""
import re
import sys
sys.path.insert(0, '.')

from app.services.similarity import compare, compare_against_corpus, flag_threshold


def test_identical_code_scores_near_one():
    code = "def foo(x):\n    return x + 1\n"
    result = compare(code, code, language="Python")
    assert result.overall_score >= 0.95, f"Expected ≥ 0.95, got {result.overall_score}"
    assert result.is_flagged


def test_completely_different_code_scores_low():
    a = "def foo(x):\n    return x + 1\n"
    b = "class LinkedList:\n    def __init__(self):\n        self.head = None\n"
    result = compare(a, b, language="Python")
    assert result.overall_score < 0.60, f"Expected < 0.60, got {result.overall_score}"
    assert not result.is_flagged


def test_renamed_variables_still_high_structural():
    a = """
def twoSum(nums, target):
    seen = {}
    for i, n in enumerate(nums):
        comp = target - n
        if comp in seen:
            return [seen[comp], i]
        seen[n] = i
    return []
"""
    b = """
def find_indices(arr, goal):
    memo = {}
    for idx, val in enumerate(arr):
        diff = goal - val
        if diff in memo:
            return [memo[diff], idx]
        memo[val] = idx
    return []
"""
    result = compare(a, b, language="Python")
    # Renamed vars but same structure — structural similarity should be high
    assert result.structural_score >= 0.70, f"Expected structural ≥ 0.70, got {result.structural_score}"


LONG = """
def solve(nodes, edges):
    graph = {n: [] for n in nodes}
    degree = {n: 0 for n in nodes}
    for a, b in edges:
        graph[a].append(b)
        degree[b] += 1
    ready = [n for n in nodes if degree[n] == 0]
    order = []
    while ready:
        current = ready.pop()
        order.append(current)
        for other in graph[current]:
            degree[other] -= 1
            if degree[other] == 0:
                ready.append(other)
    if len(order) != len(nodes):
        raise ValueError("cycle")
    return order
"""


def _rename(code, **names):
    for a, b in names.items():
        code = re.sub(rf"\b{a}\b", b, code)
    return code


def test_corpus_compare_finds_best_match():
    corpus = [
        {"label": "irrelevant",  "code": "class Bar:\n    pass\n"},
        {"label": "close_match", "code": LONG, "source": "ai"},
    ]
    match = compare_against_corpus(LONG, "Python", corpus)
    assert (match.label, match.source) == ("close_match", "ai")
    assert match.result.overall_score >= 0.95


def test_renamed_copy_of_long_code_is_flagged_in_any_language():
    renamed = _rename(LONG, graph="adj", degree="count", ready="queue", order="result", current="node", other="nxt")
    for language in ("Python", "JavaScript"):
        assert compare(renamed, LONG, language).is_flagged


def test_the_shorter_the_code_the_closer_it_must_match():
    assert flag_threshold(10) == flag_threshold(80) == 0.95
    assert flag_threshold(180) == flag_threshold(1000) == 0.70
    assert 0.70 < flag_threshold(130) < 0.95
    # Same three-line idea with other names: that's just how everyone writes it
    a, b = "def f(x):\n    return x + 1\n", "def g(y):\n    return y + 1\n"
    result = compare(a, b, "Python")
    assert result.structural_score == 1.0 and not result.is_flagged


def test_what_many_past_candidates_wrote_is_not_flagged():
    renamed = _rename(LONG, graph="adj", degree="count", ready="queue")
    def past(n):
        return [{"label": str(i), "code": LONG, "source": "past_submission"} for i in range(n)]
    assert compare_against_corpus(renamed, "Python", past(2)).result.is_flagged
    match = compare_against_corpus(renamed, "Python", past(3))
    assert match.common == 3 and not match.result.is_flagged
    # …unless it's word for word
    assert compare_against_corpus(LONG, "Python", past(3)).result.is_flagged


def test_diff_json_is_valid_json():
    import json
    a = "x = 1\n"
    b = "x = 2\n"
    result = compare(a, b, "Python")
    parsed = json.loads(result.diff_json)
    assert isinstance(parsed, list)


def test_analytics_scoring():
    from app.services.analytics import compute_scores

    snapshots = [
        {"elapsed_seconds": 60,  "keystroke_rate": 12.0, "char_count": 200},
        {"elapsed_seconds": 120, "keystroke_rate": 8.0,  "char_count": 350},
        {"elapsed_seconds": 180, "keystroke_rate": 0.0,  "char_count": 350},  # idle window
    ]
    signals = [
        {"risk_level": "high",   "signal_type": "tab_switch"},
        {"risk_level": "medium", "signal_type": "clipboard_paste"},
    ]
    result = compute_scores(snapshots, signals, similarity_scores=[30.0])

    assert 0 <= result.engagement_score <= 100
    assert 0 <= result.focus_score      <= 100
    assert 0 <= result.risk_score       <= 100
    assert 0 <= result.integrity_score  <= 100
    assert result.risk_score > 0   # 2 signals should produce non-zero risk
    assert len(result.summary) > 0
