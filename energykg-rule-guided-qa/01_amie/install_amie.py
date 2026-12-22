"""Install the AMIE binary used during the experiments."""

import argparse
from hashlib import file_digest
from pathlib import Path
import shutil
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/dig-team/AMIE/releases/download/v4.0.0/amie4.0.0.jar"
SHA256 = "bbf65ef5b54f896a7c6d05e3faeaf5b58262e3828e61ae6dc3f3c71c932b8485"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Reuse a locally downloaded AMIE JAR")
    parser.add_argument("--output", type=Path, default=ROOT / "third_party/amie4.0.0.jar")
    args = parser.parse_args()
    target = args.output
    if target.exists():
        if digest(target) != SHA256:
            parser.exit(1, f"Different binary already present at {target}\n")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        pending = target.with_suffix(".download")
        try:
            response = args.source.open("rb") if args.source else urlopen(URL, timeout=60)
            with response as source, pending.open("wb") as output:
                shutil.copyfileobj(source, output)
            if digest(pending) != SHA256:
                raise ValueError("AMIE release checksum mismatch")
            pending.replace(target)
        finally:
            pending.unlink(missing_ok=True)
    print(f"Verified AMIE 4.0.0 at {target}")


if __name__ == "__main__":
    main()
