#!/usr/bin/env python3
"""Draft term entries for _terms/terms.yml from the posts.

    python3 tools/draft_terms.py            # writes _terms/candidates.yml

Candidates come from three places in each post:
  * text set in red, [term]{.c-red}  (how the thermal notes mark definitions),
  * the keywords line that opens every lecture, ::: {.keywords},
  * *italic* words in a sentence of the form "An *X* is ..." / "called *X*"
    (how the GR notes mark definitions),
  * **bold** words inside a Definition box, or after "called" and the like
    (how the topology notes mark definitions).

Terms already in _terms/terms.yml (by name or alias) are skipped, so after a
new post is added the candidates file holds only what is new. Review it and
move the entries you want into terms.yml; nothing here edits terms.yml.

The definition field is the sentence in which the term is introduced, copied
verbatim from the post (inline and display math included), so equations are
never retyped.
"""
from __future__ import annotations

import re
import sys
import unicodedata

import yaml

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
import termlib as tl  # noqa: E402

RED = re.compile(r"\[((?:[^\[\]]|\[[^\]]*\])+)\]\{\.c-red\}")
KEYWORDS = re.compile(r"^::: \{\.keywords\}\n\*Keywords:\*\s*(.*?)\n:::", re.M)
STRONG = re.compile(r"(?<!\[)\*\*([^*\n]+?)\*\*")
EMPH = re.compile(r"(?<![*\w])\*([^*\n]+?)\*(?![*\w])")
DEF_CUE = re.compile(
    r"(\b(?:an?|the)\s+$|\bcalled\s+(?:an?\s+|the\s+)?$|\bknown as\s+(?:an?\s+|the\s+)?$|\bdefine[sd]?\s+(?:an?\s+|the\s+)?$|\bis\s+$|\bare\s+$)",
    re.I,
)


def block_bounds(body: str, offset: int) -> tuple[int, int]:
    """The paragraph or list item containing offset."""
    start = body.rfind("\n\n", 0, offset)
    start = 0 if start < 0 else start + 2
    # A list item starts at the nearest preceding line beginning with "- " at the same indent.
    li = [m.start() for m in re.finditer(r"^\s*(?:[-*+]|\d+\.)\s", body[start:offset], re.M)]
    if li:
        start += li[-1]
    end = body.find("\n\n", offset)
    end = len(body) if end < 0 else end
    nxt = re.search(r"^\s*(?:[-*+]|\d+\.)\s", body[offset:end], re.M)
    if nxt:
        end = offset + nxt.start()
    return start, end


def strip_footnotes(text: str) -> str:
    """Remove inline footnotes ^[...] (brackets may nest)."""
    out, i = [], 0
    while True:
        j = text.find("^[", i)
        if j < 0:
            out.append(text[i:])
            return "".join(out)
        out.append(text[i:j])
        depth, k = 0, j + 1
        while k < len(text):
            depth += {"[": 1, "]": -1}.get(text[k], 0)
            if depth == 0:
                break
            k += 1
        i = k + 1


def sentence(body: str, masked: str, offset: int) -> str:
    """The sentence around offset, with the display equation that completes it."""
    bs, be = block_bounds(body, offset)
    m_block = masked[bs:be]
    rel = offset - bs
    # Sentence boundaries: ". " or ".\n" outside math (math is blanked in masked).
    cuts = [m.end() for m in re.finditer(r"[.!?](?=\s+[A-Z(\[*]|\s*$)", m_block)]
    b_block = body[bs:be]
    disp = [m.end() for m in tl.DISPLAY_MATH.finditer(b_block)]
    starts = cuts + disp
    ends = cuts + [d for d in disp if re.match(r"\s*(?:\{[^}]*\})?\s*(?:[A-Z]|$)", b_block[d:])]
    s = max([c for c in starts if c <= rel], default=0)
    e = min([c for c in ends if c > rel], default=len(m_block))
    text = body[bs + s: bs + e]
    # Display math that finishes the sentence ("we define X as $$...$$").
    if "$$" in text and text.count("$$") % 2 == 1:
        close = body.find("$$", bs + e)
        if close > 0:
            text = body[bs + s: close + 2]
    text = strip_footnotes(text)
    text = re.sub(r"\{#eq-[\w-]+\}", "", text)
    text = re.sub(r"!\[.*?\]\(.*?\)(\{[^}]*\})?", "", text, flags=re.S)
    lines = [ln.strip() for ln in text.strip().splitlines() if not ln.strip().startswith(":::")]
    out, in_math = [], False
    for ln in lines:
        if not in_math and ln.startswith("$$"):
            single = len(ln) > 2 and ln.endswith("$$")
            out.append("\n\n" + ln + ("\n\n" if single else "\n"))
            in_math = not single
        elif in_math and ln.endswith("$$"):
            out.append(ln + "\n\n")
            in_math = False
        elif in_math:
            out.append(ln + "\n")
        else:
            out.append(ln + " ")
    text = "".join(out)
    text = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", text.strip())
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def slug(name: str) -> str:
    s = tl.INLINE_MATH.sub(lambda m: re.sub(r"\\(\w+)", r"\1", m.group(0)).strip("$"), name)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = s.lower().replace("’", "").replace("'", "")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def clean_name(raw: str) -> list[str]:
    raw = raw.strip().rstrip(".")
    if "[" in raw or len(raw.split()) > 7 or len(raw) < 2:
        return []
    if raw.lower() in {"red", "green"}:
        return []
    return [p.strip() for p in raw.split(",") if p.strip()]


def main() -> None:
    cfg = tl.load_config()
    known = set()
    for t in cfg.get("terms") or []:
        for n in [t["name"], *(t.get("aliases") or [])]:
            known.add(tl.norm(str(n)))
    for n in cfg.get("rejected") or []:
        known.add(tl.norm(str(n)))

    cands: dict[str, dict] = {}

    def add(name: str, page: str, body: str, masked: str, offset: int, how: str) -> None:
        key = tl.norm(name)
        if key in known:
            return
        if key in cands:
            c = cands[key]
            if how == "red" and c["_how"] != "red":
                pass  # a red definition beats a keyword or an italic
            else:
                if name not in c["aliases"] and name != c["name"]:
                    c["aliases"].append(name)
                return
        if how == "keyword":
            # Quote the first sentence after the keywords line that uses the term.
            rx = re.compile(r"(?<![\w-])" + tl.alias_pattern(name) + r"(?![\w-])", re.I)
            kw_end = body.find("\n:::", offset) + 4
            m = next((m for m in rx.finditer(masked, kw_end)
                      if not body[body.rfind("\n", 0, m.start()) + 1:].startswith("#")), None)
            defn = sentence(body, masked, m.start()) if m else ""
            # Only keep a quote that reads as a statement about the term.
            if not re.match(r"[A-Z\[*]", defn) or len(defn.split()) < 6 or "](figures/" in defn:
                defn = ""
        else:
            defn = sentence(body, masked, offset)
        cands[key] = {
            "id": slug(name),
            "name": name,
            "aliases": [],
            "defined_in": page,
            "definition": defn,
            "_how": how,
        }

    for path in tl.post_files(cfg):
        page = path.as_posix()
        _, body = tl.read_post(path)
        masked = tl.mask(body, keep_inline_math=False)
        for m in RED.finditer(body):
            for name in clean_name(m.group(1)):
                add(name, page, body, masked, m.start(), "red")
        if tl.subject_of(page, cfg) in set(cfg.get("italic_definition_subjects", [])):
            for m in EMPH.finditer(body):
                before = body[max(0, m.start() - 40): m.start()]
                if DEF_CUE.search(before) or re.match(r"\s*(?:is|are|refers)\b", body[m.end(): m.end() + 12]):
                    for name in clean_name(m.group(1)):
                        add(name, page, body, masked, m.start(), "italic")
        if tl.subject_of(page, cfg) in set(cfg.get("bold_definition_subjects", [])):
            for m in STRONG.finditer(body):
                before = body[max(0, m.start() - 40): m.start()]
                if tl.in_definition_box(body, m.start()) or DEF_CUE.search(before):
                    for name in clean_name(m.group(1)):
                        add(name, page, body, masked, m.start(), "bold")
        for m in KEYWORDS.finditer(body):
            for name in clean_name(m.group(1)):
                add(name, page, body, masked, m.start(), "keyword")

    out = []
    for c in cands.values():
        c.pop("_how")
        if not c["aliases"]:
            c.pop("aliases")
        out.append(c)
    dest = tl.ROOT / "_terms" / "candidates.yml"
    with open(dest, "w", encoding="utf-8") as f:
        f.write("# Candidate terms drafted by tools/draft_terms.py. Move the ones you want into terms.yml.\n")
        yaml.safe_dump(out, f, allow_unicode=True, sort_keys=False, width=1000)
    print(f"{len(out)} candidates -> {dest.relative_to(tl.ROOT)}")


if __name__ == "__main__":
    main()
