"""Knowledge graphs: loading, canonical names, BRINK-style removal of test heads, random held-out facts, entity-ID masking, DIGIMON export."""
from __future__ import annotations

import ast
import hashlib
import re
import json
import random
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path


def local_name(x) -> str:
    """Canonical name of an IRI or a literal: identical to the v20 pipeline (utils/canonicalization.local_name)."""
    s = str(x).strip()
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1]
    if s.startswith("http://") or s.startswith("https://"):
        s = s.rstrip("/").rsplit("#", 1)[-1].rsplit("/", 1)[-1]
    return s


def _namespace(iri: str) -> str:
    iri = iri.strip("<>")
    return iri[: len(iri) - len(local_name(iri))]


class Canon:
    """Canonical names with collision handling.  The canonical name of an IRI is its local name; two IRIs of DIFFERENT namespaces that share a local name (a relation:
    FrenchRoyalty's `rdf:type` and its own `type`; an entity: the same label under two namespaces) would be merged, and every count that involves them changes, whereas the
    original CoPCA calculator (rdflib, full IRIs) keeps them apart.  A colliding name keeps its local name only in the MAJORITY namespace (separately for relations and
    entities); the others become `<namespace-slug>:<local>`.  Build it from the KG file, then use it for the triples AND for the validation log."""

    def __init__(self, rel_rename=None, ent_rename=None):
        self.rel_rename, self.ent_rename = rel_rename or {}, ent_rename or {}

    @staticmethod
    def _rename(by_local, ns_count):
        majority = ns_count.most_common(1)[0][0] if ns_count else ""
        out = {}
        for loc, iris in by_local.items():
            if len(iris) > 1:
                for iri in iris:
                    if _namespace(iri) != majority:
                        out[iri] = re.sub(r"[^A-Za-z0-9]+", "_", _namespace(iri).split("//")[-1]).strip("_") + ":" + loc
        return out

    @classmethod
    def from_nt(cls, path: str) -> "Canon":
        import collections
        rel, ent = collections.defaultdict(set), collections.defaultdict(set)
        rn, en = collections.Counter(), collections.Counter()
        for line in open(path, encoding="utf-8", errors="replace"):
            t = line.strip()
            if not t or t.startswith("#"):
                continue
            p = t.rstrip(".").strip().split(None, 2)
            if len(p) != 3:
                continue
            s_, r_, o_ = (x.strip().rstrip(".").strip().strip("<>") for x in p)
            rel[local_name(r_)].add(r_); rn[_namespace(r_)] += 1
            for e in (s_, o_) if not p[2].strip().startswith('"') else (s_,):
                ent[local_name(e)].add(e); en[_namespace(e)] += 1
        return cls(cls._rename(rel, rn), cls._rename(ent, en))

    def rel(self, tok: str) -> str:
        t = tok.strip("<>")
        return self.rel_rename.get(t) or local_name(t)

    def ent(self, tok: str) -> str:
        t = tok.strip("<>")
        return self.ent_rename.get(t) or local_name(t)


def read_triples(path: str, disambiguate: bool = False, canon: "Canon | None" = None) -> set[tuple[str, str, str]]:
    """N-Triples (.nt) or a 3-column TSV, as a set of canonical (subject, relation, object).  Default: local names, merging colliding IRIs (the v20 pipeline).
    `disambiguate=True` (or an explicit `canon`) keeps colliding IRIs of different namespaces apart (see `Canon`)."""
    rows = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if path.endswith(".nt"):
                p = line.rstrip(".").strip().split(None, 2)
                if len(p) == 3:
                    rows.append(tuple(x.strip().rstrip(".").strip() for x in p))
            else:
                p = line.split("\t")
                if len(p) >= 3:
                    rows.append(tuple(p[:3]))
    if canon is None and disambiguate and path.endswith(".nt"):
        canon = Canon.from_nt(path)
    if canon is not None:
        return {(canon.ent(s), canon.rel(r), canon.ent(o)) for s, r, o in rows}
    return {(local_name(s), local_name(r), local_name(o)) for s, r, o in rows}


class Graph:
    """Immutable set of triples with the indices the rule engine and the retrievers need."""

    def __init__(self, triples):
        self.facts = frozenset(triples)
        self.sp, self.po, self.rel = defaultdict(set), defaultdict(set), defaultdict(list)
        self.out, self.inn = defaultdict(set), defaultdict(set)
        for s, r, o in sorted(self.facts):                 # sorted: every index list is in a canonical order, independent of PYTHONHASHSEED
            self.sp[(s, r)].add(o); self.po[(r, o)].add(s); self.rel[r].append((s, o))
            self.out[s].add((r, o)); self.inn[o].add((s, r))

    def __len__(self):
        return len(self.facts)

    def __contains__(self, fact):
        return tuple(fact) in self.facts

    def without(self, facts) -> "Graph":
        return Graph(self.facts - set(map(tuple, facts)))

    def entities(self):
        return {s for s, _, _ in self.facts} | {o for _, _, o in self.facts}

    def neighbourhood(self, seeds, radius: int) -> set[str]:
        """Entities within `radius` undirected hops of `seeds`."""
        seen, frontier = set(seeds), set(seeds)
        for _ in range(radius):
            nxt = set()
            for e in frontier:
                nxt |= {o for _, o in self.out.get(e, ())} | {s for s, _ in self.inn.get(e, ())}
            frontier = nxt - seen
            seen |= nxt
        return seen


@dataclass
class Query:
    qid: str
    topic: str
    relation: str
    hard: str
    gold: frozenset
    head: tuple
    text: str = ""
    meta: dict = field(default_factory=dict)


def _as_list(v):
    return v if isinstance(v, (list, tuple)) else ast.literal_eval(v)


def default_question(topic: str, relation: str) -> str:
    return f"What are the {relation} of {topic}?"


def load_queries(path: str, g_complete: Graph) -> list[Query]:
    """Frozen BRINK-style questions (test_questions.json). Gold = every object of (topic, relation) in the COMPLETE graph."""
    out = []
    for q in json.load(open(path, encoding="utf-8")):
        head = tuple(local_name(x) for x in _as_list(q["head"]))
        topic, rel, hard = local_name(q["topic_entity"]), local_name(q["relation"]), local_name(q["hard_answer"])
        gold = frozenset(g_complete.sp[(topic, rel)]) | {hard}
        out.append(Query(str(q["question_id"]), topic, rel, hard, gold, head, q.get("question") or default_question(topic, rel),
                         {"rule_id": q.get("rule_id"), "pca_confidence": q.get("pca_confidence")}))
    return out


def sample_random_heldout(g_complete: Graph, head_relations, n: int, seed: int = 42) -> list[Query]:
    """N facts drawn uniformly among the facts whose relation is the head of at least one rule.  Not selected by rule confidence."""
    pool = sorted(f for f in g_complete.facts if f[1] in set(head_relations))
    rng = random.Random(seed)
    pick = sorted(rng.sample(range(len(pool)), min(n, len(pool))))
    out = []
    for k, i in enumerate(pick):
        s, r, o = pool[i]
        out.append(Query(f"RND_{seed}_{k:05d}", s, r, o, frozenset(g_complete.sp[(s, r)]) | {o}, (s, r, o), default_question(s, r)))
    return out


def incomplete_graph(g_complete: Graph, queries) -> Graph:
    """G_I = G_C minus the head of every query (BRINK: the supporting fact is removed, the bodies of the rules are kept)."""
    return g_complete.without({q.head for q in queries})


class IdMask:
    """Entity labels replaced by stable pseudo-identifiers (BRINK private IDs); relation names are kept."""

    def __init__(self, seed: int = 42, enabled: bool = True):
        self.seed, self.enabled, self._rev = seed, enabled, {}

    def entity(self, e: str) -> str:
        if not self.enabled:
            return e
        m = "ent_" + hashlib.sha1(f"{self.seed}|{e}".encode()).hexdigest()[:10]
        self._rev[m] = e
        return m

    def fact(self, f):
        return (self.entity(f[0]), f[1], self.entity(f[2]))

    def unmask(self, m: str) -> str:
        return self._rev.get(m, m)

    def query_text(self, q: Query) -> str:
        return default_question(self.entity(q.topic), q.relation) if self.enabled else (q.text or default_question(q.topic, q.relation))


def to_graphml(g: Graph, path: str, mask: IdMask | None = None, directed: bool = True) -> None:
    """DIGIMON-compatible GraphML: nodes carry `entity_name` (primary key), edges `src_id`, `tgt_id`, `relation_name`, `weight`, `description`.

    directed=True (default) writes an nx.DiGraph: father(A, B) and child(B, A) stay two different edges, and only relations between the SAME ordered pair are
    merged (DIGIMON's NetworkXStorage keeps a graph that is directed).  directed=False reproduces a plain nx.Graph, which also merges (A, B) with (B, A)
    and therefore loses the direction of every relation: use it only to mimic DIGIMON's own text-extracted graphs."""
    import networkx as nx
    mask = mask or IdMask(enabled=False)
    G = nx.DiGraph() if directed else nx.Graph()
    for e in sorted(g.entities()):
        m = mask.entity(e)
        G.add_node(m, entity_name=m, entity_type="", description="", source_id="kg")
    for s, r, o in sorted(g.facts):
        ms, mo = mask.entity(s), mask.entity(o)
        if G.has_edge(ms, mo):
            d = G[ms][mo]; d["relation_name"] += f"|{r}"; d["description"] += f"; {ms} {r} {mo}"
        else:
            G.add_edge(ms, mo, src_id=ms, tgt_id=mo, relation_name=r, weight=1.0, description=f"{ms} {r} {mo}", keywords="", source_id="kg")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    nx.write_graphml(G, path)


def write_incomplete_nt(src: str, removed, dst: str) -> dict:
    """Copy an N-Triples file without the removed facts (matched on canonical names), keeping every other line byte for byte.
    The output is G_I as a file: the input of the CoPCA validation and PCA calculators when the statistics must not see the test heads."""
    removed = set(map(tuple, removed))
    kept = dropped = 0
    with open(src, encoding="utf-8", errors="replace") as f, open(dst, "w", encoding="utf-8") as o:
        for line in f:
            t = line.strip()
            if t and not t.startswith("#"):
                p = t.rstrip(".").strip().split(None, 2)
                if len(p) == 3 and tuple(local_name(x.strip().rstrip(".").strip()) for x in p) in removed:
                    dropped += 1
                    continue
                kept += 1
            o.write(line)
    return {"kept": kept, "dropped": dropped}


def iri_collisions(path: str, examples: int = 5) -> dict:
    """How many distinct IRIs share a local name in an N-Triples file.  Canonicalisation by local name merges them (and merges rdf:type with a `type` predicate of another
    namespace); counts computed on merged entities then differ from counts computed on full IRIs, as in the original calculator (rdflib)."""
    ent, rel = {}, {}
    raw = 0
    for line in open(path, encoding="utf-8", errors="replace"):
        t = line.strip()
        if not t or t.startswith("#"):
            continue
        p = t.rstrip(".").strip().split(None, 2)
        if len(p) != 3:
            continue
        raw += 1
        o = p[2].strip().rstrip(".").strip()
        ent.setdefault(local_name(p[0]), set()).add(p[0])
        if not o.startswith('"'):
            ent.setdefault(local_name(o), set()).add(o)
        rel.setdefault(local_name(p[1]), set()).add(p[1])
    coll = {k: v for k, v in ent.items() if len(v) > 1}
    rcoll = {k: v for k, v in rel.items() if len(v) > 1}
    return {"raw_lines": raw, "distinct_entity_iris": sum(len(v) for v in ent.values()), "distinct_entity_local_names": len(ent),
            "colliding_entity_local_names": len(coll), "colliding_relation_local_names": len(rcoll),
            "entity_collision_examples": [[k, sorted(v)[:3]] for k, v in list(coll.items())[:examples]], "relation_collision_examples": [[k, sorted(v)[:3]] for k, v in list(rcoll.items())[:examples]]}
