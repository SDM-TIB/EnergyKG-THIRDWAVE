"""Stage the frozen experiment inputs from an existing workspace or data release."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent


def sha256(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Directory containing the original project folders")
    parser.add_argument("--destination", type=Path, default=ROOT)
    args = parser.parse_args()
    manifest = json.loads((ROOT / "input_manifest.json").read_text(encoding="utf-8"))
    entries = {entry["destination"]: entry for entry in manifest}
    for entry in entries.values():
        source = args.source / entry["source"]
        target = args.destination / entry["destination"]
        if not source.is_file() or sha256(source) != entry["sha256"]:
            parser.exit(1, f"Missing or different frozen input: {source}\n")
        if target.exists() and sha256(target) != entry["sha256"]:
            parser.exit(1, f"Destination already contains a different input: {target}\n")
    for entry in entries.values():
        source = args.source / entry["source"]
        target = args.destination / entry["destination"]
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            pending = target.with_suffix(target.suffix + ".copying")
            shutil.copyfile(source, pending)
            pending.replace(target)
    print(f"Verified and staged {len(entries)} input files for pipelines A and B.")


if __name__ == "__main__":
    main()
