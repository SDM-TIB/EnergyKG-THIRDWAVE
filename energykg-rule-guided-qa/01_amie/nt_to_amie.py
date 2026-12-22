#!/usr/bin/env python3
"""Convert N-Triples to AMIE TSV, retaining URI-to-URI facts.

Usage: python nt_to_amie.py input.nt output.tsv
Dependency: pip install rdflib

Keeps full URIs (including rdf:type), removes duplicate triples, and sorts
output for reproducibility. Literal-valued and blank-node facts are excluded
and counted. This is an entity-relation mining view, not a lossless RDF export.
The graph and sorted triples are loaded into memory.
"""

import argparse
import os
from pathlib import Path
import sys
import tempfile

from rdflib import Graph, URIRef


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Input N-Triples (.nt)")
    parser.add_argument("output", type=Path, help="Output tab-separated triples")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    source = args.input.expanduser().resolve()
    target = args.output.expanduser().resolve()
    if source == target:
        parser.error("Input and output must be different files.")
    if not source.is_file():
        parser.error(f"Input file not found: {source}")
    if target.exists() and not args.overwrite:
        parser.error("Output already exists. Use --overwrite to replace it.")

    graph = Graph()
    try:
        graph.parse(str(source), format="nt")
    except Exception as exc:
        parser.exit(1, f"Cannot parse N-Triples: {exc}\n")

    rows = []
    excluded = 0
    for subject, predicate, obj in graph:
        if not all(isinstance(term, URIRef) for term in (subject, predicate, obj)):
            excluded += 1
            continue
        row = tuple(term.n3() for term in (subject, predicate, obj))
        if any(any(char in value for char in "\t\r\n") for value in row):
            parser.exit(1, "A URI contains a tab or newline; cannot export safely.\n")
        rows.append(row)
    if not rows:
        parser.exit(1, "No URI-to-URI triples remain. No output written.\n")

    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=target.parent, prefix=".amie-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            for row in sorted(rows):
                handle.write("\t".join(row) + "\n")
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

    print(f"Distinct RDF triples parsed: {len(graph)}", file=sys.stderr)
    print(f"URI-to-URI triples exported: {len(rows)}", file=sys.stderr)
    print(f"Literal or blank-node triples excluded: {excluded}", file=sys.stderr)
    print(f"Predicates exported: {len({row[1] for row in rows})}", file=sys.stderr)
    print(f"Output: {target}", file=sys.stderr)


if __name__ == "__main__":
    main()
