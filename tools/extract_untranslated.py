#!/usr/bin/env python3
"""
Extract untranslated lines from strings.csv into a 2-column CSV: line,en.

A line is considered untranslated when:
  - `en` is non-empty, AND
  - `pt_br` is empty (after stripping whitespace) OR equal to `en`.

`line` is the 1-based file line number in the input CSV (header is line 1,
first data row is line 2) so it matches text editors and spreadsheets.
"""
import csv
import sys
from pathlib import Path

DEFAULT_INPUT = Path("translation_workspace/translated/strings.csv")
DEFAULT_OUTPUT = Path("translation_workspace/untranslated.csv")


def main():
    in_path = Path(sys.argv[1]) if len(sys.argv) >= 2 else DEFAULT_INPUT
    out_path = Path(sys.argv[2]) if len(sys.argv) >= 3 else DEFAULT_OUTPUT

    if not in_path.exists():
        print(f"Input file not found: {in_path}", file=sys.stderr)
        sys.exit(1)

    untranslated = []
    empty_pt = 0
    equal_en = 0

    with in_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for line_num, row in enumerate(reader, start=2):
            en = row.get("en", "")
            pt = row.get("pt_br", "")
            if not en.strip():
                continue
            if not pt.strip():
                empty_pt += 1
                untranslated.append({"line": line_num, "en": en})
            elif pt == en:
                equal_en += 1
                untranslated.append({"line": line_num, "en": en})

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["line", "en"])
        writer.writeheader()
        writer.writerows(untranslated)

    print(
        f"Extracted {len(untranslated)} untranslated lines "
        f"({empty_pt} empty pt_br, {equal_en} equal to en) -> {out_path}"
    )


if __name__ == "__main__":
    main()
