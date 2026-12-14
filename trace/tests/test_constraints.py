import random

import rdflib

from nsrag.constraints import ShapeAuditor, make_negatives, parse_patterns, shape_relations
from nsrag.kg import Graph, read_triples


def _auditor(w, removed=()):
    data = rdflib.Graph(); data.parse(w["nt"], format="nt")
    shapes = rdflib.Graph(); shapes.parse(w["ttl"], format="turtle")
    return ShapeAuditor(data, shapes, removed=removed), shapes


def test_shape_relations_and_patterns_are_read_from_the_sparql(shape_world):
    au, shapes = _auditor(shape_world)
    assert shape_relations(shapes) == {"child", "mother", "spouse"}
    assert au.patterns["FatherWithChild"] == [("$this", "child", "?child"), ("?child", "mother", "?mother"), ("$this", "spouse", "?mother")]
    assert parse_patterns("SELECT $this WHERE { $this ?p ?o . FILTER (?o != 1) }", {}) == []            # unreadable -> whole-graph fallback


def test_static_violations_match_a_hand_check(shape_world):
    au, _ = _auditor(shape_world)
    T = set(shape_world["triples"]); expected = set()
    for s, p, o in T:
        if p == "child":
            for c, q, m in T:
                if c == o and q == "mother" and (s, "spouse", m) in T:
                    expected.add(s)
    assert au.violating_entities() == expected and len(expected) > 0
    assert au.violations() == au.violations_pyshacl()                          # direct SPARQL evaluation == pySHACL on all targets


def test_differential_status_new_violation_only(shape_world):
    au, _ = _auditor(shape_world)
    base = au.violating_entities()
    # a fact that completes the pattern for a person who does not violate yet must be 'invalid'; an unrelated fact must be 'valid'
    T = set(shape_world["triples"]); P = shape_world["persons"]
    found = None
    for a in P:
        if a in base:
            continue
        for _, q, c in [t for t in T if t[1] == "mother"]:
            pass
        for m in P:
            for c in P:
                if (a, "child", c) not in T and (c, "mother", m) in T and (a, "spouse", m) in T and a != c:
                    found = (a, "child", c); break
            if found: break
        if found: break
    assert found is not None and au.delta_new(found)["status"] == "invalid"
    assert au.delta_new(("x0", "type", "Person"))["status"] == "valid"                # already a fact: nothing new
    assert au.delta_new(("x0", "child", "unknown_entity"))["status"] == "unresolved"   # unknown term: never silently 'valid'


def _creating_candidates(w, au, n=12):
    """Candidates that really create a violation: (a, child, c) for a person a not yet violating whose spouse is the mother of c."""
    T = set(w["triples"]); P = w["persons"]; base = au.violating_entities(); out = []
    for a in P:
        if a in base:
            continue
        for c in P:
            if a != c and (a, "child", c) not in T and any((c, "mother", m) in T and (a, "spouse", m) in T for m in P):
                out.append((a, "child", c)); break
        if len(out) >= n:
            break
    return out


def _third_party_candidates(w, au, n=15):
    """(c, mother, m) where some person f, not yet violating, has child c and spouse m: the violation appears for f, a THIRD entity (not c, not m)."""
    T = set(w["triples"]); base = au.violating_entities(); out = []
    for f in w["persons"]:
        if f in base:
            continue
        for (_, _, c) in [t for t in T if t[0] == f and t[1] == "child"]:
            for (_, _, m) in [t for t in T if t[0] == f and t[1] == "spouse"]:
                if c != m and (c, "mother", m) not in T and (c, "mother", m) not in out:
                    out.append((c, "mother", m))
    return out[:n]


def test_delta_rule_equals_the_pyshacl_reference_valid_and_invalid_outcomes(shape_world):
    au, _ = _auditor(shape_world)
    P = shape_world["persons"]; rng = random.Random(3); T = set(shape_world["triples"])
    cands = _creating_candidates(shape_world, au) + _third_party_candidates(shape_world, au, 8)
    while len(cands) < 40:
        c = (rng.choice(P), rng.choice(["child", "mother", "spouse"]), rng.choice(P))
        if c[0] != c[2] and c not in T and c not in cands:
            cands.append(c)
    full = {c: au.delta_new_full(c) for c in cands}
    fast = {c: au.delta_new(c) for c in cands}
    bad = [(c, full[c], fast[c]) for c in cands if full[c] != fast[c]]
    n_inv = sum(v["status"] == "invalid" for v in full.values())
    assert n_inv >= 15 and not bad, (n_inv, bad[:2])


def test_restricting_to_the_candidate_endpoints_misses_violations_on_third_entities(shape_world):
    """The focus node of this shape can be a THIRD entity.  Validating only {subject, object} of the candidate (what the v20 pipeline does) calls
    these candidates valid; the delta rule and the all-targets reference find every one."""
    au, _ = _auditor(shape_world)
    cands = _third_party_candidates(shape_world, au)
    assert len(cands) >= 3
    full = [au.delta_new_full(c)["status"] for c in cands]
    ends = [au.delta_new_endpoints(c)["status"] for c in cands]
    fast = [au.delta_new(c)["status"] for c in cands]
    assert full.count("invalid") == len(cands) and fast == full and ends.count("valid") == len(cands)


def test_unsupported_query_falls_back_to_whole_graph_evaluation(shape_world, tmp_path):
    """A SELECT with FILTER (...) cannot be seeded; the auditor must still give the exact answer."""
    ttl = open(shape_world["ttl"]).read().replace("FILTER EXISTS { $this <http://t.org/spouse> ?mother . }", "FILTER EXISTS { $this <http://t.org/spouse> ?mother . } FILTER (?child != ?mother)")
    (tmp_path / "s2.ttl").write_text(ttl)
    data = rdflib.Graph(); data.parse(shape_world["nt"], format="nt"); sh = rdflib.Graph(); sh.parse(str(tmp_path / "s2.ttl"), format="turtle")
    au2 = ShapeAuditor(data, sh)
    assert au2.patterns["FatherWithChild"] == []
    au, _ = _auditor(shape_world)
    cands = _third_party_candidates(shape_world, au, 5)
    assert [au2.delta_new(c)["status"] for c in cands] == [au.delta_new_full(c)["status"] for c in cands]


def test_audit_classifies_a_shape_that_flags_the_consistent_configuration_as_inverted(shape_world):
    """True facts COMPLETE the family pattern (the 'violation'), negatives do not: P(v|true) >> P(v|neg) -> verdict 'inverted'."""
    au, _ = _auditor(shape_world)
    T = set(shape_world["triples"]); P = shape_world["persons"]; base = au.violating_entities()
    true = [(a, "child", c) for a in P if a not in base for c in P if a != c and (a, "child", c) not in T and any((c, "mother", m) in T and (a, "spouse", m) in T for m in P)]
    assert len(true) >= 10
    G = Graph(T)
    neg = [(a, "child", c) for a in P for c in P if a != c and (a, "child", c) not in T and not any((c, "mother", m) in T and (a, "spouse", m) in T for m in P)][:120]
    tab = au.audit(true[:30], neg).set_index("shape")
    r = tab.loc["FatherWithChild"]
    assert r["P_viol_true"] == 1.0 and r["P_viol_negative"] == 0.0 and r["verdict"] == "inverted" and r["LR_hi"] < 1


def test_audit_says_non_discriminating_when_nothing_separates_the_two(shape_world):
    au, _ = _auditor(shape_world)
    T = set(shape_world["triples"]); P = shape_world["persons"]
    rng = random.Random(5)
    pool = [(a, "child", c) for a in P for c in P if a != c and (a, "child", c) not in T]
    rng.shuffle(pool)
    tab = au.audit(pool[:40], pool[40:80]).set_index("shape")
    assert tab.loc["FatherWithChild", "verdict"] == "non-discriminating"


def test_make_negatives_are_not_true_facts_and_reproducible(shape_world):
    G = Graph(read_triples(shape_world["nt"])); true = [f for f in sorted(G.facts) if f[1] == "child"][:15]
    a = make_negatives(G, true, 3, seed=1); b = make_negatives(G, true, 3, seed=1)
    assert a == b and a and all(n not in G for n in a) and all(n[1] == "child" for n in a)


def test_official_projection_form_is_read_by_the_sparql_path_and_refused_clearly_by_pyshacl(shape_world, tmp_path):
    """The official CoPCA / VANILLA shapes use `SELECT ($this AS ?this)`.  The SPARQL path handles it; the pySHACL reference refuses it with a clear message."""
    import pytest
    ttl = open(shape_world["ttl"]).read().replace("SELECT $this", "SELECT ($this AS ?this)")
    (tmp_path / "off.ttl").write_text(ttl)
    data = rdflib.Graph(); data.parse(shape_world["nt"], format="nt"); sh = rdflib.Graph(); sh.parse(str(tmp_path / "off.ttl"), format="turtle")
    au = ShapeAuditor(data, sh)
    ref, _ = _auditor(shape_world)
    assert au.violations() == ref.violations() and len(au.violations()) > 0
    with pytest.raises(ValueError, match="rewrite it as"):
        au.violations_pyshacl()


def test_subject_corruption_reveals_a_shape_that_object_corruption_cannot_see(tmp_path):
    """A shape that depends only on the SUBJECT ('has a p-edge and nobody points to it with q') gives true and object-corrupted facts the same status; subject corruption separates them."""
    from nsrag.constraints import ShapeAuditor, make_negatives
    ns = "http://t.org/"; TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
    # subjects a0..a19 are 'well formed' (someone points to them with q), b0..b19 are not.  TRUE facts (x, p, o) exist only for the well-formed a*.
    T = [("hub", "q", f"a{i}") for i in range(60)] + [(f"a{i}", "p", f"o{i}") for i in range(60)] + [(f"b{i}", "p", f"z{i}") for i in range(60)] + [(e, "type", "N") for e in
         [f"a{i}" for i in range(60)] + [f"b{i}" for i in range(60)] + ["hub"]]
    (tmp_path / "s.nt").write_text("".join(f"<{ns}{s}> <{TYPE if p == 'type' else ns + p}> <{ns}{o}> .\n" for s, p, o in T))
    (tmp_path / "s.ttl").write_text(f"@prefix sh: <http://www.w3.org/ns/shacl#> .\n@prefix ex: <{ns}> .\n<{ns}S> a sh:NodeShape ; sh:targetClass ex:N ; sh:sparql [ sh:select "
                                    f"\"SELECT $this WHERE {{ $this <{ns}p> ?x . FILTER NOT EXISTS {{ ?y <{ns}q> $this }} }}\" ] .\n")
    d = rdflib.Graph(); d.parse(str(tmp_path / "s.nt"), format="nt"); sh = rdflib.Graph(); sh.parse(str(tmp_path / "s.ttl"), format="turtle")
    G = Graph({tuple(t) for t in T})
    true = [(f"a{i}", "p", f"o{i}") for i in range(60)]                                   # true facts: well-formed subjects only -> adding them never violates
    # the b* subjects are 'ill formed' (nobody points to them with q) and have NO p fact yet in the audited graph, so adding one to them creates a NEW violation
    au = ShapeAuditor(d, sh, removed=set(true) | {(f"b{i}", "p", f"z{i}") for i in range(60)})
    by_obj = au.audit(true, make_negatives(G, true, 2, 1, corrupt="object")).iloc[0]
    by_sub = au.audit(true, make_negatives(G, true, 2, 1, corrupt="subject")).iloc[0]
    assert by_obj["violating_true"] == by_obj["violating_negative"] == 0 and by_obj["verdict"] == "non-discriminating"       # object corruption: blind
    assert by_sub["violating_true"] == 0 and by_sub["violating_negative"] > 0 and by_sub["verdict"] == "useful"               # subject corruption: the shape is useful


def test_audit_counts_only_the_facts_whose_relation_occurs_in_each_shape(tmp_path):
    """Two shapes on DISJOINT relations: each must be audited on its own facts (the union of relations used to dilute both denominators)."""
    import rdflib
    from nsrag.constraints import ShapeAuditor
    ns = "http://t.org/"; TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
    T = [(f"x{i}", "type", "N") for i in range(30)] + [(f"x{i}", "p", f"y{i}") for i in range(30)] + [(f"x{i}", "q", f"z{i}") for i in range(30)]
    (tmp_path / "w.nt").write_text("".join(f"<{ns}{s}> <{TYPE if p == 'type' else ns + p}> <{ns}{o}> .\n" for s, p, o in T))
    (tmp_path / "w.ttl").write_text(f"@prefix sh: <http://www.w3.org/ns/shacl#> .\n@prefix ex: <{ns}> .\n"
        f"<{ns}OnP> a sh:NodeShape ; sh:targetClass ex:N ; sh:sparql [ sh:select \"SELECT $this WHERE {{ $this <{ns}p> ?o . FILTER EXISTS {{ $this <{ns}p> ?o2 }} }}\" ] .\n"
        f"<{ns}OnQ> a sh:NodeShape ; sh:targetClass ex:N ; sh:sparql [ sh:select \"SELECT $this WHERE {{ $this <{ns}q> ?o . FILTER EXISTS {{ $this <{ns}q> ?o2 }} }}\" ] .\n")
    d = rdflib.Graph(); d.parse(str(tmp_path / "w.nt"), format="nt"); sh = rdflib.Graph(); sh.parse(str(tmp_path / "w.ttl"), format="turtle")
    true = [(f"x{i}", "p", f"y{i}") for i in range(20)] + [(f"x{i}", "q", f"z{i}") for i in range(20)]
    au = ShapeAuditor(d, sh, removed=set(true))
    tab = au.audit(true, [(f"x{i}", "p", f"w{i}") for i in range(10)] + [(f"x{i}", "q", f"w{i}") for i in range(10)]).set_index("shape")
    assert tab.loc["OnP", "n_true_in_shape"] == 20 and tab.loc["OnQ", "n_true_in_shape"] == 20          # not 40 for both
    assert tab.loc["OnP", "n_negative_in_shape"] == 10 and tab.loc["OnQ", "n_negative_in_shape"] == 10
