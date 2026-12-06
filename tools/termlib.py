"""Shared helpers for the term graph (tools/draft_terms.py, tools/build_term_graph.py).

The term graph never edits a post. It only reads the .qmd sources, and every
equation is either masked out (when looking for terms) or copied verbatim
(when a definition is quoted).
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TERMS_FILE = ROOT / "_terms" / "terms.yml"

# --------------------------------------------------------------------------
# Reading posts
# --------------------------------------------------------------------------

FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
DISPLAY_MATH = re.compile(r"\$\$.*?\$\$", re.S)
INLINE_MATH = re.compile(r"(?<![\\$])\$(?!\$)(?:\\.|[^$\\])+?\$")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*(\{[^}]*\})?\s*$", re.M)


def load_config() -> dict:
    with open(TERMS_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def post_files(cfg: dict) -> list[Path]:
    """All posts that take part in the graph, as paths relative to ROOT."""
    pages = sorted(p.relative_to(ROOT) for p in (ROOT / "posts").rglob("index.qmd"))
    excl = cfg.get("exclude_pages", [])
    pages = [p for p in pages if not any(fnmatch.fnmatch(p.as_posix(), e) for e in excl)]
    # Reading order: subjects in the order listed in terms.yml, then by path,
    # so "where a term is first defined" follows the order of the courses.
    order = {s["id"]: i for i, s in enumerate(cfg["subjects"])}
    return sorted(pages, key=lambda p: (order.get(subject_of(p.as_posix(), cfg), 99), p.as_posix()))


def read_post(path: Path) -> tuple[dict, str]:
    text = (ROOT / path).read_text(encoding="utf-8")
    m = FRONT_MATTER.match(text)
    meta = yaml.safe_load(m.group(1)) if m else {}
    body = text[m.end():] if m else text
    return meta or {}, body


def subject_of(page: str, cfg: dict) -> str | None:
    for s in cfg["subjects"]:
        if any(fnmatch.fnmatch(page, pat) for pat in s["pages"]):
            return s["id"]
    return None


def in_definition_box(body: str, offset: int) -> bool:
    """Is offset inside a ::: {... .tb-definition} box (tools/convert_topology.py)?"""
    start = body.rfind("\n::: {", 0, offset)
    if start < 0 or ".tb-definition" not in body[start: body.find("\n", start + 1)]:
        return False
    return body.find("\n:::\n", start + 1) >= offset or body.find("\n:::\n", start + 1) < 0


def mask(text: str, keep_inline_math: bool = False) -> str:
    """Blank out everything that is not running prose, keeping offsets intact.

    Display math, inline math (unless keep_inline_math), comments, fenced code,
    link targets, attribute blocks and fenced-div markers are replaced by
    spaces of the same length, so a match offset in the masked text is the
    same offset in the original text.
    """
    def blank(m: re.Match) -> str:
        return re.sub(r"[^\n]", " ", m.group(0))

    out = re.sub(r"<!--.*?-->", blank, text, flags=re.S)
    out = re.sub(r"^```.*?^```", blank, out, flags=re.S | re.M)
    out = DISPLAY_MATH.sub(blank, out)
    if not keep_inline_math:
        out = INLINE_MATH.sub(blank, out)
    out = re.sub(r"\]\([^)]*\)", lambda m: "]" + " " * (len(m.group(0)) - 1), out)
    out = re.sub(r"\{[#.][^}\n]*\}", blank, out)
    out = re.sub(r"^:::.*$", blank, out, flags=re.M)
    out = re.sub(r"@(?:eq|fig|sec|thm|lem|cor|prp|def|exm|exr|rem|tbl)-[\w-]+", blank, out)
    return out


# --------------------------------------------------------------------------
# Headings and anchors (mirrors Pandoc's auto_identifiers closely enough)
# --------------------------------------------------------------------------

def pandoc_id(title: str) -> str:
    s = INLINE_MATH.sub("", title)
    s = re.sub(r"\[([^\]]*)\]\{[^}]*\}", r"\1", s)
    s = re.sub(r"[*_`]", "", s)
    s = s.lower()
    s = re.sub(r"[^\w\s.-]", "", s)
    s = re.sub(r"\s+", "-", s.strip())
    s = re.sub(r"^[^a-z]+", "", s)
    return s or "section"


def headings(body: str) -> list[tuple[int, str, str]]:
    """(offset, title, anchor) for each heading of level 2-4."""
    seen: dict[str, int] = {}
    out = []
    masked_code = re.sub(r"^```.*?^```", lambda m: " " * len(m.group(0)), body, flags=re.S | re.M)
    for m in HEADING.finditer(masked_code):
        title = m.group(2)
        attrs = m.group(3) or ""
        idm = re.search(r"#([\w:-]+)", attrs)
        if idm:
            anchor = idm.group(1)
        else:
            base = pandoc_id(title)
            n = seen.get(base, 0)
            anchor = base if n == 0 else f"{base}-{n}"
            seen[base] = n + 1
        if 2 <= len(m.group(1)) <= 4:
            out.append((m.start(), title, anchor))
    return out


def section_at(heads: list[tuple[int, str, str]], offset: int) -> tuple[str, str] | None:
    cur = None
    for off, title, anchor in heads:
        if off > offset:
            break
        cur = (title, anchor)
    return cur


# --------------------------------------------------------------------------
# Matching terms in prose
# --------------------------------------------------------------------------

def norm(name: str) -> str:
    """Key used to merge spellings of one term."""
    s = name.lower().strip()
    s = s.replace("’", "'")
    s = re.sub(r"[-–—]+", "-", s)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"^the ", "", s)
    return s


def alias_pattern(alias: str) -> str:
    """A regex body for one alias, tolerant of dashes, quotes and spacing.

    The same pattern is shipped to the browser (graph/terms.json), so it
    only uses syntax shared by Python and JavaScript regexes.
    """
    parts = []
    for ch in alias:
        if ch in "-–—":
            if parts and parts[-1] == "[-–—]{1,2}":
                continue
            parts.append("[-–—]{1,2}")
        elif ch in "'’":
            parts.append("['’]")
        elif ch.isspace():
            if parts and parts[-1] == r"\s+":
                continue
            parts.append(r"\s+")
        else:
            parts.append(re.escape(ch))
    body = "".join(parts)
    # Plurals: "ensembles", "processes", "hierarchies" ("y" -> "ies").
    if alias[-1:].isalpha():
        if alias.endswith("y") and not alias[-2:-1] in "aeiou":
            body = body[:-1] + "(?:y|ies)"
        else:
            body += "(?:s|es)?"
    return body


def term_aliases(term: dict) -> list[str]:
    names = [term["name"]] + list(term.get("aliases") or [])
    out, seen = [], set()
    for n in names:
        n = str(n)
        if "$" in n:          # names written with math are matched only at their definition
            continue
        if norm(n) not in seen:
            seen.add(norm(n))
            out.append(n)
    return out


def build_matcher(terms: list[dict]) -> tuple[re.Pattern, re.Pattern, dict]:
    """One alternation regex per case mode, longest alias first.

    Returns (insensitive_regex, sensitive_regex, group_name -> term id).
    """
    ins, sens, groups = [], [], {}
    entries = []
    for t in terms:
        if t.get("match") is False:
            continue
        for a in term_aliases(t):
            entries.append((len(a), a, t))
    entries.sort(key=lambda e: -e[0])
    for i, (_, a, t) in enumerate(entries):
        g = f"t{i}"
        groups[g] = t["id"]
        pat = f"(?P<{g}>{alias_pattern(a)})"
        (sens if t.get("case_sensitive") else ins).append(pat)

    def compile_(alts, flags):
        if not alts:
            return re.compile(r"(?!x)x")
        return re.compile(r"(?<![\w-])(?:" + "|".join(alts) + r")(?![\w-])", flags)

    return compile_(ins, re.I), compile_(sens, 0), groups


def find_terms(text: str, matchers) -> list[tuple[int, int, str]]:
    """Non-overlapping (start, end, term id), longest match wins on overlap."""
    ins, sens, groups = matchers
    hits = []
    for rx in (sens, ins):
        for m in rx.finditer(text):
            hits.append((m.start(), m.end(), groups[m.lastgroup]))
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    out, end = [], -1
    for s, e, tid in hits:
        if s >= end:
            out.append((s, e, tid))
            end = e
    return out
