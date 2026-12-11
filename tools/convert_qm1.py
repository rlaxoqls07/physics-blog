#!/usr/bin/env python3
"""Convert the Quantum Mechanics I (PH.50003) lecture notes to Quarto posts.

    python3 tools/convert_qm1.py "<path to the Lecture Note (itemized) folder>"

Reads QM1_master.tex for the order of the lecture files (les_NN.tex, each
followed by a "%Lecture N" comment), splits the text at every \\chapter, and
writes one post per chapter to

    posts/quantum-mechanics-i/<slug>/index.qmd
    posts/quantum-mechanics-i/<slug>/tikz/*.tex   (for tools/tikz2svg.sh)

together with the series index (posts/quantum-mechanics-i/index.qmd). It builds
on tools/convert_qm2.py, since the two courses share the itemized style file.

What is particular to these notes:

* Numbered items written with the macros of style.sty:
  \\thmitem{Theorem|Lemma|Definition|...}{label}{title}, \\remitem[title]{label}
  and \\qitem{label}. They become a bold lead-in with an anchor, numbered
  chapter.section.n as in the PDF (theorem-like items and remarks share one
  counter per section; questions have their own).
* \\hwitem{label} (assigned homework) is left out of the site, but it still
  advances the remark counter so that the numbers match the PDF.
* A nested list that starts with "\\textit{Proof.}" becomes a collapsible proof.
* The notes use the physics package, whose two-argument \\braket{a}{b} MathJax
  reads correctly, so the \\braket rewrite of the QM II converter is not applied.
* A grey "Lecture N" line opens each lecture (the notes carry no dates).

The math is copied verbatim apart from those mechanical changes. Run
tools/tikz2svg.sh on the new tikz/*.tex files afterwards. Re-running overwrites
the generated files, so make edits in the LaTeX source, not in the .qmd files.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import convert_thermal_statistical as base  # noqa: E402
import convert_qm2 as qm2  # noqa: E402
from convert_thermal_statistical import (  # noqa: E402
    match_brace, read_arg, read_opt, slugify, strip_comments, tidy, warn, WARN)

ROOT = base.ROOT
OUT = ROOT / "posts" / "quantum-mechanics-i"
MACROS_OUT = ROOT / "tools" / "tikz-preamble-qm1-macros.tex"
SERIES = "Graduate Quantum Mechanics I"
CATEGORY = "Quantum Mechanics"
MASTER = "QM1_master.tex"

# Fixes for problems in the LaTeX source, applied before conversion: (file, old, new).
SOURCE_PATCHES = []

CIRCLED = "①②③④⑤⑥⑦⑧⑨"


class Chapter(qm2.Chapter):
    @property
    def subtitle(self):
        return "%s · Chapter %s" % (SERIES, self.num)


class QM1Converter(qm2.QM2Converter):
    def __init__(self, chapter, labels, final):
        super().__init__(chapter, labels, final)
        self.thm_n = 0
        self.q_n = 0

    # ---------------------------------------------------------------- numbering
    def heading(self, level, title_src, s, j):
        if level == 2:
            self.thm_n = 0
            self.q_n = 0
        return super().heading(level, title_src, s, j)

    def number(self, n):
        return "%s.%d.%d" % (self.ch.num, self.sec, n)

    def numbered_item(self, kind, label, title_md):
        """Bold lead-in of a theorem-like item, a remark or a question."""
        if kind == "Question":
            self.q_n += 1
            num = self.number(self.q_n)
        else:
            self.thm_n += 1
            num = self.number(self.thm_n)
        head = "%s %s" % (kind, num)
        ident = None
        if label:
            prefix = {"Question": "q", "Remark": "rem"}.get(kind, "thm")
            ident = self.unique("%s-%s" % (prefix, slugify(re.sub(r"^[a-z]+:", "", label), 40)))
            self.register(label, "thm", ident, num, title=head)
        text = "**%s**" % head
        if title_md:
            text += " (%s)" % title_md
        cls = ".thm-lead"
        if kind == "Remark":
            cls += " .rem-lead"
        elif kind == "Question":
            cls += " .q-lead"
        attrs = ("#%s %s" % (ident, cls)) if ident else cls
        return "[%s.]{%s} " % (text, attrs)

    # ---------------------------------------------------------------- refs
    def ref_one(self, label, plain=False):
        info = self.labels.table.get(label)
        if info is not None and info["kind"] == "thm":
            text = info["title"]
            if plain:
                return text
            url = "" if info["slug"] == self.ch.slug else "../%s/index.qmd" % info["slug"]
            return "[%s](%s#%s)" % (text, url, info["anchor"])
        return super().ref_one(label, plain)

    # ---------------------------------------------------------------- math
    def fix_math(self, m, display):
        # \text{\normalfont\textcircled{\raisebox{..}{1}}} -> \text{①}
        m = re.sub(r"\\text\{\\normalfont\\textcircled\{\\raisebox\{[^}]*\}\{(\d)\}\}\}",
                   lambda x: "\\text{%s}" % CIRCLED[int(x.group(1)) - 1], m)
        # MathJax's physics package reads \dd^{n} as \dd with a missing argument
        m = re.sub(r"\\dd(?=\s*\^)", r"\\mathrm{d}", m)
        m = qm2.fix_text_groups(m)
        return base.Converter.fix_math(self, m, display)

    def display_math(self, content, env=None):
        if env and env.startswith("align") and len(re.findall(r"\\label\{", content)) > 1:
            # one display per labelled row, so that every label gets its own number
            return "".join(base.Converter.display_math(self, g, env) for g in split_rows(content))
        return base.Converter.display_math(self, content, env)

    def environment(self, env, body):
        md = super().environment(env, body)
        if env == "table":
            # Quarto does not number a "Table: caption {#tbl-..}" table inside a list
            # item, but it does number the div form.
            m = re.search(r"\n\n: (.*) \{#(tbl-[^}]*)\}\n\n$", md, re.S)
            if m:
                md = "\n\n::: {#%s}\n%s\n\n%s\n:::\n\n" % (
                    m.group(2), md[:m.start()].strip("\n"), m.group(1))
        return md

    # ---------------------------------------------------------------- commands
    def command(self, name, s, j):
        if name == "lecturemark":
            num, j = read_arg(s, j)
            return "\n\n::: {.lecture-mark}\nLecture %s\n:::\n\n" % num, j
        if name == "thmitem":
            kind, j = read_arg(s, j)
            label, j = read_arg(s, j)
            title, j = read_arg(s, j)
            return self.numbered_item(kind.strip(), label.strip(),
                                      self.inline(title) if title.strip() else ""), j
        if name == "remitem":
            title, j = read_opt(s, j)
            label, j = read_arg(s, j)
            return self.numbered_item("Remark", label.strip(),
                                      self.inline(title) if title and title.strip() else ""), j
        if name == "qitem":
            label, j = read_arg(s, j)
            return self.numbered_item("Question", label.strip(), ""), j
        if name == "qmistep":
            _, j = read_arg(s, j)
            self.thm_n += 1                       # a left-out \hwitem keeps its number
            return "", j
        return super().command(name, s, j)

    def list_env(self, env, body):
        items = self.items(body)
        if env == "itemize" and items:
            first = items[0][1].lstrip()
            if first.startswith("\\textit{Proof"):
                return self.proof_list(body)
        return super().list_env(env, body)

    def proof_list(self, body):
        k = body.index("\\textit{Proof")
        arg, e = read_arg(body, k + len("\\textit"))
        title = arg.strip().rstrip(".").strip()
        body = body[:k] + body[e:].lstrip()
        md = super().list_env("itemize", body).strip("\n")
        attr = ".proof"
        if title != "Proof":
            t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", self.inline(title)).replace('"', "'")
            attr += ' title="%s"' % t
        return "\n\n::: {%s}\n%s\n:::\n\n" % (attr, md)


def split_rows(content):
    """Split the body of an align at the top-level row breaks into groups that
    each end with a labelled row (unlabelled rows join the following group)."""
    rows, depth, env, start, i = [], 0, 0, 0, 0
    while i < len(content):
        c = content[i]
        if c == "\\":
            if content.startswith("\\\\", i) and depth == 0 and env == 0:
                rows.append(content[start:i])
                i += 2
                start = i
                continue
            m = re.match(r"\\(begin|end)\{", content[i:])
            if m:
                env += 1 if m.group(1) == "begin" else -1
            i += 2 if i + 1 < len(content) else 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        i += 1
    rows.append(content[start:])
    groups, cur = [], []
    for r in rows:
        cur.append(r)
        if "\\label{" in r:
            groups.append(cur)
            cur = []
    if cur and "".join(cur).strip():
        if groups:
            groups[-1] += cur
        else:
            groups.append(cur)
    return ["\\\\".join(g) for g in groups]


# --------------------------------------------------------------------------- driver

def load(src):
    master_raw = (src / MASTER).read_text()
    doc = master_raw[master_raw.index("\\begin{document}"):]
    lectures = [(m.group(1), int(m.group(2))) for m in re.finditer(
        r"^[ \t]*\\input\{([^}]*?)(?:\.tex)?\}[ \t]*%[ \t]*Lecture[ \t]*(\d+)", doc, re.M)]
    chapters, defs = [], []
    for fn, num in lectures:
        raw = (src / (fn + ".tex")).read_text()
        for f, old, new in SOURCE_PATCHES:
            if f == fn:
                if old not in raw:
                    warn("source patch for %s no longer applies: %s" % (fn, old))
                raw = raw.replace(old, new)
        text = strip_comments(raw)
        text, file_defs = qm2.extract_defs(text)
        defs += file_defs
        # homework items are left out (but keep their number), and so is the
        # end-of-proof square, which the collapsible proof draws itself
        text = re.sub(r"\\item\s*\\hwitem\{[^}]*\}[^\n]*", r"\\qmistep{}", text)
        text = re.sub(r"\\hfill\s*\$\\square\$", "", text)
        if "\\keywords{" in text:
            text = text.replace("\\keywords{", "\\lecturemark{%d}\\keywords{" % num, 1)
        else:
            warn("%s has no \\keywords line" % fn)
        pieces = re.split(r"\\chapter\{", text)
        if pieces[0].strip():
            if not chapters:
                raise SystemExit("text before the first chapter in %s" % fn)
            chapters[-1].body += "\n\n" + pieces[0]
        for rest in pieces[1:]:
            end = match_brace("{" + rest, 0) - 1
            title, rest = rest[:end], rest[end + 1:]
            chapters.append(Chapter(len(chapters) + 1, title, rest))
    preface = master_raw[master_raw.index("\\paragraph{Preface}"): master_raw.index("\\tableofcontents")]
    preface = re.sub(r"\\footnote\{\\texttt\{[^{}]*\}\}", "", preface)     # e-mail addresses
    return chapters, defs, strip_comments(preface), lectures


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


def write_macros(defs):
    MACROS_OUT.write_text(
        "% Generated by tools/convert_qm1.py: the TikZ macros that the Quantum Mechanics I\n"
        "% lecture files define, in the order they appear. Do not edit; change the lecture\n"
        "% files and re-run the converter.\n"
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
        QM1Converter(ch, labels, final=False).conv(ch.body)
    WARN.clear()
    WARN.extend(patch_warnings)
    for k, ch in enumerate(chapters):         # pass 2: write
        cv = QM1Converter(ch, labels, final=True)
        md = qm2.escape_item_markers(tidy(cv.conv(ch.body)))
        d = OUT / ch.slug
        (d / "tikz").mkdir(parents=True, exist_ok=True)
        for f in (d / "tikz").glob("*.tex"):
            if f.name != "_preamble.tex":
                f.unlink()
        (d / "tikz" / "_preamble.tex").write_text(
            "% Figures of this post use the Quantum Mechanics I TikZ preamble.\n"
            "\\input{tikz-preamble-qm1.tex}\n")
        for name, tex in cv.fig_files.items():
            (d / "tikz" / (name + ".tex")).write_text(tex)
        (d / "index.qmd").write_text(
            "<!-- Generated by tools/convert_qm1.py from the LaTeX notes; edit the source and re-run. -->\n\n"
            .join([front_matter(ch, qm2.describe(ch, md)), ""])
            + qm2.mark_paper(md, cv.fig_files) + qm2.nav_footer(chapters, k))
    write_index(chapters, preface, labels, lectures)
    for w in WARN:
        print("warning:", w)
    print("wrote %d chapters" % len(chapters))


def write_index(chapters, preface, labels, lectures):
    dummy = Chapter(0, "index", "")
    dummy.slug = "__index__"
    cv = QM1Converter(dummy, labels, final=True)
    preface = preface.replace("\\paragraph{Preface}", "")
    preface = re.sub(r"\\paragraph\{([^}]*)\}", r"\\subsection*{\1}", preface)
    pre_md = tidy(cv.conv(preface)).strip()
    lines = ["---",
             'title: "%s"' % SERIES,
             'subtitle: "Lecture notes for PH.50003 Graduate Quantum Mechanics I, KAIST, Spring 2026"',
             'description: "Graduate quantum mechanics following Sakurai: the formalism of kets and '
             'observables, quantum dynamics and the path integral, the theory of angular momentum, '
             'symmetry in quantum mechanics, and approximation methods up to Berry\'s phase and '
             'Fermi\'s golden rule."',
             "date: 2026-12-11",
             "categories: [%s, Lecture Notes]" % CATEGORY,
             "toc: false",
             "---", "",
             "<!-- Generated by tools/convert_qm1.py; edit the source and re-run. -->", "",
             "## About the course", "", pre_md, "",
             "On this site each chapter of the notes is one page. A grey line with the lecture number "
             "marks where each of the %d lectures began, followed by that day's keywords. "
             "Theorems, remarks and questions are numbered as in the PDF of the notes, and proofs "
             "are folded: click a proof to open it." % len(lectures), "",
             "## Contents", ""]
    for ch in chapters:
        lines.append("- [%s](%s/index.qmd)" % (ch.nav_label, ch.slug))
        for (lvl, n, t, a) in ch.sections:
            if lvl == 2:
                lines.append("    - [%s. %s](%s/index.qmd#%s)" % (n, t, ch.slug, a))
    lines += ["", "## Related", "",
              "- [Graduate Quantum Mechanics II](../quantum-mechanics-ii/index.qmd), "
              "the second half of the course sequence.", ""]
    (OUT / "index.qmd").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
