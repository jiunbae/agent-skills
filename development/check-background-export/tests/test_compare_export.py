import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from scripts.compare_export import LIMIT, compare


class CompareExportTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.baseline = Path(directory.name) / "expected.csv"

    def check(self, expected, raw):
        self.baseline.write_bytes(expected)
        result = compare(self.baseline, BytesIO(raw))
        self.assertEqual(self.baseline.read_bytes(), expected)
        return result

    def test_decodes_once_and_preserves_embedded_newlines(self):
        csv = 'name,note\r\n봄,"a\nb"\r\n'
        code, _ = self.check(csv.encode(), json.dumps(csv).encode() + b"\n")
        self.assertEqual(code, 0)

    def test_missing_final_newline_does_not_print_the_row(self):
        code, message = self.check(b"private\n", b'"private"\n')
        self.assertEqual(code, 1)
        self.assertIn("offset 7 ", message)
        self.assertNotIn("private", message)

    def test_offsets_count_bytes_not_characters(self):
        code, message = self.check("봄,1".encode(), '"봄,2"'.encode())
        self.assertEqual(code, 1)
        self.assertIn("offset 4 ", message)

    def test_limit_excludes_one_cli_line_break(self):
        value = b"x" * (LIMIT - 2)
        code, _ = self.check(value, b'"' + value + b'"\n')
        self.assertEqual(code, 0)
        with self.assertRaises(ValueError):
            self.check(value, b'"' + value + b'x"\n')

    def test_no_result_or_invalid_output_cannot_match(self):
        for raw in (b"", b'{"status":"pending"}', b'"abc', b'"a" "b"', b'"\xff"'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.check(b"", raw)
