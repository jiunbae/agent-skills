#!/usr/bin/env python3
"""Publish self-contained static artifacts (single HTML files, images, PDFs) to a
private S3-compatible bucket and hand out time-limited presigned links.

Standard library only: requests are signed with AWS Signature Version 4.

Commands
  status                      configuration, credentials present (yes/no), bucket privacy
  publish FILE --title T      dry run by default; --execute uploads and refreshes the gallery
  list                        artifacts recorded under the prefix
  delete KEY                  dry run by default; --execute removes it and refreshes the gallery
  link KEY [--expires 7d]     presigned GET URL (at most 7 days)

Configuration (environment; values are never printed)
  STATIC_ARTIFACT_ENDPOINT    default https://s3.jiun.dev
  STATIC_ARTIFACT_BUCKET      default artifacts
  STATIC_ARTIFACT_PREFIX      default artifacts/ (every key must live under it)
  STATIC_ARTIFACT_REGION      default us-east-1
  STATIC_ARTIFACT_ACCESS_KEY_ID / STATIC_ARTIFACT_SECRET_ACCESS_KEY
                              fall back to AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import html
import json
import mimetypes
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ENDPOINT = "https://s3.jiun.dev"
DEFAULT_BUCKET = "artifacts"
DEFAULT_PREFIX = "artifacts/"
DEFAULT_REGION = "us-east-1"
MAX_EXPIRES = 7 * 24 * 3600  # SigV4 presigned URLs cannot outlive 7 days.
GALLERY_NAME = "index.html"
MANIFEST_NAME = "_manifest.json"
RESERVED = {GALLERY_NAME, MANIFEST_NAME}
LARGE_BYTES = 20 * 1024 * 1024
UNSIGNED_PAYLOAD = "UNSIGNED-PAYLOAD"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
# Cloudflare's Browser Integrity Check rejects the default "Python-urllib/x.y"
# agent with "error code: 1010" before the request reaches the S3 server.
USER_AGENT = "static-artifact/1.0 (+https://github.com/jiunbae/agent-skills)"

SECRET_PATTERNS = [
    (re.compile(rb"AKIA[0-9A-Z]{16}"), "looks like an AWS access key id"),
    (re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "contains a private key block"),
    (re.compile(rb"(?i)\b(?:api[_-]?key|secret|password|passwd|token)\b\s*[:=]\s*['\"][^'\"]{8,}"),
     "contains something that looks like a credential assignment"),
    (re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{30,}"), "looks like a GitHub token"),
    (re.compile(rb"\bsk-[A-Za-z0-9_-]{20,}"), "looks like an API secret key"),
]


class ArtifactError(Exception):
    """A refusal or failure reported to the user without a traceback."""


# --------------------------------------------------------------------------- config


@dataclass(frozen=True)
class Config:
    endpoint: str
    bucket: str
    prefix: str
    region: str
    access_key: str | None
    secret_key: str | None

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        prefix = env.get("STATIC_ARTIFACT_PREFIX", DEFAULT_PREFIX).strip("/")
        if not prefix or ".." in prefix.split("/"):
            raise ArtifactError("STATIC_ARTIFACT_PREFIX must be a non-empty path without '..'")
        endpoint = env.get("STATIC_ARTIFACT_ENDPOINT", DEFAULT_ENDPOINT).rstrip("/")
        if not endpoint.startswith("https://") and not endpoint.startswith("http://127.0.0.1") \
                and not endpoint.startswith("http://localhost"):
            raise ArtifactError("STATIC_ARTIFACT_ENDPOINT must use https (plain http only for localhost)")
        return cls(
            endpoint=endpoint,
            bucket=env.get("STATIC_ARTIFACT_BUCKET", DEFAULT_BUCKET),
            prefix=prefix + "/",
            region=env.get("STATIC_ARTIFACT_REGION", DEFAULT_REGION),
            access_key=env.get("STATIC_ARTIFACT_ACCESS_KEY_ID") or env.get("AWS_ACCESS_KEY_ID"),
            secret_key=env.get("STATIC_ARTIFACT_SECRET_ACCESS_KEY") or env.get("AWS_SECRET_ACCESS_KEY"),
        )

    @property
    def has_credentials(self) -> bool:
        return bool(self.access_key and self.secret_key)

    def require_credentials(self) -> None:
        if not self.has_credentials:
            raise ArtifactError(
                "credentials missing: set STATIC_ARTIFACT_ACCESS_KEY_ID and "
                "STATIC_ARTIFACT_SECRET_ACCESS_KEY (for example from the vault-secrets skill)"
            )

    def redact(self, text: str) -> str:
        for value in (self.secret_key, self.access_key):
            if value:
                text = text.replace(value, "***")
        return text


# --------------------------------------------------------------------------- SigV4


def _quote(value: str, safe: str = "-_.~") -> str:
    return urllib.parse.quote(value, safe=safe)


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def signing_key(secret: str, date: str, region: str, service: str = "s3") -> bytes:
    k = _hmac(("AWS4" + secret).encode("utf-8"), date)
    k = _hmac(k, region)
    k = _hmac(k, service)
    return _hmac(k, "aws4_request")


def canonical_query(params: dict[str, str]) -> str:
    return "&".join(f"{_quote(k)}={_quote(v)}" for k, v in sorted(params.items()))


def object_path(bucket: str, key: str = "") -> str:
    path = "/" + _quote(bucket, safe="-_.~")
    if key:
        path += "/" + _quote(key, safe="-_.~/")
    return path


def sign_headers(cfg: Config, method: str, host: str, path: str, query: dict[str, str],
                 payload_hash: str, now: dt.datetime, extra: dict[str, str] | None = None) -> dict[str, str]:
    cfg.require_credentials()
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date = amz_date[:8]
    headers = {"host": host, "x-amz-content-sha256": payload_hash, "x-amz-date": amz_date}
    for k, v in (extra or {}).items():
        headers[k.lower()] = v.strip()
    names = sorted(headers)
    canonical = "\n".join([
        method, path, canonical_query(query),
        "".join(f"{n}:{headers[n]}\n" for n in names),
        ";".join(names), payload_hash,
    ])
    scope = f"{date}/{cfg.region}/s3/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope,
                         hashlib.sha256(canonical.encode()).hexdigest()])
    sig = hmac.new(signing_key(cfg.secret_key, date, cfg.region), to_sign.encode(),
                   hashlib.sha256).hexdigest()
    headers["authorization"] = (f"AWS4-HMAC-SHA256 Credential={cfg.access_key}/{scope}, "
                                f"SignedHeaders={';'.join(names)}, Signature={sig}")
    headers.pop("host")
    return headers


def presign(cfg: Config, key: str, expires: int, now: dt.datetime | None = None,
            host: str | None = None, path: str | None = None) -> str:
    cfg.require_credentials()
    if not 1 <= expires <= MAX_EXPIRES:
        raise ArtifactError(f"expiry must be between 1 second and 7 days ({MAX_EXPIRES}s)")
    now = now or dt.datetime.now(dt.timezone.utc)
    parsed = urllib.parse.urlsplit(cfg.endpoint)
    host = host or parsed.netloc
    path = path or (parsed.path.rstrip("/") + object_path(cfg.bucket, key))
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    scope = f"{amz_date[:8]}/{cfg.region}/s3/aws4_request"
    query = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{cfg.access_key}/{scope}",
        "X-Amz-Date": amz_date,
        "X-Amz-Expires": str(expires),
        "X-Amz-SignedHeaders": "host",
    }
    canonical = "\n".join(["GET", path, canonical_query(query), f"host:{host}\n", "host",
                           UNSIGNED_PAYLOAD])
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope,
                         hashlib.sha256(canonical.encode()).hexdigest()])
    sig = hmac.new(signing_key(cfg.secret_key, amz_date[:8], cfg.region), to_sign.encode(),
                   hashlib.sha256).hexdigest()
    return f"{parsed.scheme}://{host}{path}?{canonical_query(query)}&X-Amz-Signature={sig}"


# --------------------------------------------------------------------------- transport


@dataclass
class Response:
    status: int
    body: bytes
    headers: dict[str, str]


def proxy_hint(resp: "Response") -> str:
    """Name a block by a proxy in front of the S3 server, which answers in plain text."""
    if resp.status < 300 or resp.body.lstrip().startswith(b"<"):
        return ""
    server = resp.headers.get("server", "")
    first = resp.body.decode("utf-8", "replace").strip().splitlines()[:1]
    return f" from {server or 'a proxy'}: {first[0][:80]}" if first else ""


def http_request(method: str, url: str, headers: dict[str, str], body: bytes | None) -> Response:
    headers = {"User-Agent": USER_AGENT, **headers}
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - https enforced in Config
            return Response(resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()})
    except urllib.error.HTTPError as err:
        return Response(err.code, err.read(), {k.lower(): v for k, v in err.headers.items()})


class Client:
    def __init__(self, cfg: Config, transport=http_request, clock=None):
        self.cfg = cfg
        self.transport = transport
        self.clock = clock or (lambda: dt.datetime.now(dt.timezone.utc))
        parsed = urllib.parse.urlsplit(cfg.endpoint)
        self.scheme, self.host, self.base = parsed.scheme, parsed.netloc, parsed.path.rstrip("/")

    def _url(self, key: str = "", query: dict[str, str] | None = None) -> tuple[str, str]:
        path = self.base + object_path(self.cfg.bucket, key)
        qs = canonical_query(query or {})
        return path, f"{self.scheme}://{self.host}{path}" + (f"?{qs}" if qs else "")

    def request(self, method: str, key: str = "", query: dict[str, str] | None = None,
                body: bytes | None = None, headers: dict[str, str] | None = None,
                signed: bool = True) -> Response:
        query = query or {}
        path, url = self._url(key, query)
        payload_hash = hashlib.sha256(body).hexdigest() if body is not None else EMPTY_SHA256
        if signed:
            hdrs = sign_headers(self.cfg, method, self.host, path, query, payload_hash, self.clock(),
                                headers)
        else:
            hdrs = dict(headers or {})
        try:
            return self.transport(method, url, hdrs, body)
        except OSError as err:
            raise ArtifactError(self.cfg.redact(f"{method} failed: {err}")) from None

    def check(self, resp: Response, what: str) -> Response:
        if resp.status >= 300:
            code = ""
            try:
                code = ET.fromstring(resp.body).findtext("Code") or ""
            except ET.ParseError:
                pass
            raise ArtifactError(f"{what} failed: HTTP {resp.status} {code}".strip() + proxy_hint(resp))
        return resp

    # -- bucket privacy -----------------------------------------------------

    def public_reasons(self) -> list[str]:
        reasons = []
        anon = self.request("GET", query={"list-type": "2", "max-keys": "1"}, signed=False)
        if anon.status == 200:
            reasons.append("anonymous listing of the bucket succeeds")
        policy = self.request("GET", query={"policy": ""})
        if policy.status == 200 and _policy_is_public(policy.body):
            reasons.append("bucket policy allows Principal '*' to read objects")
        acl = self.request("GET", query={"acl": ""})
        if acl.status == 200 and b"http://acs.amazonaws.com/groups/global/AllUsers" in acl.body:
            reasons.append("bucket ACL grants AllUsers")
        return reasons

    def require_private(self) -> None:
        reasons = self.public_reasons()
        if reasons:
            raise ArtifactError("refusing: the bucket is public (" + "; ".join(reasons) + ")")

    # -- manifest -----------------------------------------------------------

    def load_manifest(self) -> list[dict]:
        resp = self.request("GET", self.cfg.prefix + MANIFEST_NAME)
        if resp.status == 404:
            return []
        self.check(resp, "reading the manifest")
        data = json.loads(resp.body or b"[]")
        return data if isinstance(data, list) else []

    def save_manifest(self, entries: list[dict]) -> None:
        body = json.dumps(entries, ensure_ascii=False, indent=2).encode()
        self.check(self.request("PUT", self.cfg.prefix + MANIFEST_NAME, body=body,
                                headers={"content-type": "application/json"}), "writing the manifest")

    def refresh_gallery(self, entries: list[dict], expires: int) -> str:
        now = self.clock()
        items = []
        for e in sorted(entries, key=lambda x: x.get("published_at", ""), reverse=True):
            link = presign(self.cfg, e["key"], expires, now=now)
            items.append(
                f'<li><a href="{html.escape(link)}">{html.escape(e.get("title") or e["key"])}</a>'
                f' <small>{html.escape(e.get("published_at", "")[:10])} · '
                f'{_human(e.get("size", 0))}</small></li>'
            )
        until = (now + dt.timedelta(seconds=expires)).strftime("%Y-%m-%d %H:%M UTC")
        page = GALLERY_TEMPLATE.format(count=len(entries), until=until,
                                       items="\n".join(items) or "<li>(empty)</li>")
        key = self.cfg.prefix + GALLERY_NAME
        self.check(self.request("PUT", key, body=page.encode(),
                                headers={"content-type": "text/html; charset=utf-8",
                                         "cache-control": "no-store"}), "writing the gallery")
        return presign(self.cfg, key, expires, now=now)


GALLERY_TEMPLATE = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Artifacts</title>
<style>body{{font:16px/1.6 -apple-system,system-ui,sans-serif;max-width:760px;margin:40px auto;padding:0 16px}}
li{{margin:.4em 0}}small{{color:#666}}</style></head>
<body><h1>Artifacts ({count})</h1>
<p><small>Links in this page expire at {until}. Run <code>artifact.py publish</code> or
<code>artifact.py link</code> again for fresh ones.</small></p>
<ul>
{items}
</ul></body></html>
"""


def _policy_is_public(body: bytes) -> bool:
    try:
        policy = json.loads(body)
    except ValueError:
        return False
    for stmt in policy.get("Statement", []):
        if stmt.get("Effect") != "Allow":
            continue
        principal = stmt.get("Principal")
        anyone = principal == "*" or (isinstance(principal, dict) and
                                      "*" in _as_list(principal.get("AWS")))
        actions = _as_list(stmt.get("Action"))
        if anyone and any(a in ("s3:GetObject", "s3:*", "*", "s3:ListBucket") for a in actions):
            return True
    return False


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _human(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return str(size)


# --------------------------------------------------------------------------- keys


def slugify(text: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return slug[:60] or "artifact"


def default_key(cfg: Config, path: Path, title: str, today: dt.date) -> str:
    ext = path.suffix.lower() or ".html"
    return f"{cfg.prefix}{today:%Y%m%d}-{slugify(title) if title else slugify(path.stem)}{ext}"


def validate_key(cfg: Config, key: str) -> str:
    key = key.lstrip("/")
    if not key.startswith(cfg.prefix):
        key_in_prefix = cfg.prefix + key
    else:
        key_in_prefix = key
    parts = key_in_prefix.split("/")
    if any(p in ("", ".", "..") for p in parts) or "\\" in key_in_prefix:
        raise ArtifactError(f"refusing key {key!r}: empty, '.' or '..' segments are not allowed")
    if not key_in_prefix.startswith(cfg.prefix) or len(key_in_prefix) <= len(cfg.prefix):
        raise ArtifactError(f"refusing key {key!r}: outside the allowed prefix {cfg.prefix!r}")
    if key_in_prefix[len(cfg.prefix):] in RESERVED:
        raise ArtifactError(f"refusing key {key!r}: {', '.join(sorted(RESERVED))} are reserved")
    return key_in_prefix


def strict_key(cfg: Config, key: str) -> str:
    """For delete/link: the key must already be spelled with the prefix."""
    if not key.startswith(cfg.prefix):
        raise ArtifactError(f"refusing key {key!r}: outside the allowed prefix {cfg.prefix!r}")
    return validate_key(cfg, key)


def parse_expires(text: str) -> int:
    m = re.fullmatch(r"(\d+)([smhd]?)", text.strip())
    if not m:
        raise ArtifactError(f"cannot read expiry {text!r}; use e.g. 3600, 12h or 7d")
    seconds = int(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]
    if not 1 <= seconds <= MAX_EXPIRES:
        raise ArtifactError("expiry must be between 1 second and 7 days")
    return seconds


def inspect_file(path: Path) -> tuple[int, str, list[str]]:
    if not path.is_file():
        raise ArtifactError(f"not a file: {path}")
    data = path.read_bytes()
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if ctype == "text/html":
        ctype = "text/html; charset=utf-8"
    warnings = []
    if len(data) > LARGE_BYTES:
        warnings.append(f"large file ({_human(len(data))}); consider compressing images")
    if path.suffix.lower() in (".html", ".htm"):
        for m in re.finditer(rb"""(?:src|href)\s*=\s*["'](?!https?:|data:|#|mailto:)([^"']+)["']""", data):
            warnings.append(f"references a local file that will not be uploaded: {m.group(1).decode(errors='replace')[:80]}")
            break
    for pattern, label in SECRET_PATTERNS:
        if pattern.search(data):
            warnings.append(f"possible secret: {label}; check before sharing")
    return len(data), ctype, warnings


# --------------------------------------------------------------------------- commands


def cmd_status(client: Client, out) -> int:
    cfg = client.cfg
    print(f"endpoint:    {cfg.endpoint}", file=out)
    print(f"bucket:      {cfg.bucket}", file=out)
    print(f"prefix:      {cfg.prefix}", file=out)
    print(f"credentials: {'present' if cfg.has_credentials else 'missing'}", file=out)
    if not cfg.has_credentials:
        return 2
    head = client.request("HEAD")
    print(f"bucket reachable: {'yes' if head.status < 300 else f'no (HTTP {head.status}{proxy_hint(head)})'}", file=out)
    reasons = client.public_reasons()
    print("bucket privacy: " + ("PUBLIC - " + "; ".join(reasons) if reasons else "private"), file=out)
    return 0 if head.status < 300 and not reasons else 1


def cmd_publish(client: Client, args, out) -> int:
    cfg = client.cfg
    path = Path(args.file)
    size, ctype, warnings = inspect_file(path)
    title = args.title.strip()
    if not title:
        raise ArtifactError("--title is required")
    today = client.clock().date()
    key = validate_key(cfg, args.key) if args.key else default_key(cfg, path, title, today)
    expires = parse_expires(args.expires)
    print(f"key:      {key}", file=out)
    print(f"size:     {_human(size)}", file=out)
    print(f"type:     {ctype}", file=out)
    print(f"title:    {title}", file=out)
    print(f"link ttl: {expires // 3600}h" if expires >= 3600 else f"link ttl: {expires}s", file=out)
    for w in warnings:
        print(f"warning:  {w}", file=out)
    if not args.execute:
        print("dry run: nothing uploaded. Re-run with --execute only after the user asked to share it.",
              file=out)
        return 0
    cfg.require_credentials()
    client.require_private()
    entries = client.load_manifest()
    if any(e["key"] == key for e in entries) and not args.replace:
        raise ArtifactError(f"{key} already exists; pass --replace to overwrite it")
    client.check(client.request("PUT", key, body=path.read_bytes(),
                                headers={"content-type": ctype}), "upload")
    now = client.clock().replace(microsecond=0).isoformat()
    entries = [e for e in entries if e["key"] != key]
    entries.append({"key": key, "title": title, "size": size, "content_type": ctype,
                    "published_at": now})
    client.save_manifest(entries)
    gallery = client.refresh_gallery(entries, expires)
    print(f"published: {key}", file=out)
    print(f"link:      {presign(cfg, key, expires, now=client.clock())}", file=out)
    print(f"gallery:   {gallery}", file=out)
    return 0


def cmd_list(client: Client, out, as_json: bool) -> int:
    client.cfg.require_credentials()
    entries = sorted(client.load_manifest(), key=lambda e: e.get("published_at", ""), reverse=True)
    if as_json:
        json.dump(entries, out, ensure_ascii=False, indent=2)
        print(file=out)
        return 0
    if not entries:
        print("(no artifacts)", file=out)
    for e in entries:
        print(f"{e.get('published_at', '')[:16]}  {_human(e.get('size', 0)):>9}  {e['key']}  "
              f"{e.get('title', '')}", file=out)
    return 0


def cmd_delete(client: Client, args, out) -> int:
    cfg = client.cfg
    key = strict_key(cfg, args.key)
    cfg.require_credentials()
    entries = client.load_manifest()
    known = next((e for e in entries if e["key"] == key), None)
    head = client.request("HEAD", key)
    exists = head.status < 300
    print(f"key:    {key}", file=out)
    print(f"title:  {known.get('title', '') if known else '(not in manifest)'}", file=out)
    print(f"exists: {'yes' if exists else 'no'}", file=out)
    if not args.execute:
        print("dry run: nothing deleted. Re-run with --execute after the user confirms.", file=out)
        return 0
    if not exists and not known:
        raise ArtifactError(f"{key} does not exist")
    client.require_private()
    if exists:
        client.check(client.request("DELETE", key), "delete")
    entries = [e for e in entries if e["key"] != key]
    client.save_manifest(entries)
    client.refresh_gallery(entries, parse_expires(args.expires))
    print(f"deleted: {key}", file=out)
    return 0


def cmd_link(client: Client, args, out) -> int:
    key = args.key
    cfg = client.cfg
    if key.startswith(cfg.prefix) and key[len(cfg.prefix):] == GALLERY_NAME:
        key = cfg.prefix + GALLERY_NAME
    else:
        key = strict_key(cfg, key)
    cfg.require_credentials()
    head = client.request("HEAD", key)
    if head.status >= 300:
        raise ArtifactError(f"{key} does not exist (HTTP {head.status})")
    print(presign(cfg, key, parse_expires(args.expires), now=client.clock()), file=out)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="artifact.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="show configuration and bucket privacy")
    pub = sub.add_parser("publish", help="dry run, or --execute to upload")
    pub.add_argument("file")
    pub.add_argument("--title", required=True)
    pub.add_argument("--key", help="object key under the prefix (default: YYYYMMDD-<title-slug>.<ext>)")
    pub.add_argument("--expires", default="7d", help="link lifetime, at most 7d (default 7d)")
    pub.add_argument("--replace", action="store_true", help="overwrite an existing key")
    pub.add_argument("--execute", action="store_true", help="actually upload")
    ls = sub.add_parser("list", help="list published artifacts")
    ls.add_argument("--json", action="store_true")
    de = sub.add_parser("delete", help="dry run, or --execute to delete")
    de.add_argument("key")
    de.add_argument("--expires", default="7d", help="lifetime of the refreshed gallery links")
    de.add_argument("--execute", action="store_true")
    li = sub.add_parser("link", help="presigned link for an existing key")
    li.add_argument("key")
    li.add_argument("--expires", default="7d")
    return p


def main(argv: list[str] | None = None, env: dict[str, str] | None = None, transport=http_request,
         out=None, err=None, clock=None) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    args = build_parser().parse_args(argv)
    cfg = None
    try:
        cfg = Config.from_env(env)
        client = Client(cfg, transport=transport, clock=clock)
        if args.cmd == "status":
            return cmd_status(client, out)
        if args.cmd == "publish":
            return cmd_publish(client, args, out)
        if args.cmd == "list":
            return cmd_list(client, out, args.json)
        if args.cmd == "delete":
            return cmd_delete(client, args, out)
        return cmd_link(client, args, out)
    except ArtifactError as exc:
        msg = cfg.redact(str(exc)) if cfg else str(exc)
        print(f"error: {msg}", file=err)
        return 1


if __name__ == "__main__":
    sys.exit(main())
