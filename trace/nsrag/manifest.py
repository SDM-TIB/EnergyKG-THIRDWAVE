"""Provenance manifest: SHA-256 of every input file, seeds, hash seed, library versions. Written next to the results."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
from pathlib import Path


def sha256_file(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def build_manifest(inputs: dict[str, str], params: dict, out_path: str | None = None) -> dict:
    libs = {}
    for name in ("numpy", "pandas", "rdflib", "pyshacl", "scipy", "sklearn", "networkx", "requests"):
        try:
            libs[name] = __import__(name).__version__
        except Exception:
            libs[name] = None
    m = {"inputs": {k: {"path": v, "sha256": sha256_file(v)} for k, v in inputs.items() if v and Path(v).exists()},
         "params": params, "python": sys.version.split()[0], "platform": platform.platform(),
         "PYTHONHASHSEED": os.environ.get("PYTHONHASHSEED"), "libraries": libs}
    if m["PYTHONHASHSEED"] is None:
        m["warning"] = "PYTHONHASHSEED is not set; nsrag does not depend on it (canonical ordering), external retrievers may."
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
    return m


# Figures of the official CoPCA repository README (https://github.com/SDM-TIB/CoPCA), for comparison with the files actually used.
OFFICIAL_COPCA = {
    "FrenchRoyalty": {"triples": 10526, "entities": 2601, "relations": 12, "constraints": 2, "valid": 1979, "invalid": 243},
    "DB100K": {"triples": 695572, "entities": 99604, "relations": 470, "constraints": 6, "valid": 406533, "invalid": 45842},
    "YAGO3-10": {"triples": 1080264, "entities": 123086, "relations": 37, "constraints": 4, "valid": 407480, "invalid": 44444}}


def kg_fact_sheet(path: str, name: str | None = None) -> dict:
    """Counts of the graph file actually used, next to the official CoPCA figures.  Differences must be explained in the paper (e.g. rdf:type triples)."""
    from .kg import Graph, read_triples
    raw = sum(1 for l in open(path, encoding="utf-8", errors="replace") if l.strip() and not l.lstrip().startswith("#"))
    g = Graph(read_triples(path))
    types = sum(1 for _, r, _ in g.facts if r == "type")
    sheet = {"file": path, "sha256": sha256_file(path), "raw_lines": raw, "canonical_triples": len(g), "type_triples": types,
             "canonical_triples_without_type": len(g) - types, "entities": len(g.entities()), "relations": len({r for _, r, _ in g.facts})}
    if name in OFFICIAL_COPCA:
        sheet["official_copca_readme"] = OFFICIAL_COPCA[name]
        sheet["difference_triples_vs_readme"] = {"raw_lines": raw - OFFICIAL_COPCA[name]["triples"], "canonical_triples": len(g) - OFFICIAL_COPCA[name]["triples"]}
    return sheet
