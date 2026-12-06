// Interactive term graph (graph/index.qmd).
//
// termGraph(d3, data, root) returns a DOM element. `data` is graph/terms.json
// written by tools/build_term_graph.py; `root` is the site root URL.
//
// Nodes: terms (circles, coloured by the subject that defines them; bridge
// terms, used in two or more subjects, are larger and ringed) and posts
// (rounded squares). Edges: term -> post where the term is used (base layer)
// and term -> term where one term occurs in the other's definition (toggle).

export function termGraph(d3, data, root) {
  const subj = new Map(data.subjects.map((s) => [s.id, s]));
  const pageByPath = new Map(data.pages.map((p) => [p.path, p]));
  const termById = new Map(data.terms.map((t) => [t.id, t]));
  const url = (u) => new URL(u, root).href;
  const plain = (s) => s.replace(/\$/g, "");
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

  // ------------------------------------------------------------------ DOM
  const el = document.createElement("div");
  el.className = "tg";
  el.innerHTML = `
    <div class="tg-controls">
      <label><input type="checkbox" name="pages" checked> Posts (term ↔ post)</label>
      <label><input type="checkbox" name="deps" checked> Term ↔ term (definitions)</label>
      <label><input type="checkbox" name="bridges"> Bridge terms only</label>
      <span class="tg-subjects"></span>
    </div>
    <div class="tg-controls tg-path">
      <input list="tg-terms" name="find" placeholder="Find a term…" aria-label="Find a term">
      <span class="tg-sep">Path from</span>
      <input list="tg-terms" name="from" placeholder="term A" aria-label="Path from">
      <span class="tg-sep">to</span>
      <input list="tg-terms" name="to" placeholder="term B" aria-label="Path to">
      <button type="button" name="go" class="btn btn-sm btn-outline-primary">Find path</button>
      <button type="button" name="clear" class="btn btn-sm btn-outline-secondary">Clear</button>
      <datalist id="tg-terms"></datalist>
    </div>
    <div class="tg-body">
      <div class="tg-canvas"></div>
      <aside class="tg-panel"><p class="tg-hint">Click a term or a post to see its definition and connections.
        Drag to move nodes, scroll to zoom.</p></aside>
    </div>
    <div class="tg-pathout" aria-live="polite"></div>`;
  const $ = (sel) => el.querySelector(sel);
  const panel = $(".tg-panel");
  const pathOut = $(".tg-pathout");

  const dl = $("#tg-terms");
  for (const t of [...data.terms].sort((a, b) => plain(a.name).localeCompare(plain(b.name)))) {
    const o = document.createElement("option");
    o.value = plain(t.name);
    dl.appendChild(o);
  }
  const termByName = new Map(data.terms.map((t) => [plain(t.name).toLowerCase(), t]));

  const subjBox = $(".tg-subjects");
  const activeSubjects = new Set(data.subjects.map((s) => s.id));
  for (const s of data.subjects) {
    const l = document.createElement("label");
    l.className = "tg-subject";
    l.innerHTML = `<input type="checkbox" checked value="${s.id}"><span class="tg-swatch" style="background:${s.color}"></span>${esc(s.name)}`;
    subjBox.appendChild(l);
  }

  // ------------------------------------------------------------------ graph data
  const allNodes = [];
  for (const t of data.terms) {
    allNodes.push({ id: "t:" + t.id, kind: "term", term: t, subject: t.subject, label: plain(t.name), weight: t.uses.length });
  }
  for (const p of data.pages) {
    allNodes.push({ id: "p:" + p.path, kind: "page", page: p, subject: p.subject, label: p.title, weight: p.terms.length });
  }
  const nodeById = new Map(allNodes.map((n) => [n.id, n]));
  const allLinks = [];
  for (const t of data.terms) {
    for (const u of t.uses) allLinks.push({ source: "t:" + t.id, target: "p:" + u.page, kind: "uses", count: u.count });
    for (const d of t.depends_on) allLinks.push({ source: "t:" + t.id, target: "t:" + d, kind: "depends" });
  }

  const width = 900, height = 640;
  const centers = new Map(data.subjects.map((s, i) => {
    const a = (2 * Math.PI * i) / data.subjects.length - Math.PI / 2;
    return [s.id, { x: width / 2 + 230 * Math.cos(a), y: height / 2 + 190 * Math.sin(a) }];
  }));
  const radius = (n) => n.kind === "page" ? 9 : (n.term.bridge ? 7 : 4) + Math.sqrt(n.weight) * 1.6;

  const svg = d3.create("svg").attr("viewBox", [0, 0, width, height]).attr("class", "tg-svg");
  svg.append("defs").append("marker")
    .attr("id", "tg-arrow").attr("viewBox", "0 -4 8 8").attr("refX", 14).attr("refY", 0)
    .attr("markerWidth", 6).attr("markerHeight", 6).attr("orient", "auto")
    .append("path").attr("d", "M0,-4L8,0L0,4").attr("class", "tg-arrowhead");
  const gZoom = svg.append("g");
  const gLinks = gZoom.append("g").attr("class", "tg-links");
  const gNodes = gZoom.append("g").attr("class", "tg-nodes");
  const gLabels = gZoom.append("g").attr("class", "tg-labels");
  let zoomK = 1;
  const zoom = d3.zoom().scaleExtent([0.3, 6]).on("zoom", (ev) => {
    gZoom.attr("transform", ev.transform);
    zoomK = ev.transform.k;
    updateLabels();
  });
  svg.call(zoom);
  $(".tg-canvas").appendChild(svg.node());

  const sim = d3.forceSimulation()
    .force("link", d3.forceLink().id((d) => d.id)
      .distance((l) => (l.kind === "uses" ? 70 : 45))
      .strength((l) => (l.kind === "uses" ? 0.15 : 0.35)))
    .force("charge", d3.forceManyBody().strength((d) => (d.kind === "page" ? -260 : -55)))
    .force("collide", d3.forceCollide().radius((d) => radius(d) + 3))
    .force("x", d3.forceX((d) => centers.get(d.subject).x).strength((d) => (d.kind === "page" ? 0.25 : 0.05)))
    .force("y", d3.forceY((d) => centers.get(d.subject).y).strength((d) => (d.kind === "page" ? 0.25 : 0.05)))
    .on("tick", ticked);
  sim.stop();
  let fitted = false;
  function fit(list, duration = 500) {
    list = list || nodes;
    if (!list.length || (selected && list === nodes)) return;
    const xs = list.map((n) => n.x), ys = list.map((n) => n.y);
    const x0 = Math.min(...xs) - 60, x1 = Math.max(...xs) + 60, y0 = Math.min(...ys) - 40, y1 = Math.max(...ys) + 40;
    const k = Math.min(width / Math.max(x1 - x0, 1), height / Math.max(y1 - y0, 1), 2);
    svg.transition().duration(duration).call(zoom.transform,
      d3.zoomIdentity.translate(width / 2, height / 2).scale(k).translate(-(x0 + x1) / 2, -(y0 + y1) / 2));
  }

  let nodes = [], links = [], nodeSel, linkSel, labelSel;
  let selected = null;
  let pathSet = null;      // Set of node ids on the highlighted path
  let pathEdges = null;    // Set of "a|b" keys

  function visibleGraph() {
    const showPages = $('input[name="pages"]').checked;
    const showDeps = $('input[name="deps"]').checked;
    const bridgesOnly = $('input[name="bridges"]').checked;
    const ns = allNodes.filter((n) => {
      if (!activeSubjects.has(n.subject)) return false;
      if (n.kind === "page") return showPages;
      if (bridgesOnly && !n.term.bridge) return false;
      return true;
    });
    const keep = new Set(ns.map((n) => n.id));
    const ls = allLinks.filter((l) => {
      const s = typeof l.source === "object" ? l.source.id : l.source;
      const t = typeof l.target === "object" ? l.target.id : l.target;
      if (!keep.has(s) || !keep.has(t)) return false;
      return l.kind === "uses" ? showPages : showDeps;
    });
    return { ns, ls };
  }

  function render() {
    const { ns, ls } = visibleGraph();
    nodes = ns;
    links = ls.map((l) => ({ ...l, source: typeof l.source === "object" ? l.source.id : l.source, target: typeof l.target === "object" ? l.target.id : l.target }));
    for (const n of nodes) {
      if (n.x === undefined) {
        const c = centers.get(n.subject);
        n.x = c.x + (Math.random() - 0.5) * 80;
        n.y = c.y + (Math.random() - 0.5) * 80;
      }
    }

    linkSel = gLinks.selectAll("line").data(links, (l) => l.source + "|" + l.target + "|" + l.kind)
      .join("line")
      .attr("class", (l) => "tg-link tg-link-" + l.kind)
      .attr("marker-end", (l) => (l.kind === "depends" ? "url(#tg-arrow)" : null));

    nodeSel = gNodes.selectAll(".tg-node").data(nodes, (d) => d.id)
      .join((enter) => {
        const g = enter.append("g").attr("class", (d) => "tg-node tg-" + d.kind + (d.kind === "term" && d.term.bridge ? " tg-bridge" : ""));
        g.each(function (d) {
          const s = d3.select(this);
          const col = subj.get(d.subject).color;
          if (d.kind === "page") {
            s.append("rect").attr("x", -9).attr("y", -9).attr("width", 18).attr("height", 18).attr("rx", 4)
              .attr("fill", "#fff").attr("stroke", col).attr("stroke-width", 3);
          } else {
            if (d.term.bridge) s.append("circle").attr("r", radius(d) + 3).attr("class", "tg-ring").attr("stroke", col);
            s.append("circle").attr("r", radius(d)).attr("fill", col);
          }
          s.append("title").text(d.kind === "page" ? d.label : `${d.label} (${d.term.uses.length} post${d.term.uses.length === 1 ? "" : "s"})`);
        });
        g.on("click", (ev, d) => { ev.stopPropagation(); select(d); })
          .call(d3.drag()
            .on("start", (ev, d) => { if (!ev.active) sim.alphaTarget(0.2).restart(); d.fx = d.x; d.fy = d.y; })
            .on("drag", (ev, d) => { d.fx = ev.x; d.fy = ev.y; })
            .on("end", (ev, d) => { if (!ev.active) sim.alphaTarget(0); d.fx = null; d.fy = null; }));
        return g;
      });

    labelSel = gLabels.selectAll("text").data(nodes, (d) => d.id)
      .join("text")
      .attr("class", (d) => "tg-label tg-label-" + d.kind)
      .attr("dy", (d) => -radius(d) - 4)
      .text((d) => d.label);

    sim.nodes(nodes);
    sim.force("link").links(links);
    if (!fitted) {
      // Settle the first layout off-screen, then frame it.
      sim.stop();
      for (let i = 0; i < 300; i++) sim.tick();
      ticked();
      fitted = true;
      fit(nodes, 0);
      sim.alpha(0.05).restart();
    } else {
      sim.alpha(0.6).restart();
    }
    highlight();
  }

  function ticked() {
    if (!linkSel) return;
    linkSel.attr("x1", (l) => l.source.x).attr("y1", (l) => l.source.y)
      .attr("x2", (l) => l.target.x).attr("y2", (l) => l.target.y);
    nodeSel.attr("transform", (d) => `translate(${d.x},${d.y})`);
    labelSel.attr("x", (d) => d.x).attr("y", (d) => d.y);
  }

  function neighbours(id) {
    const s = new Set([id]);
    for (const l of links) {
      if (l.source.id === id) s.add(l.target.id);
      if (l.target.id === id) s.add(l.source.id);
    }
    return s;
  }

  function updateLabels() {
    if (!labelSel) return;
    const near = selected ? neighbours(selected.id) : null;
    labelSel.attr("display", (d) => {
      if (pathSet && pathSet.has(d.id)) return null;
      if (near && near.has(d.id)) return null;
      if (d.kind === "page") return null;
      if (d.term.bridge && zoomK >= 1.4) return null;
      if (zoomK >= 1.8 && d.weight >= 2) return null;
      if (zoomK >= 3) return null;
      return "none";
    });
  }

  function highlight() {
    if (!nodeSel) return;
    const near = selected ? neighbours(selected.id) : null;
    const focus = pathSet || near;
    nodeSel.classed("tg-dim", (d) => !!focus && !focus.has(d.id))
      .classed("tg-selected", (d) => selected && d.id === selected.id)
      .classed("tg-onpath", (d) => !!pathSet && pathSet.has(d.id));
    linkSel.classed("tg-dim", (l) => {
      if (pathEdges) return !(pathEdges.has(l.source.id + "|" + l.target.id) || pathEdges.has(l.target.id + "|" + l.source.id));
      if (near) return !(l.source.id === selected.id || l.target.id === selected.id);
      return false;
    }).classed("tg-onpath", (l) => !!pathEdges && (pathEdges.has(l.source.id + "|" + l.target.id) || pathEdges.has(l.target.id + "|" + l.source.id)));
    labelSel.classed("tg-dim", (d) => !!focus && !focus.has(d.id));
    updateLabels();
  }

  // ------------------------------------------------------------------ panel
  function termLink(id) {
    const t = termById.get(id);
    return `<a href="#${id}" data-term="${id}" class="tg-termref">${esc(plain(t.name))}</a>`;
  }

  function showTerm(t) {
    const p = pageByPath.get(t.defined_in.page);
    const s = subj.get(t.subject);
    const defHref = url(p.url + (t.defined_in.anchor ? "#" + t.defined_in.anchor : ""));
    let h = `<h3><span class="tg-swatch" style="background:${s.color}"></span>${esc(plain(t.name))}</h3>`;
    h += `<p class="tg-meta">${esc(s.name)}${t.bridge ? ' · <strong>bridge term</strong> (' + t.subjects.map((x) => esc(subj.get(x).name)).join(", ") + ")" : ""}</p>`;
    if (t.definition_html) h += `<div class="tg-def">${t.definition_html}</div>`;
    h += `<p class="tg-meta">Defined in <a href="${defHref}">${esc(p.title)}</a>${t.defined_in.section_html ? ", “" + t.defined_in.section_html + "”" : ""}.</p>`;
    h += `<h4>Used in ${t.uses.length} post${t.uses.length === 1 ? "" : "s"}</h4><ul>`;
    for (const u of t.uses) {
      const q = pageByPath.get(u.page);
      h += `<li><a href="${url(q.url)}">${esc(q.title)}</a> <span class="tg-count">${u.count}×</span></li>`;
    }
    h += "</ul>";
    if (t.depends_on.length) h += `<h4>Builds on</h4><p>${t.depends_on.map(termLink).join(", ")}</p>`;
    if (t.used_by.length) h += `<h4>Used to define</h4><p>${t.used_by.map(termLink).join(", ")}</p>`;
    h += `<p><a class="btn btn-sm btn-outline-primary" href="${url(t.url)}">Term page</a></p>`;
    panel.innerHTML = h;
    typeset(panel);
  }

  function showPage(p) {
    let h = `<h3><span class="tg-swatch tg-swatch-page" style="border-color:${subj.get(p.subject).color}"></span>${esc(p.title)}</h3>`;
    h += `<p class="tg-meta">${esc(subj.get(p.subject).name)} · <a href="${url(p.url)}">open post</a></p>`;
    const defined = new Set(data.terms.filter((t) => t.defined_in.page === p.path).map((t) => t.id));
    const d = p.terms.filter((id) => defined.has(id)).sort();
    const u = p.terms.filter((id) => !defined.has(id)).sort();
    if (d.length) h += `<h4>Defined here (${d.length})</h4><p>${d.map(termLink).join(", ")}</p>`;
    if (u.length) h += `<h4>Also used (${u.length})</h4><p>${u.map(termLink).join(", ")}</p>`;
    panel.innerHTML = h;
  }

  // The graph page itself has no math, so Quarto does not load MathJax on it;
  // load it on demand (the site's macros are already in window.MathJax).
  let mathjaxReady = null;
  function ensureMathJax() {
    if (window.MathJax && window.MathJax.typesetPromise) return Promise.resolve();
    if (!mathjaxReady) {
      mathjaxReady = new Promise((resolve) => {
        const cfg = window.MathJax || {};
        cfg.startup = Object.assign({}, cfg.startup, { ready() { window.MathJax.startup.defaultReady(); resolve(); } });
        window.MathJax = cfg;
        const s = document.createElement("script");
        s.src = "https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml-full.js";
        s.async = true;
        document.head.appendChild(s);
      });
    }
    return mathjaxReady;
  }
  function typeset(node) {
    ensureMathJax().then(() => window.MathJax.typesetPromise([node])).catch(() => {});
  }

  panel.addEventListener("click", (ev) => {
    const a = ev.target.closest("a.tg-termref");
    if (!a) return;
    ev.preventDefault();
    const n = nodeById.get("t:" + a.dataset.term);
    if (n) select(n, true);
  });

  function select(n, center) {
    selected = n;
    if (n.kind === "term") {
      showTerm(n.term);
      history.replaceState(null, "", "#" + n.term.id);
    } else {
      showPage(n.page);
    }
    highlight();
    if (center && n.x !== undefined) {
      svg.transition().duration(600).call(zoom.transform,
        d3.zoomIdentity.translate(width / 2, height / 2).scale(Math.max(zoomK, 1.6)).translate(-n.x, -n.y));
    }
  }

  svg.on("click", () => { selected = null; highlight(); });

  // ------------------------------------------------------------------ path search
  function findPath(a, b) {
    const adj = new Map(nodes.map((n) => [n.id, []]));
    for (const l of links) {
      adj.get(l.source.id).push(l.target.id);
      adj.get(l.target.id).push(l.source.id);
    }
    const prev = new Map([[a, null]]);
    const queue = [a];
    while (queue.length) {
      const x = queue.shift();
      if (x === b) break;
      for (const y of adj.get(x) || []) {
        if (!prev.has(y)) { prev.set(y, x); queue.push(y); }
      }
    }
    if (!prev.has(b)) return null;
    const path = [];
    for (let x = b; x !== null; x = prev.get(x)) path.unshift(x);
    return path;
  }

  function lookup(name) {
    return termByName.get((name || "").trim().toLowerCase());
  }

  $('button[name="go"]').addEventListener("click", () => {
    const a = lookup($('input[name="from"]').value), b = lookup($('input[name="to"]').value);
    if (!a || !b) { pathOut.textContent = "Pick two terms from the list."; return; }
    const ida = "t:" + a.id, idb = "t:" + b.id;
    if (!nodes.find((n) => n.id === ida) || !nodes.find((n) => n.id === idb)) {
      pathOut.textContent = "One of the terms is hidden by the current filters.";
      return;
    }
    const path = findPath(ida, idb);
    if (!path) {
      pathOut.textContent = "No connection with the layers currently shown. Try turning on posts or term ↔ term links.";
      pathSet = pathEdges = null;
      highlight();
      return;
    }
    pathSet = new Set(path);
    pathEdges = new Set(path.slice(1).map((x, i) => path[i] + "|" + x));
    selected = null;
    highlight();
    const parts = path.map((id) => {
      const n = nodeById.get(id);
      return n.kind === "term" ? termLink(n.term.id)
        : `<a href="${url(n.page.url)}" class="tg-pageref">${esc(n.page.title)}</a>`;
    });
    fit(path.map((id) => nodeById.get(id)));
    pathOut.innerHTML = `<strong>Path (${path.length - 1} step${path.length === 2 ? "" : "s"}):</strong> ` + parts.join(" → ");
  });
  pathOut.addEventListener("click", (ev) => {
    const a = ev.target.closest("a.tg-termref");
    if (!a) return;
    ev.preventDefault();
    select(nodeById.get("t:" + a.dataset.term), true);
  });
  $('button[name="clear"]').addEventListener("click", () => {
    pathSet = pathEdges = null; selected = null; pathOut.textContent = ""; highlight();
  });
  $('input[name="find"]').addEventListener("change", (ev) => {
    const t = lookup(ev.target.value);
    if (t) select(nodeById.get("t:" + t.id), true);
  });

  for (const box of el.querySelectorAll(".tg-controls input[type=checkbox]")) {
    box.addEventListener("change", () => {
      if (box.value && subj.has(box.value)) {
        box.checked ? activeSubjects.add(box.value) : activeSubjects.delete(box.value);
      }
      pathSet = pathEdges = null;
      pathOut.textContent = "";
      render();
    });
  }

  render();

  // Open a term from the URL hash (term pages link to graph/#<id>).
  const fromHash = () => {
    const id = decodeURIComponent(location.hash.slice(1));
    const n = nodeById.get("t:" + id);
    if (n) setTimeout(() => select(n, true), 900);
  };
  fromHash();
  window.addEventListener("hashchange", fromHash);

  return el;
}
