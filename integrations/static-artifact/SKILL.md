---
name: static-artifact
description: Publishes a finished, self-contained static artifact (a single HTML page, image or PDF) to the user's private S3-compatible bucket and returns a presigned link that expires in at most 7 days, plus a refreshed gallery page. Use when the user asks to share, publish, upload or get a link for a report, guide, mockup or other generated page — "링크로 공유", "아티팩트 게시", "업로드해서 링크", "share this page", "publish the report". Always dry-run first; upload only after the user asked to share.
---

# Static Artifact

`scripts/artifact.py` uploads one file to a **private** bucket and prints a presigned
link. It uses only the Python standard library (requests are signed with SigV4), so it
runs anywhere `python3` exists.

## Rules

- **Dry run first, every time.** `publish` and `delete` only report what they would do
  unless `--execute` is given.
- **Publish only on request.** Run `publish --execute` only when the user asked to share
  or publish the file in this conversation. A finished file is not a request to share it.
- **Private buckets only.** The script refuses to write when the bucket allows anonymous
  listing, has a policy granting `Principal: "*"`, or an ACL granting AllUsers.
- **Links expire.** Presigned links last at most 7 days (`--expires`, default `7d`). Say
  the expiry date when you hand a link over. Run `link` again for a fresh one.
- **Credentials stay in the environment.** Never print, echo or paste their values. If
  they are missing, fetch them with the `vault-secrets` skill into the environment of the
  one command that needs them.
- **Cite code by commit.** When a page points at source code, link the commit you checked
  and the file path on the code host (for example
  `https://github.com/<owner>/<repo>/blob/<sha>/<path>`), not a branch that moves. Keep
  local paths (`/Users/...`, worktree folders, symlinks) out of anything you publish.
- **One self-contained file.** Inline images (data URIs), CSS and scripts. The dry run
  warns about local `src`/`href` references that would break after upload, and about
  strings that look like secrets. Resolve every warning before `--execute`.

## Configuration

| Variable | Default |
|:--|:--|
| `STATIC_ARTIFACT_ENDPOINT` | `https://s3.jiun.dev` |
| `STATIC_ARTIFACT_BUCKET` | `artifacts` |
| `STATIC_ARTIFACT_PREFIX` | `artifacts/` — every key must live under it |
| `STATIC_ARTIFACT_REGION` | `us-east-1` |
| `STATIC_ARTIFACT_ACCESS_KEY_ID`, `STATIC_ARTIFACT_SECRET_ACCESS_KEY` | fall back to `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` |

The endpoint must be `https` (plain `http` is accepted only for `localhost`).

## Workflow

### 1. Check the setup

```bash
python3 scripts/artifact.py status
```

It prints the endpoint, bucket, prefix, whether credentials are present (never their
values), whether the bucket is reachable, and whether it is private. Exit code `2` means
credentials are missing; `1` means unreachable or public.

If `bucket reachable` names a proxy, such as `HTTP 403 from cloudflare: error code: 1010`,
the request was stopped in front of the S3 server and never reached it. The script
sends its own `User-Agent` because Cloudflare's Browser Integrity Check blocks the
default `Python-urllib` one.

### 2. Dry run

```bash
python3 scripts/artifact.py publish ./report.html --title "주간 보고서"
```

Shows the object key (`<prefix>YYYYMMDD-<title-slug>.<ext>` unless `--key` is given), size,
content type, title, link lifetime and warnings. Show this to the user when anything in it
is surprising.

### 3. Publish

```bash
python3 scripts/artifact.py publish ./report.html --title "주간 보고서" --execute
```

Uploads the file, records it in `<prefix>_manifest.json`, rewrites the gallery page
`<prefix>index.html` with fresh links to every artifact, and prints the artifact link and
the gallery link. An existing key is not overwritten without `--replace`.

### 4. List, link, delete

```bash
python3 scripts/artifact.py list            # --json for machine-readable output
python3 scripts/artifact.py link artifacts/20261210-report.html --expires 24h
python3 scripts/artifact.py delete artifacts/20261210-report.html            # dry run
python3 scripts/artifact.py delete artifacts/20261210-report.html --execute  # after the user confirms
```

`delete` and `link` take the full key including the prefix. Keys outside the prefix, keys
with `..`, and the reserved names `index.html` and `_manifest.json` are refused. `delete
--execute` also refreshes the gallery.

## Reporting

Report the link, its expiry date and time, the gallery link, and any warning the dry run
showed. Do not claim the page was shared with anyone: a presigned link is a capability,
and whoever holds it can open the file until it expires.
