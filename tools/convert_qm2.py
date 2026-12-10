#!/usr/bin/env python3
"""Convert the Quantum Mechanics II (PH.50004) lecture notes to Quarto posts.

    python3 tools/convert_qm2.py "<path to the Lecture Note folder>"

Reads QM2_master.tex for the order and dates of the lecture files (les_NN.tex),
splits the text at every \\chapter (and the closing \\chapter*{Concluding
Remarks}), and writes one post per chapter to

    posts/quantum-mechanics-ii/<slug>/index.qmd
    posts/quantum-mechanics-ii/<slug>/tikz/*.tex   (for tools/tikz2svg.sh)

together with the series index (posts/quantum-mechanics-ii/index.qmd). It reuses
the LaTeX reader of tools/convert_thermal_statistical.py, whose notes share this
course's style file (\\keywords, \\paragraph, red definitions, I./A. numbering).

What is new for these notes:

* The diagram macros the lectures define (\\diagGzero, \\impd, \\wickfour, ...)
  draw TikZ inside equations, which MathJax cannot do. Every equation that uses
  one, inline or displayed, is typeset by LaTeX as a whole and shown as an SVG
  (tikz/eq-*.tex, marked "% tikz2svg: math"). The macro definitions are
  collected from the lecture files into tools/tikz-preamble-qm2-macros.tex.
* \\braket{a|b} of the braket package becomes \\langle a|b \\rangle, because the
  physics package that MathJax loads reads \\braket{a} as <a|a>.
* A grey line with the lecture number and date (from the comments of the master
  file) opens each lecture, above its keywords.

The math is copied verbatim apart from those mechanical changes. Run
tools/tikz2svg.sh afterwards to render the figures. Re-running overwrites the
generated files, so make edits in the LaTeX source, not in the .qmd files.
"""
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import convert_thermal_statistical as base  # noqa: E402
from convert_thermal_statistical import (  # noqa: E402
    match_brace, read_arg, read_opt, slugify, strip_comments, tidy, warn, WARN)

ROOT = base.ROOT
OUT = ROOT / "posts" / "quantum-mechanics-ii"
MACROS_OUT = ROOT / "tools" / "tikz-preamble-qm2-macros.tex"
SERIES = "Graduate Quantum Mechanics II"
CATEGORY = "Quantum Mechanics"
MASTER = "QM2_master.tex"

# Macros whose expansion draws TikZ. An equation that uses one is rendered by LaTeX.
DIAGRAM = re.compile(r"\\(?:tikz(?![A-Za-z])|diagGzero|diagGfull|impd|fl(?![A-Za-z])|sigblob|wickfour)")

# Fixes for problems in the LaTeX source, applied before conversion. Each one
# should also be made in the .tex file, after which it can be removed here.
SOURCE_PATCHES = []


class Chapter(base.Chapter):
    def __init__(self, num, title, body):
        self.part = "Q"
        self.num = num                      # 1, 2, ... or None (Concluding Remarks)
        self.title = title
        self.label = None
        self.body = body
        if num is None:
            self.slug = slugify(title, 60)
        else:
            self.slug = "ch-%d-%s" % (num, slugify(title, 50))
        self.sections = []

    @property
    def heading_number(self):
        return str(self.num)

    @property
    def kind(self):
        return "chapter"

    @property
    def subtitle(self):
        if self.num is None:
            return SERIES
        return "%s · Chapter %s" % (SERIES, self.num)

    @property
    def nav_label(self):
        return self.title if self.num is None else "Chapter %s. %s" % (self.num, self.title)


base.PUBLISH.add("Q")


def fix_braket(m):
    """\\braket{a | b} (braket package) -> \\langle a | b \\rangle."""
    out = ""
    while True:
        k = m.find("\\braket{")
        if k < 0:
            return out + m
        e = match_brace(m, k + 7)
        out += m[:k] + "\\langle " + m[k + 8: e].strip() + " \\rangle"
        m = m[e + 1:]


def fix_text_groups(m):
    """MathJax's \\text{} does not read macros: lift \\textcolor out of it and
    turn control spaces into spaces."""
    out, i = "", 0
    for t in re.finditer(r"\\text\s*\{", m):
        if t.start() < i:
            continue
        e = match_brace(m, t.end() - 1)
        inner = m[t.end(): e]
        out += m[i: t.start()]
        inner = re.sub(r"\\[ ,]", " ", inner)
        pieces, j = [], 0
        for c in re.finditer(r"\\textcolor\{([^}]*)\}\{", inner):
            if c.start() < j:
                continue
            ce = match_brace(inner, c.end() - 1)
            if inner[j: c.start()]:
                pieces.append("\\text{%s}" % inner[j: c.start()])
            pieces.append("\\textcolor{%s}{\\text{%s}}" % (c.group(1), inner[c.end(): ce]))
            j = ce + 1
        if inner[j:] or not pieces:
            pieces.append("\\text{%s}" % inner[j:])
        out += "".join(pieces)
        i = e + 1
    return out + m[i:]


def latex_math(m):
    """The braket fix, for math that LaTeX typesets (diagram equations)."""
    m = re.sub(r"\\label\{[^}]*\}|\\(nonumber|notag)\b", "", m)
    return fix_braket(m)


TEXT_DIAGRAMS = {"impd": 1, "fl": 0, "sigblob": 0, "diagGzero": 0, "diagGfull": 0, "wickfour": 1}
CIRCLED = "①②③④⑤⑥⑦⑧⑨"


class QM2Converter(base.Converter):
    def __init__(self, chapter, labels, final):
        super().__init__(chapter, labels, final)
        self.eq_img_n = 0

    # ---------------------------------------------------------------- refs
    def ref_one(self, label, plain=False):
        info = self.labels.table.get(label)
        if info is not None and info["kind"] in ("eq", "fig", "tbl") and info["slug"] != self.ch.slug:
            ch = info["chapter"]
            name = {"eq": "Eq.", "fig": "Figure", "tbl": "Table"}[info["kind"]]
            num = "(%s)" % info["number"] if info["kind"] == "eq" else str(info["number"])
            where = "chapter %s" % ch.num if ch.num is not None else ch.title
            text = "%s %s of %s" % (name, num, where)
            return text if plain else "[%s](../%s/index.qmd#%s)" % (text, info["slug"], info["anchor"])
        return super().ref_one(label, plain)

    # ---------------------------------------------------------------- math
    def fix_math(self, m, display):
        m = fix_braket(m)
        m = fix_text_groups(m)
        return super().fix_math(m, display)

    def math_image_path(self, src, display):
        """Write an equation with TikZ diagrams as a LaTeX source; return the SVG path."""
        self.eq_img_n += 1
        name = "eq-diagram-%d" % self.eq_img_n
        body = latex_math(src).strip()
        lines = [l.strip() for l in body.split("\n") if l.strip()]
        tex = "%% tikz2svg: math\n$%s%s$\n" % ("\\displaystyle\n" if display else "", "\n".join(lines))
        return self.write_tikz(name, tex)

    def math_image(self, src, display):
        """An equation with TikZ diagrams, typeset by LaTeX as one SVG."""
        path = self.math_image_path(src, display)
        alt = "Equation with diagrams" if display else "diagram"
        if display:
            return "\n\n::: {.eq-diagram}\n![](%s){.eq-img fig-alt=\"%s\"}\n:::\n\n" % (path, alt)
        return "![](%s){.eq-img-inline fig-alt=\"%s\"}" % (path, alt)

    def display_math(self, content, env=None):
        if DIAGRAM.search(content):
            if re.search(r"\\label\{", content):
                warn("%s: a label inside a diagram equation is not numbered on the site" % self.ch.slug)
            if env and env.startswith("align"):
                content = "\\begin{aligned}%s\\end{aligned}" % content
            return self.math_image(content, True)
        return super().display_math(content, env)

    # ---------------------------------------------------------------- commands
    def command(self, name, s, j):
        if name == "lecturemark":
            num, j = read_arg(s, j)
            when, j = read_arg(s, j)
            return "\n\n::: {.lecture-mark}\nLecture %s · %s\n:::\n\n" % (num, when), j
        if name == "diagmath":
            a, j = read_arg(s, j)
            return self.math_image(a, False), j
        if name in TEXT_DIAGRAMS:
            # a diagram macro used in running text (\\impd wraps itself in \\ensuremath)
            src = "\\" + name
            for _ in range(TEXT_DIAGRAMS[name]):
                a, j = read_arg(s, j)
                src += "{%s}" % a
            return self.math_image(src, False), j
        if name == "textcircled":
            a, j = read_arg(s, j)
            d = re.sub(r"\\[A-Za-z]+|\s", "", a)
            return (CIRCLED[int(d) - 1] if d.isdigit() and 0 < int(d) <= 9 else "(%s)" % d), j
        if name == "S":
            return "§", j
        if name == "texorpdfstring":
            a, j = read_arg(s, j)
            _, j = read_arg(s, j)
            return self.conv(a), j
        if name == "ensuremath":
            a, j = read_arg(s, j)
            return self.conv("$" + a + "$"), j
        if name in ("scriptsize", "today"):
            return "", j
        if name == "chapter*":
            _, j = read_arg(s, j)
            return "", j
        return super().command(name, s, j)

    def list_env(self, env, body):
        items = self.items(body)
        if env != "itemize" or not items or all(label is None for label, _ in items):
            return super().list_env(env, body)
        # \item[(i)] ...: escape the parenthesis so that Pandoc does not read "(i)"
        # as an ordered-list marker. When every item has a label, the labels stand
        # in for the bullets, as in the PDF.
        out = []
        for label, content in items:
            md = re.sub(r"\n{3,}", "\n\n", self.conv(content).strip("\n "))
            if label is not None:
                lab = re.sub(r"^([(\[])", r"\\\1", self.inline(label))
                md = "%s %s" % (lab, md)
            lines = md.split("\n")
            out.append("\n".join(["- " + lines[0]] + [("  " + l) if l.strip() else "" for l in lines[1:]]))
        md = "\n".join(o + "\n" for o in out)
        if any(label is None for label, _ in items):
            return "\n\n" + md + "\n"
        return "\n\n::: {.labelled-list}\n" + md + ":::\n\n"

    def figure_env(self, body):
        dm = re.search(r"\\diagmath\{", body)
        if not dm or "\\begin{tikzpicture}" in body:
            return super().figure_env(body)
        # a figure whose content is an equation drawn with diagram macros
        caption, label = self.extract_caption(body)
        e = match_brace(body, dm.end() - 1)
        path = self.math_image_path(body[dm.end(): e], True)
        attrs = ""
        if label:
            ident = self.unique(base.fig_id(label))
            self.fig_n += 1
            self.register(label, "fig", ident, self.fig_n)
            attrs = "{#%s}" % ident
        return "\n\n![%s](%s)%s\n\n" % (self.inline(caption or ""), path, attrs)


# --------------------------------------------------------------------------- driver

DEF_CMDS = re.compile(r"\\(newcommand|renewcommand|tikzset|usetikzlibrary)\b")


def extract_defs(text):
    """Remove \\newcommand, \\tikzset and \\usetikzlibrary from text; return (text, defs)."""
    defs, out, i = [], "", 0
    for m in DEF_CMDS.finditer(text):
        if m.start() < i:
            continue
        j = m.end()
        if m.group(1) in ("newcommand", "renewcommand"):
            _, j = read_arg(text, j)                 # \name
            while True:                              # [n] [default]
                o, j2 = read_opt(text, j)
                if o is None:
                    break
                j = j2
        _, j = read_arg(text, j)
        defs.append(text[m.start(): j])
        out += text[i: m.start()]
        i = j
    return out + text[i:], defs


def protect_inline_diagrams(text):
    """Inline $...$ that draws TikZ -> \\diagmath{...} (typeset as an SVG)."""
    out, i = "", 0
    while True:
        k = text.find("$", i)
        if k < 0:
            return out + text[i:]
        if text.startswith("$$", k):
            e = text.index("$$", k + 2) + 2
            out += text[i:e]
            i = e
            continue
        if k > 0 and text[k - 1] == "\\":
            out += text[i: k + 1]
            i = k + 1
            continue
        e = k + 1
        while True:
            e = text.index("$", e)
            if text[e - 1] != "\\":
                break
            e += 1
        inner = text[k + 1: e]
        out += text[i: k]
        out += ("\\diagmath{%s}" % inner) if DIAGRAM.search(inner) else text[k: e + 1]
        i = e + 1


def load(src):
    master_raw = (src / MASTER).read_text()
    doc = master_raw[master_raw.index("\\begin{document}"):]
    lectures = []
    for m in re.finditer(r"^[ \t]*\\input\{([^}]*?)(?:\.tex)?\}[ \t]*%[ \t]*(\d{4})/(\d{2})/(\d{2})", doc, re.M):
        d = date(int(m.group(2)), int(m.group(3)), int(m.group(4)))
        lectures.append((m.group(1), d))
    chapters, defs = [], []
    for n, (fn, d) in enumerate(lectures, 1):
        raw = (src / (fn + ".tex")).read_text()
        for f, old, new in SOURCE_PATCHES:
            if f == fn:
                if old not in raw:
                    warn("source patch for %s no longer applies: %s" % (fn, old))
                raw = raw.replace(old, new)
        text = strip_comments(raw)
        text, file_defs = extract_defs(text)
        defs += file_defs
        when = "%d %s %d" % (d.day, d.strftime("%B"), d.year)
        if "\\keywords{" in text:
            text = text.replace("\\keywords{", "\\lecturemark{%d}{%s}\\keywords{" % (n, when), 1)
        else:
            warn("%s has no \\keywords line" % fn)
        text = protect_inline_diagrams(text)
        pieces = re.split(r"\\chapter(\*?)\{", text)
        if pieces[0].strip():
            if not chapters:
                raise SystemExit("text before the first chapter in %s" % fn)
            chapters[-1].body += "\n\n" + pieces[0]
        for k in range(1, len(pieces), 2):
            star, rest = pieces[k], pieces[k + 1]
            end = match_brace("{" + rest, 0) - 1
            title, rest = rest[:end], rest[end + 1:]
            num = None if star else sum(1 for c in chapters if c.num is not None) + 1
            chapters.append(Chapter(num, title, rest))
    preface = master_raw[master_raw.index("\\paragraph{Preface}"): master_raw.index("\\tableofcontents")]
    return chapters, defs, strip_comments(preface), lectures


# Figures drawn with pale highlights (yellow, cyan) would all but vanish when the
# dark theme inverts the SVG: they get the class .paper (shown un-inverted on a
# light card, styles.css), as in the topology notes.
LIGHT_COLOURS = re.compile(r"yellow|cyan|Goldenrod")
FIG_REF = re.compile(r"!\[((?:[^\[\]]|\[[^\]]*\])*)\]\(figures/([^)]+)\.svg\)(\{[^}]*\})?")


def mark_paper(md, fig_files):
    def sub(m):
        cap, name, attrs = m.group(1), m.group(2), m.group(3)
        if not LIGHT_COLOURS.search(fig_files.get(name, "")):
            return m.group(0)
        attrs = "{.paper}" if not attrs else attrs[:-1] + " .paper}"
        return "![%s](figures/%s.svg)%s" % (cap, name, attrs)
    return FIG_REF.sub(sub, md)


def escape_item_markers(md):
    """"- (i) text" would make Pandoc open an ordered list inside the bullet."""
    return re.sub(r"^(\s*- )(\((?:[ivx]+|\d+|[a-z])\) )", r"\1\\\2", md, flags=re.M)


def front_matter(ch, description):
    def q(s):
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return "\n".join([
        "---",
        "title: %s" % q(ch.title),
        "subtitle: %s" % q(ch.subtitle),
        "description: %s" % q(description),
        "categories: [%s, Lecture Notes]" % CATEGORY,
        "toc-depth: 2",
        "---", "", ""])


def nav_footer(chapters, k):
    prev_ = chapters[k - 1] if k > 0 else None
    next_ = chapters[k + 1] if k + 1 < len(chapters) else None
    cells = []
    if prev_:
        cells.append("[← %s](../%s/index.qmd)" % (prev_.nav_label, prev_.slug))
    cells.append("[Contents](../index.qmd)")
    if next_:
        cells.append("[%s →](../%s/index.qmd)" % (next_.nav_label, next_.slug))
    return "\n\n::: {.series-nav}\n%s\n:::\n" % "\n\n".join(cells)


def plain_text(t):
    """Card descriptions are plain text: no TeX, no Markdown."""
    t = t.replace("$\\mathbb{Z}_2$", "ℤ₂").replace("--", "–")
    return re.sub(r"[\\*$]", "", t)


def describe(ch, md):
    plain = [plain_text(t) for (lvl, n, t, a) in ch.sections if lvl == 2]
    if not plain:
        heads = re.findall(r"^#### (.+?)(?: \{[^}]*\})?$", md, re.M)
        plain = [plain_text(h) for h in heads][:6]
    if not plain:
        return "%s, %s." % (SERIES, ch.title)
    if len(plain) == 1:
        return plain[0] + "."
    if len(plain) == 2:
        return "%s and %s." % tuple(plain)
    return ", ".join(plain[:-1]) + ", and " + plain[-1] + "."


def write_macros(defs):
    MACROS_OUT.write_text(
        "% Generated by tools/convert_qm2.py: the TikZ styles and diagram macros that the\n"
        "% Quantum Mechanics II lecture files define, in the order they appear. Do not edit;\n"
        "% change the lecture files and re-run the converter.\n"
        + "\n".join(d.replace("\t", "  ") for d in defs) + "\n")


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    src = Path(sys.argv[1])
    chapters, defs, preface, lectures = load(src)
    write_macros(defs)
    patch_warnings = list(WARN)
    labels = base.Labels()
    for ch in chapters:                       # pass 1: labels
        QM2Converter(ch, labels, final=False).conv(ch.body)
    WARN.clear()
    WARN.extend(patch_warnings)
    for k, ch in enumerate(chapters):         # pass 2: write
        cv = QM2Converter(ch, labels, final=True)
        md = escape_item_markers(tidy(cv.conv(ch.body)))
        d = OUT / ch.slug
        (d / "tikz").mkdir(parents=True, exist_ok=True)
        for f in (d / "tikz").glob("*.tex"):
            if f.name != "_preamble.tex":
                f.unlink()
        (d / "tikz" / "_preamble.tex").write_text(
            "% Figures of this post use the Quantum Mechanics II TikZ preamble.\n"
            "\\input{tikz-preamble-qm2.tex}\n")
        for name, tex in cv.fig_files.items():
            (d / "tikz" / (name + ".tex")).write_text(tex)
        (d / "index.qmd").write_text(
            "<!-- Generated by tools/convert_qm2.py from the LaTeX notes; edit the source and re-run. -->\n\n"
            .join([front_matter(ch, describe(ch, md)), ""]) + mark_paper(md, cv.fig_files) + nav_footer(chapters, k))
    write_index(chapters, preface, labels, lectures)
    for w in WARN:
        print("warning:", w)
    print("wrote %d chapters" % len(chapters))


def write_index(chapters, preface, labels, lectures):
    dummy = Chapter(0, "index", "")
    dummy.slug = "__index__"
    cv = QM2Converter(dummy, labels, final=True)
    preface = preface.replace("\\paragraph{Preface}", "")
    preface = re.sub(r"\\paragraph\{([^}]*)\}", r"\\subsection*{\1}", preface)
    pre_md = tidy(cv.conv(preface)).strip()
    pre_md = re.sub(r"^### ", "### ", pre_md, flags=re.M)
    first, last = lectures[0][1], lectures[-1][1]
    lines = ["---",
             'title: "%s"' % SERIES,
             'subtitle: "Lecture notes for PH.50004 Graduate Quantum Mechanics II, KAIST, Fall 2026"',
             'description: "Quantum many-body physics in the language of field theory: identical particles, '
             'second quantization, the transverse-field Ising model and its dualities, bosons on a lattice and '
             'particle–vortex duality, real- and imaginary-time Green\'s functions, and Feynman diagrams."',
             "date: 2026-12-10",
             "categories: [%s, Lecture Notes]" % CATEGORY,
             "toc: false",
             "---", "",
             "<!-- Generated by tools/convert_qm2.py; edit the source and re-run. -->", "",
             "## About the course", "", pre_md, "",
             "On this site each chapter of the notes is one page. A grey line with the lecture number and date "
             "marks where each of the %d lectures (%s – %s) began, followed by that day's keywords. "
             "Equations that contain diagrams are typeset by LaTeX and shown as images."
             % (len(lectures), first.strftime("%-d %B"), last.strftime("%-d %B %Y")), "",
             "## Contents", ""]
    for ch in chapters:
        lines.append("- [%s](%s/index.qmd)" % (ch.nav_label, ch.slug))
        for (lvl, n, t, a) in ch.sections:
            if lvl == 2:
                lines.append("    - [%s. %s](%s/index.qmd#%s)" % (n, t, ch.slug, a))
    lines += ["", "## Related", "",
              "- Talk: [A Duality Web in 2+1 Dimensions](../talks/ph504-duality-web/index.qmd), "
              "the term presentation for this course.", ""]
    (OUT / "index.qmd").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
