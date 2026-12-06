import sys
from typing import List, Optional

from . import rules
from .checks import render, run_checks
from .model import parse_entries, show


def fail(line: str) -> int:
    sys.stderr.write(line + chr(10))
    return 2


def read(path: str) -> Optional[bytes]:
    try:
        if path == "-":
            return sys.stdin.buffer.read(rules.MAX_BYTES + 1)
        with open(path, "rb") as fh:
            return fh.read(rules.MAX_BYTES + 1)
    except OSError:
        return None


def main(argv: List[str]) -> int:
    if len(argv) != 1 or argv[0] == "" or (argv[0].startswith("-") and argv[0] != "-"):
        return fail(rules.USAGE)
    blob = read(argv[0])
    if blob is None:
        return fail("error: %s: cannot read the file" % show(argv[0]))
    entries, problem = parse_entries(blob)
    if entries is None:
        return fail("error: %s: %s" % (show(argv[0]), problem))
    report = run_checks(entries)
    sys.stdout.write(render(report))
    return 1 if len(report.findings) > 0 and not report.skipped else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


def main_cli() -> int:
    import sys
    return main(sys.argv[1:])
