#!/usr/bin/env python3
"""Build a single-file HTML feature guide from a spec JSON and annotated captures.

    python3 build-guide.py guide.json --check
    python3 build-guide.py guide.json -o feature-guide.html [--stroke 2.5] [--links links.json]
                           [--image auto|webp|original] [--quality 80]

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
      "pc_annotations": "captures/pc-01-editor.json",      # annotate.js output
      "mobile_annotations": "captures/m-01-editor.json"
    }
  ],
  "states": {                                 # optional: captures reached only through `go`
    "pc-01-editor.saved": {"caption": "저장 직후", "callouts": [{"n": 1, "text": "저장됨 표시"}]}
  },
  "notes": ["테스트 계정으로 촬영했습니다."]
}

Annotation files from annotate.js `measure()` ("mode": "measure") go with clean captures:
the guide draws the numbered, colour-coded boxes over the image, and readers switch between
numbered, original and side-by-side views and pick the stroke width. Files from `annotate()`
belong to captures that already have boxes painted in; those images are shown as they are.

A `go` on an annotation or region makes that area clickable: it opens the named capture
(file name without extension, found next to the capture that links to it) in the same
frame, and the flow tab draws every link as an arrow between capture cards. `--links`
re-points numbered boxes without measuring again: {"pc-01-editor": {"2": "pc-01-editor.saved"}}.

Checks: file names pc-NN-*/m-NN-* with the same NN per section and NN in order,
2–6 callouts numbered 1..k, annotation files (when given) mark exactly the callout
numbers on both PC and mobile, every referenced image and link target exists. A missing
capture is an error unless the section says why it is missing — the guide never invents a screen.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import math
import mimetypes
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

MIN_CALLOUTS, MAX_CALLOUTS = 2, 6
NAME_RE = {"pc": re.compile(r"^pc-(\d{2})-[\w.-]+\.(png|jpe?g|webp)$"),
           "mobile": re.compile(r"^m-(\d{2})-[\w.-]+\.(png|jpe?g|webp)$")}
SHOT_NAME = re.compile(r"^[\w.-]+$")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
PALETTE = ["#e5484d", "#3e63dd", "#30a46c", "#f76b15", "#8e4ec6", "#12a594", "#d6409f",
           "#978365", "#5b5bd6"]
STROKES = [(1.5, "얇게"), (2.5, "보통"), (4.0, "굵게")]
HERE = Path(__file__).resolve().parent


class SpecError(Exception):
    pass


LEGACY_COLOR = "#ff3b30"   # the single colour older annotate() versions painted
COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def palette(n) -> str:
    try:
        return PALETTE[(int(n) - 1) % len(PALETTE)]
    except (TypeError, ValueError):
        return PALETTE[0]


def _number(value) -> int | None:
    """A callout or badge number: a positive int (bools and strings are refused)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


def _clean_layout(data, where: str) -> tuple[dict, list[str]]:
    """Check a layout JSON and return a copy that is safe to put into HTML and CSS."""
    problems: list[str] = []
    if not isinstance(data, dict):
        return {}, [f"{where}: layout must be a JSON object"]
    measured = data.get("mode") == "measure"
    out: dict = {"mode": data.get("mode"), "annotations": [], "regions": [], "missing": []}
    vp = data.get("viewport")
    if isinstance(vp, dict) and all(isinstance(vp.get(k), (int, float)) and not isinstance(vp.get(k), bool)
                                    and math.isfinite(vp[k]) and vp[k] > 0 for k in ("width", "height")):
        out["viewport"] = {"width": float(vp["width"]), "height": float(vp["height"])}
    elif measured:
        problems.append(f"{where}: measured layout needs viewport width and height")
    if isinstance(data.get("caption"), str):
        out["caption"] = data["caption"]
    missing = data.get("missing") or []
    out["missing"] = [m for m in missing if isinstance(m, dict)] if isinstance(missing, list) else []
    for key in ("annotations", "regions"):
        if not isinstance(data.get(key) or [], list):
            problems.append(f"{where}: {key} must be a list")
            data = dict(data, **{key: []})
    for a in data.get("annotations") or []:
        if not isinstance(a, dict):
            problems.append(f"{where}: annotation {a!r} is not an object")
            continue
        n = _number(a.get("n"))
        go = a.get("go")
        if go is not None and (not isinstance(go, str) or not SHOT_NAME.match(go)):
            problems.append(f"{where}: bad link target {go!r}")
            go = None
        if n is None:
            if a.get("n") is not None:
                problems.append(f"{where}: annotation number {a.get('n')!r} must be a positive integer")
            elif go:
                out["regions"].append({"go": go, "box": _box(a)})
            continue
        color = a.get("color")
        if color is None:
            color = palette(n) if measured else LEGACY_COLOR
        elif not isinstance(color, str) or not COLOR_RE.match(color):
            problems.append(f"{where}: number {n} has colour {color!r}; use #rgb or #rrggbb")
            color = palette(n)
        clean = {"n": n, "color": color, "box": _box(a)}
        badge = a.get("badge")
        if isinstance(badge, dict) and all(isinstance(badge.get(k), (int, float)) and not isinstance(badge.get(k), bool)
                                           and math.isfinite(badge[k]) for k in ("x", "y")):
            clean["badge"] = {"x": float(badge["x"]), "y": float(badge["y"]), "at": "l" if badge.get("at") == "l" else "c"}
        if go:
            clean["go"] = go
        if measured and clean["box"] is None:
            problems.append(f"{where}: number {n} needs a box [x, y, width, height]")
        out["annotations"].append(clean)
    for r in data.get("regions") or []:
        go = r.get("go") if isinstance(r, dict) else None
        if not isinstance(go, str) or not SHOT_NAME.match(go):
            problems.append(f"{where}: bad link target {go!r}")
            continue
        out["regions"].append({"go": go, "box": _box(r)})
    if (any(a.get("go") for a in out["annotations"]) or out["regions"]) and "viewport" not in out:
        problems.append(f"{where}: a layout with links needs viewport width and height")
    return out, problems


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _callout_problems(where: str, callouts: list, minimum: int) -> list[str]:
    problems = []
    numbers = [c.get("n") for c in callouts]
    if not minimum <= len(callouts) <= MAX_CALLOUTS:
        problems.append(f"{where}: {len(callouts)} callouts; a capture takes {minimum}-{MAX_CALLOUTS}")
    if numbers != list(range(1, len(callouts) + 1)):
        problems.append(f"{where}: callouts must be numbered 1..{len(callouts)} in order")
    if any(not str(c.get("text", "")).strip() for c in callouts):
        problems.append(f"{where}: every callout needs text")
    return problems


def _box(item: dict):
    box = item.get("box")
    if isinstance(box, dict):
        vals = [box.get(k) for k in ("x", "y", "width", "height")]
    elif isinstance(box, list):
        vals = box
    else:
        return None
    if len(vals) != 4 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals):
        return None
    return [float(v) for v in vals]


class Shot:
    """One capture: its image, its annotation layout and where it appears."""

    def __init__(self, name: str, image: Path, layout_path: Path | None):
        self.name = name
        self.image = image
        self.layout_path = layout_path
        self.layout: dict = {}
        self.caption = name
        self.section: int | None = None   # 1-based section index for captures in the body
        self.callouts: list | None = None

    @property
    def measured(self) -> bool:
        return self.layout.get("mode") == "measure"

    def links(self) -> list[dict]:
        out = []
        for a in self.layout.get("annotations", []):
            if a.get("go"):
                out.append({"n": a["n"], "go": a["go"], "box": a["box"], "color": a["color"]})
        for r in self.layout.get("regions", []):
            out.append({"n": None, "go": r["go"], "box": r["box"], "color": None})
        return out


def _find_image(folder: Path, name: str) -> Path | None:
    for ext in IMAGE_EXTS:
        if (folder / f"{name}{ext}").is_file():
            return folder / f"{name}{ext}"
    return None


def collect(spec: dict, base: Path, links: dict | None = None) -> tuple[dict[str, Shot], list[str]]:
    """Load every capture in the body plus every state reachable through `go`."""
    shots: dict[str, Shot] = {}
    problems: list[str] = []
    links = links or {}
    pending: list[Shot] = []

    def load(shot: Shot) -> None:
        if shot.layout_path is None:
            return
        try:
            raw = _read_json(shot.layout_path)
        except (OSError, ValueError) as exc:
            problems.append(f"{shot.layout_path.name}: cannot read annotations: {exc}")
            return
        shot.layout, found = _clean_layout(raw, shot.layout_path.name)
        problems.extend(found)
        if shot.layout.get("caption") and shot.section is None:
            shot.caption = str(shot.layout["caption"])
        override = links.get(shot.name, {})
        for number, target in override.items():
            hits = [a for a in shot.layout.get("annotations", []) if str(a.get("n")) == str(number)]
            if len(hits) != 1:
                problems.append(f"--links {shot.name}: number {number} must match exactly one box")
                continue
            if not isinstance(target, str) or not SHOT_NAME.match(target):
                problems.append(f"--links {shot.name}: bad link target {target!r}")
                continue
            hits[0]["go"] = target

    for index, sec in enumerate(spec.get("sections") or [], start=1):
        for kind, label in (("pc", "PC"), ("mobile", "모바일")):
            rel = sec.get(kind)
            if not rel or not (base / rel).is_file():
                continue
            path = base / rel
            ann = sec.get(f"{kind}_annotations")
            shot = Shot(path.stem, path, base / ann if ann and (base / ann).is_file() else None)
            if shot.name in shots:
                problems.append(f"section {index}: capture name {shot.name!r} is used twice")
                continue
            shot.section = index
            shot.caption = f"{sec.get('title', '')} — {label}"
            shot.callouts = sec.get("callouts") or []
            shots[shot.name] = shot
            load(shot)
            pending.append(shot)

    states = spec.get("states") or {}
    if not isinstance(states, dict) or not all(isinstance(v, dict) for v in states.values()):
        problems.append("spec.states must map capture names to objects")
        states = {}
    while pending:
        shot = pending.pop(0)
        for link in shot.links():
            target = link["go"]
            where = f"{shot.name}: link to {target!r}"
            if not isinstance(target, str) or not SHOT_NAME.match(target):
                problems.append(f"{shot.name}: bad link target {target!r}")
                continue
            box = link["box"]
            if not box or box[2] <= 0 or box[3] <= 0:
                problems.append(f"{where} needs a box with a positive size")
            if target in shots:
                continue
            image = _find_image(shot.image.parent, target)
            if image is None:
                problems.append(f"{where}: no image {target}.png next to {shot.image.name}")
                continue
            layout = shot.image.parent / f"{target}.json"
            state = Shot(target, image, layout if layout.is_file() else None)
            meta = states.get(target) or {}
            if meta.get("caption"):
                state.caption = str(meta["caption"])
            state.callouts = meta.get("callouts")
            shots[target] = state
            load(state)
            if meta.get("caption"):
                state.caption = str(meta["caption"])
            pending.append(state)

    for name in links:
        if name not in shots:
            problems.append(f"--links {name}: no such capture in the guide")
    for name, shot in shots.items():
        marked = [a["n"] for a in shot.layout.get("annotations", [])]
        if shot.section is None and marked and not (states.get(name) or {}).get("callouts"):
            problems.append(f"{name}: marks {sorted(marked)} but has no callouts; add them under "
                            f"states.{name}.callouts")
    for name, meta in states.items():
        if name not in shots:
            problems.append(f"states.{name}: no capture links to it (add a go to reach it)")
            continue
        shot = shots[name]
        if shot.section is not None:
            problems.append(f"states.{name}: it is a body capture; describe it in its section")
            continue
        callouts = meta.get("callouts") or []
        if callouts:
            problems += _callout_problems(f"states.{name}", callouts, 1)
            if shot.layout:
                marked = {a["n"] for a in shot.layout.get("annotations", [])}
                if marked != {c.get("n") for c in callouts}:
                    problems.append(f"states.{name}: capture marks {sorted(marked)} but callouts are "
                                    f"{sorted(c.get('n') for c in callouts)}")
    return shots, problems


def validate(spec: dict, base: Path, links: dict | None = None) -> list[str]:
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
        problems += _callout_problems(where, callouts, MIN_CALLOUTS)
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
                try:
                    data, _ = _clean_layout(_read_json(ann_path), ann)
                except (OSError, ValueError) as exc:
                    problems.append(f"{where}: cannot read {ann}: {exc}")
                    continue
                found = {a["n"] for a in data.get("annotations", [])}
                missing = [m.get("n", m.get("go")) for m in data.get("missing", [])]
                if missing:
                    problems.append(f"{where}: {kind} capture could not mark {missing}")
                if found != set(numbers):
                    problems.append(f"{where}: {kind} marks {sorted(found)} but callouts are "
                                    f"{sorted(n for n in numbers if isinstance(n, int))}")
    _, link_problems = collect(spec, base, links)
    return problems + link_problems


# --- images -----------------------------------------------------------------------------

def _png_size(path: Path) -> tuple[int, int] | None:
    with path.open("rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def _webp(path: Path, quality: int, tmp: Path) -> Path | None:
    """Convert a PNG to WebP with cwebp or ImageMagick; halve captures wider than 2000 px."""
    size = _png_size(path)
    if size is None:
        return None
    out = tmp / f"{path.stem}.webp"
    half = size[0] > 2000
    if shutil.which("cwebp"):
        cmd = ["cwebp", "-quiet", "-q", str(quality)]
        if half:
            cmd += ["-resize", str(size[0] // 2), "0"]
        cmd += [str(path), "-o", str(out)]
    elif shutil.which("magick"):
        cmd = ["magick", str(path)] + (["-resize", "50%"] if half else []) + ["-quality", str(quality), str(out)]
    else:
        return None
    if subprocess.run(cmd, capture_output=True).returncode != 0 or not out.is_file():
        return None
    return out


class Images:
    def __init__(self, mode: str, quality: int):
        self.mode = mode
        self.quality = quality
        self.tmp = Path(tempfile.mkdtemp(prefix="feature-guide-"))
        self.converted = 0

    def uri(self, path: Path) -> str:
        source = path
        if self.mode != "original" and path.suffix.lower() == ".png":
            webp = _webp(path, self.quality, self.tmp)
            if webp is not None:
                source = webp
                self.converted += 1
            elif self.mode == "webp":
                raise SpecError("--image webp needs cwebp or ImageMagick (magick) on PATH")
        ctype = mimetypes.guess_type(source.name)[0] or "image/png"
        if source.suffix.lower() == ".webp":
            ctype = "image/webp"
        return f"data:{ctype};base64,{base64.b64encode(source.read_bytes()).decode()}"

    def close(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


# --- rendering --------------------------------------------------------------------------

def _pct(value: float, size: float) -> str:
    return f"{value / size * 100:.3f}%"


def pane(shot: Shot, uri: str, alt: str) -> str:
    esc = html.escape
    vp = shot.layout.get("viewport") or {}
    vw, vh = vp.get("width"), vp.get("height")
    if not shot.measured:
        # Boxes are already painted into this image (or there is no layout): show it as is,
        # with its links as click areas when the layout says where they are.
        hots = _hotspots(shot, vw, vh) if vw and vh else ""
        return (f'<div class="pane flat" data-shot="{esc(shot.name)}"><img src="{uri}" alt="{esc(alt)}">'
                f'{hots}</div>')
    boxes, badges = [], []
    for a in shot.layout.get("annotations", []):
        box = a["box"]
        if box is None:
            continue
        n = a["n"]
        color = a["color"]
        x, y, w, h = box
        boxes.append(f'<g data-n="{n}" style="--c:{esc(color)}">'
                     f'<rect class="halo" x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="8"/>'
                     f'<rect class="ln" x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="8"/></g>')
        badge = a.get("badge") or {"x": x, "y": y, "at": "c"}
        at = " at-l" if badge.get("at") == "l" else ""
        badges.append(f'<span class="bdg{at}" data-n="{n}" style="--c:{esc(color)};'
                      f'left:{_pct(badge["x"], vw)};top:{_pct(badge["y"], vh)}">{n}</span>')
    hots = _hotspots(shot, vw, vh)
    return (f'<div class="pane" data-shot="{esc(shot.name)}" style="--ratio:{vw:g}/{vh:g};--vw:{vw:g}px">'
            f'<img src="{uri}" alt="{esc(alt)}">'
            f'<svg class="ov" viewBox="0 0 {vw:g} {vh:g}" preserveAspectRatio="none" aria-hidden="true">'
            f'{"".join(boxes)}</svg>{"".join(badges)}{hots}</div>')


def _hotspots(shot: Shot, vw: float, vh: float) -> str:
    esc = html.escape
    hots = []
    for link in shot.links():
        if not link["box"]:
            continue
        x, y, w, h = link["box"]
        n = f' data-n="{link["n"]}"' if link["n"] is not None else ""
        hots.append(f'<button type="button" class="hot" data-go="{esc(link["go"])}"{n} '
                    f'aria-label="{esc(link["go"])} 화면 열기" style="left:{_pct(x, vw)};top:{_pct(y, vh)};'
                    f'width:{_pct(w, vw)};height:{_pct(h, vh)}"></button>')
    return "".join(hots)


def legend(callouts: list, colors: dict[int, str]) -> str:
    esc = html.escape
    return "".join(
        f'<li data-n="{int(c["n"])}"><span class="badge" style="--c:{esc(colors.get(int(c["n"]), palette(c["n"])))}">'
        f'{int(c["n"])}</span><span>{esc(c["text"])}</span></li>' for c in callouts)


def _colors(*shots: Shot | None) -> dict[int, str]:
    colors: dict[int, str] = {}
    for shot in shots:
        for a in (shot.layout.get("annotations", []) if shot else []):
            colors.setdefault(a["n"], a["color"])
    return colors


def _asset(name: str) -> str:
    return (HERE / name).read_text(encoding="utf-8")


def render(spec: dict, base: Path, links: dict | None = None, stroke: float = 2.5,
           images: Images | None = None) -> str:
    esc = html.escape
    own_images = images is None
    images = images or Images("original", 80)
    try:
        shots, problems = collect(spec, base, links)
        if problems:
            raise SpecError("; ".join(problems))
        uris = {name: images.uri(shot.image) for name, shot in shots.items()}
        any_measured = any(s.measured for s in shots.values())
        toc, blocks = [], []
        for index, sec in enumerate(spec["sections"], start=1):
            anchor = f"s{index:02d}"
            toc.append(f'<li><a href="#{anchor}">{esc(sec["title"])}</a></li>')
            pc_shot = shots[Path(sec["pc"]).stem]
            m_shot = shots.get(Path(sec["mobile"]).stem) if sec.get("mobile") else None
            figures = [f'<figure class="frame" data-shot="{esc(pc_shot.name)}"><div class="stage">'
                       f'{pane(pc_shot, uris[pc_shot.name], sec["title"] + " — PC")}</div>'
                       f'<figcaption>PC {_vp(pc_shot)}</figcaption></figure>']
            if m_shot:
                figures.append(f'<figure class="frame" data-shot="{esc(m_shot.name)}"><div class="stage">'
                               f'{pane(m_shot, uris[m_shot.name], sec["title"] + " — 모바일")}</div>'
                               f'<figcaption>모바일 {_vp(m_shot)}</figcaption></figure>')
            else:
                figures.append(f'<div class="nomobile">모바일 캡처 없음: {esc(sec["mobile_missing"])}</div>')
            desc = f'<p>{esc(sec["description"])}</p>' if sec.get("description") else ""
            blocks.append(f'<section id="{anchor}" class="sec"><h2>{index}. {esc(sec["title"])}</h2>{desc}'
                          f'<div class="shots">{"".join(figures)}</div>'
                          f'<div class="legend"><ol class="callouts">'
                          f'{legend(sec["callouts"], _colors(pc_shot, m_shot))}</ol></div></section>')
        hidden = "".join(
            f'<template data-state="{esc(s.name)}">{pane(s, uris[s.name], s.caption)}</template>'
            for s in shots.values() if s.section is None)
        data = {
            "stroke": stroke,
            "order": list(shots),
            "shots": {
                s.name: {
                    "caption": s.caption,
                    "section": s.section,
                    "sectionTitle": spec["sections"][s.section - 1]["title"] if s.section else None,
                    "legend": [{"n": int(c["n"]), "text": c["text"],
                                "color": _colors(s).get(int(c["n"]), palette(c["n"]))}
                               for c in (s.callouts or [])] or None,
                    "links": [{"n": l["n"], "go": l["go"], "color": l["color"]} for l in s.links()],
                    "measured": s.measured,
                } for s in shots.values()
            },
        }
        has_links = any(d["links"] for d in data["shots"].values())
        notes = spec.get("notes") or []
        notes_html = ('<section class="notes"><h2>참고</h2><ul>'
                      + "".join(f"<li>{esc(n)}</li>" for n in notes) + "</ul></section>") if notes else ""
        meta = f'<p class="meta">{esc(spec["version"])}</p>' if spec.get("version") else ""
        summary = f'<p class="summary">{esc(spec["summary"])}</p>' if spec.get("summary") else ""
        options = STROKES + ([] if any(v == stroke for v, _ in STROKES) else [(stroke, f"기본 ({stroke:g}px)")])
        select = "".join(f'<option value="{v:g}"{" selected" if v == stroke else ""}>{esc(t)}</option>'
                         for v, t in options)
        bar = ('<div class="viewbar" role="toolbar" aria-label="캡처 보기">'
               + ('<span class="seg" data-group="tab"><button type="button" data-tab="guide" aria-pressed="true">가이드'
                  '</button><button type="button" data-tab="flow" aria-pressed="false">플로우</button></span>'
                  if has_links else "")
               + ('<span class="seg" data-group="view"><button type="button" data-view="ann" aria-pressed="true">'
                  '번호 표시</button><button type="button" data-view="raw" aria-pressed="false">원본</button>'
                  '<button type="button" data-view="both" aria-pressed="false">나란히</button></span>'
                  f'<label class="stroke">굵기 <select>{select}</select></label>' if any_measured else "")
               + "</div>") if any_measured or has_links else ""
        payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
        return PAGE.format(
            lang=esc(spec.get("lang", "ko")), title=esc(spec["title"]), summary=summary, meta=meta,
            toc="".join(toc), sections="\n".join(blocks), notes=notes_html, bar=bar, hidden=hidden,
            data=payload, css=_asset("guide-viewer.css"), js=_asset("guide-viewer.js"), stroke=f"{stroke:g}")
    finally:
        if own_images:
            images.close()


def _vp(shot: Shot) -> str:
    vp = shot.layout.get("viewport") if shot.layout else None
    if vp and vp.get("width") and vp.get("height"):
        return f'{int(vp["width"])}×{int(vp["height"])}'
    return ""


PAGE = """<!DOCTYPE html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{title}</title>
<style>:root{{--fg-stroke:{stroke}px}}
{css}</style></head>
<body><main>
<header class="head"><h1>{title}</h1>
{summary}
{meta}
{bar}</header>
<div class="view-guide">
<nav><ol>{toc}</ol></nav>
{sections}
{notes}
</div>
<div class="view-flow" hidden></div>
</main>
{hidden}
<script type="application/json" id="fg-data">{data}</script>
<script>{js}</script>
</body></html>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("spec", help="guide spec JSON")
    parser.add_argument("-o", "--output", help="output HTML file (required unless --check)")
    parser.add_argument("--check", action="store_true", help="validate only; writes nothing")
    parser.add_argument("--stroke", type=float, default=2.5, help="initial box stroke in px (default 2.5)")
    parser.add_argument("--links", help="JSON {capture: {number: target}} that re-points numbered boxes")
    parser.add_argument("--image", choices=("auto", "webp", "original"), default="auto",
                        help="auto: WebP when cwebp or ImageMagick is installed (default)")
    parser.add_argument("--quality", type=int, default=80, help="WebP quality (default 80)")
    args = parser.parse_args(argv)
    if not args.check and not args.output:
        parser.error("-o/--output is required unless --check is given")
    if not (args.stroke > 0 and math.isfinite(args.stroke) and args.stroke <= 20):
        parser.error("--stroke must be a positive number up to 20")
    if not 1 <= args.quality <= 100:
        parser.error("--quality must be 1-100")
    spec_path = Path(args.spec)
    try:
        spec = _read_json(spec_path)
        links = _read_json(Path(args.links)) if args.links else {}
    except (OSError, ValueError) as exc:
        print(f"error: cannot read spec or links: {exc}", file=sys.stderr)
        return 1
    if not isinstance(links, dict) or not all(isinstance(v, dict) for v in links.values()):
        print('error: --links must be {"capture": {"number": "target"}}', file=sys.stderr)
        return 1
    base = spec_path.resolve().parent
    problems = validate(spec, base, links)
    if problems:
        for p in problems:
            print(f"error: {p}", file=sys.stderr)
        return 1
    if args.check:
        print(f"ok: {len(spec['sections'])} sections")
        return 0
    images = Images(args.image, args.quality)
    try:
        page = render(spec, base, links, args.stroke, images)
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        images.close()
    out = Path(args.output)
    out.write_text(page, encoding="utf-8")
    webp = f", {images.converted} images as WebP" if images.converted else ""
    print(f"wrote {out} ({len(page.encode()) / 1024:.0f} KB, {len(spec['sections'])} sections{webp})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
