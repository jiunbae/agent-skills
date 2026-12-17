/*
 * feature-guide annotate.js — find UI elements and lay out numbered boxes for a capture.
 *
 * Inject into the page, then either measure (the default for HTML guides) or draw:
 *
 *   await page.addScriptTag({ path: "scripts/annotate.js" });
 *   const targets = [{ n: 1, selector: "[data-testid=save]" }, { n: 2, label: "Export" },
 *                    { text: "Comments 3", go: "pc-02-editor.comments" }];
 *
 *   // measure: nothing is drawn. Take a clean screenshot; build-guide.py draws the boxes
 *   // over it, so readers can switch between numbered, original and side-by-side views.
 *   const layout = await page.evaluate((t) => window.featureGuide.measure(t), targets);
 *   fs.writeFileSync("captures/pc-02-editor.json", JSON.stringify(layout, null, 2));
 *   await page.screenshot({ path: "captures/pc-02-editor.png" });
 *
 *   // draw: the same boxes are painted into the page, for a flat image (chat, wiki).
 *   await page.evaluate((t) => window.featureGuide.annotate(t, { stroke: 2.5 }), targets);
 *   await page.screenshot({ path: "flat/pc-02-editor.png" });
 *   await page.evaluate(() => window.featureGuide.clear());
 *
 * Target fields — the element is looked up by `selector`, then aria-label (`label`), then
 * visible text (`text`, or `label` again); only visible elements count.
 *   n        number shown in the badge. Its colour is PALETTE[n - 1]; the guide's legend uses
 *            the same colour. Omit n on a target that has `go` to make a click area only.
 *   index    which visible match to take (default 0)
 *   up       climb this many parents from the match, to box a whole row or card
 *   rect     [x, y, width, height] in viewport CSS px, when no lookup finds the right element
 *   pad      space around the element in px (default 4; 0 or less for adjacent rows)
 *   go       name of another capture (file name without extension) that this area opens,
 *            for example "pc-02-editor.comments". The guide turns it into a clickable area
 *            and the flow tab draws it as an arrow.
 *   color    palette index override (0-based) when two numbers must look alike
 * A capture takes 2–6 numbered targets (`{ min: 0 }` allows fewer, for a state capture).
 *
 * Both calls return
 *   { mode: "measure" | "drawn", viewport: { width, height },
 *     annotations: [{ n, found_by, color, box: { x, y, width, height }, badge: { x, y, at }, go? }],
 *     regions: [{ go, found_by, box }], missing: [{ n?, go?, tried }] }
 * with boxes (padding included) in viewport CSS px. badge.at is "l" when the badge sits just
 * outside the box's left edge at (x, y), or "c" when it is centred on (x, y), a box corner.
 * Scroll so every target is on screen before calling; `{ scroll: true }` scrolls the first
 * target into view. No network calls and no app state changes; clear() removes the drawing.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.featureGuide = api;
})(typeof window !== "undefined" ? window : null, function () {
  const LAYER_ID = "feature-guide-annotations";
  const MIN_TARGETS = 2;
  const MAX_TARGETS = 6;
  const PALETTE = ["#e5484d", "#3e63dd", "#30a46c", "#f76b15", "#8e4ec6", "#12a594", "#d6409f",
                   "#978365", "#5b5bd6"];
  const BADGE_R = 12;
  const BADGE_GAP = 38;
  const TEXT_CANDIDATES =
    "button,a,[role],label,summary,h1,h2,h3,h4,h5,h6,th,td,li,p,span,div,input,select,textarea";

  function normalize(text) {
    return String(text || "").replace(/\s+/g, " ").trim().toLowerCase();
  }

  function isVisible(el, win) {
    if (!el || typeof el.getBoundingClientRect !== "function") return false;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
    const style = win && win.getComputedStyle ? win.getComputedStyle(el) : null;
    if (style && (style.visibility === "hidden" || style.display === "none" || style.opacity === "0")) {
      return false;
    }
    return true;
  }

  function visibleList(list, win) {
    return list.filter((el) => isVisible(el, win));
  }

  function cssEscape(value) {
    return String(value).replace(/["\\]/g, "\\$&");
  }

  function byText(doc, win, wanted, index) {
    const target = normalize(wanted);
    if (!target) return null;
    const exact = [];
    const partial = [];
    for (const el of doc.querySelectorAll(TEXT_CANDIDATES)) {
      if (!isVisible(el, win)) continue;
      const own = normalize(el.innerText !== undefined ? el.innerText : el.textContent);
      const value = normalize(el.value);
      const r = el.getBoundingClientRect();
      const hit = { el, area: r.width * r.height };
      if (own === target || value === target) exact.push(hit);
      else if (own.includes(target)) partial.push(hit);
    }
    // The smallest element is the most specific; index picks among equally good matches.
    const pick = (hits) => {
      if (!hits.length) return null;
      if (!index) return hits.reduce((a, b) => (b.area < a.area ? b : a)).el;
      const leaves = hits.filter((h) => !hits.some((o) => o !== h && contains(h.el, o.el)));
      return (leaves[index] || {}).el || null;
    };
    return pick(exact) || pick(partial);
  }

  function contains(outer, inner) {
    return typeof outer.contains === "function" ? outer !== inner && outer.contains(inner) : false;
  }

  function climb(el, up) {
    for (let k = 0; el && k < (up || 0); k++) el = el.parentElement || el;
    return el;
  }

  function find(target, doc, win) {
    const tried = [];
    const index = target.index || 0;
    if (target.selector) {
      tried.push("selector");
      let list = [];
      try {
        list = Array.from(doc.querySelectorAll(target.selector));
      } catch (err) {
        list = [];
      }
      const el = visibleList(list, win)[index];
      if (el) return { el: climb(el, target.up), found_by: "selector", tried };
    }
    if (target.label) {
      tried.push("aria-label");
      const list = Array.from(doc.querySelectorAll(`[aria-label="${cssEscape(target.label)}"]`));
      const el = visibleList(list, win)[index];
      if (el) return { el: climb(el, target.up), found_by: "aria-label", tried };
    }
    const text = target.text || target.label;
    if (text) {
      tried.push("text");
      const el = byText(doc, win, text, index);
      if (el) return { el: climb(el, target.up), found_by: "text", tried };
    }
    return { el: null, found_by: null, tried };
  }

  function validate(targets, options) {
    const min = options && Number.isInteger(options.min) ? options.min : MIN_TARGETS;
    if (!Array.isArray(targets)) throw new Error("targets must be an array");
    const numbered = targets.filter((t) => t && t.n !== undefined && t.n !== null);
    if (numbered.length < min || numbered.length > MAX_TARGETS) {
      throw new Error(`a capture takes ${min}-${MAX_TARGETS} numbered targets, got ${numbered.length}`);
    }
    const seen = new Set();
    for (const t of targets) {
      const name = t.n !== undefined && t.n !== null ? `target ${t.n}` : `go target ${t.go}`;
      if (t.n !== undefined && t.n !== null) {
        if (!Number.isInteger(t.n) || t.n < 1) throw new Error("n must be a positive integer");
        if (seen.has(t.n)) throw new Error(`duplicate number ${t.n}`);
        seen.add(t.n);
      } else if (!t.go) {
        throw new Error("a target without n needs go");
      }
      if (t.go !== undefined && !/^[\w.-]+$/.test(String(t.go))) throw new Error(`${name}: bad go name`);
      if (t.rect !== undefined && !(Array.isArray(t.rect) && t.rect.length === 4 && t.rect.every(Number.isFinite))) {
        throw new Error(`${name}: rect must be [x, y, width, height]`);
      }
      if (!t.selector && !t.label && !t.text && !t.rect) throw new Error(`${name} needs selector, label, text or rect`);
    }
  }

  function clear(doc) {
    doc = doc || (typeof document !== "undefined" ? document : null);
    const old = doc && doc.getElementById ? doc.getElementById(LAYER_ID) : null;
    if (old && old.parentNode) old.parentNode.removeChild(old);
  }

  function colorFor(t) {
    const i = Number.isInteger(t.color) ? t.color : t.n - 1;
    return PALETTE[((i % PALETTE.length) + PALETTE.length) % PALETTE.length];
  }

  // Place each badge where it hides nothing: just outside the box's left edge, else on a
  // corner, else further along the top edge. A badge must stay clear of other badges and of
  // other boxes, except a box that encloses this one (a card around its parts).
  function placeBadges(boxes, vw, vh) {
    const placed = [];
    const encloses = (a, b) => a.x <= b.x && a.y <= b.y && a.x + a.width >= b.x + b.width &&
      a.y + a.height >= b.y + b.height;
    const over = (cx, cy, b) => cx > b.x - 6 && cx < b.x + b.width + 6 && cy > b.y - 6 &&
      cy < b.y + b.height + 6;
    const clampX = (x) => Math.min(vw - BADGE_R - 1, Math.max(BADGE_R + 1, x));
    const clampY = (y) => Math.min(vh - BADGE_R - 1, Math.max(BADGE_R + 1, y));
    for (const own of boxes) {
      const b = own.box;
      const free = (cx, cy) => placed.every((p) => Math.hypot(p.cx - cx, p.cy - cy) >= BADGE_GAP) &&
        boxes.every((o) => o === own || encloses(o.box, b) || !over(cx, cy, o.box));
      const midY = b.y + Math.min(b.height / 2, 16);
      const tries = [];
      if (b.x - 2 * BADGE_R - 6 > 0) {
        tries.push({ x: b.x, y: midY, cx: b.x - BADGE_R - 4, cy: midY, at: "l" });
      }
      for (const [x, y] of [[b.x, b.y], [b.x + b.width, b.y], [b.x, b.y + b.height], [b.x + b.width, b.y + b.height]]) {
        tries.push({ x: clampX(x), y: clampY(y), cx: clampX(x), cy: clampY(y), at: "c" });
      }
      let pos = tries.find((t) => free(t.cx, t.cy));
      for (let k = 1; !pos && k < 20; k++) {
        const x = clampX(b.x + k * BADGE_GAP);
        const y = clampY(b.y);
        if (free(x, y)) pos = { x, y, cx: x, cy: y, at: "c" };
      }
      pos = pos || tries[0];
      placed.push(pos);
      own.badge = { x: Math.round(pos.x), y: Math.round(pos.y), at: pos.at };
    }
  }

  function layout(targets, options) {
    const doc = options.document || document;
    const win = options.window || (typeof window !== "undefined" ? window : null);
    validate(targets, options);
    clear(doc);
    const vw = win ? win.innerWidth : 0;
    const vh = win ? win.innerHeight : 0;
    const annotations = [];
    const regions = [];
    const missing = [];
    let scrolled = false;
    for (const t of targets) {
      let r;
      let foundBy = "rect";
      if (t.rect) {
        r = { left: t.rect[0], top: t.rect[1], width: t.rect[2], height: t.rect[3] };
      } else {
        const hit = find(t, doc, win);
        if (!hit.el) {
          const miss = { tried: hit.tried };
          if (t.n !== undefined && t.n !== null) miss.n = t.n;
          if (t.go) miss.go = t.go;
          missing.push(miss);
          continue;
        }
        if (options.scroll === true && !scrolled && typeof hit.el.scrollIntoView === "function") {
          hit.el.scrollIntoView({ block: "center", inline: "nearest" });
          scrolled = true;
        }
        r = hit.el.getBoundingClientRect();
        foundBy = hit.found_by;
      }
      const pad = Number.isFinite(t.pad) ? t.pad : 4;
      const x = Math.max(1, r.left - pad);
      const y = Math.max(1, r.top - pad);
      const right = vw ? Math.min(vw - 1, r.left + r.width + pad) : r.left + r.width + pad;
      const bottom = vh ? Math.min(vh - 1, r.top + r.height + pad) : r.top + r.height + pad;
      const box = { x: Math.round(x), y: Math.round(y), width: Math.round(right - x), height: Math.round(bottom - y) };
      if (box.width <= 0 || box.height <= 0) {
        missing.push(Object.assign({ tried: ["on screen"] }, t.n ? { n: t.n } : {}, t.go ? { go: t.go } : {}));
        continue;
      }
      if (t.n === undefined || t.n === null) {
        regions.push({ go: t.go, found_by: foundBy, box });
        continue;
      }
      const a = { n: t.n, found_by: foundBy, color: colorFor(t), box };
      if (t.go) a.go = t.go;
      annotations.push(a);
    }
    placeBadges(annotations, vw || 1e6, vh || 1e6);
    return { viewport: win ? { width: vw, height: vh } : null, annotations, regions, missing };
  }

  function measure(targets, options) {
    const out = layout(targets, options || {});
    return Object.assign({ mode: "measure" }, out);
  }

  function draw(doc, annotations, stroke) {
    const halo = stroke * 2.4;
    const layer = doc.createElement("div");
    layer.id = LAYER_ID;
    layer.setAttribute("aria-hidden", "true");
    layer.style.cssText = "position:fixed;inset:0;pointer-events:none;z-index:2147483647;" +
      "font:700 13px/1 system-ui,sans-serif";
    // Every box first, then every badge, so no badge ends up under another box.
    for (const a of annotations) {
      const box = doc.createElement("div");
      const inset = (halo - stroke) / 2;
      box.style.cssText =
        `position:fixed;left:${a.box.x}px;top:${a.box.y}px;width:${a.box.width}px;` +
        `height:${a.box.height}px;border:${stroke}px solid ${a.color};border-radius:8px;` +
        `box-sizing:border-box;box-shadow:0 0 0 ${inset}px #fff,inset 0 0 0 ${inset}px #fff`;
      layer.appendChild(box);
    }
    for (const a of annotations) {
      const badge = doc.createElement("div");
      badge.textContent = String(a.n);
      const d = BADGE_R * 2;
      const left = a.badge.at === "l" ? a.badge.x - d - 4 : a.badge.x - BADGE_R;
      badge.style.cssText =
        `position:fixed;left:${left}px;top:${a.badge.y - BADGE_R}px;width:${d}px;height:${d}px;` +
        `border-radius:${BADGE_R}px;background:${a.color};color:#fff;border:2.5px solid #fff;` +
        "box-sizing:border-box;display:flex;align-items:center;justify-content:center";
      layer.appendChild(badge);
    }
    doc.body.appendChild(layer);
  }

  function annotate(targets, options) {
    options = options || {};
    const stroke = options.stroke === undefined ? 2.5 : Number(options.stroke);
    if (!(stroke > 0 && Number.isFinite(stroke))) throw new Error("stroke must be a positive number");
    const doc = options.document || document;
    const out = layout(targets, options);
    if (options.draw !== false && out.annotations.length) draw(doc, out.annotations, stroke);
    return Object.assign({ mode: options.draw === false ? "measure" : "drawn" }, out);
  }

  return { annotate, measure, clear, find, validate, PALETTE, LAYER_ID };
});
