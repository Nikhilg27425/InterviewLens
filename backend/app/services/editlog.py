"""
Analysis of the recorded coding process.

Rebuilds every state of the candidate's code from the edit log and looks for things
that are hard to explain by someone solving the problem in the editor. Findings are
evidence for a conversation with the candidate, never a verdict: typing patterns in
particular can be faked, and can look odd for honest reasons.
"""
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

LARGE_INSERT_CHARS = 50          # a single edit this big is a paste, not typing

RAPID_WINDOW_MS    = 5_000       # typing faster than 25 characters/s for 5s
RAPID_CHARS        = 125
RAPID_COOLDOWN_MS  = 60_000

LINEAR_MIN_CHARS   = 250         # code typed start to finish with almost no corrections
LINEAR_MAX_CORRECTIONS = 0.01    # per character typed
LINEAR_MAX_JUMPS   = 3

ABSENCE_MIN_MS     = 60_000      # away this long, then most of the solution appears
ABSENCE_WINDOW_MS  = 120_000
ABSENCE_MIN_CHARS  = 200
ABSENCE_MIN_SHARE  = 0.6
ABSENCE_PASS_MS    = 300_000

# Heartbeats come every 10s, but browsers slow background tabs down to one a minute
MAX_SILENCE = timedelta(seconds=90)


# A check has to be down this long before it's worth mentioning
CHECK_OFF_MIN = timedelta(seconds=60)

# Two copies of the interview running at once. A reload overlaps for a moment at most.
OPEN_TWICE_MIN = timedelta(seconds=30)


# These appear at most once per problem, at a time that can move as the interview goes on
ONCE_TYPES = {"linear_typing", "submission_mismatch", "camera_check_off", "screen_check_off",
              "detector_off", "opened_twice", "missing_batches"}


@dataclass
class Finding:
    type:            str
    risk_level:      str
    t:               int     # ms since the interview started
    detail:          str
    problem_id:      str | None = None
    language:        str | None = None
    elapsed_seconds: int = field(init=False)

    def __post_init__(self):
        self.elapsed_seconds = self.t // 1000

    @property
    def key(self) -> str:
        """Identifies this finding across recalculations, for alerts and reviews."""
        parts = [self.type, self.problem_id or "-", self.language or "-"]
        return ":".join(parts if self.type in ONCE_TYPES else [*parts, str(self.t)])


@dataclass
class ProblemContext:
    starters: dict[str, str]     # language -> starter code
    text:     str                # statement, examples… anything the candidate may copy


@dataclass
class Run:
    problem_id:   str
    language:     str
    source_code:  str
    submitted_at: datetime
    is_accepted:  bool


@dataclass
class Batch:
    stream:  str
    seq:     int
    made_at: datetime
    events:  list[dict]
    checks:  dict | None = None


@dataclass
class Analysis:
    findings: list[Finding] = field(default_factory=list)
    events:   list[dict] = field(default_factory=list)   # all streams merged, pastes labelled
    coverage: float = 0.0                                # share of the time that was recorded
    code:     dict[tuple[str, str], str] = field(default_factory=dict)   # latest, by (problem, language)


def _utf16(s: str) -> str:
    """One character per UTF-16 unit, so JavaScript positions work as indexes."""
    if s.isascii() or all(c <= "\uffff" for c in s):
        return s
    raw = s.encode("utf-16-le", "surrogatepass")
    return "".join(chr(raw[i] | raw[i + 1] << 8) for i in range(0, len(raw), 2))


def _from_utf16(s: str) -> str:
    return s.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _digest(text: str) -> bytes:
    return hashlib.sha1(text.encode("utf-8", "surrogatepass")).digest()


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _duration(delta_ms: float) -> str:
    s = int(delta_ms // 1000)
    return f"{s // 60}m {s % 60:02d}s" if s >= 60 else f"{s}s"


def _merge(batches: list[Batch]) -> list[dict]:
    """All events in time order. Edits within a stream must keep their order, even if
    network jitter placed a later batch slightly earlier on the server's clock."""
    streams: dict[str, list[Batch]] = defaultdict(list)
    for b in batches:
        streams[b.stream].append(b)
    merged = []
    for stream, items in streams.items():
        latest = 0
        for b in sorted(items, key=lambda b: b.seq):
            for e in b.events:
                latest = max(latest, e["t"])
                merged.append({**e, "t": latest, "stream": stream})
    return sorted(merged, key=lambda e: e["t"])   # stable


class _Buffer:
    """Edit statistics for one problem + language."""

    def __init__(self):
        self.typed = 0
        self.corrections = 0
        self.jumps = 0
        self.cursor: int | None = None
        self.last_t = 0
        self.recent: list[tuple[int, int]] = []   # (t, chars) typed in the rapid window
        self.rapid_until = -1


def analyse(
    batches: list[Batch],
    problems: dict[str, ProblemContext],
    runs: list[Run],
    started_at: datetime,
    ended_at: datetime,          # when monitoring should have stopped
    unused: frozenset[str] | set[str] = frozenset(),   # checks this interview doesn't use
) -> Analysis:
    out = Analysis(events=_merge(batches))
    if not batches:
        return out

    def add(type_, risk, t, detail, key=(None, None)):
        out.findings.append(Finding(type_, risk, int(t), detail, key[0], key[1]))

    Key = tuple[str, str]
    text:    dict[tuple[str, str, str], str] = {}                 # (stream, problem, language) -> code
    states:  dict[Key, set[bytes]] = defaultdict(set)             # every version ever shown
    latest:  dict[Key, str] = {}
    buffers: dict[Key, _Buffer] = defaultdict(_Buffer)
    added:   list[tuple[int, Key, int, int]] = []                 # (t, key, new chars, own chars after)
    # Text the candidate legitimately had in front of them
    seen = [_squash(p.text) for p in problems.values()]
    for pid, p in problems.items():
        for language, starter in p.starters.items():
            seen.append(_squash(starter))
            states[pid, language].add(_digest(_utf16(starter)))

    def starter_length(key: Key) -> int:
        p = problems.get(key[0])
        return len(p.starters.get(key[1], "")) if p else 0

    edits = 0
    for e in out.events:
        if e["k"] not in ("open", "edit") or not e.get("p") or not e.get("l"):
            continue
        t, key = e["t"], (e["p"], e["l"])
        ins = _utf16(e.get("ins") or "")

        if e["k"] == "open":
            # After a reload the editor must show code we already know about
            known_starter = key[0] in problems and key[1] in problems[key[0]].starters
            if _digest(ins) not in states[key] and (key in latest or known_starter):
                extra = len(ins) - max(len(latest.get(key, "")), starter_length(key))
                if extra >= LARGE_INSERT_CHARS:
                    add("unexpected_text", "medium", t,
                        f"The editor reopened with {extra} characters that were never recorded being typed", key)
            text[(e["stream"], *key)] = latest[key] = ins
            states[key].add(_digest(ins))
            seen.append(_squash(ins))
            continue

        before = text.get((e["stream"], *key), latest.get(key, ""))
        pos, rm = min(e["pos"], len(before)), e["rm"]
        removed = before[pos:pos + rm]
        after = before[:pos] + ins + before[pos + rm:]
        text[(e["stream"], *key)] = latest[key] = after
        states[key].add(_digest(after))
        buf = buffers[key]
        buf.last_t = t

        size = len(ins.strip())
        if size >= LARGE_INSERT_CHARS:
            needle = _squash(ins)
            internal = any(needle in s for s in seen) or any(needle in _squash(s) for s in text.values() if s is not after) \
                or needle in _squash(before)
            e["origin"] = "internal" if internal else "external"
            if not internal:
                if e.get("src") in ("paste", "drop"):
                    add("external_paste", "high", t, f"Pasted {size} characters from outside the interview", key)
                else:
                    add("bulk_insert", "high", t, f"{size} characters appeared at once without being typed or pasted", key)
                added.append((t, key, size, len(after) - starter_length(key)))
        elif ins:
            buf.recent = [(at, n) for at, n in buf.recent if at > t - RAPID_WINDOW_MS] + [(t, len(ins))]
            burst = sum(n for _, n in buf.recent)
            if burst > RAPID_CHARS and t > buf.rapid_until:
                add("rapid_typing", "medium", t, f"{burst} characters typed within 5 seconds", key)
                buf.rapid_until = t + RAPID_COOLDOWN_MS
            added.append((t, key, len(ins), len(after) - starter_length(key)))

        if size < LARGE_INSERT_CHARS:
            if buf.typed >= 20:
                buf.corrections += rm > 0
                buf.jumps += buf.cursor is not None and pos != buf.cursor and not rm
            buf.typed += len(ins)
        buf.cursor = pos + len(ins)

        # Remember earlier versions, so moving your own code around isn't "external"
        edits += 1
        if len(removed) >= 20:
            seen.append(_squash(before))
        elif edits % 50 == 0:
            seen.append(_squash(after))

    out.code = {key: _from_utf16(code) for key, code in latest.items()}

    # ── Typed straight through ────────────────────────────────────────────────
    for key, buf in buffers.items():
        if (buf.typed >= LINEAR_MIN_CHARS
                and buf.corrections <= buf.typed * LINEAR_MAX_CORRECTIONS
                and buf.jumps <= LINEAR_MAX_JUMPS):
            add("linear_typing", "medium", buf.last_t,
                f"{buf.typed} characters typed start to finish with {buf.corrections} "
                f"correction{'' if buf.corrections == 1 else 's'}", key)

    # ── Away, then most of the solution at once ───────────────────────────────
    left_at = None
    for e in out.events:
        if e["k"] == "away" and left_at is None:
            left_at = e["t"]
        elif e["k"] == "back" and left_at is not None:
            gone, back, left_at = e["t"] - left_at, e["t"], None
            if gone < ABSENCE_MIN_MS:
                continue
            per_key: dict[Key, list[int]] = {}
            for t, key, n, own in added:
                if back <= t <= back + ABSENCE_WINDOW_MS:
                    total = per_key.setdefault(key, [0, 0])
                    total[0] += n
                    total[1] = own
            for key, (n, own) in per_key.items():
                if n < ABSENCE_MIN_CHARS or n < own * ABSENCE_MIN_SHARE:
                    continue
                passed = any(
                    (r.problem_id, r.language) == key and r.is_accepted
                    and back <= (r.submitted_at - started_at).total_seconds() * 1000 <= back + ABSENCE_PASS_MS
                    for r in runs)
                add("absence_then_solution", "high" if passed else "medium", back,
                    f"Away for {_duration(gone)}, then wrote {n} characters within 2 minutes"
                    + (" and passed all tests" if passed else ""), key)

    # ── Submitted code that was never in the editor ───────────────────────────
    last_made = max(b.made_at for b in batches)
    mismatched = set()
    for r in runs:
        key = (r.problem_id, r.language)
        # Anything newer than the last batch may simply not have been uploaded yet
        if key not in mismatched and r.submitted_at <= last_made and _digest(_utf16(r.source_code)) not in states[key]:
            mismatched.add(key)
            add("submission_mismatch", "high", (r.submitted_at - started_at).total_seconds() * 1000,
                "Submitted code that doesn't match anything recorded in the editor", key)

    # ── Holes in the recording ────────────────────────────────────────────────
    times = sorted(b.made_at for b in batches if b.made_at <= ended_at)
    silence = timedelta()
    for i, (a, b) in enumerate(zip([started_at, *times], [*times, ended_at])):
        if b - a > MAX_SILENCE:
            silence += b - a
            if i > 0:    # before the first batch they simply hadn't opened the editor
                add("monitoring_gap", "medium", (a - started_at).total_seconds() * 1000,
                    f"No recording for {_duration((b - a).total_seconds() * 1000)}")
    total = (ended_at - started_at).total_seconds()
    if total > 0:
        out.coverage = max(0.0, 1 - silence.total_seconds() / total)

    by_stream: dict[str, set[int]] = defaultdict(set)
    for b in batches:
        by_stream[b.stream].add(b.seq)
    missing = sum(max(seqs) - len(seqs) for seqs in by_stream.values())
    if missing:
        add("missing_batches", "medium", (last_made - started_at).total_seconds() * 1000,
            f"{missing} recording batch{'' if missing == 1 else 'es'} never arrived")

    # ── Checks that weren't running ───────────────────────────────────────────
    belongs_to = {"camera_check_off": "camera", "screen_check_off": "screen", "detector_off": "camera"}
    down = {
        "camera_check_off": ("medium", "The camera was off", lambda c: not c["camera"]),
        "screen_check_off": ("medium", "The screen wasn't shared", lambda c: not c["screen"]),
        # Our problem more often than theirs: old computers, blocked downloads
        "detector_off":     ("low", "Face and phone detection wasn't working",
                             lambda c: c["camera"] and c["detector"] in ("loading", "unavailable")),
    }
    timed = sorted((b for b in batches if b.checks and b.made_at <= ended_at), key=lambda b: b.made_at)
    for type_, (risk, text_, is_down) in down.items():
        if belongs_to[type_] in unused:
            continue
        total_down, first = timedelta(), None
        for b, following in zip(timed, [*(t.made_at for t in timed[1:]), ended_at]):
            if is_down(b.checks):
                # Longer silences are already reported as gaps
                total_down += min(max(following - b.made_at, timedelta()), MAX_SILENCE)
                first = first or b.made_at
        if total_down >= CHECK_OFF_MIN:
            add(type_, risk, (first - started_at).total_seconds() * 1000,
                f"{text_} for {_duration(total_down.total_seconds() * 1000)}")

    # ── Opened twice ──────────────────────────────────────────────────────────
    spans: dict[str, list[datetime]] = {}
    for b in batches:
        lo, hi = spans.get(b.stream, [b.made_at, b.made_at])
        spans[b.stream] = [min(lo, b.made_at), max(hi, b.made_at)]
    ordered = sorted(spans.values())
    latest_end = None
    for lo, hi in ordered:
        if latest_end and min(latest_end, hi) - lo > OPEN_TWICE_MIN:
            add("opened_twice", "medium", (lo - started_at).total_seconds() * 1000,
                "The interview was open in two places at the same time")
            break
        latest_end = max(latest_end or hi, hi)

    out.findings.sort(key=lambda f: f.t)
    return out


# ── Loading from the database ─────────────────────────────────────────────────

async def expect_recording(db, session_id) -> None:
    """Note that this interview should have an edit log (see SERVER_STREAM)."""
    from sqlalchemy.dialects.postgresql import insert
    from app.models.editlog import SERVER_STREAM, EditBatch
    now = datetime.now().astimezone()
    await db.execute(insert(EditBatch).values(
        session_id=session_id, stream=SERVER_STREAM, seq=0, events="[]", made_at=now, received_at=now,
    ).on_conflict_do_nothing())


async def analyse_session(db, session, ended_at: datetime) -> Analysis | None:
    """None when the interview predates edit recording."""
    import asyncio
    from sqlalchemy import select
    from app.models.editlog import SERVER_STREAM, EditBatch
    from app.models.problem import Problem
    from app.models.submission import Submission
    from app.services.session_rules import unused_checks

    rows = (await db.execute(
        select(EditBatch).where(EditBatch.session_id == session.id).order_by(EditBatch.id)
    )).scalars().all()
    if not rows or session.started_at is None:
        return None
    runs = (await db.execute(
        select(Submission).where(
            Submission.session_id == session.id, Submission.candidate_id == session.candidate_id,
        ).order_by(Submission.submitted_at)
    )).scalars().all()

    def work() -> Analysis:
        batches = [
            Batch(r.stream, r.seq, r.made_at, json.loads(r.events), json.loads(r.checks) if r.checks else None)
            for r in rows if r.stream != SERVER_STREAM
        ]
        return analyse(
            batches, contexts,
            [Run(str(r.problem_id), r.language, r.source_code, r.submitted_at, r.is_accepted) for r in runs],
            session.started_at, ended_at, unused_checks(session),
        )

    problem_ids = {e["p"] for r in rows for e in json.loads(r.events) if e.get("p")} | {str(r.problem_id) for r in runs}
    problems = (await db.execute(select(Problem).where(Problem.id.in_(problem_ids)))).scalars().all()
    contexts = {str(p.id): _context(p) for p in problems}
    # CPU-bound: keep it off the event loop that serves the live WebSockets
    return await asyncio.to_thread(work)


def _context(problem) -> ProblemContext:
    try:
        starters = {k: v for k, v in json.loads(problem.starter_code or "{}").items() if isinstance(v, str)}
    except (ValueError, AttributeError):
        starters = {}
    statement = re.sub(r"<[^>]+>", " ", problem.description or "")
    return ProblemContext(starters, " ".join([statement, problem.examples or "", problem.constraints or ""]))


# ── Live alerts ───────────────────────────────────────────────────────────────

LIVE_CHECK_SECONDS = 15

# session id -> (when last checked, findings already announced). In memory, like the
# WebSocket rooms: after a restart the interviewer may see an alert a second time.
_live: dict[str, tuple[float, set]] = {}


async def announce_findings(session_id) -> None:
    """Background task: tell the interviewer about anything new in the edit log."""
    import time
    from app.db.base import AsyncSessionLocal
    from app.models.session import InterviewSession
    from app.websocket.manager import manager

    key, now = str(session_id), time.monotonic()
    checked, announced = _live.get(key, (float("-inf"), set()))
    if now - checked < LIVE_CHECK_SECONDS or not manager.room_size(key):
        return
    for old in [k for k, (t, _) in _live.items() if now - t > 6 * 3600]:
        del _live[old]
    _live[key] = (now, announced)

    async with AsyncSessionLocal() as db:
        session = await db.get(InterviewSession, session_id)
        log = session and await analyse_session(db, session, datetime.now().astimezone())
    for f in log.findings if log else []:
        # A growing gap keeps the same start, so it's announced once too
        ident = f.key
        if ident in announced:
            continue
        announced.add(ident)
        await manager.broadcast_to_session(key, {
            "type": "finding", "finding": f.type, "risk_level": f.risk_level, "detail": f.detail,
            "elapsed_seconds": f.elapsed_seconds, "problem_id": f.problem_id, "language": f.language,
        }, staff_only=True)
