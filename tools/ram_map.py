#!/usr/bin/env python3
"""Write the "Named variables" table of book/src/ram-map.md from src/ram.inc.

    python3 tools/ram_map.py           rewrite the table
    python3 tools/ram_map.py --check   exit 1 if the table is out of date

Every name in src/ram.inc that is not a placeholder (zp_XX, ram_XXXX,
wram_XXXX) and is an address (`name = $XXXX`, lower case: constants such as
OBJ_SLOTS are left out) becomes a row: name, address, and the comment of
its line. The table sits between the markers <!-- ram-map:begin --> and
<!-- ram-map:end --> of the page.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAM = ROOT / "src" / "ram.inc"
PAGE = ROOT / "book" / "src" / "ram-map.md"
BEGIN, END = "<!-- ram-map:begin -->", "<!-- ram-map:end -->"
LINE = re.compile(r"^([a-z]\w*)\s*=\s*\$([0-9A-F]+)\s*(?:;\s*(.*))?$")
PLACEHOLDER = re.compile(r"^(zp_[0-9A-F]{2}|ram_[0-9A-F]{4}|wram_[0-9A-F]{4})$")


def table():
    rows = ["| name | address | meaning |", "|---|---|---|"]
    for line in RAM.read_text().splitlines():
        m = LINE.match(line.rstrip())
        if m and not PLACEHOLDER.match(m.group(1)):
            rows.append("| `%s` | `$%s` | %s |" % (m.group(1), m.group(2),
                                                 (m.group(3) or "").replace("|", "\\|")))
    return "\n".join(rows)


def main():
    page = PAGE.read_text()
    if BEGIN not in page or END not in page:
        sys.exit(f"{PAGE}: markers {BEGIN} / {END} not found")
    head, rest = page.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    new = f"{head}{BEGIN}\n{table()}\n{END}{tail}"
    if "--check" in sys.argv[1:]:
        if new != page:
            print(f"{PAGE.relative_to(ROOT)} is out of date: run python3 tools/ram_map.py", file=sys.stderr)
            return 1
        print("RAM map OK")
        return 0
    PAGE.write_text(new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
