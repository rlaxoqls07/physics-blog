-- Term graph: anchors and backlinks in posts (HTML only).
--
-- Reads graph/terms.json (written by tools/build_term_graph.py) and, for the
-- post being rendered,
--   * gives the span that defines a term (red text, *italics* in the GR
--     notes, or **bold** in the topology notes) the id "term-<id>", so term pages and hover cards can link to it;
--   * adds a "Terms in this post" box before the series navigation (or at the
--     end), listing the terms defined here and the other terms used here.
--
-- The text and math of the post are not changed.

local data = nil
local page = nil

local function read_json(path)
  local f = io.open(path, "r")
  if not f then return nil end
  local s = f:read("a")
  f:close()
  return pandoc.json.decode(s, false)
end

local function rel_page()
  local input = quarto.doc.input_file
  local root = quarto.project.directory
  if not input or not root then return nil end
  input = input:gsub("\\", "/")
  root = root:gsub("\\", "/"):gsub("/$", "")
  if input:sub(1, #root + 1) == root .. "/" then
    return input:sub(#root + 2)
  end
  return nil
end

local function norm(s)
  s = s:gsub("%$", ""):gsub("’", "'"):gsub("–", "-"):gsub("—", "-"):gsub("%-%-", "-")
  s = s:gsub("%s+", " "):lower()
  return (s:gsub("^%s+", ""):gsub("%s+$", ""))
end

-- Depth-relative prefix from the page's directory to the site root.
local function to_root(path)
  local depth = select(2, path:gsub("/", ""))
  return string.rep("../", depth)
end

local function setup(meta)
  if not quarto.doc.is_format("html") then return end
  local root = quarto.project.directory
  if not root then return end
  data = read_json(root .. "/graph/terms.json")
  if not data then return end
  local path = rel_page()
  for _, p in ipairs(data.pages) do
    if p.path == path then page = p end
  end
end

local pending = {}   -- span text (normalized) -> term id, for terms defined on this page

local function anchor_spans(doc)
  if not page then return doc end
  for _, d in ipairs(page.defines) do
    pending[norm(d.span)] = d.id
  end
  local used = {}
  local function try(el, wrap)
    local key = norm(pandoc.utils.stringify(el))
    local id = pending[key]
    if id and not used[id] then
      used[id] = true
      if wrap then
        return pandoc.Span({el}, pandoc.Attr("term-" .. id, {"term-def"}))
      end
      el.identifier = "term-" .. id
      el.classes:insert("term-def")
      return el
    end
  end
  doc = doc:walk({
    Span = function(el)
      if el.classes:includes("c-red") then return try(el, false) end
    end,
    Emph = function(el) return try(el, true) end,
    Strong = function(el) return try(el, true) end,
  })
  return doc
end

local function backlinks(doc)
  if not page or #page.terms == 0 then return doc end
  local by_id = {}
  for _, t in ipairs(data.terms) do by_id[t.id] = t end
  local prefix = to_root(page.path)
  local defined, used = {}, {}
  local here = {}
  for _, d in ipairs(page.defines) do here[d.id] = true end
  for _, t in ipairs(data.terms) do
    if t.defined_in.page == page.path then here[t.id] = true end
  end
  local ids = {}
  for _, id in ipairs(page.terms) do table.insert(ids, id) end
  table.sort(ids, function(a, b) return by_id[a].name:lower() < by_id[b].name:lower() end)
  for _, id in ipairs(ids) do
    local t = by_id[id]
    local link = pandoc.Link(pandoc.read(t.name, "markdown").blocks[1].content,
      prefix .. "terms/" .. id .. ".qmd", "", pandoc.Attr("", {"term-chip"}))
    if here[id] then table.insert(defined, link) else table.insert(used, link) end
  end
  local function line(label, links)
    local inl = pandoc.Inlines({pandoc.Strong(label), pandoc.Space()})
    for i, l in ipairs(links) do
      if i > 1 then inl:insert(pandoc.Str(",")); inl:insert(pandoc.Space()) end
      inl:insert(l)
    end
    return pandoc.Para(inl)
  end
  local blocks = pandoc.Blocks({})
  if #defined > 0 then blocks:insert(line("Defined here:", defined)) end
  if #used > 0 then blocks:insert(line("Also used:", used)) end
  blocks:insert(pandoc.Para({pandoc.Link("Open the term graph", prefix .. "graph/index.qmd")}))
  local box = pandoc.Div(blocks, pandoc.Attr("term-backlinks", {"term-backlinks"}))

  -- Put the box before the series navigation, if the post has one.
  for i = #doc.blocks, 1, -1 do
    local b = doc.blocks[i]
    if b.t == "Div" and b.classes:includes("series-nav") then
      doc.blocks:insert(i, box)
      return doc
    end
  end
  doc.blocks:insert(box)
  return doc
end

return {
  { Meta = setup },
  { Pandoc = function(doc)
      doc = anchor_spans(doc)
      return backlinks(doc)
    end },
}
