"""Export a BRINK-style task to the layout DIGIMON reads (verified in its code):

    <dir>/Question.json   JSON lines with `question` and `answer` (plus any other attribute, e.g. `id`, `gold`)
    <dir>/Corpus.json     JSON lines with `title` and `context`
    <dir>/graph.graphml   nodes: entity_name (primary key), source_id, entity_type, description
                          edges: src_id, tgt_id, relation_name, weight, description, keywords, source_id

The graph is the INCOMPLETE graph G_I, so DIGIMON's graph-building stage (LLM extraction from text) can be skipped by loading it with
NetworkXStorage.load_graph.  End-to-end execution inside DIGIMON is NOT tested here (it needs its dependencies and an LLM): only the file
formats are, against the attribute names found in DIGIMON's `Core/Schema/EntityRelation.py`, `Data/QueryDataset.py` and `NetworkXStorage`.
"""
from __future__ import annotations

import json
from pathlib import Path

from .kg import Graph, IdMask, Query, to_graphml


def export_dataset(out_dir: str, g_inc: Graph, queries: list[Query], mask: IdMask | None = None) -> dict:
    mask = mask or IdMask(enabled=False)
    d = Path(out_dir); d.mkdir(parents=True, exist_ok=True)
    with open(d / "Question.json", "w", encoding="utf-8") as f:
        for i, q in enumerate(queries):
            f.write(json.dumps({"id": q.qid, "question": mask.query_text(q), "answer": mask.entity(q.hard),
                                "gold": sorted(mask.entity(x) for x in q.gold)}, ensure_ascii=False) + "\n")
    by_entity: dict[str, list[str]] = {}
    for s, r, o in sorted(g_inc.facts):
        text = f"{mask.entity(s)} {r} {mask.entity(o)}."
        by_entity.setdefault(mask.entity(s), []).append(text); by_entity.setdefault(mask.entity(o), []).append(text)
    with open(d / "Corpus.json", "w", encoding="utf-8") as f:
        for e in sorted(by_entity):
            f.write(json.dumps({"title": e, "context": " ".join(dict.fromkeys(by_entity[e]))}, ensure_ascii=False) + "\n")
    to_graphml(g_inc, str(d / "graph.graphml"), mask)
    (d / "README.txt").write_text(
        "Copy this folder to <DIGIMON>/Data/<name>/ . Question.json / Corpus.json follow Data/QueryDataset.py.\n"
        "graph.graphml can be loaded with NetworkXStorage.load_graph to skip the LLM graph-building stage.\n"
        "Evaluate with the BRINK set-based metrics (nsrag.metrics), not with DIGIMON's substring accuracy.\n", encoding="utf-8")
    return {"questions": len(queries), "documents": len(by_entity), "facts": len(g_inc)}
