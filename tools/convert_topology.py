#!/usr/bin/env python3
"""Convert the Topology (MAS331) lecture notes to Quarto posts.

    python3 tools/convert_topology.py "<path to the Topology folder>"

Reads MAS331_master.tex for the order of the lecture files (les_NN.tex), splits
the text at every \\chapter, and writes one post per chapter to

    posts/topology/<slug>/index.qmd
    posts/topology/<slug>/tikz/*.tex      (bare TikZ, for tools/tikz2svg.sh)

together with the series index (posts/topology/index.qmd). It reuses the LaTeX
reader of tools/convert_thermal_statistical.py and adds what these notes need:
numbered theorem boxes (Definition, Theorem, Lemma and Proposition are numbered
through the whole book, as in the PDF), run-in \\paragraph headings, lecture
markers for \\lesson, and the \\let redefinitions of the notes' preamble
(\\epsilon is \\varepsilon, \\implies is \\Rightarrow, ...).

The math is copied verbatim apart from those mechanical changes. Run
tools/tikz2svg.sh afterwards to render the figures. Re-running overwrites the
generated files, so make edits in the LaTeX source, not in the .qmd files.
"""
import re
import unicodedata
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import convert_thermal_statistical as base  # noqa: E402
from convert_thermal_statistical import (  # noqa: E402
    match_brace, read_arg, read_opt, find_env_end, slugify, strip_comments, tidy, warn, WARN)

ROOT = base.ROOT
OUT = ROOT / "posts" / "topology"
SERIES = "Topology"
base.PUBLISH.add("T")

# Theorem-like environments of the notes' preamble: name, numbered?, box style.
THEOREMS = {
    "definition": ("Definition", True, "definition"),
    "theorem": ("Theorem", True, "theorem"),
    "lemma": ("Lemma", True, "theorem"),
    "prop": ("Proposition", True, "theorem"),
    "corollary": ("Corollary", False, "theorem"),
    "conjecture": ("Conjecture", False, "theorem"),
    "eg": ("Example", False, "example"),
    "remark": ("Remark", False, "remark"),
    "note": ("Note", False, "remark"),
}

# \newtheorem* environments that the notes use as run-in commands (\question ...).
RUNIN = {"question": "Question", "claim": "Claim", "convention": "Convention",
         "notation": "Notation", "observe": "Observe", "problem": "Problem",
         "property": "Property", "intuition": "Intuition", "previouslyseen": "As previously seen"}

# \let in the preamble: what the PDF actually prints.
MATH_LETS = [("epsilon", "varepsilon"), ("implies", "Rightarrow"),
             ("impliedby", "Leftarrow"), ("iff", "Leftrightarrow")]

TEXT_COLORS = {"red": "red", "red!80!black": "red", "blue": "blue", "blue!80!black": "blue",
               "NavyBlue": "blue", "green!60!black": "green", "ForestGreen": "green"}

# Fixes for problems in the LaTeX source, applied before conversion. Each one
# should also be made in the .tex file, after which it can be removed here.
SOURCE_PATCHES = [
    ("les_14", "\\chapter{Seperation Axioms}", "\\chapter{Separation Axioms}"),
    ("les_14", "\\section{The Seperation Axioms}", "\\section{The Separation Axioms}"),
    ("les_14", "{Seperation Axioms, Urysohn's lemma}", "{Separation Axioms, Urysohn's lemma}"),
    ("les_17", "\\paragraph{Existance}", "\\paragraph{Existence}"),
    ("les_06", "\\begin{definition}[Seperation]", "\\begin{definition}[Separation]"),
    ("les_19", "[Existance of the universal cover]", "[Existence of the universal cover]"),
]


class Chapter:
    part = "T"
    kind = "chapter"

    def __init__(self, num, title, body, lecture=None):
        self.num = num
        self.title = title
        self.label = None
        self.body = body
        ascii_title = unicodedata.normalize("NFKD", self.plain_title).encode("ascii", "ignore").decode()
        slug = slugify(ascii_title, 60)
        if len(slugify(ascii_title, 200)) > 60:
            slug = slug.rsplit("-", 1)[0]
        self.slug = "ch-%d-%s" % (num, slug)
        self.sections = []
        self.lectures = []        # lecture numbers that start in this chapter

    @property
    def heading_number(self):
        return str(self.num)

    @property
    def subtitle(self):
        return "%s · Chapter %s" % (SERIES, self.num)

    @property
    def plain_title(self):
        return self.title.replace("\\'{e}", "é").replace("\\'e", "é")


class TopoConverter(base.Converter):
    counters = {}

    def __init__(self, chapter, labels, final):
        super().__init__(chapter, labels, final)

    # ---------------------------------------------------------------- refs
    def ref_one(self, label, plain=False):
        info = self.labels.table.get(label)
        if info is None:
            if self.final:
                warn("%s: unresolved reference %r" % (self.ch.slug, label))
            return "??"
        same = info["slug"] == self.ch.slug
        k = info["kind"]
        if k == "fig" and same and not plain:
            return "@" + info["anchor"]
        url = ("" if same else "../%s/index.qmd" % info["slug"]) + "#" + info["anchor"]
        if k == "thm":
            text = info["title"]
        elif k == "fig":
            text = "Figure %s" % info["number"]
            if not same:
                text += " of chapter %s" % info["chapter"].num
        elif k == "item":
            text = info["number"]
        elif k == "sec":
            text = "Section %s" % info["number"] if info["number"] else "here"
        else:
            return super().ref_one(label, plain)
        return text if plain else "[%s](%s)" % (text, url)

    # ---------------------------------------------------------------- math
    def fix_math(self, m, display):
        for a, b in MATH_LETS:
            m = re.sub(r"\\%s(?![A-Za-z])" % a, r"\\" + b, m)
        # \phantom\qedhere and \qedhere only move the QED box in the PDF
        m = re.sub(r"\\qedhere\b", "", m)
        return super().fix_math(m, display)

    def display_math(self, content, env=None):
        if "\\begin{tikzpicture}" in content:
            return self.tikz_figure(content.strip(), caption=None, label=None)
        return super().display_math(content, env)

    # ---------------------------------------------------------------- headings
    def heading(self, level, title_src, s, j):
        label = None
        lm = re.match(r"\s*\\label\{([^}]*)\}", s[j:])
        if lm:
            label = lm.group(1)
            j += lm.end()
        title = self.inline(title_src)
        if level == 2:
            self.sec += 1
            self.subsec = 0
            number = "%d.%d" % (self.ch.num, self.sec)
        else:
            self.subsec += 1
            number = "%d.%d.%d" % (self.ch.num, self.sec, self.subsec)
        anchor = self.unique("sec-" + slugify(number + " " + title_src, 50))
        if label:
            self.register(label, "sec", anchor, number)
        if level == 2 and not self.final:
            self.ch.sections.append((2, number, title, anchor))
        return "\n\n%s %s %s {#%s}\n\n" % ("#" * level, number, title, anchor), j

    # ---------------------------------------------------------------- commands
    def command(self, name, s, j):
        if name in ("section", "subsection"):
            _, j = read_opt(s, j)
            title, j = read_arg(s, j)
            return self.heading(2 if name == "section" else 3, title, s, j)
        if name in ("paragraph", "paragraph*"):
            title, j = read_arg(s, j)
            t = self.inline(title).strip()
            return "\n\n**%s** " % t, j
        if name == "lesson":
            num, j = read_arg(s, j)
            date, j = read_arg(s, j)
            title, j = read_arg(s, j)
            if not self.final:
                self.ch.lectures.append(num)
            d = re.match(r"(\d+) (\w+) (\d+)", date.strip())
            when = "%d %s %s" % (int(d.group(1)), d.group(2), d.group(3)) if d else date
            text = "Lecture %s · %s" % (num, when)
            if title.strip():
                text += " · %s" % self.inline(title)
            return "\n\n::: {.lecture-mark}\n%s\n:::\n\n" % text, j
        if name in RUNIN:
            return "\n\n**%s.** " % RUNIN[name], j
        if name == "footnote":
            a, j = read_arg(s, j)
            if re.search(r"Email\s*:", a):
                return "", j            # drop the lecturer's e-mail address
            return super().command(name, s, j - len(a) - 2) if False else (
                "^[%s]" % re.sub(r"\n\s*\n", " ", self.conv(a).strip()), j)
        if name == "textcolor":
            col, j = read_arg(s, j)
            a, j = read_arg(s, j)
            cls = TEXT_COLORS.get(col)
            if not cls:
                warn("%s: unknown color %s" % (self.ch.slug, col))
                return self.conv(a), j
            return "[%s]{.c-%s}" % (self.inline(a), cls), j
        if name == "contra":
            return "↯", j
        if name == "checkmark":
            return "✓", j
        if name in ("qedhere", "leavevmode", "sffamily", "scriptsize", "qed"):
            return "", j
        if name in ("addvspace", "phantom"):
            _, j = read_arg(s, j)
            return "", j
        if name == "label":
            a, j = read_arg(s, j)
            anchor = self.unique("ref-" + slugify(a, 40))
            self.register(a, "sec", anchor, None)
            return "[]{#%s}" % anchor, j
        return super().command(name, s, j)

    # ---------------------------------------------------------------- lists
    def list_env(self, env, body):
        style = None
        lab, k = read_opt(body, 0)
        if lab:
            if "\\arabic" in lab:
                style = "arabic"
            elif "\\roman" in lab:
                style = "roman"
            elif "\\alph" in lab:
                style = "alph"
            body = body[k:]
        if env != "enumerate" or not style:
            return self._list(env, body, None)
        return self._list(env, body, style)

    def _list(self, env, body, style):
        out = []
        for k, (label, content) in enumerate(self.items(body)):
            n = k + 1
            if env == "enumerate":
                if style == "arabic":
                    marker = "(%d) " % n
                elif style == "roman":
                    marker = "(%s) " % base.roman(n).lower()
                elif style == "alph":
                    marker = "(%s) " % "abcdefghij"[k]
                else:
                    marker = "%d. " % n
            else:
                marker = "- "
            lm = re.search(r"\\label\{([^}]*)\}", content)
            anchor_md = ""
            if lm and env == "enumerate" and not self._in_math(content, lm.start()):
                anchor = self.unique("item-" + slugify(lm.group(1), 40))
                self.register(lm.group(1), "item", anchor, marker.strip().rstrip("."))
                content = content[: lm.start()] + content[lm.end():]
                anchor_md = "[]{#%s}" % anchor
            md = self.conv(content).strip("\n ")
            md = re.sub(r"\n{3,}", "\n\n", md)
            if label is not None:
                marker = "- " if env != "description" else marker
                md = ("**%s** %s" if env == "description" else "%s %s") % (self.inline(label), md)
            md = anchor_md + md
            pad = " " * len(marker)
            lines = md.split("\n")
            res = [marker + lines[0]] + [(pad + l) if l.strip() else "" for l in lines[1:]]
            out.append("\n".join(res))
        return "\n\n" + "\n".join(o + "\n" for o in out) + "\n"

    @staticmethod
    def _in_math(s, pos):
        return s[:pos].count("$") % 2 == 1

    # ---------------------------------------------------------------- environments
    def theorem(self, env, body):
        name, numbered, style = THEOREMS[env]
        note, k = read_opt(body, 0)
        body = body[k:]
        label = None
        lm = re.match(r"\s*\\label\{([^}]*)\}", body)
        if lm:
            label = lm.group(1)
            body = body[lm.end():]
        if numbered:
            self.counters[env] = self.counters.get(env, 0) + 1
            head = "%s %d" % (name, self.counters[env])
            ident = self.unique(slugify(head))
        else:
            head = name
            ident = self.unique("%s-%s" % (name.lower(), slugify(label, 40))) if label else None
        if label:
            self.register(label, "thm", ident, title=head)
        head_md = "**%s**" % head
        if note:
            head_md += " (%s)" % self.inline(note)
        attrs = ".thm-box .tb-%s" % style
        if ident:
            attrs = "#%s %s" % (ident, attrs)
        md = self.conv(body).strip("\n")
        return "\n\n::: {%s}\n[%s]{.thm-head}\n\n%s\n:::\n\n" % (attrs, head_md, md)

    def environment(self, env, body):
        if env in THEOREMS:
            return self.theorem(env, body)
        if env in ("proof", "explanation"):
            _, k = read_opt(body, 0)
            md = self.conv(body[k:]).strip("\n")
            return "\n\n::: {.proof}\n%s\n:::\n\n" % md
        if env == "mdframed":
            _, k = read_opt(body, 0)
            md = self.conv(body[k:]).strip("\n")
            return "\n\n::: {.thm-box .tb-example}\n%s\n:::\n\n" % md
        if env == "sidewaysfigure":
            env = "figure"
        if env == "figure":
            _, k = read_opt(body, 0)
            return self.figure_env(body[k:])
        return super().environment(env, body)

    # tikz sources keep their \newcommand lines (multi-line ones inside the picture are untouched)


# --------------------------------------------------------------------------- driver

def load(src):
    master = strip_comments((src / "MAS331_master.tex").read_text())
    doc = master[master.index("\\begin{document}"):]
    files = re.findall(r"\\input\{([^}]*?)(?:\.tex)?\}", doc)
    chapters, preface, lesson_before = [], "", None
    for fn in files:
        raw = (src / (fn + ".tex")).read_text()
        for f, old, new in SOURCE_PATCHES:
            if f == fn:
                if old not in raw:
                    warn("source patch for %s no longer applies: %s" % (fn, old))
                raw = raw.replace(old, new)
        text = strip_comments(raw)
        pieces = re.split(r"\\chapter\{", text)
        if pieces[0].strip():
            if not chapters:
                lm = re.search(r"\\lesson\{[^}]*\}\{[^}]*\}\{[^}]*\}", pieces[0])
                if lm:
                    lesson_before = lm.group(0)
                    pieces[0] = pieces[0].replace(lesson_before, "")
                preface += pieces[0]
            else:
                chapters[-1].body += "\n\n" + pieces[0]
        for rest in pieces[1:]:
            end = match_brace("{" + rest, 0) - 1
            title, rest = rest[:end], rest[end + 1:]
            if not chapters and lesson_before:
                rest = lesson_before + "\n" + rest
            chapters.append(Chapter(len(chapters) + 1, title, rest))
    return chapters, preface


def front_matter(ch, description):
    def q(s):
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return "\n".join([
        "---",
        "title: %s" % q(ch.plain_title),
        "subtitle: %s" % q(ch.subtitle),
        "description: %s" % q(description),
        "categories: [Topology, Lecture Notes]",
        "toc-depth: 2",
        "---", "", ""])


def nav_footer(chapters, k):
    prev_ = chapters[k - 1] if k > 0 else None
    next_ = chapters[k + 1] if k + 1 < len(chapters) else None
    cells = []
    if prev_:
        cells.append("[← Chapter %s. %s](../%s/index.qmd)" % (prev_.num, prev_.plain_title, prev_.slug))
    cells.append("[Contents](../index.qmd)")
    if next_:
        cells.append("[Chapter %s. %s →](../%s/index.qmd)" % (next_.num, next_.plain_title, next_.slug))
    return "\n\n::: {.series-nav}\n%s\n:::\n" % "\n\n".join(cells)


def describe(ch):
    plain = [re.sub(r"[\\*$]", "", t) for (lvl, n, t, a) in ch.sections]
    if not plain:
        return "%s, %s." % (SERIES, ch.plain_title)
    if len(plain) == 1:
        return plain[0] + "."
    return ", ".join(plain[:-1]) + ", and " + plain[-1] + "."


# Figures drawn in light colours (yellow, pale or pure green) all but vanish when
# the dark theme inverts the SVG. They get the class .paper: shown un-inverted on
# a light card in dark mode (styles.css).
LIGHT_COLOURS = re.compile(r"Goldenrod|yellow|PineGreen!\d|(?<![!\w])green(?![!\w])")
FIG_REF = re.compile(r"!\[((?:[^\[\]]|\[[^\]]*\])*)\]\(figures/([^)]+)\.svg\)(\{[^}]*\})?")


def mark_paper(md, fig_files):
    def sub(m):
        cap, name, attrs = m.group(1), m.group(2), m.group(3)
        if not LIGHT_COLOURS.search(fig_files.get(name, "")):
            return m.group(0)
        attrs = "{.paper}" if not attrs else attrs[:-1] + " .paper}"
        return "![%s](figures/%s.svg)%s" % (cap, name, attrs)
    return FIG_REF.sub(sub, md)


def run_pass(chapters, labels, final):
    TopoConverter.counters = {}
    results = []
    for ch in chapters:
        cv = TopoConverter(ch, labels, final)
        md = cv.conv(ch.body)
        results.append((cv, md))
    return results


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    src = Path(sys.argv[1])
    chapters, preface = load(src)
    patch_warnings = list(WARN)
    labels = base.Labels()
    run_pass(chapters, labels, final=False)
    WARN.clear()
    WARN.extend(patch_warnings)
    results = run_pass(chapters, labels, final=True)
    for k, (ch, (cv, md)) in enumerate(zip(chapters, results)):
        d = OUT / ch.slug
        (d / "tikz").mkdir(parents=True, exist_ok=True)
        for f in (d / "tikz").glob("*.tex"):
            if f.name != "_preamble.tex":
                f.unlink()
        (d / "tikz" / "_preamble.tex").write_text(
            "% Figures of this post use the topology TikZ preamble.\n"
            "\\input{tikz-preamble-topology.tex}\n")
        for name, tex in cv.fig_files.items():
            (d / "tikz" / (name + ".tex")).write_text(tex)
        (d / "index.qmd").write_text(
            "<!-- Generated by tools/convert_topology.py from the LaTeX notes; edit the source and re-run. -->\n\n"
            .join([front_matter(ch, describe(ch)), ""]) + tidy(mark_paper(md, cv.fig_files)) + nav_footer(chapters, k))
    write_index(chapters, preface, labels)
    for w in WARN:
        print("warning:", w)
    print("wrote %d chapters" % len(chapters))


def write_index(chapters, preface, labels):
    dummy = Chapter(0, "index", "")
    dummy.slug = "__index__"
    cv = TopoConverter(dummy, labels, final=True)
    # the opening lecture's course information, without the \lesson marker
    preface = re.sub(r"\\newpage|\\lesson\{[^}]*\}\{[^}]*\}\{[^}]*\}", "", preface)
    pre_md = tidy(cv.conv(preface)).strip()
    lines = ["---",
             'title: "%s"' % SERIES,
             'subtitle: "Lecture notes for MAS331 Topology, KAIST, Spring 2026"',
             'description: "Point-set topology following Munkres: topological spaces, connectedness, compactness, '
             'metric spaces, separation axioms and Urysohn\'s lemma, the fundamental group and covering spaces, '
             'Seifert–van Kampen, and mapping class groups."',
             "date: 2026-12-06",
             "categories: [Topology, Lecture Notes]",
             "toc: false",
             "---", "",
             "<!-- Generated by tools/convert_topology.py; edit the source and re-run. -->", "",
             "## About the course", "", pre_md, "",
             "On this site each chapter of the notes is one page; a grey line marks where a lecture began. "
             "Definitions, theorems, lemmas and propositions keep the numbers they have in the PDF, "
             "and proofs are folded: click a proof to open it.", "",
             "## Contents", ""]
    for ch in chapters:
        lines.append("- [Chapter %s. %s](%s/index.qmd)" % (ch.num, ch.plain_title, ch.slug))
        for (lvl, n, t, a) in ch.sections:
            lines.append("    - [%s %s](%s/index.qmd#%s)" % (n, t, ch.slug, a))
    lines += ["", "## Reference", "",
              "1. J. R. Munkres, *Topology*, 2nd ed. (Prentice Hall, Upper Saddle River, NJ, 2000).", ""]
    (OUT / "index.qmd").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
