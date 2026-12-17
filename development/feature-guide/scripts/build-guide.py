#!/usr/bin/env python3
"""Build a single-file HTML feature guide from a spec JSON and annotated captures.

    python3 build-guide.py guide.json -o feature-guide.html

Spec (paths are relative to the spec file):

{
  "title": "Acme 기능 가이드",
  "summary": "누가 무엇을 할 수 있는지 한두 문장.",
  "version": "v1.4.0 (abc1234)",          # optional: what build the captures came from
  "sections": [
    {
      "title": "문서 저장",
      "description": "편집한 문서를 저장하고 내보냅니다.",
      "pc": "captures/pc-01-editor.png",
      "mobile": "captures/m-01-editor.png",  # or null with "mobile_missing": "<reason>"
      "callouts": [{"n": 1, "text": "저장"}, {"n": 2, "text": "내보내기"}],
      "pc_annotations": "captures/pc-01-editor.json",      # optional annotate.js output
      "mobile_annotations": "captures/m-01-editor.json"   # optional
    }
  ],
  "notes": ["테스트 계정으로 촬영했습니다."]
}

Checks: file names pc-NN-*/m-NN-* with the same NN per section and NN in order,
2–6 callouts numbered 1..k, annotation files (when given) mark exactly the callout
numbers on both PC and mobile, and every referenced image exists. A missing capture is
an error unless the section says why it is missing — the guide never invents a screen.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import mimetypes
import re
import sys
from pathlib import Path

MIN_CALLOUTS, MAX_CALLOUTS = 2, 6
NAME_RE = {"pc": re.compile(r"^pc-(\d{2})-[\w.-]+\.(png|jpe?g|webp)$"),
           "mobile": re.compile(r"^m-(\d{2})-[\w.-]+\.(png|jpe?g|webp)$")}


class SpecError(Exception):
    pass


def _image_data_uri(path: Path) -> str:
    ctype = mimetypes.guess_type(path.name)[0] or "image/png"
    return f"data:{ctype};base64,{base64.b64encode(path.read_bytes()).decode()}"


def _annotation_numbers(path: Path) -> tuple[set[int], list[int]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    found = {int(a["n"]) for a in data.get("annotations", [])}
    missing = [int(m["n"]) for m in data.get("missing", [])]
    return found, missing


def validate(spec: dict, base: Path) -> list[str]:
    """Return problems; an empty list means the spec can be built."""
    problems: list[str] = []
    if not str(spec.get("title", "")).strip():
        problems.append("spec.title is required")
    sections = spec.get("sections")
    if not isinstance(sections, list) or not sections:
        return problems + ["spec.sections must be a non-empty list"]
    for index, sec in enumerate(sections, start=1):
        where = f"section {index} ({sec.get('title', '?')})"
        expected = f"{index:02d}"
        if not str(sec.get("title", "")).strip():
            problems.append(f"{where}: title is required")
        callouts = sec.get("callouts") or []
        numbers = [c.get("n") for c in callouts]
        if not MIN_CALLOUTS <= len(callouts) <= MAX_CALLOUTS:
            problems.append(f"{where}: {len(callouts)} callouts; a capture takes "
                            f"{MIN_CALLOUTS}-{MAX_CALLOUTS}")
        if numbers != list(range(1, len(callouts) + 1)):
            problems.append(f"{where}: callouts must be numbered 1..{len(callouts)} in order")
        if any(not str(c.get("text", "")).strip() for c in callouts):
            problems.append(f"{where}: every callout needs text")
        for kind in ("pc", "mobile"):
            rel = sec.get(kind)
            if not rel:
                if kind == "pc" or not str(sec.get("mobile_missing", "")).strip():
                    problems.append(f"{where}: {kind} capture is missing"
                                    + ("" if kind == "pc" else
                                       "; give mobile_missing with the reason instead of inventing one"))
                continue
            name = Path(rel).name
            m = NAME_RE[kind].match(name)
            if not m:
                problems.append(f"{where}: {kind} file {name!r} must be named "
                                f"{'pc' if kind == 'pc' else 'm'}-NN-<slug>.png")
            elif m.group(1) != expected:
                problems.append(f"{where}: {name!r} should use number {expected}")
            if not (base / rel).is_file():
                problems.append(f"{where}: {kind} capture not found: {rel}")
            ann = sec.get(f"{kind}_annotations")
            if ann:
                ann_path = base / ann
                if not ann_path.is_file():
                    problems.append(f"{where}: {kind}_annotations not found: {ann}")
                    continue
                found, missing = _annotation_numbers(ann_path)
                if missing:
                    problems.append(f"{where}: {kind} capture could not mark {missing}")
                if found != set(numbers):
                    problems.append(f"{where}: {kind} marks {sorted(found)} but callouts are "
                                    f"{sorted(n for n in numbers if isinstance(n, int))}")
    return problems


PAGE = """<!DOCTYPE html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{title}</title>
<style>
:root{{--fg:#1d1d1f;--muted:#6e6e73;--line:#e5e5ea;--accent:#ff3b30;--bg:#fff}}
@media (prefers-color-scheme:dark){{:root{{--fg:#f5f5f7;--muted:#a1a1a6;--line:#3a3a3c;--bg:#1c1c1e}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);
font:16px/1.65 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Noto Sans KR",system-ui,sans-serif}}
main{{max-width:1180px;margin:0 auto;padding:40px 20px 80px}}
h1{{font-size:2rem;margin:0 0 .3em}}.summary{{color:var(--muted);margin:0 0 .5em}}
.meta{{color:var(--muted);font-size:.85rem}}nav ol{{columns:2;padding-left:1.2em}}
section{{border-top:1px solid var(--line);padding-top:28px;margin-top:36px}}
h2{{font-size:1.35rem;margin:0 0 .4em}}
.shots{{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,1fr);gap:20px;align-items:start;margin:16px 0}}
figure{{margin:0}}figure img{{width:100%;height:auto;border:1px solid var(--line);border-radius:10px}}
figcaption{{color:var(--muted);font-size:.8rem;margin-top:4px}}
.nomobile{{border:1px dashed var(--line);border-radius:10px;padding:16px;color:var(--muted);font-size:.9rem}}
ol.callouts{{list-style:none;padding:0;margin:0;display:grid;gap:8px}}
ol.callouts li{{display:flex;gap:10px;align-items:flex-start}}
.badge{{flex:none;width:26px;height:26px;border-radius:13px;background:var(--accent);color:#fff;
font-weight:700;font-size:14px;display:flex;align-items:center;justify-content:center}}
.notes{{color:var(--muted);font-size:.9rem}}
@media (max-width:760px){{.shots{{grid-template-columns:1fr}}nav ol{{columns:1}}}}
</style></head>
<body><main>
<h1>{title}</h1>
{summary}
{meta}
<nav><ol>{toc}</ol></nav>
{sections}
{notes}
</main></body></html>
"""


def render(spec: dict, base: Path) -> str:
    esc = html.escape
    toc, blocks = [], []
    for index, sec in enumerate(spec["sections"], start=1):
        anchor = f"s{index:02d}"
        toc.append(f'<li><a href="#{anchor}">{esc(sec["title"])}</a></li>')
        pc = (f'<figure><img src="{_image_data_uri(base / sec["pc"])}" '
              f'alt="{esc(sec["title"])} — PC"><figcaption>PC 1440×900</figcaption></figure>')
        if sec.get("mobile"):
            mobile = (f'<figure><img src="{_image_data_uri(base / sec["mobile"])}" '
                      f'alt="{esc(sec["title"])} — 모바일"><figcaption>모바일</figcaption></figure>')
        else:
            mobile = f'<div class="nomobile">모바일 캡처 없음: {esc(sec["mobile_missing"])}</div>'
        callouts = "".join(
            f'<li><span class="badge">{int(c["n"])}</span><span>{esc(c["text"])}</span></li>'
            for c in sec["callouts"])
        desc = f'<p>{esc(sec["description"])}</p>' if sec.get("description") else ""
        blocks.append(f'<section id="{anchor}"><h2>{index}. {esc(sec["title"])}</h2>{desc}'
                      f'<div class="shots">{pc}{mobile}</div>'
                      f'<ol class="callouts">{callouts}</ol></section>')
    notes = spec.get("notes") or []
    notes_html = ("<section class=\"notes\"><h2>참고</h2><ul>"
                  + "".join(f"<li>{esc(n)}</li>" for n in notes) + "</ul></section>") if notes else ""
    meta = f'<p class="meta">{esc(spec["version"])}</p>' if spec.get("version") else ""
    summary = f'<p class="summary">{esc(spec["summary"])}</p>' if spec.get("summary") else ""
    return PAGE.format(lang=esc(spec.get("lang", "ko")), title=esc(spec["title"]), summary=summary,
                       meta=meta, toc="".join(toc), sections="\n".join(blocks), notes=notes_html)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("spec", help="guide spec JSON")
    parser.add_argument("-o", "--output", help="output HTML file (required unless --check)")
    parser.add_argument("--check", action="store_true", help="validate only; writes nothing")
    args = parser.parse_args(argv)
    if not args.check and not args.output:
        parser.error("-o/--output is required unless --check is given")
    spec_path = Path(args.spec)
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"error: cannot read spec: {exc}", file=sys.stderr)
        return 1
    base = spec_path.resolve().parent
    problems = validate(spec, base)
    if problems:
        for p in problems:
            print(f"error: {p}", file=sys.stderr)
        return 1
    if args.check:
        print(f"ok: {len(spec['sections'])} sections")
        return 0
    page = render(spec, base)
    out = Path(args.output)
    out.write_text(page, encoding="utf-8")
    print(f"wrote {out} ({len(page.encode()) / 1024:.0f} KB, {len(spec['sections'])} sections)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
