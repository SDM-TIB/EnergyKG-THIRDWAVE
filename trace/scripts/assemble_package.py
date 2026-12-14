#!/usr/bin/env python3
"""Build the TRACE reproducibility package from local copies, using ARTIFACT_INVENTORY.csv.

Usage:
    python3 trace/scripts/assemble_package.py DESTINATION SOURCE_DIR [SOURCE_DIR ...]

For each inventory row, the script searches the SOURCE_DIRs for a file with the same base
name whose SHA-256 equals the inventory value (or starts with it when a prefix is given),
lists every candidate (several identical copies, or files with the same name and another
hash), copies it to DESTINATION/<package_path> and checks the copy. Existing files are never
overwritten. Missing rows are listed. When every row is found, DESTINATION/SHA256SUMS is
written. Exit code 0 if complete, 4 otherwise.
"""
import csv, hashlib, os, shutil, sys

def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    dest, sources = sys.argv[1], sys.argv[2:]
    inv = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ARTIFACT_INVENTORY.csv")
    by_name = {}
    for s in sources:
        for d, _, fs in os.walk(s):
            for f in fs:
                by_name.setdefault(f, []).append(os.path.join(d, f))
    found = missing = 0
    with open(inv, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            exp = row["sha256"].strip().lower(); target = os.path.join(dest, row["package_path"])
            if os.path.exists(target):
                if sha256(target).startswith(exp): found += 1
                else: print("EXISTS-DIFFERENT", row["package_path"]); missing += 1
                continue
            cands = by_name.get(os.path.basename(target), [])
            matches = [c for c in cands if sha256(c).startswith(exp)]
            if not matches:
                print("MISSING", row["package_path"], exp[:12])
                for c in cands:
                    print("   same name, other SHA-256:", c)
                missing += 1; continue
            if len(matches) > 1:
                print("SEVERAL COPIES", row["package_path"], "(identical content, first one used):")
                for c in matches:
                    print("  ", c)
            hit = matches[0]
            os.makedirs(os.path.dirname(target), exist_ok=True); shutil.copy2(hit, target)
            if sha256(target).startswith(exp): found += 1
            else: print("COPY-ERROR", row["package_path"]); missing += 1
    print(f"{found} found, {missing} missing")
    if missing:
        sys.exit(4)
    with open(os.path.join(dest, "SHA256SUMS"), "w") as out:
        for d, _, fs in sorted(os.walk(dest)):
            for f in sorted(fs):
                if f != "SHA256SUMS":
                    p = os.path.join(d, f); out.write(f"{sha256(p)}  {os.path.relpath(p, dest)}\n")
    print("SHA256SUMS written in", dest)

if __name__ == "__main__":
    main()
