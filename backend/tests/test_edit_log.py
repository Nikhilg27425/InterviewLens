"""Edit-log analysis: what gets flagged, and what must not be."""
from datetime import datetime, timedelta, timezone

from app.services.editlog import Batch, ProblemContext, Run, analyse

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
P, L = "p1", "Python"
STARTER = "def f(x):\n    # Write your solution here\n    return 0\n"
CODE = """def f(x):
    memo = {}
    def walk(node, depth):
        if node is None:
            return depth
        if node in memo:
            return memo[node]
        best = max(walk(node.left, depth + 1), walk(node.right, depth + 1))
        memo[node] = best
        return best
    return walk(x, 0)
"""


class Tape:
    """Simulates the browser: builds events, then batches with heartbeats."""

    def __init__(self, starter=STARTER, known=STARTER):
        self.t, self.code, self.events, self.runs, self.known = 1000, starter, [], [], known
        self.open()

    def add(self, **e):
        self.events.append({"t": self.t, **e})

    def open(self, code=None):
        self.code = self.code if code is None else code
        self.add(k="open", p=P, l=L, ins=self.code)

    def edit(self, pos, rm, ins, src="type"):
        self.code = self.code[:pos] + ins + self.code[pos + rm:]
        self.add(k="edit", p=P, l=L, pos=pos, rm=rm, ins=ins, src=src)

    def type(self, text, ms=150, typo_every=0):
        pos = len(self.code)
        for i, ch in enumerate(text):
            self.t += ms
            if typo_every and i % typo_every == typo_every - 1:
                self.edit(pos, 0, "z")
                self.t += ms
                self.edit(pos, 1, "", "delete")
            self.edit(pos, 0, ch)
            pos += 1

    def away(self, seconds):
        self.add(k="away")
        self.t += seconds * 1000
        self.add(k="back")

    def run(self, code=None, accepted=True):
        self.t += 1000
        self.runs.append(Run(P, L, self.code if code is None else code, START + timedelta(milliseconds=self.t), accepted))

    def analyse(self, drop=lambda b: False):
        self.t += 2000
        batches = []
        for n, start in enumerate(range(0, self.t + 5000, 5000), 1):
            batches.append(Batch("s", n, START + timedelta(milliseconds=start + 5000),
                                 [e for e in self.events if start <= e["t"] < start + 5000]))
        kept = [b for b in batches if not drop(b)]
        return analyse(kept, {P: ProblemContext({L: self.known}, "Find the depth of a tree")}, self.runs,
                       START, batches[-1].made_at)

    def found(self, **kw):
        return [(f.type, f.risk_level) for f in self.analyse(**kw).findings]


# ── Honest candidates ─────────────────────────────────────────────────────────

def test_normal_session_is_clean():
    t = Tape()
    t.type(CODE, typo_every=25)
    t.run()
    result = t.analyse()
    assert result.findings == []
    assert result.coverage == 1.0


def test_moving_your_own_code_is_not_an_external_paste():
    t = Tape()
    t.type(CODE, typo_every=25)
    chunk = t.code[60:200]
    t.edit(60, 140, "", "delete")                 # cut…
    t.edit(0, 0, chunk, "paste")                  # …and paste elsewhere
    t.edit(0, 0, STARTER, "reset")                # starter code is known too
    result = t.analyse()
    assert result.findings == []
    assert [e["origin"] for e in result.events if e.get("origin")] == ["internal", "internal"]


def test_copying_from_the_problem_statement_is_fine():
    long_text = "Given the root of a binary tree, return its maximum depth as an integer."
    t = Tape()
    t.edit(0, 0, "# " + long_text, "paste")
    t.edit(0, 0, long_text, "paste")
    batches = [Batch("s", 1, START + timedelta(seconds=5), t.events)]
    result = analyse(batches, {P: ProblemContext({L: STARTER}, long_text)}, [], START, START + timedelta(seconds=10))
    # Pasted verbatim: known. With something added in front: no longer verbatim.
    assert [e["origin"] for e in result.events if e.get("origin")] == ["external", "internal"]


def test_short_break_then_carrying_on_is_fine():
    t = Tape()
    t.type(CODE, typo_every=25)
    t.away(90)
    t.type("# now handle the empty tree\nprint(f(None))\n" * 2, typo_every=25)
    assert t.found() == []


def test_reload_restoring_the_draft_is_fine():
    t = Tape()
    t.type(CODE, typo_every=25)
    t.open()
    assert t.found() == []


def test_starter_unknown_to_the_server_is_not_suspicious():
    t = Tape(known=STARTER)
    t.events = []
    t.add(k="open", p=P, l="Java", ins="class Main { /* a long template the database has no copy of */ }")
    assert t.found() == []


# ── Things to look at ─────────────────────────────────────────────────────────

def test_external_paste():
    t = Tape()
    t.edit(0, len(t.code), CODE, "paste")
    assert t.found() == [("external_paste", "high")]


def test_text_injected_without_a_paste_event():
    t = Tape()
    t.edit(0, len(t.code), CODE, "type")
    assert t.found() == [("bulk_insert", "high")]


def test_auto_typer():
    t = Tape()
    t.type(CODE, ms=10, typo_every=25)
    assert t.found() == [("rapid_typing", "medium")]


def test_transcribing_without_corrections():
    t = Tape()
    t.type(CODE)
    assert t.found() == [("linear_typing", "medium")]


def test_absence_then_full_solution():
    t = Tape()
    t.away(120)
    t.type(CODE, typo_every=25)
    assert t.found() == [("absence_then_solution", "medium")]
    t.run()
    assert t.found() == [("absence_then_solution", "high")]


def test_submitting_code_that_was_never_in_the_editor():
    t = Tape()
    t.type("# hi\n")
    t.run(code=CODE)
    t.run(code=CODE)
    t.t += 10_000
    assert t.found() == [("submission_mismatch", "high")]


def test_draft_changed_behind_the_editors_back():
    t = Tape()
    t.type("# hi\n")
    t.open(STARTER + CODE)
    assert t.found() == [("unexpected_text", "medium")]


def test_gap_in_the_recording():
    t = Tape()
    t.type("a = 1\n")
    t.t += 600_000
    result = t.analyse(drop=lambda b: 10 < b.seq <= 90)
    assert [f.type for f in result.findings] == ["monitoring_gap", "monitoring_gap"]   # silence + missing numbers
    assert result.coverage < 0.5


def test_nothing_recorded():
    result = analyse([], {}, [], START, START + timedelta(minutes=5))
    assert result.coverage == 0 and result.findings == []


# ── Reconstruction ────────────────────────────────────────────────────────────

def test_positions_follow_javascript_string_indexes():
    """An emoji is one character in Python but two in JavaScript."""
    events = [
        {"k": "open", "t": 0, "p": P, "l": L, "ins": "# \U0001F600\n"},
        {"k": "edit", "t": 1, "p": P, "l": L, "pos": 5, "rm": 0, "ins": "x = 1"},
    ]
    runs = [Run(P, L, "# \U0001F600\nx = 1", START + timedelta(seconds=2), True)]
    result = analyse([Batch("s", 1, START + timedelta(seconds=5), events)], {}, runs, START, START + timedelta(seconds=10))
    assert result.findings == []


def test_order_within_a_stream_survives_network_jitter():
    batches = [
        Batch("s", 1, START + timedelta(seconds=5), [
            {"k": "open", "t": 0, "p": P, "l": L, "ins": ""},
            {"k": "edit", "t": 900, "p": P, "l": L, "pos": 0, "rm": 0, "ins": "a"}]),
        Batch("s", 2, START + timedelta(seconds=8), [
            {"k": "edit", "t": 850, "p": P, "l": L, "pos": 1, "rm": 0, "ins": "b"}]),
    ]
    runs = [Run(P, L, "ab", START + timedelta(seconds=6), True)]
    result = analyse(batches, {}, runs, START, START + timedelta(seconds=10))
    assert [e["t"] for e in result.events] == [0, 900, 900]
    assert result.findings == []
