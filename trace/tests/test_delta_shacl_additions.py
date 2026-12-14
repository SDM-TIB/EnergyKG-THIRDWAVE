"""Audit additions (v1.6 docs): three edge cases of ShapeAuditor.delta_new/status, plus the status mapping used in the deck."""
import random
import rdflib

from nsrag.constraints import ShapeAuditor
from test_constraints import _auditor

MAP = {"valid": "COMPLIANT", "invalid": "VIOLATES_SHAPE_AS_WRITTEN", "unresolved": "UNKNOWN"}   # code status -> deck/protocol label


def _pick_new_fact(w):
    T = set(w["triples"]); ents = sorted({x for s, _, o in T for x in (s, o)})
    return T, ents


def test_fact_already_in_graph_is_valid_with_no_new_violation(shape_world):
    au, _ = _auditor(shape_world)
    for f in sorted(shape_world["triples"])[:25]:
        r = au.delta_new(f)
        assert r == {"status": "valid", "new": []}


def test_unknown_entity_or_relation_is_unresolved_not_an_exception(shape_world):
    au, _ = _auditor(shape_world)
    f0 = sorted(shape_world["triples"])[0]
    assert au.delta_new(("NO_SUCH_ENTITY_ZZZ", f0[1], f0[2]))["status"] == "unresolved"
    assert au.delta_new((f0[0], "NO_SUCH_RELATION_ZZZ", f0[2]))["status"] == "unresolved"
    assert MAP["unresolved"] == "UNKNOWN"


def test_result_is_independent_of_triple_order(shape_world, tmp_path):
    T = sorted(shape_world["triples"]); ents = sorted({x for s, _, o in T for x in (s, o)}); rels = sorted({p for _, p, _ in T})
    def build(order):
        g = rdflib.Graph(); g.parse(shape_world["nt"], format="nt")
        nt = tmp_path / "shuf.nt"; lines = [l for l in open(shape_world["nt"]).read().splitlines() if l.strip()]; order(lines)
        nt.write_text("\n".join(lines) + "\n"); d = rdflib.Graph(); d.parse(str(nt), format="nt")
        sh = rdflib.Graph(); sh.parse(shape_world["ttl"], format="turtle")
        return ShapeAuditor(d, sh)
    a = build(lambda l: None); b = build(lambda l: random.Random(7).shuffle(l)); c = build(lambda l: l.reverse())
    rng = random.Random(3); cands = [(rng.choice(ents), rng.choice(rels), rng.choice(ents)) for _ in range(60)]
    assert a.violations() == b.violations() == c.violations()
    for f in cands:
        assert a.delta_new(f) == b.delta_new(f) == c.delta_new(f)


def test_status_mapping_is_total():
    assert set(MAP) == {"valid", "invalid", "unresolved"} and len(set(MAP.values())) == 3
