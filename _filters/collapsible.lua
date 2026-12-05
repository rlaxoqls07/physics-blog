-- Collapsible proofs and derivations (HTML only).
--
--   ::: {.proof}                      -> collapsed <details> titled "Proof"
--   ::: {.proof title="Proof of Theorem 2"}
--   ::: {.derivation}                 -> collapsed <details> titled "Derivation"
--   ::: {.derivation title="Expanding the interval"}
--   add the class .open to start expanded.
--
-- The block's content stays in the document AST, so cross-references
-- (@eq-..., @thm-...) inside it are still resolved by Quarto.

local function wrap(div, kind, default_title)
  local title = div.attributes["title"]
  local title_inlines
  if title then
    -- Parse the title as Markdown so math and @-references in it work.
    local doc = pandoc.read(title, "markdown")
    title_inlines = doc.blocks[1] and doc.blocks[1].content or pandoc.Inlines(title)
  else
    title_inlines = pandoc.Inlines(default_title)
  end
  local open = div.classes:includes("open") and " open" or ""
  local blocks = pandoc.List({
    pandoc.RawBlock("html",
      '<details class="collapsible ' .. kind .. '"' .. open .. '>' ..
      '<summary><span class="collapsible-title">'),
    pandoc.Plain(title_inlines),
    pandoc.RawBlock("html", '</span></summary><div class="collapsible-body">'),
  })
  blocks:extend(div.content)
  blocks:insert(pandoc.RawBlock("html", "</div></details>"))
  return blocks
end

function Div(div)
  if not quarto.doc.is_format("html") then return nil end
  if div.classes:includes("derivation") then
    return wrap(div, "derivation", "Derivation")
  end
  if div.classes:includes("proof") then
    return wrap(div, "proof", "Proof")
  end
end
