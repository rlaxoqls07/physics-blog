# physics-blog

Lecture notes and paper reviews in theoretical physics, built with [Quarto](https://quarto.org)
and published at <https://taebin-kim-phys.github.io/physics-blog/>.

Every push to `main` renders the site and publishes it to the `gh-pages` branch
(`.github/workflows/publish.yml`).

## Local preview

```sh
quarto preview          # live-reloading preview at http://localhost:4200
quarto render           # full build into _site/
```

## Writing a post

Create `posts/<slug>/index.qmd`:

```markdown
---
title: "GR Lecture 2: Manifolds"
date: 2026-09-03
categories: [General Relativity, Lecture Notes]
---
```

### LaTeX → Quarto cheat sheet

| LaTeX | Quarto |
|---|---|
| `\(…\)` | `$…$` |
| `\[…\]` | `$$…$$` (unnumbered) |
| `\begin{equation}…\label{eq:foo}\end{equation}` | `$$…$$ {#eq-foo}` |
| `\begin{align}…\end{align}` | `$$\begin{aligned}…\end{aligned}$$ {#eq-foo}` (one number for the block) |
| `\cref{eq:foo}` | `@eq-foo` (renders "Eq. 3") |
| `\begin{theorem}[Name]\label{thm:foo}…\end{theorem}` | `::: {#thm-foo}` / `## Name` / body / `:::` |
| `\begin{proof}…\end{proof}` | `::: {.proof}` / body / `:::` |
| `\emph{…}`, `\textit{…}` | `*…*` |

Numbered theorem-like environments use these label prefixes:
`thm` (Theorem), `lem` (Lemma), `cor` (Corollary), `prp` (Proposition), `cnj` (Conjecture),
`def` (Definition), `exm` (Example), `exr` (Exercise), `rem` (Remark), `sol` (Solution).
Unnumbered: `.proof`, `.remark`, `.solution`.

```markdown
::: {#thm-stokes}
## Stokes
Let $M$ be an oriented smooth $n$-manifold with boundary and $\omega\in\Omega^{n-1}_c(M)$. Then
$$
\int_M \dd\omega = \int_{\partial M}\iota^*\omega .
$$
:::

::: {.proof}
…
:::
```

### Collapsible proofs and derivations

`.proof` and `.derivation` blocks render as collapsed, click-to-expand panels
(`_filters/collapsible.lua`). Add `title="…"` to change the heading (Markdown, math and
`@`-references allowed) and `.open` to start expanded:

```markdown
::: {.derivation title="Derivation of @eq-lorentz-condition"}
…
:::
```

Hovering any cross-reference (`@eq-…`, `@thm-…`, `@fig-…`) shows a preview of its target.

### Interactive figures

Use [Observable JS](https://quarto.org/docs/interactive/ojs/) cells: they run in the reader's
browser, so the build needs nothing extra. `Inputs` (sliders etc.), `Plot` and `d3` are
available out of the box. See the Lorentz-boost diagram in
`posts/gr-01-special-relativity/index.qmd`:

````markdown
```{ojs}
//| echo: false
viewof v = Inputs.range([-0.9, 0.9], {value: 0.5, step: 0.01, label: "v"})
```

```{ojs}
//| echo: false
//| label: fig-boost-interactive
//| fig-cap: 'Caption with $math$ (single quotes, so backslashes are safe).'
Plot.plot({ /* … uses v … */ })
```
````

### Math macros

MathJax loads the `physics`, `mathtools` and `cancel` packages, so `\dd`, `\vb`, `\qty`, `\pdv`,
`\dv`, `\ev`, `\bra`, `\ket`, … work as in LaTeX. Site-wide macros (`\Ham`, `\Lag`, `\Mid`, …)
live in `_includes/mathjax-config.html`. Post-local macros can go in a hidden block at the top of a post:

```markdown
::: {.hidden}
$$
\newcommand{\Tr}{\operatorname{Tr}}
$$
:::
```

### TikZ figures

1. Put the bare `tikzpicture` in `posts/<slug>/tikz/<name>.tex`.
2. Run `tools/tikz2svg.sh` (needs `latex` + `dvisvgm`, both in MacTeX/TeX Live). It writes
   `posts/<slug>/figures/<name>.svg`, re-rendering only out-of-date figures (`-f` forces all).
3. Include it: `![Caption with $math$ and @eq-foo.](figures/<name>.svg){#fig-name width="65%"}`,
   and reference it with `@fig-name`.

Shared TikZ libraries and macros are in `tools/tikz-preamble.tex`. Commit the generated SVGs:
the CI build does not run TeX.

## Lecture-note series generated from LaTeX

These series are generated from the LaTeX notes by a converter; re-run it after editing the
notes, and never hand-edit the generated `.qmd` files.

| Series | Converter | Notes |
|---|---|---|
| Thermal and Statistical Physics | `tools/convert_thermal_statistical.py "<Lecture note(merged)>" [I,II,A]` | one post per chapter in `posts/thermal-statistical/` |
| Topology (MAS331) | `tools/convert_topology.py "<Topology folder>"` | one post per chapter in `posts/topology/`; Definition/Theorem/Lemma/Proposition keep the PDF's numbering; figures with yellow or pale green strokes get `.paper` (not inverted in dark mode) |
| Graduate Quantum Mechanics II (PH.50004) | `tools/convert_qm2.py "<Lecture Note folder>"` | one post per chapter in `posts/quantum-mechanics-ii/` (plus Concluding Remarks); lecture number and date from the comments of `QM2_master.tex`; equations that draw diagrams with the notes' TikZ macros become LaTeX-rendered SVGs (`tikz/eq-diagram-*.tex`, first line `% tikz2svg: math`); the macros are collected into `tools/tikz-preamble-qm2-macros.tex` |
| Graduate Quantum Mechanics I (PH.50003) | `tools/convert_qm1.py "<Lecture Note (itemized) folder>"` | one post per chapter in `posts/quantum-mechanics-i/`; a "Lecture N" line (from the `%Lecture N` comments of `QM1_master.tex`) opens each lecture; `\thmitem`/`\remitem`/`\qitem` keep the PDF's numbering, `\hwitem` (homework) is left out, and a nested list that starts with *Proof.* becomes a collapsible proof; aligns with several labels are split into one display per label; drawing macros go to `tools/tikz-preamble-qm1-macros.tex` |

Then run `tools/tikz2svg.sh` for the figures. Typos fixed in headings are listed in the
converter's `SOURCE_PATCHES`; fix them in the `.tex` too and drop the patch.

## Term graph

The [term graph](https://taebin-kim-phys.github.io/physics-blog/graph/), the
[glossary](https://taebin-kim-phys.github.io/physics-blog/terms/), the hover cards on terms in posts,
and the "Defined here / Also used" box at the end of each post all come from one file,
`_terms/terms.yml`.

| File | Role |
|---|---|
| `_terms/terms.yml` | Curated list of terms (edit by hand): name, aliases, the post that defines it, the defining sentence quoted verbatim, optional `depends_on`, `match: false`, `case_sensitive: true`. Also the subject list and colours. |
| `tools/draft_terms.py` | Proposes new terms from the posts (red text `[...]{.c-red}`, keywords lines, `*italic*` definitions in the GR notes, `**bold**` terms in the topology notes' Definition boxes) into `_terms/candidates.yml` (not committed). Skips terms already in `terms.yml` or under `rejected:`. |
| `tools/build_term_graph.py` | Scans the posts and writes `graph/terms.json`, `terms/<id>.qmd` and `terms/index.qmd`. Fails if math quoted in a definition does not appear verbatim in its source post. Runs in CI before every publish. |
| `_filters/terms.lua` | Gives each defining span the anchor `#term-<id>` and adds the terms box to each post. Never changes the post's text or math. |
| `_includes/term-links.html` | Links the first occurrence of each term in a post to its term page, with a hover card. |
| `graph/index.qmd`, `graph/term-graph.js` | The interactive graph (Observable JS + D3). |

Edges: a term is linked to every post whose prose uses it (math is ignored), and term A
points to term B when B occurs in A's quoted definition (or is listed in A's `depends_on`).
A term used in two or more subjects is a *bridge term*.

After adding a post:

```sh
python3 tools/draft_terms.py        # review _terms/candidates.yml, move entries into terms.yml
python3 tools/build_term_graph.py   # regenerate (CI also does this on push)
```
