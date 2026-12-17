---
name: feature-guide
description: Builds a one-page, illustrated feature guide for a web app — a feature list taken from the code, PC (1440×900) and mobile captures with numbered callouts, assembled into a single self-contained HTML file and published with static-artifact. Use when the user asks for a feature guide, user manual, walkthrough, onboarding doc or "기능 가이드", "사용 설명서", "화면 설명서", "기능 소개 문서", "스크린샷 가이드".
---

# Feature Guide

A guide made of real captures from a running build, each with 2–6 numbered boxes and a
matching numbered list. It ends as one HTML file with every image inlined. Readers can
switch each capture between **numbered**, **original** and **side by side**, pick the box
stroke, hover a list item to light up its box, click marked areas to move to the next
screen state, and open a **flow** tab that draws every screen-to-screen link as a graph.

- `scripts/annotate.js` — injected into the page; finds elements (CSS selector, then
  aria-label, then visible text) and lays out numbered, colour-coded boxes. `measure()`
  only records the layout (for a clean capture); `annotate()` also paints it.
- `scripts/build-guide.py` — checks a spec JSON and the captures, then writes the
  single-file HTML guide with `guide-viewer.css` and `guide-viewer.js` inlined.

## Ground rules

- **Captures are evidence.** Every screen in the guide comes from a capture you took in
  this task. When a screen cannot be captured, say so in the guide (`mobile_missing`) or
  leave the feature out; never draw, mock or describe a screen you did not see.
- **Local data only.** Run against a local or disposable environment with a test account
  and test data. Do not change production data, and do not capture real people's
  personal information. If only production is available, stop and ask.
- **Code is the source of truth** for which features exist; the running app is the source
  for what they look like.

## Workflow

### 1. Confirm the scope

Agree with the user on the app, the audience (end users, admins, internal), the language,
and which areas to cover. Note the commit or build you will capture (`git rev-parse
--short HEAD`) for the guide's `version` line.

### 2. List the features from the code

Read routes, navigation, menus and feature flags to list the user-facing features. Order
them the way a user meets them. Each becomes one section with its own number `NN` (01,
02, …). Mark features hidden behind flags or roles you cannot enable.

### 3. Prepare the capture environment

Start the app locally (or on a disposable environment) with a test account and seeded
test data. Drive the browser with Playwright: the project's own install, or a scratch
folder with `npm i playwright` outside the repo. If the package wants a browser build
that is not downloaded, point `chromium.launch({ executablePath })` at a Chromium that
is already in the Playwright cache instead of downloading another. Turn off animations
and dismiss banners that would cover the UI.

### 4. Capture PC and mobile with numbered callouts

For each section, capture the PC viewport at **1440×900** and a mobile viewport (for
example 390×844 or 430×932, `isMobile: true`). Mark **2–6** elements per capture, and use
the **same numbers for the same elements** on PC and mobile. Measure, then take a
**clean** screenshot: the guide draws the boxes itself.

```js
await page.setViewportSize({ width: 1440, height: 900 });
await page.addScriptTag({ path: "<skill>/scripts/annotate.js" });
const layout = await page.evaluate((t) => window.featureGuide.measure(t), [
  { n: 1, selector: "[data-testid=save]" },
  { n: 2, label: "내보내기", go: "pc-01-editor.export" },   // clicking it opens that capture
  { text: "댓글 3", go: "pc-01-editor.comments" },          // click area only, no number
]);
fs.writeFileSync("captures/pc-01-editor.json", JSON.stringify(layout, null, 2));
await page.screenshot({ path: "captures/pc-01-editor.png" });
```

- File names: `pc-NN-<slug>.png` and `m-NN-<slug>.png`, with the layout JSON beside each.
  Each number gets its own colour; the list in the guide uses the same colours.
- **Pin targets that are hard to name.** When text or labels repeat (two "Review" buttons),
  find the element with a Playwright locator, set an attribute on it
  (`el.setAttribute("data-fg", "5")`) and target `{ selector: '[data-fg="5"]' }`. Other
  fields: `index`, `up` (climb to the row or card), `rect`, `pad` — see the top of
  `annotate.js`.
- Scroll so every target is on screen before measuring. Mobile layouts often have a sticky
  bar at the top: keep targets below it, or the box lands on the bar. When the targets do
  not fit one mobile screen, use a taller phone viewport or pick fewer targets.
- `layout.missing` lists targets it could not find. Fix the target or recapture; do not
  ship a capture with a missing number.
- **Screen states.** For a dialog, an open tab or an expanded panel, perform the action in
  the same viewport and capture the result as `<name>.<state>` (for example
  `pc-02-share.dialog.png` + `.json`). Link to it with `go` on the target that opens it,
  and add a `go` back where the state has a close or back control. States reached only
  through `go` do not need a section; give them a caption under `states` in the spec, and
  callouts too when the state has numbered marks (the build refuses marks without them).
- `annotate(targets, { stroke: 2.5 })` paints the same boxes into the page, for a flat
  image to post somewhere without the guide; call `clear()` afterwards.
- Open a few captures and look at them before moving on.

### 5. Write the one-page guide

Write `guide.json` next to the `captures/` folder (format in the docstring of
`scripts/build-guide.py`). Each section has a title, one or two sentences on what the
feature is for, the PC and mobile captures, their layout files, and one callout line per
number. Then build it:

```bash
python3 <skill>/scripts/build-guide.py guide.json --check
python3 <skill>/scripts/build-guide.py guide.json -o feature-guide.html --stroke 2.5
```

- `--check` refuses wrong file names or numbers, 1 or more than 6 callouts, callout
  numbers that differ from the marked ones, missing image files, a missing mobile capture
  without a stated reason, and `go` links to captures that do not exist.
- `--links links.json` re-points numbered boxes without measuring again:
  `{"pc-02-share": {"2": "pc-02-share.dialog"}}`.
- Images become WebP when `cwebp` or ImageMagick is installed (`--image auto`, the
  default), which usually cuts the file to a third; `--image original` keeps them as is.
- A layout JSON without `"mode": "measure"` (painted with `annotate()`) is shown as a flat
  image, so older captures still build: its `go` links still work, but the original and
  side-by-side views need a measured capture. Colours, numbers and boxes in every layout
  are checked before they reach the page.
- With any `go` link the page gets a **플로우** tab (also `#flow` in the address): one
  graph per connected group of captures, left to right in click order, dashed arrows for
  links that go back. Clicking a card opens a preview with the capture, its numbered list
  and its actions; ←/→ step through the same flow.

Open the HTML in a browser and read it through: switch the views, click every marked
area once, and open the flow tab.

### 6. Publish with static-artifact

Hand the single HTML to the `static-artifact` skill: dry run first, then publish only
when the user asked to share it. Report the link, when it expires, the build it was
captured from, and any feature you left out or could not capture.
