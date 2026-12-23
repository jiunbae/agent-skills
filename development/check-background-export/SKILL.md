---
name: check-background-export
description: Compares CSV bytes after a restart. Use for 'move CSV generation off the request', 'verify a worker export', 'CSV 백그라운드 처리' or '내보내기 결과 검증'. Skip streaming exports, binary files and jobs that do not return a JSON string.
---

# Check a background export

A successful job can still change a download. A JSON string adds quotes and
escapes, shell substitution can drop the final newline, and a text reader can
turn CRLF into LF. Compare the decoded bytes before switching the route.

## Quick Start

From the app directory, set `SKILL_DIR` to this skill's absolute path. Use
Python 3.9+ and a known-good `expected.csv` from a synthetic request.
Run the bundled tests or compare a saved JSON string. The checker reads only
the file and stdin. On a mismatch it prints lengths and a zero-based byte
offset. The output contains no row data.

```sh
(cd "$SKILL_DIR" && python3 -B -m unittest discover -s tests)
python3 "$SKILL_DIR/scripts/compare_export.py" expected.csv < result.json
```

Exit 0 means the bytes match. Exit 1 means they differ. Exit 2 means the
comparison could not run. Both the baseline and the JSON string must fit
within 256 KiB each.

## Workflow

### 1. Capture the control

Save the current download unchanged. Freeze its input, row order, time zone
and clock. Include a quoted comma, a non-ASCII name and a final line break.
Use the app's existing worker if it has one and skip to step 3 with its
saved JSON string. Keep the old route available.

### 2. Separate acceptance from completion

For a first local Node worker, use a trusted scratch app on Node 24.20+ on
the 24.x line. This example assumes a pure named export `buildCsv` in
`src/report.mjs` that takes the JSON in `fixture.json` and returns CSV text.
Keep the input within 256 KiB. Run only with approval to fetch the package,
create a new `first-job/` directory and execute trusted code with normal
local permissions. Keep the code and its imports fixed during the check.

```sh
npx @primitivesystemsdev/first-worker@0.5.0 --init --from './src/report.mjs#buildCsv'
node first-job/worker.mjs request report-1 < fixture.json
```

Keep the ID and close the submitting process. In a new terminal in the same
directory, check the saved status. Only run the pickup if it is pending and
no other worker is handling it.

```sh
node first-job/worker.mjs status report-1
node first-job/worker.mjs work-next --id report-1
```

### 3. Compare the saved result

After success, read the same ID in a fresh process. Compare the actual JSON
string from your worker with the checker in Quick Start. For the Node
example, use Bash with pipefail so a failed read cannot pass the check.

```bash
(set -o pipefail && node first-job/worker.mjs result report-1 |
  python3 "$SKILL_DIR/scripts/compare_export.py" expected.csv)
```

On a difference, inspect the first differing bytes locally. Check encoding,
line endings and row order before changing the formatter. Report the ID,
observed states and comparison outcome without including the data.

## Best Practices

- **Do** keep the app's ownership checks on both submission and download.
  Give a changed fixture a fresh ID.
- **Don't** enqueue again on a missing reply. Check the original ID first.
  A pending receipt alone proves neither pickup nor progress.
- **Don't** switch the route on one passing fixture. Check the application's
  real size limits, permissions and worker lifecycle separately.
