#!/usr/bin/env bash
# Pre-render TikZ figures to SVG.
#
#   tools/tikz2svg.sh            # render every posts/*/tikz/*.tex that is out of date
#   tools/tikz2svg.sh -f         # force re-render of everything
#   tools/tikz2svg.sh FILE...    # render the given sources
#
# posts/<post>/tikz/<name>.tex  ->  posts/<post>/figures/<name>.svg
#
# Requires a TeX distribution with `latex` and `dvisvgm` (both ship with MacTeX
# and TeX Live). Glyphs are converted to paths (--no-fonts), so the SVGs render
# identically in every browser with no font dependencies. The SVGs are committed;
# the CI build does not need TeX.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
preamble="$root/tools/tikz-preamble.tex"
build="$root/tools/.tikz-build"
force=0

if [ "${1:-}" = "-f" ]; then force=1; shift; fi

sources=()
if [ $# -gt 0 ]; then
  sources=("$@")
else
  while IFS= read -r f; do sources+=("$f"); done \
    < <(find "$root/posts" -path '*/tikz/*.tex' ! -name '_preamble.tex' -type f | sort)
fi

if [ ${#sources[@]} -eq 0 ]; then
  echo "No TikZ sources found."; exit 0
fi

mkdir -p "$build"
status=0
for src in "${sources[@]}"; do
  src="$(cd "$(dirname "$src")" && pwd)/$(basename "$src")"
  name="$(basename "$src" .tex)"
  outdir="$(dirname "$(dirname "$src")")/figures"
  out="$outdir/$name.svg"
  mkdir -p "$outdir"

  if [ $force -eq 0 ] && [ -f "$out" ] && [ "$out" -nt "$src" ] && [ "$out" -nt "$preamble" ]; then
    continue
  fi

  # A post may add its own preamble in tikz/_preamble.tex (looked up via TEXINPUTS=tools/).
  local_pre="$(dirname "$src")/_preamble.tex"
  extra=""
  if [ -f "$local_pre" ]; then extra="\\input{$local_pre}"; fi

  job="$build/$(basename "$(dirname "$(dirname "$src")")")-$name"
  # A source whose first line is "% tikz2svg: math" holds an equation (which may
  # draw TikZ inside it) rather than a tikzpicture: typeset it as one page.
  if head -n1 "$src" | grep -q '^% tikz2svg: math'; then
    class='\documentclass[dvisvgm,border=2pt]{standalone}
\def\pgfsysdriver{pgfsys-dvisvgm.def}
\usepackage{tikz}'
  else
    class='\documentclass[dvisvgm,tikz,border=3pt]{standalone}'
  fi
  # dvipsnames must reach xcolor before standalone's tikz option loads it.
  cat > "$job.tex" <<TEX
\\PassOptionsToPackage{dvipsnames}{xcolor}
$class
\\input{$preamble}
$extra
\\begin{document}
\\input{$src}
\\end{document}
TEX
  if TEXINPUTS="$root/tools:${TEXINPUTS:-}" latex -interaction=nonstopmode -halt-on-error -output-directory="$build" "$job.tex" > "$job.stdout" 2>&1 \
     && dvisvgm --no-fonts --exact-bbox --zoom=1.3 -o "$out" "$job.dvi" > "$job.dvisvgm.log" 2>&1; then
    echo "  ok  ${out#$root/}"
  else
    echo "FAIL  ${src#$root/}  (see ${job#$root/}.log)"; status=1
  fi
done
exit $status
