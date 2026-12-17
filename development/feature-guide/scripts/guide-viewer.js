/* feature-guide viewer: numbered/original/side-by-side views, stroke width, legend highlight,
 * click-through capture states and the flow tab. Inlined into the guide by build-guide.py. */
(function () {
  "use strict";
  const data = JSON.parse(document.getElementById("fg-data").textContent);
  const SHOTS = data.shots;
  const ORDER = data.order;
  const motionQuery = window.matchMedia ? matchMedia("(prefers-reduced-motion: reduce)") : null;
  const reduced = () => !!(motionQuery && motionQuery.matches);
  const STORE = "feature-guide:stroke";
  const GO_ICON = '<svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M5 3l5 5-5 5" ' +
    'fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const caption = (name) => (SHOTS[name] ? SHOTS[name].caption : name);

  function animate(el, cls) {
    if (reduced() || !el) return;
    el.classList.remove(cls);
    void el.offsetWidth;
    el.classList.add(cls);
    el.addEventListener("animationend", () => el.classList.remove(cls), { once: true });
  }

  // Clean copies of every pane, taken before anything changes, so a state can be shown anywhere.
  const source = new Map();
  $$(".frame").forEach((f) => source.set(f.dataset.shot, $(".pane", f).cloneNode(true)));
  $$("template[data-state]").forEach((t) => source.set(t.dataset.state, t.content.querySelector(".pane")));
  const paneOf = (name) => (source.has(name) ? source.get(name).cloneNode(true) : null);

  // A hidden state is explained under the section of the first body capture that leads to it.
  const home = {};
  ORDER.forEach((name) => { if (SHOTS[name].section) home[name] = name; });
  for (let changed = true; changed;) {
    changed = false;
    ORDER.forEach((name) => {
      if (!home[name]) return;
      SHOTS[name].links.forEach((l) => {
        if (SHOTS[l.go] && !home[l.go]) { home[l.go] = home[name]; changed = true; }
      });
    });
  }
  const sectionLabel = (name) => {
    const h = home[name] && SHOTS[home[name]];
    return h ? `${h.section}. ${h.sectionTitle}` : "";
  };

  // --- stroke ---------------------------------------------------------------------------
  const strokeSelect = $(".stroke select");
  const setStroke = (v) => document.documentElement.style.setProperty("--fg-stroke", v + "px");
  if (strokeSelect) {
    try {
      const saved = localStorage.getItem(STORE);
      if (saved && $$("option", strokeSelect).some((o) => o.value === saved)) strokeSelect.value = saved;
    } catch (e) { /* storage blocked */ }
    setStroke(strokeSelect.value);
    strokeSelect.addEventListener("change", () => {
      setStroke(strokeSelect.value);
      try { localStorage.setItem(STORE, strokeSelect.value); } catch (e) { /* storage blocked */ }
    });
  }

  // --- segmented controls ---------------------------------------------------------------
  function syncSeg(seg) {
    let thumb = $(".thumb", seg);
    if (!thumb) { thumb = document.createElement("span"); thumb.className = "thumb"; seg.prepend(thumb); }
    const on = $('button[aria-pressed="true"]', seg);
    if (on && on.offsetWidth) { thumb.style.left = on.offsetLeft + "px"; thumb.style.width = on.offsetWidth + "px"; }
  }
  function press(seg, btn) {
    $$("button", seg).forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
    syncSeg(seg);
  }
  $$(".seg").forEach(syncSeg);

  // --- frames in the guide ----------------------------------------------------------------
  let view = "ann";
  const frames = $$(".frame");
  frames.forEach((f) => {
    f.stack = [f.dataset.shot];
    const nav = document.createElement("div");
    nav.className = "framenav";
    nav.hidden = true;
    f.appendChild(nav);
  });
  const current = (f) => f.stack[f.stack.length - 1];

  function tagged(pane, text) {
    const t = document.createElement("span");
    t.className = "tag";
    t.textContent = text;
    pane.appendChild(t);
    return pane;
  }

  function renderFrame(f) {
    const name = current(f);
    const stage = $(".stage", f);
    const pane = paneOf(name);
    if (!pane) return;
    stage.textContent = "";
    const measured = SHOTS[name] && SHOTS[name].measured;
    if (view === "both" && measured) {
      const raw = pane.cloneNode(true);
      raw.classList.add("raw");
      stage.append(tagged(raw, "원본"), tagged(pane, "번호 표시"));
      stage.classList.add("both");
    } else {
      if (view === "raw") pane.classList.add("raw");
      stage.append(pane);
      stage.classList.remove("both");
    }
    renderNav(f);
  }

  function renderNav(f) {
    const nav = $(".framenav", f);
    const moved = f.stack.length > 1;
    nav.hidden = !moved;
    if (!moved) { nav.textContent = ""; return; }
    const name = current(f);
    const own = SHOTS[f.dataset.shot].section;
    const target = SHOTS[name];
    const explain = target && target.section && target.section !== own
      ? `<a href="#s${String(target.section).padStart(2, "0")}">설명 보기</a>` : "";
    nav.innerHTML = `<span class="now">지금 화면: ${esc(caption(name))}</span>` +
      '<button type="button" data-act="back">← 이전</button>' +
      '<button type="button" data-act="reset">처음 상태</button>' + explain;
  }

  function renderLegend(section) {
    const box = $(".legend", section);
    if (!box) return;
    const original = $("ol.callouts", box);
    let note = $(".state-legend", box);
    const moved = $$(".frame", section).filter((f) => f.stack.length > 1);
    const last = moved.includes(section.lastMoved) ? section.lastMoved : moved[moved.length - 1];
    if (!last) {
      if (note) note.remove();
      original.hidden = false;
      return;
    }
    if (!note) { note = document.createElement("div"); note.className = "state-legend"; box.appendChild(note); }
    original.hidden = true;
    note.innerHTML = `<p class="state-note">지금 화면: <b>${esc(caption(current(last)))}</b></p>` +
      legendHtml(SHOTS[current(last)]);
    animate(note, "fade");
  }

  function legendHtml(shot) {
    if (!shot || !shot.legend) return '<p class="none">이 화면에는 설명이 따로 없습니다.</p>';
    return '<ol class="callouts">' + shot.legend.map((c) =>
      `<li data-n="${esc(c.n)}"><span class="badge" style="--c:${esc(c.color)}">${esc(c.n)}</span>` +
      `<span>${esc(c.text)}</span></li>`).join("") + "</ol>";
  }

  function goFrame(f, name, push) {
    if (push) f.stack.push(name);
    renderFrame(f);
    animate($(".stage", f), "fade");
    const section = f.closest("section");
    section.lastMoved = f;
    renderLegend(section);
  }

  frames.forEach(renderFrame);

  // --- clicks, hover ----------------------------------------------------------------------
  document.addEventListener("click", (e) => {
    const hot = e.target.closest(".hot");
    if (hot) {
      const f = hot.closest(".frame");
      if (f) goFrame(f, hot.dataset.go, true);
      else if (hot.closest(".fg-modal")) previewGo(hot.dataset.go);
      return;
    }
    const act = e.target.closest(".framenav [data-act]");
    if (act) {
      const f = act.closest(".frame");
      if (act.dataset.act === "back" && f.stack.length > 1) f.stack.pop();
      if (act.dataset.act === "reset") f.stack = [f.dataset.shot];
      goFrame(f, null, false);
      return;
    }
    const viewBtn = e.target.closest(".seg [data-view]");
    if (viewBtn) {
      view = viewBtn.dataset.view;
      press(viewBtn.parentElement, viewBtn);
      frames.forEach((f) => { renderFrame(f); animate($(".stage", f), "fade"); });
      return;
    }
    const tabBtn = e.target.closest(".seg [data-tab]");
    if (tabBtn) showTab(tabBtn.dataset.tab, true);
  });

  function highlight(scope, n) {
    $$(".pane", scope).forEach((p) => {
      p.classList.toggle("dim", n !== null);
      $$("[data-n]", p).forEach((el) => el.classList.toggle("hl", n !== null && el.dataset.n === n));
    });
    $$(".callouts li", scope).forEach((li) => li.classList.toggle("hl", n !== null && li.dataset.n === n));
  }
  document.addEventListener("mouseover", (e) => {
    const hit = e.target.closest(".callouts li[data-n], .bdg[data-n], .hot[data-n], .actions button[data-n]");
    const scope = e.target.closest("section.sec, .fg-dialog");
    if (!scope) return;
    highlight(scope, hit ? hit.dataset.n : null);
  });

  // --- tabs -------------------------------------------------------------------------------
  const guideView = $(".view-guide");
  const flowView = $(".view-flow");
  let flowBuilt = false;
  function showTab(tab, user) {
    const flow = tab === "flow";
    if (flow && !flowBuilt) { buildFlow(); flowBuilt = true; }
    document.body.classList.toggle("tab-flow", flow);
    guideView.hidden = flow;
    flowView.hidden = !flow;
    const seg = $('.seg[data-group="tab"]');
    if (seg) press(seg, $(`[data-tab="${tab}"]`, seg));
    $$(".seg").forEach(syncSeg);
    if (flow) drawEdges();
    animate(flow ? flowView : guideView, "rise");
    if (user && history.replaceState) history.replaceState(null, "", flow ? "#flow" : location.pathname + location.search);
  }

  // --- flow -------------------------------------------------------------------------------
  const edges = [];
  ORDER.forEach((from) => SHOTS[from].links.forEach((l) => {
    if (SHOTS[l.go]) edges.push({ from, to: l.go, n: l.n, color: l.color });
  }));
  const groups = [];   // { label, title, nodes (flow order), level, grid }
  const where = {};    // name -> { group, index }

  function components() {
    const parent = {};
    const findRoot = (x) => (parent[x] === x ? x : (parent[x] = findRoot(parent[x])));
    edges.forEach((e) => { parent[e.from] = parent[e.from] || e.from; parent[e.to] = parent[e.to] || e.to; });
    edges.forEach((e) => { parent[findRoot(e.from)] = findRoot(e.to); });
    const comps = {};
    ORDER.forEach((name) => {
      if (!(name in parent)) return;
      const r = findRoot(name);
      (comps[r] = comps[r] || []).push(name);
    });
    return Object.values(comps).sort((a, b) => ORDER.indexOf(a[0]) - ORDER.indexOf(b[0]));
  }

  function levels(nodes) {
    const set = new Set(nodes);
    const level = {};
    const incoming = new Set(edges.filter((e) => set.has(e.to) && e.from !== e.to).map((e) => e.to));
    let queue = nodes.filter((n) => !incoming.has(n));
    if (!queue.length) queue = [nodes[0]];
    for (;;) {
      queue.forEach((n) => { if (!(n in level)) level[n] = 0; });
      while (queue.length) {
        const n = queue.shift();
        edges.filter((e) => e.from === n && set.has(e.to) && !(e.to in level)).forEach((e) => {
          level[e.to] = level[n] + 1;
          queue.push(e.to);
        });
      }
      const rest = nodes.filter((n) => !(n in level));
      if (!rest.length) break;
      queue = [rest[0]];
    }
    return level;
  }

  function card(name) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "card";
    btn.dataset.shot = name;
    const pane = paneOf(name);
    if (pane) {
      $$(".hot", pane).forEach((h) => h.setAttribute("tabindex", "-1"));
      const vw = parseFloat(getComputedStyle(pane).getPropertyValue("--vw")) || parseFloat(pane.style.getPropertyValue("--vw"));
      if (vw && vw < 800) pane.classList.add("mobile");
      btn.appendChild(pane);
    }
    const cap = document.createElement("span");
    cap.className = "cap";
    cap.textContent = caption(name);
    btn.appendChild(cap);
    btn.setAttribute("aria-label", caption(name) + " 미리보기");
    btn.addEventListener("click", () => openPreview(name));
    return btn;
  }

  function buildFlow() {
    const comps = components();
    const linked = new Set(comps.flat());
    comps.forEach((nodes, gi) => {
      const level = levels(nodes);
      const cols = Math.max(...nodes.map((n) => level[n])) + 1;
      const columns = Array.from({ length: cols }, (_, c) => nodes.filter((n) => level[n] === c));
      const first = nodes.find((n) => SHOTS[n].section) || nodes[0];
      const g = { label: `흐름 ${gi + 1}`, title: caption(first), nodes: columns.flat(), level };
      const wrap = document.createElement("section");
      wrap.className = "flow-group";
      wrap.innerHTML = `<h3>${esc(g.label)} · ${esc(g.title)}</h3><div class="flow-scroll"><div class="flow-grid"></div></div>`;
      const grid = $(".flow-grid", wrap);
      grid.style.gridTemplateColumns = `repeat(${cols}, 220px)`;
      columns.forEach((col, c) => col.forEach((n, r) => {
        const el = card(n);
        el.style.gridColumn = String(c + 1);
        el.style.gridRow = String(r + 1);
        grid.appendChild(el);
      }));
      g.grid = grid;
      groups.push(g);
      flowView.appendChild(wrap);
    });
    const loose = ORDER.filter((n) => !linked.has(n));
    if (loose.length) {
      const g = { label: "연결 없는 화면", title: "", nodes: loose, level: null };
      const wrap = document.createElement("section");
      wrap.className = "flow-group";
      wrap.innerHTML = '<h3>연결 없는 화면</h3><div class="flow-scroll"><div class="flow-grid left"></div></div>';
      const grid = $(".flow-grid", wrap);
      grid.style.gridTemplateColumns = `repeat(${Math.min(loose.length, 6)}, 220px)`;
      loose.forEach((n) => grid.appendChild(card(n)));
      groups.push(g);
      flowView.appendChild(wrap);
    }
    if (!groups.length) flowView.innerHTML = '<p class="flow-empty">연결된 화면이 없습니다.</p>';
    groups.forEach((g, gi) => g.nodes.forEach((n, i) => { where[n] = { group: gi, index: i }; }));
  }

  function drawEdges() {
    groups.forEach((g) => {
      if (!g.grid || g.level === null) return;
      const old = $(".flow-edges", g.grid);
      if (old) old.remove();
      const box = g.grid.getBoundingClientRect();
      if (!box.width) return;
      const ns = "http://www.w3.org/2000/svg";
      const svg = document.createElementNS(ns, "svg");
      svg.setAttribute("class", "flow-edges");
      svg.setAttribute("width", box.width);
      svg.setAttribute("height", box.height);
      const rect = (n) => {
        const r = $(`.card[data-shot="${CSS.escape(n)}"]`, g.grid).getBoundingClientRect();
        return { x: r.left - box.left, y: r.top - box.top, w: r.width, h: r.height };
      };
      edges.filter((e) => e.from in g.level && e.to in g.level).forEach((e) => {
        const a = rect(e.from);
        const b = rect(e.to);
        const lf = g.level[e.from], lt = g.level[e.to];
        const forward = lt > lf;
        const ya = a.y + Math.min(a.h / 2, 80), yb = b.y + Math.min(b.h / 2, 80);
        let d;
        if (forward) {
          // right edge of the source to the left edge of a later column
          const x1 = a.x + a.w, x2 = b.x, dx = Math.max(30, (x2 - x1) / 2);
          d = `M${x1},${ya} C${x1 + dx},${ya} ${x2 - dx},${yb} ${x2},${yb}`;
        } else if (lt < lf) {
          // back to an earlier column: left edge of the source to the right edge of the target
          const x1 = a.x, x2 = b.x + b.w, dx = Math.max(30, (x1 - x2) / 2);
          d = `M${x1},${ya + 14} C${x1 - dx},${ya + 14} ${x2 + dx},${yb + 14} ${x2},${yb + 14}`;
        } else {
          // same column: bulge out to the right
          const x = Math.max(a.x + a.w, b.x + b.w), bulge = 44 + (e.from === e.to ? 10 : 0);
          d = `M${a.x + a.w},${ya} C${x + bulge},${ya} ${x + bulge},${yb + (e.from === e.to ? 24 : 0)} ${b.x + b.w},${yb + (e.from === e.to ? 24 : 0)}`;
        }
        const path = document.createElementNS(ns, "path");
        path.setAttribute("d", d);
        path.setAttribute("marker-end", "url(#fg-arrow)");
        if (!forward) path.setAttribute("class", "back");
        svg.appendChild(path);
        const len = path.getTotalLength ? path.getTotalLength() : 0;
        const mid = len ? path.getPointAtLength(len / 2) : { x: 0, y: 0 };
        const lbl = document.createElementNS(ns, "g");
        lbl.setAttribute("class", "lbl");
        lbl.setAttribute("transform", `translate(${mid.x},${mid.y})`);
        lbl.innerHTML = e.n !== null
          ? `<circle r="10" fill="${esc(e.color)}"/><text y="4">${esc(e.n)}</text>`
          : `<circle r="10" fill="#3e63dd"/><path d="M-2,-4 L2,0 L-2,4" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`;
        svg.appendChild(lbl);
      });
      const defs = document.createElementNS(ns, "defs");
      defs.innerHTML = '<marker id="fg-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" ' +
        'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="currentColor"/></marker>';
      svg.prepend(defs);
      svg.style.color = getComputedStyle(document.body).getPropertyValue("--muted") || "#888";
      g.grid.prepend(svg);
      const scroll = g.grid.parentElement;
      g.grid.classList.toggle("left", g.grid.scrollWidth > scroll.clientWidth);
    });
  }
  let resizeTimer = 0;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      $$(".seg").forEach(syncSeg);
      if (document.body.classList.contains("tab-flow")) drawEdges();
    }, 120);
  });

  // --- preview ----------------------------------------------------------------------------
  let modal = null;
  let stack = [];
  function ensureModal() {
    if (modal) return modal;
    modal = document.createElement("div");
    modal.className = "fg-modal";
    modal.hidden = true;
    modal.innerHTML = '<div class="fg-dialog" role="dialog" aria-modal="true" aria-labelledby="fg-title">' +
      '<header><h3 id="fg-title"></h3><span class="pos"></span>' +
      '<button type="button" data-act="back" hidden>← 뒤로</button>' +
      '<button type="button" data-act="close" aria-label="닫기">✕</button></header>' +
      '<div class="fg-body"><div class="fg-shot"></div><aside class="fg-panel"></aside></div>' +
      '<button type="button" class="fg-nav prev" data-act="prev" aria-label="이전 화면">‹</button>' +
      '<button type="button" class="fg-nav next" data-act="next" aria-label="다음 화면">›</button></div>';
    document.body.appendChild(modal);
    modal.addEventListener("click", (e) => {
      if (e.target === modal) return closePreview();
      const act = e.target.closest("[data-act]");
      if (act) {
        const a = act.dataset.act;
        if (a === "close") closePreview();
        if (a === "back" && stack.length > 1) { stack.pop(); renderPreview("fade"); }
        if (a === "prev") step(-1);
        if (a === "next") step(1);
        if (a === "go") previewGo(act.dataset.go);
      }
    });
    modal.addEventListener("mouseover", (e) => {
      const action = e.target.closest(".actions button[data-go]");
      $$(".fg-shot .hot", modal).forEach((h) => h.classList.toggle("hl", !!action && h.dataset.go === action.dataset.go));
      if (action && action.dataset.n) highlight($(".fg-dialog", modal), action.dataset.n);
    });
    document.addEventListener("keydown", (e) => {
      if (modal.hidden) return;
      if (e.key === "Escape") closePreview();
      if (e.key === "ArrowLeft") step(-1);
      if (e.key === "ArrowRight") step(1);
    });
    return modal;
  }

  function openPreview(name) {
    ensureModal();
    stack = [name];
    modal.hidden = false;
    renderPreview(null);
    animate($(".fg-dialog", modal), "rise");
    $('[data-act="close"]', modal).focus();
  }
  function closePreview() {
    if (!modal || modal.hidden) return;
    const dialog = $(".fg-dialog", modal);
    if (reduced()) { modal.hidden = true; return; }
    dialog.classList.add("sink");
    dialog.addEventListener("animationend", () => { dialog.classList.remove("sink"); modal.hidden = true; }, { once: true });
  }
  function previewGo(name) { stack.push(name); renderPreview("fade"); }
  function step(delta) {
    const at = where[stack[stack.length - 1]] || where[stack[0]];
    if (!at) return;
    const nodes = groups[at.group].nodes;
    const next = nodes[at.index + delta];
    if (!next) return;
    stack = [next];
    renderPreview(delta > 0 ? "from-right" : "from-left");
  }

  function renderPreview(anim) {
    const name = stack[stack.length - 1];
    const shot = SHOTS[name];
    $("#fg-title", modal).textContent = caption(name);
    const at = where[name];
    const g = at ? groups[at.group] : null;
    $(".pos", modal).textContent = g ? `${g.label} · ${at.index + 1}/${g.nodes.length}` : "";
    $('[data-act="back"]', modal).hidden = stack.length < 2;
    $('[data-act="prev"]', modal).disabled = !at || at.index === 0;
    $('[data-act="next"]', modal).disabled = !at || at.index === g.nodes.length - 1;
    const holder = $(".fg-shot", modal);
    holder.textContent = "";
    const pane = paneOf(name);
    if (pane) holder.appendChild(pane);
    const links = shot ? shot.links : [];
    const actions = links.length ? '<div class="actions"><h4>액션</h4><ul>' + links.map((l) =>
      `<li><button type="button" data-act="go" data-go="${esc(l.go)}"${l.n !== null ? ` data-n="${esc(l.n)}"` : ""}>` +
      (l.n !== null ? `<span class="badge" style="--c:${esc(l.color)}">${esc(l.n)}</span>` : `<span class="go-icon">${GO_ICON}</span>`) +
      `<span>${esc(caption(l.go))}</span></button></li>`).join("") + "</ul></div>" : "";
    const sect = sectionLabel(name);
    $(".fg-panel", modal).innerHTML = (sect ? `<p class="sect">${esc(sect)}</p>` : "") +
      "<h4>설명</h4>" + legendHtml(shot) + actions;
    if (anim) animate(holder, anim);
  }

  if ($('.seg[data-group="tab"]')) {
    if (location.hash === "#flow") showTab("flow", false);
    window.addEventListener("hashchange", () => {
      const flow = location.hash === "#flow";
      if (flow !== document.body.classList.contains("tab-flow")) showTab(flow ? "flow" : "guide", false);
    });
  }
})();
