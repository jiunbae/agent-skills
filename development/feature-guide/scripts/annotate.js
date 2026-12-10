/*
 * feature-guide annotate.js — draw numbered boxes over UI elements before a screenshot.
 *
 * Inject into the page, then call window.featureGuide.annotate(targets):
 *
 *   await page.addScriptTag({ path: "scripts/annotate.js" });
 *   const result = await page.evaluate(
 *     (t) => window.featureGuide.annotate(t),
 *     [{ n: 1, selector: "#save", label: "Save" }, { n: 2, text: "Export" }],
 *   );
 *   await page.screenshot({ path: "pc-01-editor.png" });
 *   await page.evaluate(() => window.featureGuide.clear());
 *
 * Each target is { n, selector?, label?, text? }. An element is looked up by the CSS
 * selector first, then by aria-label (`label`), then by its visible text (`text`, or
 * `label` again). Only visible elements count. A capture takes 2–6 targets. Scroll the
 * page so every target is on screen before calling; `{ scroll: true }` only scrolls the
 * first target into view.
 *
 * Returns { viewport, annotations: [{ n, found_by, box }], missing: [{ n, tried }] }
 * with boxes in CSS pixels relative to the viewport, ready to save as JSON beside the PNG.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.featureGuide = api;
})(typeof window !== "undefined" ? window : null, function () {
  const LAYER_ID = "feature-guide-annotations";
  const MIN_TARGETS = 2;
  const MAX_TARGETS = 6;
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

  function firstVisible(list, win) {
    for (const el of list) if (isVisible(el, win)) return el;
    return null;
  }

  function cssEscape(value) {
    return String(value).replace(/["\\]/g, "\\$&");
  }

  function byText(doc, win, wanted) {
    const target = normalize(wanted);
    if (!target) return null;
    let exact = null;
    let partial = null;
    for (const el of doc.querySelectorAll(TEXT_CANDIDATES)) {
      if (!isVisible(el, win)) continue;
      const own = normalize(el.innerText !== undefined ? el.innerText : el.textContent);
      const value = normalize(el.value);
      const area = (() => {
        const r = el.getBoundingClientRect();
        return r.width * r.height;
      })();
      if (own === target || value === target) {
        if (!exact || area < exact.area) exact = { el, area };
      } else if (own.includes(target)) {
        if (!partial || area < partial.area) partial = { el, area };
      }
    }
    return (exact || partial || { el: null }).el;
  }

  function find(target, doc, win) {
    const tried = [];
    if (target.selector) {
      tried.push("selector");
      let list = [];
      try {
        list = Array.from(doc.querySelectorAll(target.selector));
      } catch (err) {
        list = [];
      }
      const el = firstVisible(list, win);
      if (el) return { el, found_by: "selector", tried };
    }
    if (target.label) {
      tried.push("aria-label");
      const el = firstVisible(
        Array.from(doc.querySelectorAll(`[aria-label="${cssEscape(target.label)}"]`)),
        win,
      );
      if (el) return { el, found_by: "aria-label", tried };
    }
    const text = target.text || target.label;
    if (text) {
      tried.push("text");
      const el = byText(doc, win, text);
      if (el) return { el, found_by: "text", tried };
    }
    return { el: null, found_by: null, tried };
  }

  function validate(targets) {
    if (!Array.isArray(targets)) throw new Error("targets must be an array");
    if (targets.length < MIN_TARGETS || targets.length > MAX_TARGETS) {
      throw new Error(`a capture takes ${MIN_TARGETS}-${MAX_TARGETS} targets, got ${targets.length}`);
    }
    const seen = new Set();
    for (const t of targets) {
      if (!Number.isInteger(t.n) || t.n < 1) throw new Error("each target needs a positive integer n");
      if (seen.has(t.n)) throw new Error(`duplicate number ${t.n}`);
      if (!t.selector && !t.label && !t.text) throw new Error(`target ${t.n} needs selector, label or text`);
      seen.add(t.n);
    }
  }

  function clear(doc) {
    doc = doc || (typeof document !== "undefined" ? document : null);
    const old = doc && doc.getElementById ? doc.getElementById(LAYER_ID) : null;
    if (old && old.parentNode) old.parentNode.removeChild(old);
  }

  function draw(doc, annotations, options) {
    const color = options.color || "#ff3b30";
    const layer = doc.createElement("div");
    layer.id = LAYER_ID;
    layer.setAttribute("aria-hidden", "true");
    layer.style.cssText =
      "position:fixed;inset:0;pointer-events:none;z-index:2147483647;font:600 14px/1 system-ui,sans-serif";
    for (const a of annotations) {
      const pad = 4;
      const box = doc.createElement("div");
      box.style.cssText =
        `position:fixed;left:${a.box.x - pad}px;top:${a.box.y - pad}px;` +
        `width:${a.box.width + pad * 2}px;height:${a.box.height + pad * 2}px;` +
        `border:3px solid ${color};border-radius:8px;box-sizing:border-box`;
      const badge = doc.createElement("div");
      badge.textContent = String(a.n);
      const bx = Math.max(2, a.box.x - pad - 13);
      const by = Math.max(2, a.box.y - pad - 13);
      badge.style.cssText =
        `position:fixed;left:${bx}px;top:${by}px;width:26px;height:26px;border-radius:13px;` +
        `background:${color};color:#fff;display:flex;align-items:center;justify-content:center;` +
        "box-shadow:0 1px 3px rgba(0,0,0,.35)";
      layer.appendChild(box);
      layer.appendChild(badge);
    }
    doc.body.appendChild(layer);
  }

  function annotate(targets, options) {
    options = options || {};
    const doc = options.document || document;
    const win = options.window || (typeof window !== "undefined" ? window : null);
    validate(targets);
    clear(doc);
    const annotations = [];
    const missing = [];
    for (const t of targets) {
      const hit = find(t, doc, win);
      if (!hit.el) {
        missing.push({ n: t.n, tried: hit.tried });
        continue;
      }
      if (options.scroll === true && annotations.length === 0 && typeof hit.el.scrollIntoView === "function") {
        hit.el.scrollIntoView({ block: "center", inline: "nearest" });
      }
      const r = hit.el.getBoundingClientRect();
      annotations.push({
        n: t.n,
        found_by: hit.found_by,
        box: {
          x: Math.round(r.left),
          y: Math.round(r.top),
          width: Math.round(r.width),
          height: Math.round(r.height),
        },
      });
    }
    if (options.draw !== false && annotations.length) draw(doc, annotations, options);
    return {
      viewport: win ? { width: win.innerWidth, height: win.innerHeight } : null,
      annotations,
      missing,
    };
  }

  return { annotate, clear, find, validate, LAYER_ID };
});
