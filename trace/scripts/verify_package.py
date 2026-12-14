#!/usr/bin/env python3
"""Check a local copy of the TRACE reproducibility package against ARTIFACT_INVENTORY.csv.

Usage:
    python3 trace/scripts/verify_package.py PACKAGE_ROOT [--inventory ARTIFACT_INVENTORY.csv]

PACKAGE_ROOT is the directory that holds freeze_v1.5/ and post_freeze/ (the unpacked
Figshare archives). The inventory is checked first: a duplicated package_path, or a
sha256 value that is not hexadecimal, or shorter than 16 characters, or longer than 64,
stops the script. Then, for every row, the script reports OK (SHA-256 equal to the
inventory value, or starting with it when only a prefix is given), DIFFERENT or MISSING,
and counts separately the rows checked against a full hash and against a prefix.
Exit code 0 only if every row is OK. The script reads files and writes nothing.
"""
import argparse
import csv
import hashlib
import os
import re
import sys

HEX = re.compile(r"^[0-9a-f]{16,64}$")


def sha256(path, block=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(block), b""):
            h.update(chunk)
    return h.hexdigest()


def load(inventory):
    with open(inventory, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    seen, errors = set(), []
    for r in rows:
        p, h = r["package_path"], r["sha256"].strip().lower()
        if p in seen:
            errors.append(f"duplicated package_path: {p}")
        seen.add(p)
        if not HEX.match(h):
            errors.append(f"malformed sha256 for {p}: {h!r}")
    if errors:
        print("\n".join(errors))
        sys.exit(2)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--inventory", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ARTIFACT_INVENTORY.csv"))
    a = ap.parse_args()
    rows = load(a.inventory)
    counts = {"OK": 0, "DIFFERENT": 0, "MISSING": 0}
    full = prefix = 0
    for row in rows:
        expected = row["sha256"].strip().lower()
        is_full = len(expected) == 64
        full += is_full
        prefix += not is_full
        path = os.path.join(a.root, row["package_path"])
        if not os.path.isfile(path):
            state = "MISSING"
        else:
            state = "OK" if sha256(path).startswith(expected) else "DIFFERENT"
        counts[state] += 1
        if state != "OK" or not is_full:
            note = "" if is_full else f" (checked against a {len(expected)}-character prefix)"
            print(f"{state:9s} {row['package_path']}{note}")
    total = len(rows)
    print(f"{counts['OK']} OK, {counts['DIFFERENT']} DIFFERENT, {counts['MISSING']} MISSING, out of {total}")
    print(f"{full} rows with a full SHA-256, {prefix} with a prefix only")
    sys.exit(0 if counts["OK"] == total else 1)


if __name__ == "__main__":
    main()
