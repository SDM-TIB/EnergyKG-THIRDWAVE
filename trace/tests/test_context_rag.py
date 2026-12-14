import json

import networkx as nx
import pytest

from nsrag.context import EvidenceStore, TfidfRetriever, build_context, onehop, permute_statuses
from nsrag.digimon import export_dataset
from nsrag.kg import Graph, IdMask, incomplete_graph, load_queries, read_triples
from nsrag.kge import TransE, hybrid_ranks, kge_only_ranks
from nsrag.llm import MockLLM
from nsrag.manifest import build_manifest
from nsrag.metrics import aggregate, process_prediction
from nsrag.rag import CONDITIONS, Runner, build_messages, matched_declared, summarize
from nsrag.rules import load_rules
from nsrag.symbolic import Deriver, standard_policies


def _world(family, store_path, mask=None, llm=None):
    G = Graph(read_triples(family["kg"])); Q = load_queries(family["questions"], G); GI = incomplete_graph(G, Q); R = load_rules(family["e8"])
    return G, Q, GI, R, Runner(GI, R, standard_policies(R), llm or MockLLM(), EvidenceStore(str(store_path)), "family", mask=mask)


# ------------------------------------------------------------------------------------------------ context
def test_onehop_is_canonical_and_capped(family):
    GI = Graph(read_triples(family["kg"]))
    f = onehop(GI, "p0", k=3)
    assert f == sorted(f, key=lambda x: (x[1], x[0], x[2])) and len(f) == 3


def test_tfidf_retriever_is_deterministic_and_finds_the_entity(family):
    GI = Graph(read_triples(family["kg"])); a = TfidfRetriever(GI, k=4)("child of p3"); b = TfidfRetriever(GI, k=4)("child of p3")
    assert a == b and a and any("p3" in f for f in a)


def test_build_context_budget_order_and_styles():
    decl = [("a", "r", f"o{i}") for i in range(10)]
    cands = [{"fact": ["a", "q", "x"], "score": 0.9}, {"fact": ["a", "q", "y"], "score": 0.5}, {"fact": ["a", "q", "z"], "score": 0.7}]
    st = {("a", "q", "x"): "valid", ("a", "q", "y"): "invalid", ("a", "q", "z"): "unresolved"}
    ctx = build_context(decl, cands, budget=12, style="status", statuses=st)
    assert len(ctx) == 11 and ctx[0][1] == "DECLARED" and [c[0][2] for c in ctx[8:]] == ["x", "z", "y"]            # 8 declared, then best first
    assert ctx[8][1] == "INFERRED(conf=0.90) | CONSTRAINT_STATUS=COMPLIANT" and ctx[10][1].endswith("CONFLICTING")
    assert "OWA=NOT_FALSE" in build_context(decl, cands, 12, "explicit", st)[8][1]
    assert [c[0][2] for c in build_context(decl, cands, 12, "gate", st)[8:]] == ["x", "z"]                         # conflicting candidate dropped
    assert build_context(decl, cands, budget=9, style="plain")[8:] == [(("a", "q", "x"), "INFERRED(conf=0.90)")]    # budget respected
    assert build_context(decl, cands, style=None) == [(f, "DECLARED") for f in decl[:8]]


def test_placebo_keeps_the_multiset_of_statuses():
    s = ["valid"] * 7 + ["invalid"] * 3
    p = permute_statuses(s, 1)
    assert sorted(p) == sorted(s) and p == permute_statuses(s, 1) and p != s


def test_evidence_store_persists_and_survives_a_truncated_line(tmp_path):
    p = tmp_path / "e.jsonl"; s = EvidenceStore(str(p)); s.put("a", [1, 2])
    with open(p, "a") as f:
        f.write('{"key": "b", "val')                                   # a killed process leaves a fragment
    s2 = EvidenceStore(str(p))
    assert s2.get("a") == [1, 2] and "b" not in s2
    s2.put("c", 3)
    assert EvidenceStore(str(p)).get("c") == 3 and EvidenceStore(str(p)).get("a") == [1, 2]


# ------------------------------------------------------------------------------------------------ rag runner
def test_conditions_share_exactly_the_same_declared_facts(family, tmp_path):
    G, Q, GI, R, run = _world(family, tmp_path / "ev.jsonl")
    g1 = run.run("G1", Q, str(tmp_path / "G1.jsonl")); n1 = run.run("N1", Q, str(tmp_path / "N1.jsonl")); n2 = run.run("N2", Q, str(tmp_path / "N2.jsonl"))
    assert matched_declared(g1, n1)["share"] == 1.0 and matched_declared(g1, n2)["share"] == 1.0
    assert all(r["inferred_count"] == 0 for r in g1) and all(r["inferred_count"] >= 1 for r in n1)
    assert {r["protocol_version"] for r in n1} == {"v22"} and all("completed_at" in r and "context_hash" in r for r in n1)


def test_restart_gives_the_same_context_even_if_retrieval_changed(family, tmp_path):
    """The defect seen on ToG: after a restart the retrieval returned other facts. With the persistent store the declared facts are frozen."""
    G, Q, GI, R, run = _world(family, tmp_path / "ev.jsonl")
    a = run.run("G1", Q, str(tmp_path / "a.jsonl"))
    _, _, _, _, run2 = _world(family, tmp_path / "ev.jsonl")
    run2.g = Graph(set())                                                     # a different retrieval backend would return something else...
    b = run2.run("G1", Q, str(tmp_path / "b.jsonl"))                          # ...but the stored evidence is reused
    assert [r["context_hash"] for r in a] == [r["context_hash"] for r in b]


def test_runner_is_resumable_and_never_duplicates(family, tmp_path):
    llm = MockLLM(); G, Q, GI, R, run = _world(family, tmp_path / "ev.jsonl", llm=llm)
    out = str(tmp_path / "N1.jsonl")
    run.run("N1", Q[:3], out); n_calls = llm.calls
    with open(out, "a") as f:
        f.write('{"question_id": "partial')                                   # truncated last line
    recs = run.run("N1", Q, out)
    ids = [json.loads(l)["question_id"] for l in open(out) if l.strip().startswith("{") and l.strip().endswith("}")]
    assert len(recs) == len(Q) and len(ids) == len(set(ids)) == len(Q) and llm.calls == n_calls + (len(Q) - 3)


def test_the_removed_head_is_recovered_by_the_rules_and_shown(family, tmp_path):
    G, Q, GI, R, run = _world(family, tmp_path / "ev.jsonl")
    recs = run.run("N1", Q, str(tmp_path / "N1.jsonl"))
    assert all(any(f[2] == r["hard_answer"] and l.startswith("INFERRED") for f, l in r["context_facts"]) for r in recs)
    assert summarize(recs)["hits_hard"] == 1.0                                 # the mock answers with the best INFERRED object
    z0 = run.run("Z0", Q, str(tmp_path / "Z0.jsonl"))
    assert summarize(z0)["hits_hard"] == 0.0 and summarize(z0)["abstention"] == 1.0 and all(r["context_facts"] == [] for r in z0)


def test_id_masking_hides_entity_names_in_context_and_answers(family, tmp_path):
    G, Q, GI, R, run = _world(family, tmp_path / "ev.jsonl", mask=IdMask(5))
    r = run.run("N1", Q, str(tmp_path / "m.jsonl"))[0]
    flat = json.dumps(r["context_facts"]) + r["question"]
    assert "p0" not in flat and "c01" not in flat and "ent_" in flat and r["hard_answer"].startswith("ent_") and r["hard_answer_clear"] == "p0"
    assert summarize([r])["hits_hard"] == 1.0                                  # masked prediction compared with the masked answer


def test_constraint_conditions_without_shapes_are_unresolved_not_valid(family, tmp_path):
    G, Q, GI, R, run = _world(family, tmp_path / "ev.jsonl")
    r = run.run("N2s", Q, str(tmp_path / "s.jsonl"))[0]
    assert all(s["status"] == "unresolved" for s in r["shacl_status"]) and any("CONSTRAINT_STATUS=UNKNOWN" in l for _, l in r["context_facts"])


def test_all_declared_conditions_exist():
    assert set(CONDITIONS) >= {"Z0", "V1", "G1", "N1", "N2", "N2s", "N2x", "N2g", "N2p"}


def test_messages_contain_question_and_context():
    m = build_messages("Who?", [(("a", "r", "b"), "DECLARED")])
    assert "QUESTION:\nWho?" in m[0]["content"] and "DECLARED | a | r | b" in m[0]["content"] and "ONLY the supplied facts" in m[0]["content"]


# ------------------------------------------------------------------------------------------------ metrics, export, kge, manifest
def test_metrics_are_set_based_not_substring():
    assert process_prediction("Alpha, The b ,, c") == {"alpha", "b", "c"} and process_prediction("A") == set()   # articles are removed, as in the BRINK evaluator
    m = aggregate([("Paris, Lyon", ["paris"], "paris"), ("Paris is big", ["paris"], "paris"), ("UNKNOWN", ["paris"], "paris")])
    assert m["hits_hard"] == pytest.approx(1 / 3) and m["abstention"] == pytest.approx(1 / 3)       # "Paris is big" is NOT a hit


def test_digimon_export_formats(family, tmp_path):
    G = Graph(read_triples(family["kg"])); Q = load_queries(family["questions"], G); GI = incomplete_graph(G, Q)
    info = export_dataset(str(tmp_path / "dg"), GI, Q, IdMask(2))
    qs = [json.loads(l) for l in open(tmp_path / "dg" / "Question.json")]
    cs = [json.loads(l) for l in open(tmp_path / "dg" / "Corpus.json")]
    assert len(qs) == len(Q) and {"question", "answer"} <= set(qs[0]) and {"title", "context"} <= set(cs[0]) and info["facts"] == len(GI)
    X = nx.read_graphml(tmp_path / "dg" / "graph.graphml")
    assert X.number_of_nodes() == len(GI.entities()) and all("entity_name" in d for _, d in X.nodes(data=True))


def test_transe_learns_a_trivial_relation_and_hybrid_runs(family):
    G = Graph(read_triples(family["kg"])); Q = load_queries(family["questions"], G); GI = incomplete_graph(G, Q); R = load_rules(family["e8"])
    m = TransE(dim=16, epochs=60, seed=1).fit(GI)
    ranks = kge_only_ranks(Q, m)
    assert len(ranks) == len(Q) and all(r is None or r >= 1 for r in ranks)
    pol = standard_policies(R)[next(n for n in standard_policies(R) if n.startswith("P1 "))]
    hy = hybrid_ranks(Q, Deriver(GI, R), pol, m)
    assert all(r == 1 for r in hy)                                              # a single candidate per query: rank 1 whatever the KGE says


def test_manifest_hashes_inputs(family, tmp_path):
    m = build_manifest({"kg": family["kg"], "missing": str(tmp_path / "nope")}, {"seed": 1}, str(tmp_path / "m.json"))
    assert len(m["inputs"]["kg"]["sha256"]) == 64 and "missing" not in m["inputs"] and json.load(open(tmp_path / "m.json"))["params"] == {"seed": 1}
