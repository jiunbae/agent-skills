"""Compare a worker's JSON string on stdin with an existing UTF-8 export."""

import json
import sys
from pathlib import Path

LIMIT = 256 * 1024


def compare(expected_path, stream):
    if not expected_path.is_file():
        raise ValueError
    with expected_path.open("rb") as file:
        expected = file.read(LIMIT + 1)
    # Allow the CLI's final newline without stripping a newline inside the string.
    raw = stream.read(LIMIT + 2).removesuffix(b"\n")
    if len(raw) > LIMIT or len(expected) > LIMIT:
        raise ValueError
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, str):
        raise ValueError
    actual = value.encode("utf-8")
    if expected == actual:
        return 0, f"Match ({len(actual)} bytes)"

    offset = next(
        (i for i, (a, b) in enumerate(zip(expected, actual)) if a != b),
        min(len(expected), len(actual)),
    )
    return 1, (
        f"First difference at byte offset {offset} "
        f"(expected {len(expected)} bytes, received {len(actual)})"
    )


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.stdin.isatty():
        print("Usage: python3 compare_export.py EXPECTED.csv < RESULT.json", file=sys.stderr)
        sys.exit(2)
    try:
        code, message = compare(Path(sys.argv[1]), sys.stdin.buffer)
    except (OSError, ValueError, RecursionError):
        print("Need a readable file and one UTF-8 JSON string, each up to 256 KiB.", file=sys.stderr)
        sys.exit(2)
    print(message)
    sys.exit(code)
