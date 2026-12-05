# physics-blog

Lecture notes and paper reviews in theoretical physics, built with [Quarto](https://quarto.org)
and published at <https://rlaxoqls07.github.io/physics-blog/>.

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
