import base64
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location("build_guide", ROOT / "scripts" / "build-guide.py")
build_guide = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_guide)

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class BuildGuideTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        (self.base / "captures").mkdir()
        for name in ("pc-01-editor.png", "m-01-editor.png", "pc-02-share.png"):
            (self.base / "captures" / name).write_bytes(PNG)

    def tearDown(self):
        self.tmp.cleanup()

    def spec(self, **overrides):
        spec = {
            "title": "가이드 <테스트>",
            "summary": "요약",
            "sections": [
                {
                    "title": "편집기",
                    "description": "문서를 편집합니다.",
                    "pc": "captures/pc-01-editor.png",
                    "mobile": "captures/m-01-editor.png",
                    "callouts": [{"n": 1, "text": "저장"}, {"n": 2, "text": "<b>내보내기</b>"}],
                },
                {
                    "title": "공유",
                    "pc": "captures/pc-02-share.png",
                    "mobile": None,
                    "mobile_missing": "모바일에서는 공유 메뉴가 없습니다",
                    "callouts": [{"n": 1, "text": "링크"}, {"n": 2, "text": "권한"}],
                },
            ],
        }
        spec.update(overrides)
        return spec

    def write(self, spec):
        path = self.base / "guide.json"
        path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        return path

    def test_builds_a_single_self_contained_file(self):
        out = self.base / "guide.html"
        code = build_guide.main([str(self.write(self.spec())), "-o", str(out), "--image", "original"])
        self.assertEqual(code, 0)
        page = out.read_text(encoding="utf-8")
        self.assertEqual(page.count("data:image/png;base64,"), 3)
        self.assertNotIn('src="captures/', page)
        self.assertIn("가이드 &lt;테스트&gt;", page)
        self.assertIn("&lt;b&gt;내보내기&lt;/b&gt;", page)
        self.assertIn("모바일 캡처 없음: 모바일에서는 공유 메뉴가 없습니다", page)

    def test_check_needs_no_output_and_writes_nothing(self):
        spec_path = self.write(self.spec())
        before = sorted(p.name for p in self.base.iterdir())
        self.assertEqual(build_guide.main([str(spec_path), "--check"]), 0)
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), before)
        bad = self.spec()
        bad["sections"][0]["callouts"] = bad["sections"][0]["callouts"][:1]
        self.assertEqual(build_guide.main([str(self.write(bad)), "--check"]), 1)

    def test_build_without_output_is_a_usage_error(self):
        with self.assertRaises(SystemExit) as ctx:
            build_guide.main([str(self.write(self.spec()))])
        self.assertEqual(ctx.exception.code, 2)

    def test_missing_mobile_without_reason_is_refused(self):
        spec = self.spec()
        del spec["sections"][1]["mobile_missing"]
        problems = build_guide.validate(spec, self.base)
        self.assertTrue(any("mobile capture is missing" in p for p in problems), problems)

    def test_missing_image_file_is_refused(self):
        spec = self.spec()
        spec["sections"][0]["mobile"] = "captures/m-01-absent.png"
        problems = build_guide.validate(spec, self.base)
        self.assertTrue(any("not found" in p for p in problems), problems)

    def test_names_and_numbers_are_checked(self):
        spec = self.spec()
        spec["sections"][1]["pc"] = "captures/pc-01-editor.png"
        spec["sections"][0]["mobile"] = "captures/mobile-editor.png"
        problems = build_guide.validate(spec, self.base)
        self.assertTrue(any("should use number 02" in p for p in problems), problems)
        self.assertTrue(any("must be named" in p for p in problems), problems)

    def test_callout_count_and_order(self):
        for callouts in ([{"n": 1, "text": "a"}],
                         [{"n": i, "text": "a"} for i in range(1, 8)],
                         [{"n": 2, "text": "a"}, {"n": 1, "text": "b"}]):
            with self.subTest(n=len(callouts)):
                spec = self.spec()
                spec["sections"][0]["callouts"] = callouts
                self.assertTrue(build_guide.validate(spec, self.base))

    def test_annotation_numbers_must_match_on_pc_and_mobile(self):
        cap = self.base / "captures"
        (cap / "pc-01-editor.json").write_text(json.dumps(
            {"annotations": [{"n": 1}, {"n": 2}], "missing": []}))
        (cap / "m-01-editor.json").write_text(json.dumps(
            {"annotations": [{"n": 1}], "missing": [{"n": 2, "tried": ["text"]}]}))
        spec = self.spec()
        spec["sections"][0]["pc_annotations"] = "captures/pc-01-editor.json"
        spec["sections"][0]["mobile_annotations"] = "captures/m-01-editor.json"
        problems = build_guide.validate(spec, self.base)
        self.assertEqual(len([p for p in problems if "mobile" in p]), 2, problems)
        self.assertFalse([p for p in problems if "pc marks" in p], problems)


FAKE_DOM = r"""
const api = require(process.argv[1]);
function el(tag, attrs, rect, text) {
  return {
    tagName: tag, attrs: attrs || {}, rect: rect, textContent: text || "", innerText: text || "",
    getAttribute(n) { return this.attrs[n] ?? null; },
    getBoundingClientRect() { return { left: rect[0], top: rect[1], width: rect[2], height: rect[3] }; },
  };
}
const nodes = [
  el("button", { id: "save" }, [10, 10, 80, 30], "Save"),
  el("button", { id: "hidden" }, [0, 0, 0, 0], "Hidden"),
  el("button", { "aria-label": "Close dialog" }, [300, 10, 24, 24], "x"),
  el("div", {}, [0, 100, 800, 400], "Export settings and more"),
  el("a", {}, [20, 120, 60, 20], "Export"),
];
const appended = [];
const doc = {
  body: { appendChild(n) { appended.push(n); } },
  getElementById() { return null; },
  createElement(tag) {
    const n = { tag, style: {}, children: [], setAttribute() {}, appendChild(c) { this.children.push(c); } };
    return n;
  },
  querySelectorAll(sel) {
    if (sel === "#save") return nodes.filter((n) => n.attrs.id === "save");
    if (sel === "#hidden") return nodes.filter((n) => n.attrs.id === "hidden");
    const m = sel.match(/^\[aria-label="(.*)"\]$/);
    if (m) return nodes.filter((n) => n.attrs["aria-label"] === m[1]);
    if (sel === "::bad") throw new Error("bad selector");
    return nodes;
  },
};
const win = { innerWidth: 1440, innerHeight: 900, getComputedStyle: () => ({ visibility: "visible", display: "block", opacity: "1" }) };
const out = { ok: api.annotate([
  { n: 1, selector: "#save" },
  { n: 2, selector: "#hidden", label: "Close dialog" },
  { n: 3, selector: "::bad", text: "export" },
  { n: 4, text: "Nowhere" },
], { document: doc, window: win }) };
for (const bad of [[{ n: 1, text: "a" }], [{ n: 1, text: "a" }, { n: 1, text: "b" }],
                   Array.from({ length: 7 }, (_, i) => ({ n: i + 1, text: "a" }))]) {
  try { api.validate(bad); out.accepted = (out.accepted || 0) + 1; } catch (e) { out.rejected = (out.rejected || 0) + 1; }
}
out.layers = appended.length;
out.children = appended[0] ? appended[0].children.length : 0;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AnnotateTests(unittest.TestCase):
    def test_lookup_order_boxes_and_validation(self):
        proc = subprocess.run(["node", "-e", FAKE_DOM, str(ROOT / "scripts" / "annotate.js")],
                              capture_output=True, text=True, check=True)
        out = json.loads(proc.stdout)
        result = out["ok"]
        self.assertEqual(result["viewport"], {"width": 1440, "height": 900})
        found = {a["n"]: a for a in result["annotations"]}
        self.assertEqual(found[1]["found_by"], "selector")
        self.assertEqual(found[1]["box"], {"x": 6, "y": 6, "width": 88, "height": 38}, "4 px padding by default")
        self.assertEqual(found[1]["color"], "#e5484d")
        self.assertEqual(found[2]["color"], "#3e63dd")
        self.assertEqual(found[2]["found_by"], "aria-label")
        self.assertEqual(found[3]["found_by"], "text")
        self.assertEqual(found[3]["box"]["width"], 68, "the exact, smallest text match wins")
        self.assertEqual(result["missing"], [{"n": 4, "tried": ["text"]}])
        self.assertEqual(out["rejected"], 3)
        self.assertEqual(out["layers"], 1)
        self.assertEqual(out["children"], 6, "a box and a badge per found target")
        self.assertEqual(result["mode"], "drawn")


if __name__ == "__main__":
    unittest.main()
