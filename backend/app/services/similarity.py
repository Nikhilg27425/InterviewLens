"""
Code similarity analysis engine.

Before comparing, lines that come from the problem's starter code are removed from
both sides: everyone is given that code, so sharing it says nothing about copying.

Three complementary metrics are computed on what's left and combined:

1. structural_score  — same code with identifiers renamed to v0, v1… compared as an AST
   (Python) or as a token sequence (other languages, or Python that doesn't parse)
2. token_score       — token-sequence similarity, ignoring whitespace and comments
3. literal_score     — raw character-level similarity

Overall score = 0.50 * structural + 0.30 * token + 0.20 * literal

What counts as suspicious depends on how much code there is. Two people solving an easy
problem independently write nearly the same ten lines, so short code has to match almost
word for word, and code that many past candidates also wrote is never flagged.
"""

import ast
import re
import difflib
import json
import textwrap
from dataclasses import dataclass
from typing import Optional


# ── AST normalisation ─────────────────────────────────────────────────────────

class _NameNormaliser(ast.NodeTransformer):
    """Replace all Name/arg/FunctionDef/ClassDef identifiers with canonical tokens."""

    def __init__(self):
        self._map: dict[str, str] = {}
        self._counter = 0

    def _norm(self, name: str) -> str:
        if name in self._map:
            return self._map[name]
        tok = f"v{self._counter}"
        self._map[name] = tok
        self._counter += 1
        return tok

    def visit_Name(self, node):
        node.id = self._norm(node.id)
        return node

    def visit_arg(self, node):
        node.arg = self._norm(node.arg)
        return node

    def visit_FunctionDef(self, node):
        node.name = self._norm(node.name)
        self.generic_visit(node)
        return node

    def visit_AsyncFunctionDef(self, node):
        node.name = self._norm(node.name)
        self.generic_visit(node)
        return node

    def visit_ClassDef(self, node):
        node.name = self._norm(node.name)
        self.generic_visit(node)
        return node


def _ast_dump(source: str) -> Optional[str]:
    """Parse Python source, normalise identifiers, return canonical AST dump."""
    try:
        tree = ast.parse(source)
        normaliser = _NameNormaliser()
        norm_tree = normaliser.visit(tree)
        # Without field names and Load()/Store() markers, which make any two programs look alike
        return re.sub(r"(, )?(Load|Store|Del)\(\)", "", ast.dump(norm_tree, annotate_fields=False))
    except SyntaxError:
        return None


# ── Tokenisation (language-agnostic) ─────────────────────────────────────────

# Per language family: '#' starts a C++ #include, and '//' is Python floor division
_PY_COMMENT_RE = re.compile(r"'''.*?'''|\"\"\".*?\"\"\"|#[^\n]*", re.DOTALL)
_C_COMMENT_RE  = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)
_TOKEN_RE = re.compile(r'[A-Za-z_]\w*|[0-9]+(?:\.[0-9]+)?|[^\s\w]')


def _tokenise(source: str, language: str = "Python") -> list[str]:
    """Strip comments, extract tokens."""
    comments = _PY_COMMENT_RE if language == "Python" else _C_COMMENT_RE
    stripped = comments.sub("", source)
    return _TOKEN_RE.findall(stripped)


# ── Starter code removal ──────────────────────────────────────────────────────

# Below this many tokens of the candidate's own code, everyone's answer looks alike
MIN_ORIGINAL_TOKENS = 20


def strip_starter(source: str, starter: str) -> str:
    """Remove lines that came, in order, from the starter code."""
    lines = source.splitlines()
    if not starter.strip():
        return source
    matcher = difflib.SequenceMatcher(
        None, [l.strip() for l in lines], [l.strip() for l in starter.splitlines()], autojunk=False,
    )
    given = {i for block in matcher.get_matching_blocks() for i in range(block.a, block.a + block.size)}
    return textwrap.dedent("\n".join(l for i, l in enumerate(lines) if i not in given))


# ── Similarity metrics ────────────────────────────────────────────────────────

def _seq_ratio(a: str | list, b: str | list) -> float:
    # autojunk ignores frequent items in long inputs, which for code is most of them
    return difflib.SequenceMatcher(None, a, b, autojunk=isinstance(a, str)).ratio()


_KEYWORDS = frozenset("""
and as assert async await break case catch class const continue def default del do elif else enum
except export extends false final finally for from function if implements import in instanceof
interface is lambda let namespace new none null of or not pass private protected public raise
return static struct super switch template this throw throws true try typeof using var virtual void
while with yield int long float double char bool boolean string auto unsigned
""".split())


def _normalised(tokens: list[str]) -> list[str]:
    """Rename identifiers in order of appearance, so renaming variables changes nothing."""
    names: dict[str, str] = {}
    return [
        names.setdefault(t, f"v{len(names)}") if (t[0].isalpha() or t[0] == "_") and t.lower() not in _KEYWORDS else t
        for t in tokens
    ]


LONG_CODE_TOKENS, LONG_CODE_THRESHOLD = 180, 0.70
SHORT_CODE_TOKENS, SHORT_CODE_THRESHOLD = 80, 0.95


def flag_threshold(tokens: int) -> float:
    """How similar code of this size has to be before it's worth a look."""
    share = (tokens - SHORT_CODE_TOKENS) / (LONG_CODE_TOKENS - SHORT_CODE_TOKENS)
    share = min(1.0, max(0.0, share))
    return SHORT_CODE_THRESHOLD - share * (SHORT_CODE_THRESHOLD - LONG_CODE_THRESHOLD)


@dataclass
class SimilarityResult:
    overall_score:    float
    structural_score: float
    token_score:      float
    literal_score:    float
    is_flagged:       bool
    diff_json:        str   # JSON-serialisable diff for the frontend


def compare(candidate_code: str, reference_code: str, language: str = "Python") -> SimilarityResult:
    """
    Compare candidate code against a reference.
    Returns scores in 0.0–1.0 range (multiply by 100 for %).
    """
    # ── literal ──
    literal = _seq_ratio(candidate_code, reference_code)

    # ── token ──
    cand_tokens = _tokenise(candidate_code, language)
    ref_tokens  = _tokenise(reference_code, language)
    token = _seq_ratio(cand_tokens, ref_tokens)

    # ── structural ──
    structural = _seq_ratio(_normalised(cand_tokens), _normalised(ref_tokens))
    if language == "Python":
        cand_ast = _ast_dump(candidate_code)
        ref_ast  = _ast_dump(reference_code)
        if cand_ast and ref_ast:
            structural = _seq_ratio(_TOKEN_RE.findall(cand_ast), _TOKEN_RE.findall(ref_ast))

    # ── weighted overall ──
    overall = 0.50 * structural + 0.30 * token + 0.20 * literal

    # ── unified diff for frontend display ──
    diff_lines = list(difflib.unified_diff(
        reference_code.splitlines(),
        candidate_code.splitlines(),
        fromfile="reference",
        tofile="candidate",
        lineterm="",
        n=3,
    ))
    diff_json = json.dumps(diff_lines)

    return SimilarityResult(
        overall_score=round(overall, 4),
        structural_score=round(structural, 4),
        token_score=round(token, 4),
        literal_score=round(literal, 4),
        is_flagged=overall >= flag_threshold(len(cand_tokens)),
        diff_json=diff_json,
    )


# Comparing in full is slow, so pick the most promising references first
MAX_FULL_COMPARISONS = 5
_SHINGLE = 4

# If this many past candidates independently wrote it, it's simply the usual answer
COMMON_MIN_MATCHES = 3
COMMON_MIN_SHARE = 0.25
COMMON_VERBATIM_TOKENS = 100


def _shingles(tokens: list[str]) -> set[tuple[str, ...]]:
    t = _normalised(tokens)
    return {tuple(t[i:i + _SHINGLE]) for i in range(max(1, len(t) - _SHINGLE + 1))}


def _overlap(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a or b else 0.0


@dataclass
class Match:
    result: SimilarityResult
    label:  str
    source: str
    common: int      # past candidates who wrote much the same


def compare_against_corpus(
    candidate_code: str,
    language: str,
    corpus: list[dict],   # [{"label": str, "code": str, "source"?: str}], all in `language`
    starter: str = "",
) -> Optional[Match]:
    """
    The closest reference, ignoring the problem's starter code. None if there is nothing
    meaningful to compare: no references, or too little code of the candidate's own.
    """
    own = strip_starter(candidate_code, starter)
    tokens = _tokenise(own, language)
    if len(tokens) < MIN_ORIGINAL_TOKENS:
        return None

    mine = _shingles(tokens)
    ranked = []
    for entry in corpus:
        code = strip_starter(entry["code"], starter)
        ranked.append((_overlap(mine, _shingles(_tokenise(code, language))), code, entry))
    if not ranked:
        return None
    ranked.sort(key=lambda r: r[0], reverse=True)

    past = [overlap for overlap, _, e in ranked if e.get("source") == "past_submission"]
    alike = sum(1 for overlap in past if overlap >= 0.6)
    is_common = alike >= COMMON_MIN_MATCHES and alike >= len(past) * COMMON_MIN_SHARE

    best: Optional[Match] = None
    for _, code, entry in ranked[:MAX_FULL_COMPARISONS]:
        result = compare(own, code, language)
        # Word-for-word copies of longer code are suspicious however common the approach
        if is_common and not (len(tokens) >= COMMON_VERBATIM_TOKENS and result.literal_score >= 0.98):
            result.is_flagged = False
        if best is None or (result.is_flagged, result.overall_score) > (best.result.is_flagged, best.result.overall_score):
            best = Match(result, entry["label"], entry.get("source", "reference"), alike)
    return best
