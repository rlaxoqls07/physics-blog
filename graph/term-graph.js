// Interactive term graph (graph/index.qmd).
//
// termGraph(d3, data, root) returns a DOM element. `data` is graph/terms.json
// written by tools/build_term_graph.py; `root` is the site root URL.
//
// Two views share one canvas:
//
//   Overview  posts (squares) and, by default, only the bridge terms (terms used
//             in two or more subjects), each subject clustered in its own region.
//             Labels: posts always, bridge terms once zoomed in, the rest on hover.
//
//   Focus     opened by clicking a term or a post. Only that node and its
//             neighbours are drawn, laid out radially: posts grouped by subject
//             in separate sectors, terms linked through definitions on an inner
//             ring, and (optionally) terms that share posts with it on an outer
//             ring. Everything else is hidden, and every label is shown.
//
// A path search lays the shortest chain between two terms out in a row.

export function termGraph(d3, data, root) {
  const subj = new Map(data.subjects.map((s) => [s.id, s]));
  const subjOrder = data.subjects.map((s) => s.id);
  const pageByPath = new Map(data.pages.map((p) => [p.path, p]));
  const termById = new Map(data.terms.map((t) => [t.id, t]));
  const url = (u) => new URL(u, root).href;
  const GREEK = { alpha: "α", beta: "β", gamma: "γ", delta: "δ", epsilon: "ε", lambda: "λ", mu: "μ", nu: "ν", pi: "π", rho: "ρ", sigma: "σ", tau: "τ", phi: "φ", chi: "χ", psi: "ψ", omega: "ω", Omega: "Ω", Gamma: "Γ", Delta: "Δ" };
  const plain = (s) => s.replace(/\\([A-Za-z]+)/g, (m, w) => GREEK[w] || w).replace(/[${}]/g, "");
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const definedOn = new Map();   // page path -> Set of term ids defined there
  for (const t of data.terms) {
    if (!definedOn.has(t.defined_in.page)) definedOn.set(t.defined_in.page, new Set());
    definedOn.get(t.defined_in.page).add(t.id);
  }

  // ------------------------------------------------------------------ DOM
  const el = document.createElement("div");
  el.className = "tg";
  el.tabIndex = -1;
  el.innerHTML = `
    <div class="tg-controls tg-overview-controls">
      <label><input type="checkbox" name="allterms"> All terms <span class="tg-note">(otherwise bridge terms only)</span></label>
      <label><input type="checkbox" name="deps"> Term ↔ term links</label>
      <span class="tg-subjects"></span>
    </div>
    <div class="tg-controls tg-path">
      <input list="tg-terms" name="find" placeholder="Focus on a term…" aria-label="Focus on a term">
      <span class="tg-sep">Path from</span>
      <input list="tg-terms" name="from" placeholder="term A" aria-label="Path from">
      <span class="tg-sep">to</span>
      <input list="tg-terms" name="to" placeholder="term B" aria-label="Path to">
      <button type="button" name="go" class="btn btn-sm btn-outline-primary">Find path</button>
      <datalist id="tg-terms"></datalist>
    </div>
    <div class="tg-toolbar">
      <button type="button" name="back" class="btn btn-sm btn-outline-secondary" hidden>← Overview</button>
      <span class="tg-crumb"></span>
      <label class="tg-hops" hidden><input type="checkbox" name="hop2"> Also show terms that share posts</label>
      <button type="button" name="fit" class="btn btn-sm btn-outline-secondary">Zoom to fit</button>
    </div>
    <div class="tg-body">
      <div class="tg-canvas"></div>
      <aside class="tg-panel"><p class="tg-hint">The overview shows the posts and the <strong>bridge terms</strong>, the terms used in more than one subject.
        Click a term or a post to focus on it; hover over a node to see its name. Scroll to zoom, drag to pan.</p></aside>
    </div>
    <div class="tg-pathout" aria-live="polite"></div>`;
  const $ = (sel) => el.querySelector(sel);
  const panel = $(".tg-panel");
  const pathOut = $(".tg-pathout");
  const crumb = $(".tg-crumb");

  const dl = $("#tg-terms");
  for (const t of [...data.terms].sort((a, b) => plain(a.name).localeCompare(plain(b.name)))) {
    const o = document.createElement("option");
    o.value = plain(t.name);
    dl.appendChild(o);
  }
  const termByName = new Map(data.terms.map((t) => [plain(t.name).toLowerCase(), t]));
  const lookup = (name) => termByName.get((name || "").trim().toLowerCase());

  const activeSubjects = new Set(subjOrder);
  for (const s of data.subjects) {
    const l = document.createElement("label");
    l.className = "tg-subject";
    l.innerHTML = `<input type="checkbox" checked value="${s.id}"><span class="tg-swatch" style="background:${s.color}"></span>${esc(s.name)}`;
    $(".tg-subjects").appendChild(l);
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
  const radius = (n) => n.kind === "page" ? 9 : (n.term.bridge ? 6 : 4) + Math.sqrt(n.weight) * 1.4;

  const svg = d3.create("svg").attr("viewBox", [0, 0, width, height]).attr("class", "tg-svg");
  svg.append("defs").append("marker")
    .attr("id", "tg-arrow").attr("viewBox", "0 -4 8 8").attr("refX", 8).attr("refY", 0)
    .attr("markerWidth", 6).attr("markerHeight", 6).attr("orient", "auto")
    .append("path").attr("d", "M0,-4L8,0L0,4").attr("class", "tg-arrowhead");
  const gZoom = svg.append("g");
  const gDeco = gZoom.append("g").attr("class", "tg-deco");
  const gLinks = gZoom.append("g").attr("class", "tg-links");
  const gNodes = gZoom.append("g").attr("class", "tg-nodes");
  const gLabels = gZoom.append("g").attr("class", "tg-labels");
  let zoomK = 1;
  const zoom = d3.zoom().scaleExtent([0.3, 6]).on("zoom", (ev) => {
    gZoom.attr("transform", ev.transform);
    zoomK = ev.transform.k;
    if (mode === "overview") updateOverviewLabels();
  });
  svg.call(zoom).on("dblclick.zoom", null);
  $(".tg-canvas").appendChild(svg.node());

  const tip = document.createElement("div");
  tip.className = "tg-tip";
  tip.hidden = true;
  $(".tg-canvas").appendChild(tip);

  function fitTo(points, duration = 500, maxK = 2, padX = 90) {
    if (!points.length) return;
    const xs = points.map((p) => p.x), ys = points.map((p) => p.y);
    const x0 = Math.min(...xs) - padX, x1 = Math.max(...xs) + padX, y0 = Math.min(...ys) - 40, y1 = Math.max(...ys) + 40;
    const k = Math.min(width / Math.max(x1 - x0, 1), height / Math.max(y1 - y0, 1), maxK);
    const tr = d3.zoomIdentity.translate(width / 2, height / 2).scale(k).translate(-(x0 + x1) / 2, -(y0 + y1) / 2);
    (duration ? svg.transition().duration(duration) : svg).call(zoom.transform, tr);
    return k;
  }

  // Hover: a small card with the name.
  function showTip(ev, n) {
    const box = $(".tg-canvas").getBoundingClientRect();
    tip.innerHTML = n.kind === "term"
      ? `<strong>${esc(n.label)}</strong><br><span>${esc(subj.get(n.subject).name)} · ${n.term.uses.length} post${n.term.uses.length === 1 ? "" : "s"}${n.term.bridge ? " · bridge" : ""}</span>`
      : `<strong>${esc(n.label)}</strong><br><span>${esc(subj.get(n.subject).name)} · ${n.page.terms.length} terms</span>`;
    tip.style.left = (ev.clientX - box.left + 12) + "px";
    tip.style.top = (ev.clientY - box.top + 12) + "px";
    tip.hidden = false;
  }
  const hideTip = () => { tip.hidden = true; };

  let hoverId = null;
  function drawNodes(sel) {
    return sel.join((enter) => {
      const g = enter.append("g").attr("class", (d) => "tg-node tg-" + d.kind + (d.kind === "term" && d.term.bridge ? " tg-bridge" : ""));
      g.each(function (d) {
        const s = d3.select(this);
        const col = subj.get(d.subject).color;
        if (d.kind === "page") {
          s.append("rect").attr("x", -9).attr("y", -9).attr("width", 18).attr("height", 18).attr("rx", 4)
            .style("fill", "var(--pn-canvas)").attr("stroke", col).attr("stroke-width", 3);
        } else {
          if (d.term.bridge) s.append("circle").attr("r", radius(d) + 3).attr("class", "tg-ring").attr("stroke", col);
          s.append("circle").attr("r", radius(d)).attr("fill", col);
        }
      });
      g.on("mouseenter", (ev, d) => { showTip(ev, d); hoverId = d.id; if (mode === "overview") updateOverviewLabels(); })
        .on("mousemove", (ev, d) => showTip(ev, d))
        .on("mouseleave", () => { hideTip(); hoverId = null; if (mode === "overview") updateOverviewLabels(); })
        .on("click", (ev, d) => { ev.stopPropagation(); hideTip(); focus(d.id); });
      return g;
    });
  }

  function clearCanvas() {
    gDeco.selectAll("*").remove();
    gLinks.selectAll("*").remove();
    gNodes.selectAll("*").remove();
    gLabels.selectAll("*").remove();
  }

  // ------------------------------------------------------------------ overview
  let mode = "overview";
  let ovNodes = [], ovLinks = [], ovSettled = false;
  let linkSel, nodeSel, labelSel;

  const regions = new Map(subjOrder.map((id, i) => {
    const a = (2 * Math.PI * i) / subjOrder.length - Math.PI / 2;
    return [id, { x: width / 2 + 270 * Math.cos(a), y: height / 2 + 210 * Math.sin(a) }];
  }));

  const sim = d3.forceSimulation()
    .force("link", d3.forceLink().id((d) => d.id).distance(60).strength(0.03))
    .force("charge", d3.forceManyBody().strength((d) => (d.kind === "page" ? -240 : -70)))
    .force("collide", d3.forceCollide().radius((d) => radius(d) + 5))
    .force("x", d3.forceX((d) => regions.get(d.subject).x).strength(0.25))
    .force("y", d3.forceY((d) => regions.get(d.subject).y).strength(0.25))
    .on("tick", ovTicked);
  sim.stop();

  function overview(resettle) {
    mode = "overview";
    sim.stop();
    el.classList.remove("tg-focus-mode");
    $('button[name="back"]').hidden = true;
    $(".tg-hops").hidden = true;
    crumb.textContent = "";
    clearCanvas();

    const allTerms = $('input[name="allterms"]').checked;
    const showDeps = $('input[name="deps"]').checked;
    ovNodes = allNodes.filter((n) => activeSubjects.has(n.subject) && (n.kind === "page" || allTerms || n.term.bridge));
    const keep = new Set(ovNodes.map((n) => n.id));
    ovLinks = allLinks.filter((l) => keep.has(l.source) && keep.has(l.target) && (l.kind === "uses" || showDeps)).map((l) => ({ ...l }));
    for (const n of ovNodes) {
      if (n.ox === undefined) {
        const c = regions.get(n.subject);
        n.ox = c.x + (Math.random() - 0.5) * 120;
        n.oy = c.y + (Math.random() - 0.5) * 120;
      }
      n.x = n.ox; n.y = n.oy;
    }

    for (const id of subjOrder) {
      if (!ovNodes.some((n) => n.subject === id)) continue;
      gDeco.append("text").attr("class", "tg-region").attr("data-subject", id)
        .attr("text-anchor", "middle").attr("fill", subj.get(id).color).text(subj.get(id).name);
    }
    linkSel = gLinks.selectAll("line").data(ovLinks).join("line")
      .attr("class", (l) => "tg-link tg-ov-link tg-link-" + l.kind)
      .attr("marker-end", (l) => (l.kind === "depends" ? "url(#tg-arrow)" : null));
    nodeSel = drawNodes(gNodes.selectAll(".tg-node").data(ovNodes, (d) => d.id));
    labelSel = gLabels.selectAll("text").data(ovNodes, (d) => d.id).join("text")
      .attr("class", (d) => "tg-label tg-label-" + d.kind)
      .attr("text-anchor", "middle")
      .attr("dy", (d) => -radius(d) - 4)
      .text((d) => d.label);

    sim.nodes(ovNodes);
    sim.force("link").links(ovLinks);
    if (!ovSettled || resettle) {
      sim.alpha(1);
      for (let i = 0; i < 300; i++) sim.tick();
      ovSettled = true;
    }
    ovTicked();
    fitTo(ovNodes.concat(regionPoints()), resettle === "instant" ? 0 : 450);
    updateOverviewLabels();
  }

  function regionPoints() {
    return gDeco.selectAll(".tg-region").nodes().map((t) => ({ x: +t.getAttribute("x"), y: +t.getAttribute("y") }));
  }

  function ovTicked() {
    if (mode !== "overview" || !linkSel) return;
    for (const n of ovNodes) { n.ox = n.x; n.oy = n.y; }
    linkSel.attr("x1", (l) => l.source.x).attr("y1", (l) => l.source.y)
      .attr("x2", (l) => trim(l, "x")).attr("y2", (l) => trim(l, "y"));
    nodeSel.attr("transform", (d) => `translate(${d.x},${d.y})`);
    labelSel.attr("x", (d) => d.x).attr("y", (d) => d.y);
    gDeco.selectAll(".tg-region").each(function () {
      const mine = ovNodes.filter((n) => n.subject === this.getAttribute("data-subject"));
      if (!mine.length) return;
      d3.select(this).attr("x", d3.mean(mine, (n) => n.x)).attr("y", d3.min(mine, (n) => n.y) - 26);
    });
  }

  // End arrows at the edge of the target node.
  function trim(l, axis) {
    const s = l.source, t = l.target;
    if (l.kind !== "depends") return t[axis];
    const dx = t.x - s.x, dy = t.y - s.y, d = Math.hypot(dx, dy) || 1;
    const r = radius(t.node || t) + 3;
    return axis === "x" ? t.x - (dx / d) * r : t.y - (dy / d) * r;
  }

  function updateOverviewLabels() {
    if (!labelSel) return;
    labelSel.attr("display", (d) => {
      if (d.id === hoverId || d.kind === "page") return null;
      if (d.term.bridge && zoomK >= 1.3) return null;
      if (zoomK >= 2.5) return null;
      return "none";
    });
  }

  // ------------------------------------------------------------------ focus view
  let focusId = null;

  function neighbourhood(id, hop2) {
    const centre = nodeById.get(id);
    const pages = [], defs = [], defBy = [], terms = [];
    if (centre.kind === "term") {
      const t = centre.term;
      for (const u of t.uses) {
        if (activeSubjects.has(pageByPath.get(u.page).subject)) pages.push({ node: nodeById.get("p:" + u.page), count: u.count });
      }
      for (const d of t.depends_on) defs.push(nodeById.get("t:" + d));
      for (const d of t.used_by) defBy.push(nodeById.get("t:" + d));
    } else {
      const here = definedOn.get(centre.page.path) || new Set();
      for (const tid of centre.page.terms) {
        const n = nodeById.get("t:" + tid);
        const u = n.term.uses.find((x) => x.page === centre.page.path);
        terms.push({ node: n, count: u ? u.count : 1, definedHere: here.has(tid) });
      }
    }
    // Two hops: terms that share at least one of these posts, ranked by how many.
    let shared = [];
    if (hop2 && centre.kind === "term") {
      const seen = new Set([id, ...defs.map((n) => n.id), ...defBy.map((n) => n.id)]);
      const score = new Map();
      for (const p of pages) {
        for (const tid of p.node.page.terms) {
          const nid = "t:" + tid;
          if (seen.has(nid)) continue;
          if (!score.has(nid)) score.set(nid, { node: nodeById.get(nid), posts: [] });
          score.get(nid).posts.push(p.node.id);
        }
      }
      shared = [...score.values()]
        .sort((a, b) => b.posts.length - a.posts.length || (b.node.term.bridge - a.node.term.bridge))
        .slice(0, 18);
    }
    return { centre, pages, defs, defBy, terms, shared };
  }

  // Rings are ellipses, wider than tall, to leave room for horizontal labels.
  const ELL = 1.35;
  const ellipseArc = (r, a0, a1, cx, cy) => {
    const pts = d3.range(0, 1.0001, 1 / 40).map((f) => {
      const a = a0 + (a1 - a0) * f;
      return [cx + ELL * r * Math.cos(a), cy + r * Math.sin(a)];
    });
    return d3.line()(pts);
  };
  // Place items around a ring, one sector per subject (in subject order).
  function sectors(items, keyOf, r, cx, cy, startAngle = -Math.PI) {
    const groups = subjOrder.map((s) => items.filter((it) => keyOf(it) === s)).filter((g) => g.length);
    const gap = groups.length > 1 ? 0.35 : 0;
    const span = 2 * Math.PI - gap * groups.length;
    let a = startAngle + gap / 2;
    const out = [];
    for (const g of groups) {
      const w = span * (g.length / items.length);
      const dense = items.length > 14;
      g.forEach((it, i) => {
        const ang = a + w * ((i + 0.5) / g.length);
        const rr = dense ? r + (i % 2 ? 22 : -10) : r;
        out.push({ it, x: cx + ELL * rr * Math.cos(ang), y: cy + rr * Math.sin(ang), ang });
      });
      out.push({ sector: keyOf(g[0]), from: a, to: a + w });
      a += w + gap;
    }
    return out;
  }

  function focus(id) {
    const n = nodeById.get(id);
    if (!n) return;
    mode = "focus";
    focusId = id;
    sim.stop();
    hideTip();
    pathOut.textContent = "";
    el.classList.add("tg-focus-mode");
    $('button[name="back"]').hidden = false;
    $(".tg-hops").hidden = n.kind !== "term";
    crumb.innerHTML = `Focus: <strong>${esc(n.label)}</strong>`;
    if (n.kind === "term") history.replaceState(null, "", "#" + n.term.id);

    const hop2 = $('input[name="hop2"]').checked;
    const nb = neighbourhood(id, hop2);
    const cx = width / 2, cy = height / 2;
    const placed = [{ node: n, x: cx, y: cy, role: "centre" }];
    const links = [], deco = [];

    if (n.kind === "term") {
      // Posts on the middle ring, one sector per subject.
      const R1 = 210;
      for (const p of sectors(nb.pages, (it) => it.node.subject, R1, cx, cy)) {
        if (p.sector) { deco.push({ ...p, r: R1 + (nb.pages.length > 14 ? 50 : 34) }); continue; }
        placed.push({ node: p.it.node, x: p.x, y: p.y, ang: p.ang, role: "page", count: p.it.count });
        links.push({ a: id, b: p.it.node.id, kind: "uses" });
      }
      // Terms linked through definitions on an inner ring.
      const inner = [...nb.defs.map((x) => ({ node: x, dir: "out" })), ...nb.defBy.map((x) => ({ node: x, dir: "in" }))];
      const R0 = inner.length > 6 ? 125 : 105;
      inner.forEach((it, i) => {
        const ang = -Math.PI / 2 + (2 * Math.PI * (i + 0.5)) / inner.length;
        if (!placed.some((q) => q.node.id === it.node.id)) {
          placed.push({ node: it.node, x: cx + ELL * R0 * Math.cos(ang), y: cy + R0 * Math.sin(ang), ang, role: "def" });
        }
        links.push(it.dir === "out" ? { a: id, b: it.node.id, kind: "depends" } : { a: it.node.id, b: id, kind: "depends" });
      });
      // Two hops: an outer ring of terms that share posts, again one sector per subject.
      if (hop2 && nb.shared.length) {
        const R2 = 320;
        for (const p of sectors(nb.shared, (it) => it.node.subject, R2, cx, cy)) {
          if (p.sector) continue;
          placed.push({ node: p.it.node, x: p.x, y: p.y, ang: p.ang, role: "shared" });
          for (const q of p.it.posts) links.push({ a: p.it.node.id, b: q, kind: "shared" });
        }
      }
    } else {
      // A post in the middle, its terms around it grouped by the subject that defines them.
      const R1 = nb.terms.length > 16 ? 240 : 190;
      for (const p of sectors(nb.terms, (it) => it.node.subject, R1, cx, cy)) {
        if (p.sector) { deco.push({ ...p, r: R1 + (nb.terms.length > 14 ? 52 : 36) }); continue; }
        placed.push({ node: p.it.node, x: p.x, y: p.y, ang: p.ang, role: p.it.definedHere ? "defined" : "term", count: p.it.count });
        links.push({ a: id, b: p.it.node.id, kind: p.it.definedHere ? "defined" : "uses" });
      }
    }

    drawLocal(placed, links, deco);
    showPanel(n, nb);
    el.focus({ preventScroll: true });
  }

  function drawLocal(placed, links, deco) {
    const pos = new Map(placed.map((p) => [p.node.id, p]));
    clearCanvas();

    // Subject sectors: a faint arc and a caption.
    const cx = width / 2, cy = height / 2;
    const extra = [];
    for (const d of deco) {
      const col = subj.get(d.sector).color;
      gDeco.append("path").attr("d", ellipseArc(d.r, d.from, d.to, cx, cy)).attr("fill", "none")
        .attr("stroke", col).attr("stroke-width", 2).attr("opacity", 0.5);
      const mid = (d.from + d.to) / 2;
      const tx = cx + ELL * (d.r + 18) * Math.cos(mid), ty = cy + (d.r + 18) * Math.sin(mid);
      extra.push({ x: tx, y: ty });
      gDeco.append("text").attr("class", "tg-sector").attr("x", tx).attr("y", ty)
        .attr("text-anchor", Math.cos(mid) > 0.2 ? "start" : Math.cos(mid) < -0.2 ? "end" : "middle")
        .attr("dominant-baseline", "middle").attr("fill", col).text(subj.get(d.sector).name);
    }

    const lk = links.filter((l) => pos.has(l.a) && pos.has(l.b))
      .map((l) => ({ ...l, source: pos.get(l.a), target: pos.get(l.b) }));
    gLinks.selectAll("line").data(lk).join("line")
      .attr("class", (l) => "tg-link tg-focus-link tg-link-" + l.kind)
      .attr("marker-end", (l) => (l.kind === "depends" ? "url(#tg-arrow)" : null))
      .attr("x1", (l) => l.source.x).attr("y1", (l) => l.source.y)
      .attr("x2", (l) => trim(l, "x")).attr("y2", (l) => trim(l, "y"))
      .attr("opacity", 0).transition().delay(250).duration(250).attr("opacity", 1);

    const nodes = placed.map((p) => Object.assign(Object.create(p.node), { x: p.x, y: p.y, role: p.role, ang: p.ang, count: p.count }));
    const ns = drawNodes(gNodes.selectAll(".tg-node").data(nodes, (d) => d.id));
    ns.classed("tg-centre", (d) => d.role === "centre").classed("tg-shared", (d) => d.role === "shared")
      .attr("transform", `translate(${cx},${cy})`)
      .transition().duration(450).attr("transform", (d) => `translate(${d.x},${d.y})`);

    gLabels.selectAll("text").data(nodes, (d) => d.id).join("text")
      .attr("class", (d) => "tg-label tg-label-" + d.kind + " tg-role-" + d.role)
      .each(function (d) {
        const s = d3.select(this);
        if (d.role === "centre" || d.role === "def" || d.ang === undefined) {
          s.attr("x", d.x).attr("y", d.y - radius(d) - (d.role === "centre" ? 10 : 6)).attr("text-anchor", "middle");
        } else {
          const c = Math.cos(d.ang), sn = Math.sin(d.ang), off = radius(d) + 6;
          s.attr("x", d.x + c * off).attr("y", d.y + sn * off)
            .attr("text-anchor", c > 0.25 ? "start" : c < -0.25 ? "end" : "middle")
            .attr("dominant-baseline", sn > 0.6 ? "hanging" : sn < -0.6 ? "auto" : "middle");
        }
      })
      .text((d) => d.label + (d.role === "page" && d.count ? ` (${d.count}×)` : ""))
      .attr("opacity", 0).transition().delay(300).duration(200).attr("opacity", 1);

    // Keep focus-view text at a readable size whatever the zoom needed to fit.
    const k = fitTo(placed.concat(extra), 450, 1.6, 240);
    const scale = 1 / Math.max(Math.min(k, 1.6), 0.55);
    gLabels.selectAll("text").style("font-size", (d) => (d.role === "centre" ? 17 : d.role === "shared" ? 11.5 : 13) * scale + "px");
    gDeco.selectAll(".tg-sector").style("font-size", 14 * scale + "px");
    // Refit to the drawn extent, labels included, so no label is cut off.
    const bb = gZoom.node().getBBox();
    const kk = Math.min(width / (bb.width + 40), height / (bb.height + 40), k);
    svg.transition().duration(450).call(zoom.transform,
      d3.zoomIdentity.translate(width / 2, height / 2).scale(kk).translate(-(bb.x + bb.width / 2), -(bb.y + bb.height / 2)));
  }

  // ------------------------------------------------------------------ panel
  const termLink = (id) => `<a href="#${esc(id)}" data-node="t:${esc(id)}" class="tg-ref">${esc(plain(termById.get(id).name))}</a>`;
  const pageLink = (path) => `<a href="#" data-node="p:${esc(path)}" class="tg-ref">${esc(pageByPath.get(path).title)}</a>`;
  const swatch = (s) => `<span class="tg-swatch" style="background:${subj.get(s).color}"></span>`;

  function groupBySubject(items, subjectOf) {
    const m = new Map();
    for (const it of items) {
      const s = subjectOf(it);
      if (!m.has(s)) m.set(s, []);
      m.get(s).push(it);
    }
    return subjOrder.filter((s) => m.has(s)).map((s) => [s, m.get(s)]);
  }

  function groupedTerms(ids) {
    const sorted = [...ids].sort((a, b) => plain(termById.get(a).name).localeCompare(plain(termById.get(b).name)));
    return groupBySubject(sorted, (id) => termById.get(id).subject).map(([s, list]) =>
      `<div class="tg-group"><div class="tg-group-head">${swatch(s)}${esc(subj.get(s).name)}</div><p>${list.map(termLink).join(", ")}</p></div>`).join("");
  }

  function showPanel(n, nb) {
    let h;
    if (n.kind === "term") {
      const t = n.term;
      const p = pageByPath.get(t.defined_in.page);
      const defHref = url(p.url + (t.defined_in.anchor ? "#" + t.defined_in.anchor : ""));
      h = `<h3>${swatch(t.subject)}${esc(plain(t.name))}</h3>`;
      h += `<p class="tg-meta">${esc(subj.get(t.subject).name)}${t.bridge ? " · <strong>bridge term</strong>" : ""}</p>`;
      if (t.definition_html) h += `<div class="tg-def">${t.definition_html}</div>`;
      h += `<p class="tg-meta">Defined in <a href="${defHref}">${esc(p.title)}</a>${t.defined_in.section_html ? ", “" + t.defined_in.section_html + "”" : ""}.</p>`;
      h += `<h4>Used in ${t.uses.length} post${t.uses.length === 1 ? "" : "s"}</h4>`;
      for (const [s, list] of groupBySubject(t.uses, (u) => pageByPath.get(u.page).subject)) {
        h += `<div class="tg-group"><div class="tg-group-head">${swatch(s)}${esc(subj.get(s).name)}</div><ul>`;
        for (const u of list) {
          h += `<li>${pageLink(u.page)} <span class="tg-count">${u.count}×</span> <a class="tg-open" href="${url(pageByPath.get(u.page).url)}" title="Open the post">↗</a></li>`;
        }
        h += "</ul></div>";
      }
      if (t.depends_on.length) h += `<h4>Builds on</h4>` + groupedTerms(t.depends_on);
      if (t.used_by.length) h += `<h4>Used to define</h4>` + groupedTerms(t.used_by);
      if (nb.shared.length) h += `<h4>Shares posts with</h4>` + groupedTerms(nb.shared.map((s) => s.node.term.id));
      h += `<p><a class="btn btn-sm btn-outline-primary" href="${url(t.url)}">Term page</a></p>`;
    } else {
      const p = n.page;
      const here = definedOn.get(p.path) || new Set();
      h = `<h3><span class="tg-swatch tg-swatch-page" style="border-color:${subj.get(p.subject).color}"></span>${esc(p.title)}</h3>`;
      h += `<p class="tg-meta">${esc(subj.get(p.subject).name)} · <a href="${url(p.url)}">open the post</a></p>`;
      const d = p.terms.filter((id) => here.has(id));
      const u = p.terms.filter((id) => !here.has(id));
      if (d.length) h += `<h4>Defined here (${d.length})</h4>` + groupedTerms(d);
      if (u.length) h += `<h4>Also used (${u.length})</h4>` + groupedTerms(u);
    }
    panel.innerHTML = h;
    panel.scrollTop = 0;
    typeset(panel);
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

  function onRef(ev) {
    const a = ev.target.closest("a.tg-ref");
    if (!a) return;
    ev.preventDefault();
    focus(a.dataset.node);
  }
  panel.addEventListener("click", onRef);
  pathOut.addEventListener("click", onRef);

  // ------------------------------------------------------------------ path search
  function findPath(a, b) {
    const keep = new Set(allNodes.filter((n) => activeSubjects.has(n.subject)).map((n) => n.id));
    const adj = new Map([...keep].map((id) => [id, []]));
    for (const l of allLinks) {
      if (!keep.has(l.source) || !keep.has(l.target)) continue;
      adj.get(l.source).push(l.target);
      adj.get(l.target).push(l.source);
    }
    const prev = new Map([[a, null]]);
    const queue = [a];
    while (queue.length) {
      const x = queue.shift();
      if (x === b) break;
      for (const y of adj.get(x) || []) if (!prev.has(y)) { prev.set(y, x); queue.push(y); }
    }
    if (!prev.has(b)) return null;
    const path = [];
    for (let x = b; x !== null; x = prev.get(x)) path.unshift(x);
    return path;
  }

  function showPath(path) {
    mode = "path";
    focusId = null;
    sim.stop();
    el.classList.add("tg-focus-mode");
    $('button[name="back"]').hidden = false;
    $(".tg-hops").hidden = true;
    const first = nodeById.get(path[0]), last = nodeById.get(path[path.length - 1]);
    crumb.innerHTML = `Path: <strong>${esc(first.label)}</strong> → <strong>${esc(last.label)}</strong>`;
    const step = Math.min(170, (width - 160) / Math.max(path.length - 1, 1));
    const x0 = width / 2 - (step * (path.length - 1)) / 2;
    const placed = path.map((id, i) => ({
      node: nodeById.get(id), x: x0 + i * step, y: height / 2 + (i % 2 ? 36 : -36),
      ang: i % 2 ? Math.PI / 2 : -Math.PI / 2, role: i === 0 || i === path.length - 1 ? "centre" : "path",
    }));
    const links = path.slice(1).map((b, i) => {
      const a = path[i];
      const dep = allLinks.find((l) => l.kind === "depends" && ((l.source === a && l.target === b) || (l.source === b && l.target === a)));
      return dep ? { a: dep.source, b: dep.target, kind: "depends" } : { a, b, kind: "uses" };
    });
    drawLocal(placed, links, []);
    gLinks.selectAll("line").classed("tg-onpath", true);
    pathOut.innerHTML = `<strong>Path (${path.length - 1} step${path.length === 2 ? "" : "s"}):</strong> ` +
      path.map((id) => { const n = nodeById.get(id); return n.kind === "term" ? termLink(n.term.id) : pageLink(n.page.path); }).join(" → ") +
      ` <span class="tg-meta">A step through a post means both terms are used in it.</span>`;
    panel.innerHTML = `<p class="tg-hint">Click any node on the path to focus on it.</p>`;
  }

  $('button[name="go"]').addEventListener("click", () => {
    const a = lookup($('input[name="from"]').value), b = lookup($('input[name="to"]').value);
    if (!a || !b) { pathOut.textContent = "Pick two terms from the list."; return; }
    const path = findPath("t:" + a.id, "t:" + b.id);
    if (!path) { pathOut.textContent = "These two terms are not connected through the subjects currently shown."; return; }
    showPath(path);
  });
  $('input[name="find"]').addEventListener("change", (ev) => {
    const t = lookup(ev.target.value);
    if (t) focus("t:" + t.id);
  });
  $('button[name="back"]').addEventListener("click", () => {
    history.replaceState(null, "", location.pathname + location.search);
    pathOut.textContent = "";
    focusId = null;
    panel.innerHTML = `<p class="tg-hint">Click a term or a post to focus on it.</p>`;
    overview();
  });
  $('button[name="fit"]').addEventListener("click", () => {
    if (mode === "overview") fitTo(ovNodes.concat(regionPoints()));
    else fitTo(gNodes.selectAll(".tg-node").data(), 450, 1.6, 240);
  });
  $('input[name="hop2"]').addEventListener("change", () => { if (mode === "focus" && focusId) focus(focusId); });
  for (const box of el.querySelectorAll(".tg-overview-controls input[type=checkbox]")) {
    box.addEventListener("change", () => {
      if (subj.has(box.value)) box.checked ? activeSubjects.add(box.value) : activeSubjects.delete(box.value);
      if (mode === "focus" && focusId) focus(focusId);
      else if (mode === "overview") overview(true);
    });
  }
  el.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && mode !== "overview") $('button[name="back"]').click();
  });

  overview("instant");

  // Open a term from the URL hash (term pages link to graph/#<id>).
  const fromHash = () => {
    const id = decodeURIComponent(location.hash.slice(1));
    if (nodeById.has("t:" + id) && focusId !== "t:" + id) focus("t:" + id);
  };
  fromHash();
  window.addEventListener("hashchange", fromHash);

  return el;
}
