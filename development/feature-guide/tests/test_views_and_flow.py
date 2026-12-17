import base64
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location("build_guide_views", ROOT / "scripts" / "build-guide.py")
build_guide = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = build_guide
SPEC.loader.exec_module(build_guide)

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def measured(annotations, regions=(), caption=None):
    data = {"mode": "measure", "viewport": {"width": 1440, "height": 900}, "missing": [],
            "annotations": [dict({"found_by": "selector", "color": build_guide.palette(a["n"]),
                                  "badge": {"x": a["box"]["x"], "y": a["box"]["y"] + 10, "at": "l"}}, **a)
                            for a in annotations],
            "regions": [dict({"found_by": "text"}, **r) for r in regions]}
    if caption:
        data["caption"] = caption
    return data


BOX = {"x": 100, "y": 100, "width": 80, "height": 30}
BOX2 = {"x": 300, "y": 100, "width": 80, "height": 30}


class ViewsAndFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        cap = self.base / "captures"
        cap.mkdir()
        for name in ("pc-01-editor", "m-01-editor", "pc-01-editor.saved", "pc-01-editor.menu",
                     "pc-02-share", "m-02-share"):
            (cap / f"{name}.png").write_bytes(PNG)
        self.layout("pc-01-editor", measured(
            [{"n": 1, "box": BOX}, {"n": 2, "box": BOX2, "go": "pc-01-editor.saved"}],
            [{"go": "pc-01-editor.menu", "box": {"x": 10, "y": 10, "width": 40, "height": 40}}]))
        self.layout("m-01-editor", measured([{"n": 1, "box": BOX}, {"n": 2, "box": BOX2}]))
        self.layout("pc-01-editor.saved", measured(
            [{"n": 1, "box": BOX}], [{"go": "pc-01-editor", "box": BOX2}], caption="from json"))
        self.layout("pc-02-share", measured([{"n": 1, "box": BOX}, {"n": 2, "box": BOX2}]))
        self.layout("m-02-share", measured([{"n": 1, "box": BOX}, {"n": 2, "box": BOX2}]))

    def tearDown(self):
        self.tmp.cleanup()

    def layout(self, name, data):
        (self.base / "captures" / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    def spec(self):
        def sec(nn, slug, title):
            return {"title": title, "pc": f"captures/pc-{nn}-{slug}.png", "mobile": f"captures/m-{nn}-{slug}.png",
                    "pc_annotations": f"captures/pc-{nn}-{slug}.json",
                    "mobile_annotations": f"captures/m-{nn}-{slug}.json",
                    "callouts": [{"n": 1, "text": "하나"}, {"n": 2, "text": "둘"}]}
        return {"title": "가이드", "sections": [sec("01", "editor", "편집"), sec("02", "share", "공유")],
                "states": {"pc-01-editor.saved": {"caption": "저장 직후", "callouts": [{"n": 1, "text": "저장됨"}]}}}

    def build(self, spec=None, *extra):
        path = self.base / "guide.json"
        path.write_text(json.dumps(spec or self.spec(), ensure_ascii=False), encoding="utf-8")
        out = self.base / "guide.html"
        code = build_guide.main([str(path), "-o", str(out), "--image", "original", *extra])
        return code, (out.read_text(encoding="utf-8") if out.exists() else "")

    def data(self, page):
        m = re.search(r'<script type="application/json" id="fg-data">(.*?)</script>', page, re.S)
        return json.loads(m.group(1))

    def test_measured_captures_get_overlay_hotspots_and_hidden_states(self):
        code, page = self.build()
        self.assertEqual(code, 0)
        self.assertEqual(page.count('<svg class="ov"'), 5, "4 body panes and the measured hidden state")
        self.assertIn('<div class="pane flat" data-shot="pc-01-editor.menu">', page, "a state without JSON is shown as is")
        self.assertIn('data-go="pc-01-editor.saved" data-n="2"', page)
        self.assertIn('data-go="pc-01-editor.menu" aria-label', page, "a region without a number")
        self.assertEqual(page.count("<template data-state="), 2)
        self.assertIn('style="--c:#3e63dd"', page, "number 2 uses the second palette colour")
        for text in ('data-tab="flow"', 'data-view="both"', '<option value="2.5" selected>'):
            self.assertIn(text, page)
        self.assertIn("feature-guide viewer", page, "the viewer script is inlined")
        data = self.data(page)
        self.assertEqual(data["order"][:4], ["pc-01-editor", "m-01-editor", "pc-02-share", "m-02-share"])
        saved = data["shots"]["pc-01-editor.saved"]
        self.assertEqual(saved["caption"], "저장 직후", "the spec caption wins over the JSON caption")
        self.assertEqual(saved["legend"][0]["text"], "저장됨")
        self.assertIsNone(data["shots"]["pc-01-editor.menu"]["legend"])
        self.assertEqual([l["go"] for l in data["shots"]["pc-01-editor"]["links"]],
                         ["pc-01-editor.saved", "pc-01-editor.menu"])
        self.assertEqual(data["shots"]["pc-01-editor"]["caption"], "편집 — PC")

    def test_missing_link_target_is_refused(self):
        self.layout("pc-02-share", measured([{"n": 1, "box": BOX}, {"n": 2, "box": BOX2, "go": "pc-02-nowhere"}]))
        code, _ = self.build()
        self.assertEqual(code, 1)
        problems = build_guide.validate(self.spec(), self.base)
        self.assertTrue(any("no image pc-02-nowhere.png" in p for p in problems), problems)

    def test_links_file_repoints_a_numbered_box(self):
        links = self.base / "links.json"
        links.write_text(json.dumps({"pc-02-share": {"1": "pc-01-editor.menu"}}))
        code, page = self.build(None, "--links", str(links))
        self.assertEqual(code, 0)
        share = self.data(page)["shots"]["pc-02-share"]["links"]
        self.assertEqual(share, [{"n": 1, "go": "pc-01-editor.menu", "color": "#e5484d"}])
        links.write_text(json.dumps({"pc-02-share": {"5": "pc-01-editor.menu"}}))
        code, _ = self.build(None, "--links", str(links))
        self.assertEqual(code, 1, "a number that is not marked cannot be re-pointed")

    def test_state_callouts_must_match_its_marks(self):
        spec = self.spec()
        spec["states"]["pc-01-editor.saved"]["callouts"] = [{"n": 1, "text": "a"}, {"n": 2, "text": "b"}]
        problems = build_guide.validate(spec, self.base)
        self.assertTrue(any("states.pc-01-editor.saved: capture marks [1]" in p for p in problems), problems)
        spec = self.spec()
        spec["states"]["pc-09-unlinked"] = {"caption": "x"}
        problems = build_guide.validate(spec, self.base)
        self.assertTrue(any("no capture links to it" in p for p in problems), problems)

    def test_flat_captures_keep_working_without_the_view_switch(self):
        for name in ("pc-01-editor", "m-01-editor", "pc-02-share", "m-02-share"):
            self.layout(name, {"annotations": [{"n": 1, "box": BOX}, {"n": 2, "box": BOX2}], "missing": []})
        spec = self.spec()
        del spec["states"]
        code, page = self.build(spec)
        self.assertEqual(code, 0)
        self.assertNotIn('<svg class="ov"', page)
        self.assertNotIn('data-view="both"', page)
        self.assertEqual(page.count('class="pane flat"'), 4)

    def test_option_validation(self):
        for extra in (["--stroke", "0"], ["--stroke", "nan"], ["--quality", "0"]):
            with self.subTest(extra=extra), self.assertRaises(SystemExit) as ctx:
                self.build(None, *extra)
            self.assertEqual(ctx.exception.code, 2)
        code, page = self.build(None, "--stroke", "3")
        self.assertIn('<option value="3" selected>기본 (3px)</option>', page)
        self.assertIn("--fg-stroke:3px", page)

    def test_webp_mode_needs_a_converter(self):
        path = self.base / "guide.json"
        path.write_text(json.dumps(self.spec(), ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(build_guide.shutil, "which", return_value=None):
            code = build_guide.main([str(path), "-o", str(self.base / "x.html"), "--image", "webp"])
        self.assertEqual(code, 1)

    @unittest.skipUnless(shutil.which("cwebp") or shutil.which("magick"), "no WebP converter")
    def test_auto_mode_embeds_webp_when_a_converter_exists(self):
        path = self.base / "guide.json"
        path.write_text(json.dumps(self.spec(), ensure_ascii=False), encoding="utf-8")
        out = self.base / "w.html"
        self.assertEqual(build_guide.main([str(path), "-o", str(out)]), 0)
        page = out.read_text(encoding="utf-8")
        self.assertEqual(page.count("data:image/webp;base64,"), 6)
        self.assertNotIn("data:image/png", page)

    def test_layout_values_are_checked_before_they_reach_html(self):
        self.layout("pc-02-share", measured([
            {"n": 1, "box": BOX, "color": "red;position:fixed;inset:0;background:url(https://x.example/a)"},
            {"n": "<img src=x onerror=alert(1)>", "box": BOX2}]))
        problems = build_guide.validate(self.spec(), self.base)
        self.assertTrue(any("colour" in p and "number 1" in p for p in problems), problems)
        self.assertTrue(any("must be a positive integer" in p for p in problems), problems)
        code, page = self.build()
        self.assertEqual(code, 1)
        self.assertNotIn("position:fixed", page)

    def test_broken_layout_values_are_problems_not_tracebacks(self):
        for bad in ({"mode": "measure", "viewport": {"width": "x"}, "annotations": []},
                    {"mode": "measure", "viewport": {"width": 10, "height": 10},
                     "annotations": [{"n": 1, "box": "nope", "badge": {"x": "a"}}, {"n": None, "go": 5}]},
                    {"mode": "measure", "viewport": {"width": 10, "height": 10}, "annotations": [], "regions": "zz"},
                    {"mode": "measure", "viewport": {"width": 10, "height": 10},
                     "annotations": [{"n": 1, "box": BOX, "color": "#12345"}]},
                    ["not", "an", "object"]):
            with self.subTest(bad=bad):
                (self.base / "captures" / "pc-02-share.json").write_text(json.dumps(bad))
                problems = build_guide.validate(self.spec(), self.base)
                self.assertTrue(problems)

    def test_older_painted_layouts_keep_their_red_and_their_links(self):
        self.layout("pc-02-share", {"viewport": {"width": 1440, "height": 900}, "missing": [],
                                    "annotations": [{"n": 1, "box": BOX}, {"n": 2, "box": BOX2, "go": "pc-01-editor"}]})
        code, page = self.build()
        self.assertEqual(code, 0)
        share = self.data(page)["shots"]["pc-02-share"]
        self.assertFalse(share["measured"])
        self.assertTrue(all(c["color"] == "#ff3b30" for c in share["legend"]), share["legend"])
        self.assertIn('<div class="pane flat" data-shot="pc-02-share"><img', page)
        flat = page.split('<div class="pane flat" data-shot="pc-02-share">', 1)[1].split("</div>", 1)[0]
        self.assertIn('class="hot" data-go="pc-01-editor" data-n="2"', flat)

    def test_marked_states_need_callouts_and_links_need_known_captures(self):
        spec = self.spec()
        del spec["states"]
        problems = build_guide.validate(spec, self.base)
        self.assertTrue(any("pc-01-editor.saved: marks [1] but has no callouts" in p for p in problems), problems)
        spec = self.spec()
        spec["states"] = {"pc-01-editor.saved": "not an object"}
        self.assertIn("spec.states must map capture names to objects", build_guide.validate(spec, self.base))
        problems = build_guide.validate(self.spec(), self.base, {"pc-99-typo": {"1": "pc-01-editor"}})
        self.assertTrue(any("--links pc-99-typo: no such capture" in p for p in problems), problems)


ANNOTATE_DOM = r"""
const api = require(process.argv[1]);
function el(attrs, rect, text) {
  return { attrs, textContent: text || "", innerText: text || "",
    getAttribute(n) { return this.attrs[n] ?? null; },
    getBoundingClientRect() { return { left: rect[0], top: rect[1], width: rect[2], height: rect[3] }; } };
}
const nodes = [el({ id: "edge" }, [10, 10, 80, 30], "Edge"), el({ id: "mid" }, [400, 300, 120, 40], "Middle"),
               el({ id: "row" }, [400, 360, 120, 40], "Comments 3")];
const appended = [];
const doc = { body: { appendChild(n) { appended.push(n); } }, getElementById() { return null; },
  createElement() { return { style: {}, children: [], setAttribute() {}, appendChild(c) { this.children.push(c); } }; },
  querySelectorAll(sel) { const m = sel.match(/^#(\w+)$/); return m ? nodes.filter((n) => n.attrs.id === m[1]) : nodes; } };
const win = { innerWidth: 1440, innerHeight: 900, getComputedStyle: () => ({ visibility: "visible", display: "block", opacity: "1" }) };
const out = {};
out.measure = api.measure([{ n: 1, selector: "#edge" }, { n: 2, selector: "#mid", go: "pc-01-x.open" },
                           { text: "Comments 3", go: "pc-01-x.comments", pad: 0 },
                           { n: 3, rect: [600, 600, 50, 20] }], { document: doc, window: win });
out.appendedAfterMeasure = appended.length;
const errors = [];
for (const [targets, opts] of [[[{ selector: "#mid" }, { n: 1, text: "a" }, { n: 2, text: "b" }], {}],
                               [[{ n: 1, text: "a" }], {}],
                               [[{ n: 1, text: "a", go: "bad name" }, { n: 2, text: "b" }], {}],
                               [[{ n: 1, text: "a" }, { n: 2, text: "b" }], { stroke: 0 }]]) {
  try { opts.stroke !== undefined ? api.annotate(targets, Object.assign({ document: doc, window: win }, opts)) : api.validate(targets); errors.push("accepted"); }
  catch (e) { errors.push("rejected"); }
}
try { api.validate([{ n: 1, text: "a" }], { min: 0 }); errors.push("accepted"); } catch (e) { errors.push("rejected"); }
out.errors = errors;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AnnotateMeasureTests(unittest.TestCase):
    def run_dom(self):
        proc = subprocess.run(["node", "-e", ANNOTATE_DOM, str(ROOT / "scripts" / "annotate.js")],
                              capture_output=True, text=True, check=True)
        return json.loads(proc.stdout)

    def test_measure_lays_out_colours_badges_and_regions_without_drawing(self):
        out = self.run_dom()
        m = out["measure"]
        self.assertEqual(m["mode"], "measure")
        self.assertEqual(out["appendedAfterMeasure"], 0)
        by_n = {a["n"]: a for a in m["annotations"]}
        self.assertEqual(by_n[1]["badge"]["at"], "c", "no room left of a box at the edge: corner")
        self.assertEqual(by_n[2]["badge"], {"x": 396, "y": 312, "at": "l"}, "room on the left: outside the edge")
        self.assertEqual(by_n[2]["go"], "pc-01-x.open")
        self.assertEqual(by_n[3]["found_by"], "rect")
        self.assertEqual(by_n[3]["color"], "#30a46c")
        self.assertEqual(m["regions"], [{"go": "pc-01-x.comments", "found_by": "text",
                                         "box": {"x": 400, "y": 360, "width": 120, "height": 40}}])
        self.assertEqual(m["missing"], [])

    def test_validation(self):
        self.assertEqual(self.run_dom()["errors"], ["rejected", "rejected", "rejected", "rejected", "accepted"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ViewerScriptTests(unittest.TestCase):
    def test_viewer_script_parses(self):
        subprocess.run(["node", "--check", str(ROOT / "scripts" / "guide-viewer.js")], check=True)


if __name__ == "__main__":
    unittest.main()
