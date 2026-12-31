"""Unit tests for risk / integrity scoring and starter-code handling."""
from app.services.analytics import compute_risk, compute_scores, snapshot_coverage
from app.services.similarity import _tokenise, compare_against_corpus


def sig(signal_type, risk_level, t=None):
    return {"signal_type": signal_type, "risk_level": risk_level, "elapsed_seconds": t}


def tab_switch(t):
    """What one alt-tab really sends."""
    return [sig("tab_switch", "medium", t), sig("window_blur", "low", t), sig("window_focus", "info", t + 2)]


# ── Risk ──────────────────────────────────────────────────────────────────────

def test_one_tab_switch_is_one_incident():
    r = compute_risk(tab_switch(100))
    assert (r.incidents, r.score, r.level) == (1, 8, "low")


def test_separate_tab_switches_add_up_but_are_capped():
    r = compute_risk([s for i in range(7) for s in tab_switch(i * 60)])
    assert r.incidents == 7
    assert r.score == 40


def test_continuous_events_are_not_merged_into_one_incident():
    r = compute_risk([sig("tab_switch", "medium", t) for t in range(0, 30, 2)])
    assert r.incidents == 5


def test_harmless_noise_never_becomes_serious():
    r = compute_risk([sig("right_click", "low", i * 10) for i in range(200)])
    assert r.score == 5 and r.level == "low"


def test_large_paste_outweighs_noise_and_asks_for_review():
    paste = [sig("large_paste", "high", 50)]
    noise = [sig("right_click", "low", i * 10) for i in range(50)]
    assert compute_risk(paste).score > compute_risk(noise).score
    result = compute_scores([], paste, [])
    assert result.integrity_score == 75
    assert "review recommended" in result.summary


def test_signals_without_a_time_are_not_merged():
    assert compute_risk([sig("large_paste", "high"), sig("large_paste", "high")]).incidents == 2


# ── Integrity ─────────────────────────────────────────────────────────────────

def test_missing_monitoring_data_is_not_a_perfect_score():
    result = compute_scores([], [], [], coverage=0.0)
    assert result.integrity_score is None
    assert result.data_quality == "insufficient"


def test_clean_monitored_session_scores_100():
    result = compute_scores([], [], [], coverage=1.0)
    assert result.integrity_score == 100 and result.data_quality == "ok"


def test_coverage():
    assert snapshot_coverage(120, 3600) == 1.0
    assert snapshot_coverage(30, 3600) == 0.25
    assert snapshot_coverage(0, 3600) == 0.0
    assert snapshot_coverage(1, 40) == 0.0      # too short to judge


# ── Starter code ──────────────────────────────────────────────────────────────

STARTER = """class Solution:
    def twoSum(self, nums, target):
        # Write your code here
        pass
"""
SOLUTION = """class Solution:
    def twoSum(self, nums, target):
        seen = {}
        for i, n in enumerate(nums):
            rest = target - n
            if rest in seen:
                return [seen[rest], i]
            seen[n] = i
        return []
"""
OTHER = """class Solution:
    def twoSum(self, nums, target):
        order = sorted(range(len(nums)), key=nums.__getitem__)
        lo, hi = 0, len(nums) - 1
        while nums[order[lo]] + nums[order[hi]] != target:
            if nums[order[lo]] + nums[order[hi]] < target:
                lo += 1
            else:
                hi -= 1
        return sorted([order[lo], order[hi]])
"""
CORPUS = [{"label": "reference", "code": SOLUTION}]


def test_untouched_starter_is_never_flagged():
    assert compare_against_corpus(STARTER, "Python", CORPUS, STARTER) is None


def test_copied_short_solution_is_flagged_only_word_for_word():
    match = compare_against_corpus(SOLUTION, "Python", CORPUS, STARTER)
    assert match.result.is_flagged and match.label == "reference"
    renamed = SOLUTION.replace("seen", "memo").replace("rest", "need")
    assert not compare_against_corpus(renamed, "Python", CORPUS, STARTER).result.is_flagged


def test_different_approach_is_not_flagged():
    assert not compare_against_corpus(OTHER, "Python", CORPUS, STARTER).result.is_flagged


def test_comments_are_stripped_per_language():
    assert _tokenise("mid = a // 2 + 1  # half", "Python") == ["mid", "=", "a", "/", "/", "2", "+", "1"]
    assert _tokenise("#include <map>\nint x; // note", "C++") == ["#", "include", "<", "map", ">", "int", "x", ";"]
