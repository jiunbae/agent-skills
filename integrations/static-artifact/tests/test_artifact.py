import datetime as dt
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "artifact.py"
SPEC = importlib.util.spec_from_file_location("artifact", SCRIPT)
artifact = importlib.util.module_from_spec(SPEC)
# dataclasses resolves the defining module through sys.modules (Python <= 3.14).
sys.modules[SPEC.name] = artifact
SPEC.loader.exec_module(artifact)

ACCESS = "AKIDTESTACCESSKEY000"
SECRET = "test-secret-value-never-printed"
ENV = {
    "STATIC_ARTIFACT_ENDPOINT": "https://s3.example.test",
    "STATIC_ARTIFACT_BUCKET": "private-bucket",
    "STATIC_ARTIFACT_PREFIX": "artifacts/",
    "STATIC_ARTIFACT_ACCESS_KEY_ID": ACCESS,
    "STATIC_ARTIFACT_SECRET_ACCESS_KEY": SECRET,
}
NOW = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.timezone.utc)


class FakeS3:
    """In-memory bucket. `public` switches on anonymous listing."""

    def __init__(self, public=False, policy=None):
        self.objects = {}
        self.public = public
        self.policy = policy
        self.calls = []

    def __call__(self, method, url, headers, body):
        parts = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
        path = urllib.parse.unquote(parts.path)
        _, bucket, *rest = path.split("/", 2)
        key = rest[0] if rest else ""
        signed = "authorization" in headers
        self.calls.append((method, key, sorted(query), signed))
        if not signed:
            return artifact.Response(200 if self.public else 403, b"", {})
        if not key:
            if "policy" in query:
                if self.policy is None:
                    return artifact.Response(404, b"<Error><Code>NoSuchBucketPolicy</Code></Error>", {})
                return artifact.Response(200, json.dumps(self.policy).encode(), {})
            if "acl" in query:
                return artifact.Response(200, b"<AccessControlPolicy/>", {})
            return artifact.Response(200, b"", {})
        if method == "PUT":
            self.objects[key] = body
            return artifact.Response(200, b"", {})
        if method in ("GET", "HEAD"):
            if key not in self.objects:
                return artifact.Response(404, b"<Error><Code>NoSuchKey</Code></Error>", {})
            return artifact.Response(200, self.objects[key] if method == "GET" else b"", {})
        if method == "DELETE":
            self.objects.pop(key, None)
            return artifact.Response(204, b"", {})
        return artifact.Response(405, b"", {})

    def writes(self):
        return [c for c in self.calls if c[0] in ("PUT", "DELETE")]


def run(argv, s3=None, env=None):
    out, err = io.StringIO(), io.StringIO()
    code = artifact.main(argv, env=ENV if env is None else env, transport=s3 or FakeS3(),
                         out=out, err=err, clock=lambda: NOW)
    return code, out.getvalue(), err.getvalue()


class TransportTests(unittest.TestCase):
    def test_requests_carry_a_named_user_agent(self):
        seen = {}

        class Resp(io.BytesIO):
            status, headers = 200, {}

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(req, timeout):
            seen.update(req.header_items())
            return Resp(b"")

        original = artifact.urllib.request.urlopen
        artifact.urllib.request.urlopen = fake_urlopen
        try:
            artifact.http_request("GET", "https://s3.example.test/b", {"x-amz-date": "x"}, None)
        finally:
            artifact.urllib.request.urlopen = original
        self.assertEqual(seen.get("User-agent"), artifact.USER_AGENT)
        self.assertEqual(seen.get("X-amz-date"), "x")


class SigV4Tests(unittest.TestCase):
    def test_presign_matches_the_published_aws_example(self):
        # AWS S3 docs, "Authenticating Requests: Using Query Parameters" example.
        cfg = artifact.Config("https://examplebucket.s3.amazonaws.com", "examplebucket", "x/",
                              "us-east-1", "AKIAIOSFODNN7EXAMPLE",
                              "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
        url = artifact.presign(cfg, "test.txt", 86400,
                               now=dt.datetime(2013, 5, 24, tzinfo=dt.timezone.utc),
                               host="examplebucket.s3.amazonaws.com", path="/test.txt")
        self.assertTrue(url.endswith(
            "X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404"), url)

    def test_presign_refuses_more_than_seven_days(self):
        cfg = artifact.Config.from_env(ENV)
        with self.assertRaises(artifact.ArtifactError):
            artifact.presign(cfg, "artifacts/a.html", 7 * 86400 + 1, now=NOW)
        with self.assertRaises(artifact.ArtifactError):
            artifact.parse_expires("8d")
        self.assertEqual(artifact.parse_expires("7d"), 604800)


class KeyTests(unittest.TestCase):
    def setUp(self):
        self.cfg = artifact.Config.from_env(ENV)

    def test_reserved_and_outside_prefix_are_refused(self):
        for bad in ("artifacts/index.html", "artifacts/_manifest.json", "other/a.html",
                    "artifacts/../x.html", "artifacts/"):
            with self.subTest(bad=bad), self.assertRaises(artifact.ArtifactError):
                artifact.strict_key(self.cfg, bad)
        self.assertEqual(artifact.strict_key(self.cfg, "artifacts/a.html"), "artifacts/a.html")

    def test_plain_http_endpoint_is_refused(self):
        with self.assertRaises(artifact.ArtifactError):
            artifact.Config.from_env({**ENV, "STATIC_ARTIFACT_ENDPOINT": "http://s3.example.test"})


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.page = Path(self.tmp.name) / "report.html"
        self.page.write_text("<!DOCTYPE html><title>t</title><p>hello</p>", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_publish_is_a_dry_run_by_default(self):
        s3 = FakeS3()
        code, out, _ = run(["publish", str(self.page), "--title", "Weekly Report"], s3)
        self.assertEqual(code, 0)
        self.assertIn("key:      artifacts/20261210-weekly-report.html", out)
        self.assertIn("dry run", out)
        self.assertEqual(s3.calls, [])

    def test_execute_uploads_updates_manifest_and_gallery(self):
        s3 = FakeS3()
        code, out, err = run(["publish", str(self.page), "--title", "주간 보고", "--key",
                              "weekly.html", "--execute"], s3)
        self.assertEqual(code, 0, err)
        self.assertIn("artifacts/weekly.html", s3.objects)
        manifest = json.loads(s3.objects["artifacts/_manifest.json"])
        self.assertEqual(manifest[0]["title"], "주간 보고")
        gallery = s3.objects["artifacts/index.html"].decode()
        self.assertIn("주간 보고", gallery)
        self.assertIn("X-Amz-Expires=604800", gallery)
        self.assertIn("gallery:", out)
        self.assertNotIn(SECRET, out + err + gallery)

        code, _, err = run(["publish", str(self.page), "--title", "again", "--key", "weekly.html",
                            "--execute"], s3)
        self.assertEqual(code, 1)
        self.assertIn("--replace", err)

    def test_public_bucket_is_refused_before_any_write(self):
        for s3 in (FakeS3(public=True),
                   FakeS3(policy={"Statement": [{"Effect": "Allow", "Principal": "*",
                                                 "Action": "s3:GetObject"}]})):
            with self.subTest(public=s3.public):
                code, _, err = run(["publish", str(self.page), "--title", "x", "--execute"], s3)
                self.assertEqual(code, 1)
                self.assertIn("public", err)
                self.assertEqual(s3.writes(), [])

    def test_warnings_flag_secrets_and_local_references(self):
        self.page.write_text('<img src="shot.png"><script>const token = "abcdefghijklmnop"</script>')
        code, out, _ = run(["publish", str(self.page), "--title", "x"])
        self.assertEqual(code, 0)
        self.assertIn("local file", out)
        self.assertIn("possible secret", out)

    def test_delete_dry_run_then_execute(self):
        s3 = FakeS3()
        run(["publish", str(self.page), "--title", "a", "--key", "a.html", "--execute"], s3)
        before = len(s3.writes())
        code, out, _ = run(["delete", "artifacts/a.html"], s3)
        self.assertEqual(code, 0)
        self.assertIn("dry run", out)
        self.assertEqual(len(s3.writes()), before)
        code, _, err = run(["delete", "artifacts/a.html", "--execute"], s3)
        self.assertEqual(code, 0, err)
        self.assertNotIn("artifacts/a.html", s3.objects)
        self.assertEqual(json.loads(s3.objects["artifacts/_manifest.json"]), [])

    def test_delete_refuses_reserved_and_outside_keys(self):
        for key in ("artifacts/index.html", "artifacts/_manifest.json", "elsewhere/a.html"):
            with self.subTest(key=key):
                s3 = FakeS3()
                code, _, err = run(["delete", key, "--execute"], s3)
                self.assertEqual(code, 1)
                self.assertIn("refusing", err)
                self.assertEqual(s3.calls, [])

    def test_missing_credentials_are_reported_without_values(self):
        env = {k: v for k, v in ENV.items() if "SECRET" not in k}
        code, out, _ = run(["status"], env=env)
        self.assertEqual(code, 2)
        self.assertIn("credentials: missing", out)
        code, out, _ = run(["status"])
        self.assertIn("credentials: present", out)
        self.assertIn("bucket privacy: private", out)
        self.assertNotIn(SECRET, out)
        self.assertNotIn(ACCESS, out)

    def test_proxy_block_is_named_in_status(self):
        def blocked(method, url, headers, body):
            return artifact.Response(403, b"error code: 1010\n", {"server": "cloudflare"})
        code, out, _ = run(["status"], blocked)
        self.assertEqual(code, 1)
        self.assertIn("no (HTTP 403 from cloudflare: error code: 1010)", out)

    def test_link_requires_existing_key(self):
        s3 = FakeS3()
        code, _, err = run(["link", "artifacts/nope.html"], s3)
        self.assertEqual(code, 1)
        run(["publish", str(self.page), "--title", "a", "--key", "a.html", "--execute"], s3)
        code, out, _ = run(["link", "artifacts/a.html", "--expires", "1h"], s3)
        self.assertEqual(code, 0)
        self.assertIn("X-Amz-Expires=3600", out)
        code, out, _ = run(["link", "artifacts/index.html"], s3)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
