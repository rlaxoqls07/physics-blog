#!/usr/bin/env python3
"""Convert the merged Thermal and Statistical Physics lecture notes to Quarto posts.

    python3 tools/convert_thermal_statistical.py "<path to Lecture note(merged)>" [PARTS]

PARTS is a comma-separated list of the parts to publish: I (thermodynamics),
II (statistical physics), A (appendices). Default: I,II,A. References to a chapter
that is not published are printed as plain text, without a link.

Reads Thermal_Statistical_master.tex for the order of the lecture files, splits
the text at every \\chapter, and writes one post per chapter to

    posts/thermal-statistical/<slug>/index.qmd
    posts/thermal-statistical/<slug>/tikz/*.tex      (bare TikZ, for tools/tikz2svg.sh)

together with the series index (posts/thermal-statistical/index.qmd) and the
notation page. The math is copied verbatim apart from the mechanical changes
MathJax needs (labels removed, align -> aligned, \\cal{X} -> \\mathcal{X}, ...).
Run tools/tikz2svg.sh afterwards to render the figures. Re-running overwrites
the generated files, so make edits in the LaTeX source, not in the .qmd files.
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "posts" / "thermal-statistical"
SERIES = "Thermal and Statistical Physics"

WARN = []
PUBLISH = {"I", "II", "A"}


def warn(msg):
    WARN.append(msg)


# --------------------------------------------------------------------------- utils

def strip_comments(s):
    out = []
    for line in s.split("\n"):
        m = re.search(r"(?<!\\)%", line)
        if m:
            line = line[: m.start()]
            if not line.strip():
                # A line that is only a comment does not end a paragraph.
                out.append(None)
                continue
        out.append(line)
    return "\n".join(l for l in out if l is not None)


def slugify(s, maxlen=60):
    s = s.lower()
    s = re.sub(r"\\[a-z]+", " ", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:maxlen].rstrip("-")


def match_brace(s, i, open_="{", close="}"):
    """s[i] == open_; return index of the matching close."""
    depth = 0
    j = i
    while j < len(s):
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == open_:
            depth += 1
        elif c == close:
            depth -= 1
            if depth == 0:
                return j
        j += 1
    raise ValueError("unbalanced %s at %d: %r" % (open_, i, s[i : i + 80]))


def skip_ws(s, i, newlines=True):
    while i < len(s) and s[i] in " \t" + ("\n" if newlines else ""):
        i += 1
    return i


def read_opt(s, i):
    j = skip_ws(s, i, newlines=False)
    if j < len(s) and s[j] == "[":
        k = match_brace(s, j, "[", "]")
        return s[j + 1 : k], k + 1
    return None, i


def read_arg(s, i):
    j = skip_ws(s, i)
    if j < len(s) and s[j] == "{":
        k = match_brace(s, j)
        return s[j + 1 : k], k + 1
    # single-token argument
    if j < len(s) and s[j] == "\\":
        m = re.match(r"\\[A-Za-z]+|\\.", s[j:])
        return m.group(0), j + len(m.group(0))
    return s[j], j + 1


def find_env_end(s, i, name):
    """i is just past \\begin{name}...; return (body_end, after_end)."""
    pat = re.compile(r"\\(begin|end)\{" + re.escape(name) + r"\}")
    depth = 1
    for m in pat.finditer(s, i):
        depth += 1 if m.group(1) == "begin" else -1
        if depth == 0:
            return m.start(), m.end()
    raise ValueError("no \\end{%s}" % name)


def roman(n):
    vals = [(10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    r = ""
    for v, c in vals:
        while n >= v:
            r += c
            n -= v
    return r


ACCENTS = {
    ("'", "e"): "é", ("'", "a"): "á", ("'", "o"): "ó", ("`", "e"): "è",
    ('"', "o"): "ö", ('"', "u"): "ü", ('"', "a"): "ä", ('"', "O"): "Ö",
}

COLOR_CLASS = {
    "red": "red", "myred": "red", "mygreen": "green", "green": "green",
    "blue": "blue", "myblue": "blue", "mypink": "pink",
}
MATH_COLOR = {"myred": "red", "myblue": "blue", "mygreen": "[RGB]{3,160,0}",
              "mypink": "[RGB]{216,17,126}"}

MATH_ENVS = {"equation", "equation*", "align", "align*", "gather", "gather*",
             "multline", "multline*", "displaymath"}

DROP_CMDS = {"centering", "newpage", "clearpage", "small", "large", "Large", "LARGE",
             "huge", "Huge", "normalsize", "noindent", "hfill", "medskip", "bigskip",
             "smallskip", "par", "phantomsection", "footnotesize", "bfseries",
             "itshape", "raggedright", "vfill", "indent", "protect", "linebreak"}
DROP_WITH_ARG = {"vspace", "vspace*", "hspace", "hspace*", "pagenumbering", "thispagestyle"}
DROP_WITH_ARGS = {"addcontentsline": 3, "markboth": 2}


# --------------------------------------------------------------------------- labels

class Labels:
    """Global label table, filled while converting (pass 1) and used in pass 2."""

    def __init__(self):
        self.table = {}

    def add(self, label, **info):
        self.table[label] = info


def eq_id(label):
    return "eq-" + slugify(label.replace("eq:", ""), 50)


def fig_id(label):
    return "fig-" + slugify(re.sub(r"^fig:", "", label), 50)


def tbl_id(label):
    return "tbl-" + slugify(re.sub(r"^tab?:", "", label), 50)


def sec_id(label):
    return "sec-" + slugify(re.sub(r"^(sec|subsec):", "", label), 50)


# --------------------------------------------------------------------------- converter

class Chapter:
    def __init__(self, part, num, title, label, body, extra_labels=()):
        self.part = part              # "I", "II", "A" (appendix)
        self.num = num                # 1, 2, ... or "A", "B", ...
        self.title = title
        self.label = label
        self.body = body
        prefix = {"I": "tp", "II": "sp", "A": "app"}[part]
        self.slug = "%s-%s-%s" % (prefix, str(num).lower(), slugify(title, 40))
        self.sections = []            # (level, number, title_md, anchor)

    @property
    def heading_number(self):
        return str(self.num)

    @property
    def kind(self):
        return "appendix" if self.part == "A" else "chapter"

    @property
    def subtitle(self):
        if self.part == "A":
            return "%s · Appendix %s" % (SERIES, self.num)
        return "%s · Part %s, Chapter %s" % (SERIES, self.part, self.num)


class Converter:
    def __init__(self, chapter, labels, final):
        self.ch = chapter
        self.labels = labels
        self.final = final
        self.sec = 0
        self.subsec = 0
        self.eq_n = 0
        self.fig_n = 0
        self.tbl_n = 0
        self.fig_files = {}          # name -> tikz source
        self.used_ids = set()
        self.pending_label_target = None

    # ---------------------------------------------------------------- refs
    def register(self, label, kind, anchor, number=None, title=None):
        if self.final:
            return
        self.labels.add(label, kind=kind, slug=self.ch.slug, anchor=anchor,
                        number=number, title=title, chapter=self.ch)

    def unique(self, ident):
        base = ident
        k = 2
        while ident in self.used_ids:
            ident = "%s-%d" % (base, k)
            k += 1
        self.used_ids.add(ident)
        return ident

    def ref_one(self, label, plain=False):
        info = self.labels.table.get(label)
        if info is None:
            if self.final:
                warn("%s: unresolved reference %r" % (self.ch.slug, label))
            return "??"
        same = info["slug"] == self.ch.slug
        ch = info["chapter"]
        if ch is not None and ch.part not in PUBLISH:
            plain = True
        url = ("" if same else "../%s/index.qmd" % info["slug"]) + (
            "#" + info["anchor"] if info["anchor"] else "")
        k = info["kind"]
        if k in ("eq", "fig", "tbl"):
            name = {"eq": "Eq.", "fig": "Figure", "tbl": "Table"}[k]
            if same:
                if plain:
                    return "%s (%s)" % (name, info["number"]) if k == "eq" else "%s %s" % (name, info["number"])
                return "@" + info["anchor"]
            num = "(%s)" % info["number"] if k == "eq" else str(info["number"])
            text = "%s %s of %s %s" % (name, num, ch.kind, ch.heading_number)
        elif k == "sec":
            text = "section %s.%s" % (ch.heading_number, info["number"])
        elif k == "subsec":
            text = "section %s.%s%s" % (ch.heading_number, info["number"][0], info["number"][1])
        elif k == "part":
            text = "Part %s" % info["number"]
            url = "../index.qmd" if self.ch.slug != "__index__" else ""
        elif k == "chap":
            text = "%s %s" % (ch.kind, ch.heading_number)
            url = "" if same else "../%s/index.qmd" % info["slug"]
        else:
            text = "??"
        if plain:
            return text
        if not url:
            return text
        return "[%s](%s)" % (text, url)

    def ref(self, labels, plain=False, cap=False):
        items = [l.strip() for l in labels.split(",") if l.strip()]
        parts = [self.ref_one(l, plain) for l in items]
        if len(parts) == 1:
            s = parts[0]
        elif len(parts) == 2:
            s = parts[0] + " and " + parts[1]
        else:
            s = ", ".join(parts[:-1]) + ", and " + parts[-1]
        if cap and s and s[0].islower():
            s = s[0].upper() + s[1:]
        elif cap and s.startswith("[") and s[1].islower():
            s = "[" + s[1].upper() + s[2:]
        return s

    def partref(self, part_label, label, plain=False):
        part = {"part:TP": "I", "part:SP": "II"}.get(part_label, "?")
        return self.ref(label, plain) + " of Part " + part

    # ---------------------------------------------------------------- math
    def fix_math(self, m, display):
        labels = []
        while True:
            k = m.find("\\label{")
            if k < 0:
                break
            e = match_brace(m, k + 6)
            labels.append(m[k + 7 : e])
            m = m[:k] + m[e + 1 :]
        m = re.sub(r"\\(nonumber|notag)\b", "", m)
        # \text{\text{...$x$...}} breaks MathJax; one \text is enough
        m = re.sub(r"\\text\{\\text\{((?:[^{}]|\{[^{}]*\})*)\}\}", r"\\text{\1}", m)
        m = re.sub(r"\\cal\s*\{", r"\\mathcal{", m)
        m = re.sub(r"\\frak\s*\{", r"\\mathfrak{", m)
        for c, r in MATH_COLOR.items():
            if r.startswith("["):
                m = m.replace("\\textcolor{%s}" % c, "\\textcolor%s" % r)
                m = m.replace("\\color{%s}" % c, "\\color%s" % r)
            else:
                m = m.replace("{%s}" % c, "{%s}" % r)

        def mref(match):
            cmd, arg = match.group(1), match.group(2)
            return self.ref(arg, plain=True, cap=(cmd == "Cref"))
        m = re.sub(r"\\(cref|Cref|eqref|ref)\{([^}]*)\}", lambda x: "\\text{%s}" % mref(x)
                   if not self._inside_text(m, x.start()) else mref(x), m)
        m = re.sub(r"\\partref\{([^}]*)\}\{([^}]*)\}",
                   lambda x: "\\text{%s}" % self.partref(x.group(1), x.group(2), plain=True), m)
        if display:
            lines = [l.rstrip() for l in m.strip("\n").split("\n")]
            lines = [l for l in lines if l.strip()]
            # common indentation
            ind = min((len(l) - len(l.lstrip()) for l in lines), default=0)
            m = "\n".join(l[ind:] for l in lines).replace("\t", "  ")
        else:
            m = " ".join(m.split())
        return m, labels

    @staticmethod
    def _inside_text(m, pos):
        # crude: is pos inside a \text{...} group?
        for t in re.finditer(r"\\text\s*\{", m):
            if t.start() < pos:
                try:
                    end = match_brace(m, t.end() - 1)
                except ValueError:
                    continue
                if pos < end:
                    return True
        return False

    def display_math(self, content, env=None):
        mp = re.match(r"\s*\\begin\{minipage\}(?:\[[^\]]*\])?\{[^}]*\}(.*)\\end\{minipage\}\s*$", content, re.S)
        if mp:
            # a displayed sentence (\[ \begin{minipage} text \end{minipage} \]): show it as centred text
            return "\n\n::: {.display-text}\n%s\n:::\n\n" % self.inline(mp.group(1))
        if "\\begin{tikzcd}" in content:
            return self.tikz_figure(content.strip(), caption=None, label=None)
        # A \footnote inside a display cannot stay in the math: move it after the display.
        notes = []
        while "\\footnote{" in content:
            k = content.index("\\footnote{")
            e = match_brace(content, k + 9)
            notes.append(content[k + 10 : e])
            content = content[:k] + content[e + 1 :]
        notes_md = "".join("^[%s]" % re.sub(r"\n\s*\n", " ", self.conv(n).strip()) for n in notes)
        m, labels = self.fix_math(content, True)
        if env and env.startswith("align"):
            m = "\\begin{aligned}\n" + m + "\n\\end{aligned}"
        elif env and env.startswith("gather"):
            m = "\\begin{gathered}\n" + m + "\n\\end{gathered}"
        elif env and env.startswith("multline"):
            m = "\\begin{multline}\n" + m + "\n\\end{multline}"
        attr = ""
        if labels and not (env and env.endswith("*")):
            if len(labels) > 1:
                warn("%s: several labels in one display (%s); kept the first" % (self.ch.slug, labels))
                for extra in labels[1:]:
                    # point the extra labels at the same equation
                    pass
            ident = self.unique(eq_id(labels[0]))
            self.eq_n += 1
            for l in labels:
                self.register(l, "eq", ident, self.eq_n)
            attr = " {#%s}" % ident
        return "\n$$\n%s\n$$%s%s\n" % (m, attr, notes_md)

    # ---------------------------------------------------------------- figures
    def tikz_name(self, label):
        if label:
            return slugify(re.sub(r"^fig:", "", label), 50)
        self.fig_n_anon = getattr(self, "fig_n_anon", 0) + 1
        return "figure-%d" % self.fig_n_anon

    def write_tikz(self, name, src):
        name = name or "figure"
        base = name
        k = 2
        while name in self.fig_files:
            name = "%s-%d" % (base, k)
            k += 1
        self.fig_files[name] = src.strip() + "\n"
        return "figures/%s.svg" % name

    def split_pictures(self, body):
        """Return the list of top-level tikzpicture/tikzcd blocks in body, with
        any \\newcommand/\\def preceding them prepended."""
        pics = []
        pre = ""
        i = 0
        pat = re.compile(r"\\begin\{(tikzpicture|tikzcd)\}")
        while True:
            m = pat.search(body, i)
            if not m:
                break
            between = body[i : m.start()]
            defs = re.findall(r"\\(?:newcommand|renewcommand|def|pgfmathsetmacro|tikzset)[^\n]*", between)
            pre += "\n".join(defs) + ("\n" if defs else "")
            end, after = find_env_end(body, m.end(), m.group(1))
            pics.append(pre + body[m.start() : after])
            i = after
        return pics

    def tikz_figure(self, body, caption, label, width=None):
        pics = self.split_pictures(body)
        if not pics:
            warn("%s: figure without tikzpicture: %r" % (self.ch.slug, body[:80]))
            return ""
        cap = self.inline(caption) if caption else ""
        ident = None
        if label:
            ident = self.unique(fig_id(label))
            self.fig_n += 1
            self.register(label, "fig", ident, self.fig_n)
        name = self.tikz_name(label)
        if len(pics) == 1:
            path = self.write_tikz(name, pics[0])
            attrs = []
            if ident:
                attrs.append("#" + ident)
            if width:
                attrs.append('width="%s"' % width)
            a = "{%s}" % " ".join(attrs) if attrs else ""
            return "\n\n![%s](%s)%s\n\n" % (cap, path, a)
        imgs = []
        for k, p in enumerate(pics):
            path = self.write_tikz("%s-%d" % (name, k + 1), p)
            imgs.append("![](%s)" % path)
        head = "::: {%s layout-ncol=%d}" % ("#" + ident if ident else "", len(pics))
        return "\n\n%s\n%s\n\n%s\n:::\n\n" % (head, "\n\n".join(imgs), cap)

    def figure_env(self, body):
        caption, label = self.extract_caption(body)
        subs = list(re.finditer(r"\\begin\{subfigure\}", body))
        if not subs:
            inner = self.remove_caption(body)
            return self.tikz_figure(inner, caption, label)
        # figure with subfigures
        ident = self.unique(fig_id(label)) if label else None
        if label:
            self.fig_n += 1
            self.register(label, "fig", ident, self.fig_n)
        items, widths = [], []
        i = 0
        letters = "abcdefgh"
        for k, m in enumerate(re.finditer(r"\\begin\{subfigure\}", body)):
            if m.start() < i:
                continue
            j = m.end()
            _, j = read_opt(body, j)
            w, j = read_arg(body, j)
            end, after = find_env_end(body, j, "subfigure")
            sbody = body[j:end]
            i = after
            scap, slab = self.extract_caption(sbody)
            sid = self.unique(fig_id(slab)) if slab else None
            if slab:
                self.register(slab, "fig", sid, "%s(%s)" % (self.fig_n, letters[len(items)]))
            pics = self.split_pictures(self.remove_caption(sbody))
            name = self.tikz_name(slab) if slab else "%s-%s" % (self.tikz_name(label), letters[len(items)])
            path = self.write_tikz(name, pics[0])
            items.append("![%s](%s)%s" % (self.inline(scap or ""), path, "{#%s}" % sid if sid else ""))
            wm = re.match(r"([\d.]*)\\(text|line)width", w.strip())
            widths.append(float(wm.group(1) or 1) if wm else 0.45)
        # group into rows
        rows, row, acc = [], [], 0.0
        for w in widths:
            if row and acc + w > 1.0:
                rows.append(row)
                row, acc = [], 0.0
            row.append(w)
            acc += w
        rows.append(row)
        layout = "[" + ",".join("[" + ",".join("1" for _ in r) + "]" for r in rows) + "]"
        head = '::: {%s layout="%s"}' % ("#" + ident if ident else "", layout)
        return "\n\n%s\n%s\n\n%s\n:::\n\n" % (head, "\n\n".join(items), self.inline(caption or ""))

    def extract_caption(self, body):
        caption = label = None
        # top-level caption and label (outside subfigures)
        stripped = re.sub(r"\\begin\{subfigure\}.*?\\end\{subfigure\}", "", body, flags=re.S)
        m = re.search(r"\\caption", stripped)
        if m:
            _, j = read_opt(stripped, m.end())
            caption, _ = read_arg(stripped, j)
        lm = re.findall(r"\\label\{([^}]*)\}", self._outside_pictures(stripped))
        if lm:
            label = lm[-1]
        return caption, label

    @staticmethod
    def _outside_pictures(s):
        return re.sub(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}", "", s, flags=re.S)

    def remove_caption(self, body):
        out = body
        m = re.search(r"\\caption", out)
        while m:
            _, j = read_opt(out, m.end())
            _, j = read_arg(out, j)
            out = out[: m.start()] + out[j:]
            m = re.search(r"\\caption", out)
        return out

    # ---------------------------------------------------------------- tables
    def tabular(self, spec, body):
        body = re.sub(r"\\(hline|toprule|midrule|bottomrule)", "", body)
        rows = [r for r in re.split(r"\\\\", body)]
        # drop empty and spacer rows such as "$ $ \\\\"
        rows = [r for r in rows if re.sub(r"[\s$&]", "", r)]
        cells = [[self.inline(c).replace("|", "\\|") for c in self.split_amp(r)] for r in rows]
        ncol = max(len(r) for r in cells)
        cells = [r + [""] * (ncol - len(r)) for r in cells]
        aligns = [c for c in spec if c in "lcrp"]
        sep = []
        for k in range(ncol):
            a = aligns[k] if k < len(aligns) else "l"
            sep.append({"l": ":--", "c": ":-:", "r": "--:", "p": ":--"}[a])
        lines = ["| " + " | ".join(cells[0]) + " |", "|" + "|".join(sep) + "|"]
        for r in cells[1:]:
            lines.append("| " + " | ".join(r) + " |")
        return "\n\n" + "\n".join(lines) + "\n\n"

    @staticmethod
    def split_amp(row):
        out, depth, cur, i = [], 0, "", 0
        while i < len(row):
            c = row[i]
            if c == "\\" and i + 1 < len(row):
                cur += row[i : i + 2]
                i += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            if c == "&" and depth == 0:
                out.append(cur)
                cur = ""
            else:
                cur += c
            i += 1
        out.append(cur)
        return out

    # ---------------------------------------------------------------- text
    def inline(self, s):
        md = self.conv(s)
        return " ".join(md.split())

    @staticmethod
    def esc(t):
        t = t.replace("\\", "\\\\")
        t = re.sub(r"([*_`<>@\[\]#|])", r"\\\1", t)
        return t

    def text_chunk(self, t):
        t = t.replace("``", "“").replace("''", "”").replace("`", "‘")
        t = t.replace("~", "\u00a0")
        t = self.esc(t)
        # paragraph breaks
        t = re.sub(r"[ \t]*\n[ \t]*\n\s*", "\x00", t)
        t = re.sub(r"\s+", " ", t)
        return t.replace("\x00", "\n\n")

    def conv(self, s):
        out = []
        i = 0
        n = len(s)
        buf = ""

        def flush():
            nonlocal buf
            if buf:
                out.append(self.text_chunk(buf))
                buf = ""

        while i < n:
            c = s[i]
            if c == "$":
                flush()
                if s.startswith("$$", i):
                    j = s.index("$$", i + 2)
                    out.append(self.display_math(s[i + 2 : j]))
                    i = j + 2
                else:
                    j = i + 1
                    while True:
                        j = s.index("$", j)
                        if s[j - 1] != "\\":
                            break
                        j += 1
                    m, labels = self.fix_math(s[i + 1 : j], False)
                    if m.strip():          # "$ $" (a spacer) renders as nothing
                        out.append("$%s$" % m)
                    i = j + 1
                continue
            if c == "{":
                k = match_brace(s, i)
                buf_inner = s[i + 1 : k]
                flush()
                out.append(self.conv(buf_inner))
                i = k + 1
                continue
            if c == "}":
                i += 1
                continue
            if c != "\\":
                buf += c
                i += 1
                continue
            # backslash
            if s.startswith("\\[", i):
                flush()
                j = s.index("\\]", i)
                out.append(self.display_math(s[i + 2 : j]))
                i = j + 2
                continue
            if s.startswith("\\(", i):
                flush()
                j = s.index("\\)", i)
                m, _ = self.fix_math(s[i + 2 : j], False)
                out.append("$%s$" % m)
                i = j + 2
                continue
            if s.startswith("\\\\", i):
                flush()
                _, i = read_opt(s, i + 2)
                out.append(" ")
                continue
            m = re.match(r"\\([A-Za-z]+\*?)", s[i:])
            if not m:
                sym = s[i + 1 : i + 2]
                if sym in "'`\"" and i + 2 < n:
                    arg, j = read_arg(s, i + 2)
                    buf += ACCENTS.get((sym, arg), arg)
                    i = j
                    continue
                buf += {"%": "%", "&": "&", "$": "$", "_": "_", "#": "#", "{": "{", "}": "}",
                        ",": " ", " ": " ", ";": " ", "!": "", "-": "", "/": ""}.get(sym, sym)
                i += 2
                continue
            name = m.group(1)
            j = i + len(m.group(0))
            flush()
            r, j = self.command(name, s, j)
            if r is not None:
                out.append(r)
            i = j
        flush()
        return "".join(out)

    def heading(self, level, title_src, s, j):
        label = None
        lm = re.match(r"\s*\\label\{([^}]*)\}", s[j:])
        if lm:
            label = lm.group(1)
            j += lm.end()
        cls = ""
        gm = re.match(r"\s*\\textcolor\{(mygreen|green)\}\{(.*)\}\s*$", title_src, re.S)
        if gm:
            title_src = gm.group(2)
            cls = " .advanced"
        title = self.inline(title_src)
        anchor = None
        if level == 2:
            self.sec += 1
            self.subsec = 0
            number = roman(self.sec)
            text = "%s. %s" % (number, title)
            anchor = self.unique(sec_id(label) if label else "sec-" + slugify(title_src, 40))
            if label:
                self.register(label, "sec", anchor, number)
            self.ch.sections.append((2, number, title, anchor)) if not self.final else None
        elif level == 3:
            self.subsec += 1
            letter = chr(ord("A") + self.subsec - 1)
            number = (roman(self.sec), letter)
            text = "%s. %s" % (letter, title)
            anchor = self.unique(sec_id(label) if label else "sec-" + slugify(title_src, 40))
            if label:
                self.register(label, "subsec", anchor, number)
        else:
            text = title
            if label:
                anchor = self.unique("sec-" + slugify(label, 40))
                self.register(label, "sec", anchor, None)
        attrs = []
        if anchor:
            attrs.append("#" + anchor)
        attr = " {%s%s}" % (" ".join(attrs), cls) if (attrs or cls) else ""
        return "\n\n%s %s%s\n\n" % ("#" * level, text, attr), j

    def command(self, name, s, j):
        base = name.rstrip("*")
        if base in ("section", "subsection", "subsubsection", "paragraph", "optparagraph"):
            _, j = read_opt(s, j)
            title, j = read_arg(s, j)
            level = {"section": 2, "subsection": 3, "subsubsection": 4, "paragraph": 4,
                     "optparagraph": 4}[base]
            if base == "optparagraph":
                title = "\\textcolor{mygreen}{%s}" % title
            if name.endswith("*"):
                return "\n\n%s %s\n\n" % ("#" * level, self.inline(title)), j
            return self.heading(level, title, s, j)
        if name in ("textbf",):
            a, j = read_arg(s, j)
            return "**%s**" % self.inline(a), j
        if name in ("emph", "textit", "textsl"):
            a, j = read_arg(s, j)
            return "*%s*" % self.inline(a), j
        if name == "texttt":
            a, j = read_arg(s, j)
            return "`%s`" % a, j
        if name == "underline":
            a, j = read_arg(s, j)
            return "[%s]{.underline}" % self.inline(a), j
        if name in ("text", "mbox", "textrm", "textnormal", "textup"):
            a, j = read_arg(s, j)
            return self.conv(a), j
        if name == "textcolor":
            col, j = read_arg(s, j)
            a, j = read_arg(s, j)
            cls = COLOR_CLASS.get(col)
            if not cls:
                warn("%s: unknown color %s" % (self.ch.slug, col))
                return self.conv(a), j
            return "[%s]{.c-%s}" % (self.inline(a), cls), j
        if name == "footnote":
            a, j = read_arg(s, j)
            body = self.conv(a).strip()
            body = re.sub(r"\n\s*\n", " ", body)
            return "^[%s]" % body, j
        if name in ("cref", "Cref", "ref", "eqref", "autoref"):
            a, j = read_arg(s, j)
            return self.ref(a, cap=(name == "Cref")), j
        if name == "partref":
            a, j = read_arg(s, j)
            b, j = read_arg(s, j)
            return self.partref(a, b), j
        if name == "label":
            a, j = read_arg(s, j)
            anchor = self.unique("sec-" + slugify(a, 40))
            self.register(a, "sec", anchor, None)
            return "[]{#%s}" % anchor, j
        if name == "keywords":
            a, j = read_arg(s, j)
            return "\n\n::: {.keywords}\n*Keywords:* %s\n:::\n\n" % self.inline(a), j
        if name == "cite":
            a, j = read_arg(s, j)
            return "[%s]" % a, j
        if name == "chapter":
            _, j = read_opt(s, j)
            _, j = read_arg(s, j)
            return "", j
        if name == "begin":
            env, j = read_arg(s, j)
            end, after = find_env_end(s, j, env)
            return self.environment(env, s[j:end]), after
        if name == "item":
            warn("%s: stray \\item" % self.ch.slug)
            return "", j
        if name in DROP_CMDS:
            return "", j
        if name in DROP_WITH_ARG:
            _, j = read_arg(s, j)
            return "", j
        if name in DROP_WITH_ARGS:
            for _ in range(DROP_WITH_ARGS[name]):
                _, j = read_arg(s, j)
            return "", j
        if name in ("renewcommand", "newcommand", "setlength"):
            _, j = read_arg(s, j)
            _, j = read_arg(s, j)
            return "", j
        if name in ("ldots", "dots"):
            return "…", j
        if name == "LaTeX":
            return "LaTeX", j
        if name in ("ie",):
            return "i.e.", j
        warn("%s: unknown text command \\%s" % (self.ch.slug, name))
        return "", j

    def items(self, body):
        parts = []
        depth = 0
        idx = []
        for m in re.finditer(r"\\(begin|end)\{[^}]*\}|\\item\b", body):
            t = m.group(0)
            if t.startswith("\\begin"):
                depth += 1
            elif t.startswith("\\end"):
                depth -= 1
            elif depth == 0:
                idx.append(m)
        for k, m in enumerate(idx):
            end = idx[k + 1].start() if k + 1 < len(idx) else len(body)
            content = body[m.end() : end]
            label, j = read_opt(content, 0)
            parts.append((label, content[j:]))
        return parts

    def list_env(self, env, body):
        out = []
        for k, (label, content) in enumerate(self.items(body)):
            md = self.conv(content).strip("\n ")
            md = re.sub(r"\n{3,}", "\n\n", md)
            if env == "enumerate":
                marker = "%d. " % (k + 1)
            else:
                marker = "- "
            if env == "description" and label:
                md = "**%s** %s" % (self.inline(label), md)
            elif label is not None and env != "description":
                marker = "- "
                md = "%s %s" % (self.inline(label), md)
            pad = " " * len(marker)
            lines = md.split("\n")
            res = [marker + lines[0]] + [(pad + l) if l.strip() else "" for l in lines[1:]]
            out.append("\n".join(res))
        return "\n\n" + "\n".join(o + "\n" for o in out) + "\n"

    def environment(self, env, body):
        if env in ("itemize", "enumerate", "description"):
            return self.list_env(env, body)
        if env in MATH_ENVS:
            return self.display_math(body, env)
        if env == "figure":
            _, k = read_opt(body, 0)
            return self.figure_env(body[k:])
        if env == "table":
            _, k = read_opt(body, 0)
            body = body[k:]
            caption, label = self.extract_caption(body)
            inner = self.conv(self.remove_caption(re.sub(r"\\label\{[^}]*\}", "", body)))
            if caption:
                ident = None
                if label:
                    ident = self.unique(tbl_id(label))
                    self.tbl_n += 1
                    self.register(label, "tbl", ident, self.tbl_n)
                inner = inner.rstrip() + "\n\n: %s%s\n\n" % (self.inline(caption),
                                                            " {#%s}" % ident if ident else "")
            return inner
        if env == "tabular":
            spec, j = read_arg(body, 0)
            return self.tabular(spec, body[j:])
        if env in ("center", "minipage", "flushleft", "flushright"):
            if env == "minipage":
                _, k = read_opt(body, 0)
                _, k = read_arg(body, k)
                body = body[k:]
            return self.conv(body)
        if env in ("tikzpicture", "tikzcd"):
            return self.tikz_figure("\\begin{%s}%s\\end{%s}" % (env, body, env), None, None)
        if env == "quote":
            md = self.conv(body).strip()
            return "\n\n" + "\n".join("> " + l for l in md.split("\n")) + "\n\n"
        warn("%s: unknown environment %s" % (self.ch.slug, env))
        return self.conv(body)


# --------------------------------------------------------------------------- driver

LIST_LINE = re.compile(r"^(\s*)([-*]|\d+\.) ")


def tidy(md):
    md = re.sub(r"[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md)
    # Keep lists tight: drop the blank line before a list item when the
    # previous line already belongs to a list.
    lines = md.split("\n")
    out = []
    in_list = False
    for k, line in enumerate(lines):
        if LIST_LINE.match(line):
            if out and out[-1] == "" and in_list:
                out.pop()
            in_list = True
        elif line.strip() and not line.startswith(" "):
            in_list = False
        out.append(line)
    md = "\n".join(out)
    # a line that starts with spaces but is not inside a list must not become code
    return md.strip() + "\n"


# Fixes for problems in the LaTeX source, applied before conversion. Each one
# should also be made in the .tex file, after which it can be removed here.
SOURCE_PATCHES = [
    # SP_les_13 cites eq:quantum Liouville-von Neumann equation, but the
    # equation in SP_les_02 that it means carries no \label.
    ("SP_les_02",
     "giving the quantum Liouville-von Neumann equation\n\t\t\\begin{equation}\n",
     "giving the quantum Liouville-von Neumann equation\n\t\t\\begin{equation}\\label{eq:quantum Liouville-von Neumann equation}\n"),
]


# Lecture files that exist but are not (yet) \input by the master file, and the
# file after which each group is placed. Remove an entry once the master
# file includes it.
EXTRA_INPUTS = {
    # Degenerate Bose gas, white dwarfs, blackbody radiation, lattice vibrations: they continue
    # chapter 6 (Ideal Quantum Gas) of Part II.
    "SP_les_19": ["SP_les_20", "SP_les_21", "SP_les_22", "SP_les_23"],
}


def load_chapters(src):
    master = (src / "Thermal_Statistical_master.tex").read_text()
    master = strip_comments(master)
    doc = master[master.index("\\begin{document}") :]
    seq = []   # (part, filename)
    part = None
    for m in re.finditer(r"\\part\*?\{([^}]*)\}|\\input\{([^}]*)\}", doc):
        if m.group(1):
            part = {"Thermodynamics": "I", "Statistical Physics": "II", "Appendices": "A"}[m.group(1)]
        elif part:
            seq.append((part, m.group(2)))
            for extra in EXTRA_INPUTS.get(m.group(2), []):
                if extra not in doc:
                    seq.append((part, extra))
    chapters = []
    counters = {"I": 0, "II": 0, "A": 0}
    for part, fn in seq:
        raw = (src / (fn + ".tex")).read_text()
        for f, old, new in SOURCE_PATCHES:
            if f == fn:
                if old not in raw:
                    warn("source patch for %s no longer applies" % fn)
                raw = raw.replace(old, new)
        text = strip_comments(raw)
        pieces = re.split(r"(\\chapter\{)", text)
        # pieces: [before, '\chapter{', rest, '\chapter{', rest...]
        if pieces[0].strip():
            if not chapters or chapters[-1].part != part:
                raise SystemExit("text before first chapter in %s" % fn)
            chapters[-1].body += "\n\n" + pieces[0]
        for k in range(1, len(pieces), 2):
            rest = pieces[k + 1]
            end = match_brace("{" + rest, 0) - 1
            title = rest[:end]
            rest = rest[end + 1 :]
            lm = re.match(r"\s*\\label\{([^}]*)\}", rest)
            label = None
            if lm:
                label = lm.group(1)
                rest = rest[lm.end() :]
            counters[part] += 1
            num = counters[part] if part != "A" else chr(ord("A") + counters[part] - 1)
            chapters.append(Chapter(part, num, title, label, rest))
    return chapters


def front_matter(ch, description):
    def q(s):
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    title = ch.title
    return "\n".join([
        "---",
        "title: %s" % q(title),
        "subtitle: %s" % q(ch.subtitle),
        "description: %s" % q(description),
        "categories: [Thermal and Statistical Physics, Lecture Notes]",
        "toc-depth: 2",
        "---", "", ""])


def nav_footer(chapters, k):
    prev_ = chapters[k - 1] if k > 0 else None
    next_ = chapters[k + 1] if k + 1 < len(chapters) else None

    def label(c):
        if c.part == "A":
            return "Appendix %s. %s" % (c.num, c.title)
        return "Part %s, Chapter %s. %s" % (c.part, c.num, c.title)
    cells = []
    cells.append("[← %s](../%s/index.qmd)" % (label(prev_), prev_.slug) if prev_ else "")
    cells.append("[Contents](../index.qmd)")
    cells.append("[%s →](../%s/index.qmd)" % (label(next_), next_.slug) if next_ else "")
    return "\n\n::: {.series-nav}\n%s\n:::\n" % "\n\n".join(c for c in cells if c)


def describe(ch):
    secs = [t for (lvl, n, t, a) in ch.sections if lvl == 2]
    plain = [re.sub(r"[\\*$]", "", t) for t in secs]
    if not plain:
        return "%s, %s." % (SERIES, ch.title)
    if len(plain) == 1:
        return plain[0] + "."
    return ", ".join(plain[:-1]) + ", and " + plain[-1] + "."


def main():
    if len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    src = Path(sys.argv[1])
    if len(sys.argv) == 3:
        PUBLISH.clear()
        PUBLISH.update(p.strip() for p in sys.argv[2].split(","))
    all_chapters = load_chapters(src)
    patch_warnings = list(WARN)
    labels = Labels()
    for ch in all_chapters:
        if ch.label:
            labels.add(ch.label, kind="chap", slug=ch.slug, anchor=None, number=ch.num,
                       title=ch.title, chapter=ch)
    labels.add("part:TP", kind="part", slug="__index__", anchor=None, number="I", title="", chapter=None)
    labels.add("part:SP", kind="part", slug="__index__", anchor=None, number="II", title="", chapter=None)
    chapters = [c for c in all_chapters if c.part in PUBLISH]
    # pass 1: collect labels
    for ch in all_chapters:
        Converter(ch, labels, final=False).conv(ch.body)
    # pass 2: write
    WARN.clear()
    WARN.extend(patch_warnings)
    for k, ch in enumerate(chapters):
        cv = Converter(ch, labels, final=True)
        md = tidy(cv.conv(ch.body))
        d = OUT / ch.slug
        (d / "tikz").mkdir(parents=True, exist_ok=True)
        for f in (d / "tikz").glob("*.tex"):
            if f.name != "_preamble.tex":
                f.unlink()
        (d / "tikz" / "_preamble.tex").write_text(
            "% Figures of this post use the thermal-physics TikZ styles.\n"
            "\\input{tikz-preamble-thermal.tex}\n")
        for name, tex in cv.fig_files.items():
            (d / "tikz" / (name + ".tex")).write_text(tex)
        (d / "index.qmd").write_text(
            "<!-- Generated by tools/convert_thermal_statistical.py from the LaTeX notes; edit the source and re-run. -->\n\n"
            .join([front_matter(ch, describe(ch)), ""]) + md + nav_footer(chapters, k))
    write_index(src, chapters, labels)
    for w in WARN:
        print("warning:", w)
    print("wrote %d chapters" % len(chapters))


def write_index(src, chapters, labels):
    master = strip_comments((src / "Thermal_Statistical_master.tex").read_text())

    def grab(title):
        m = re.search(r"\\chapter\*\{%s\}(.*?)(?=\\chapter\*|\\cleardoublepage)" % title, master, re.S)
        return m.group(1)
    dummy = Chapter("I", 0, "index", None, "")
    dummy.slug = "__index__"
    cv = Converter(dummy, labels, final=True)
    preface = grab("Preface")
    preface = re.sub(r"\\begin\{flushright\}.*?\\end\{flushright\}", "", preface, flags=re.S)
    preface = preface.replace("\\cite{Blundell}", "[@blundell]").replace("\\cite{Greiner}", "[@greiner]")
    # the cross-part example in the preface is prose, not a link
    preface_md = cv.conv(preface.replace("\\cite", "\\cite"))
    preface_md = preface_md.replace("\\[\\@blundell\\]", "[1]").replace("\\[\\@greiner\\]", "[2]")
    ack_md = cv.conv(grab("Acknowledgements"))

    lines = ["---",
             'title: "%s"' % SERIES,
             'subtitle: "Lecture notes for PH.30011 Thermal Physics and PH.30012 Statistical Physics, KAIST, 2026"',
             'description: "%s"' % ("Part I, Thermodynamics: probability, the laws of thermodynamics, thermodynamic potentials, phase transitions, and kinetic theory." if PUBLISH == {"I"} else "Probability, the laws of thermodynamics, potentials, phase transitions and kinetic theory (Part I); ensemble theory, the canonical and grand canonical ensembles, and quantum statistical mechanics (Part II)."),
             "date: 2026-12-05",
             "categories: [Thermal and Statistical Physics, Lecture Notes]",
             "toc: false",
             "---", "",
             "<!-- Generated by tools/convert_thermal_statistical.py; edit the source and re-run. -->", "",
             "## Preface", "", tidy(preface_md).strip(), "",
             "On this site, each chapter of the notes is one page, and the keywords box in a page marks where a lecture began. The symbols are collected in "
             "[Notation and Conventions](notation/index.qmd).", "",
             "## Contents", ""]
    groups = [("I", "Part I. Thermodynamics"), ("II", "Part II. Statistical Physics"), ("A", "Appendices")]
    for part, head in groups:
        lines += ["### %s" % head, ""]
        if part not in PUBLISH:
            lines += ["*Coming later.*", ""]
            continue
        for ch in [c for c in chapters if c.part == part]:
            num = "%s." % ch.num
            lines.append("%s [%s](%s/index.qmd)" % ("-" if part == "A" else "-", ("Appendix %s. " % ch.num if part == "A" else "Chapter %s. " % ch.num) + ch.title, ch.slug))
            for (lvl, n, t, a) in ch.sections:
                if lvl == 2:
                    lines.append("    - [%s. %s](%s/index.qmd#%s)" % (n, t, ch.slug, a))
        lines.append("")
    lines += ["## Acknowledgements", "", tidy(ack_md).strip(), "",
              "## References", "",
              "1. S. J. Blundell and K. M. Blundell, *Concepts in Thermal Physics*, 2nd ed. (Oxford University Press, Oxford, 2010).",
              "2. W. Greiner, L. Neise, and H. Stöcker, *Thermodynamics and Statistical Mechanics*, Classical Theoretical Physics (Springer-Verlag, New York, 1995).",
              ""]
    (OUT / "index.qmd").write_text("\n".join(lines))

    # notation page
    notation = strip_comments((src / "notation.tex").read_text())
    notation = re.sub(r"\\chapter\*\{[^}]*\}|\\addcontentsline\{[^}]*\}\{[^}]*\}\{[^}]*\}|\\markboth\{[^}]*\}\{[^}]*\}", "", notation)

    def longtable(m):
        body = m.group(1)
        _, j = read_arg(body, 0)
        rows = [r for r in re.split(r"\\\\", body[j:]) if r.strip()]
        out = ["| Symbol | Meaning |", "|:--|:--|"]
        for r in rows:
            cells = Converter.split_amp(r)
            out.append("| " + " | ".join(cv.inline(c).replace("|", "\\|") for c in cells) + " |")
        return "\n\n" + "\n".join(out) + "\n\n"
    notation = re.sub(r"\\begin\{longtable\}(.*?)\\end\{longtable\}", lambda m: "\x01%d\x01" % 0 if False else longtable(m), notation, flags=re.S)
    # longtable output is markdown already; protect it from the converter
    blocks = []

    def protect(m):
        blocks.append(m.group(0))
        return "\x02%d\x02" % (len(blocks) - 1)
    notation = re.sub(r"\n\n\| Symbol.*?\n\n", protect, notation, flags=re.S)
    md = cv.conv(notation)
    md = re.sub(r"\x02(\d+)\x02", lambda m: blocks[int(m.group(1))], md)
    d = OUT / "notation"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.qmd").write_text("\n".join([
        "---", 'title: "Notation and Conventions"',
        'subtitle: "%s"' % SERIES,
        'description: "Units, sign conventions, and the symbols used throughout the notes."',
        "categories: [Thermal and Statistical Physics]", "---", "",
        "<!-- Generated by tools/convert_thermal_statistical.py; edit the source and re-run. -->", "",
        tidy(md).strip(), "", "::: {.series-nav}", "[Contents](../index.qmd)", ":::", ""]))


if __name__ == "__main__":
    main()
