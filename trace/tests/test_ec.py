"""E-C: injected-distractor experiment.  A tiny reciprocity graph (artist associatedBand band  <->  band associatedMusicalArtist artist) stands in for DB100K."""
import json

import numpy as np
import pytest

from nsrag.ec import KINDS, LEVELS, M_MAX, REL, REV, assemble, build_ec, draw_fakes, gates, write_ec
from nsrag.ec_analysis import MIN_EXPOSED, analyze_ec
from nsrag.llm_local import read_prompts, run

NS = "http://db100k.org/"
TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
SHAPE = f"""@prefix sh: <http://www.w3.org/ns/shacl#> . @prefix dbo: <{NS}> . @prefix dbS: <http://dbpedia.org/shapes/> .
dbS:MusicianBandShape a sh:NodeShape ; sh:targetClass dbo:Resource ; sh:sparql [ sh:select \"\"\"
 SELECT $this WHERE {{ $this <{NS}associatedBand> ?band . FILTER NOT EXISTS {{ ?band <{NS}associatedMusicalArtist> $this . }} }}
\"\"\" ; ] .
dbS:OtherShape a sh:NodeShape ; sh:targetClass dbo:Resource ; sh:sparql [ sh:select \"\"\"
 SELECT $this WHERE {{ $this <{NS}birthPlace> ?c . FILTER NOT EXISTS {{ ?c <{NS}nothing> $this . }} }}
\"\"\" ; ] .
"""


def make_kg(tmp, n_art=300, n_band=30, n_violators=20):
    T = []
    for i in range(n_art):
        a = f"Artist{i}"; T.append((a, "type", "Resource")); T.append((a, "collaborator", f"Artist{(i + 1) % n_art}")); T.append((a, "birthPlace", f"City{i % 7}"))
        bands = [f"Band{i % n_band}"] + ([f"Band{(i * 7 + 3) % n_band}"] if i % 3 == 0 else [])
        for b in dict.fromkeys(bands):
            T.append((a, "associatedBand", b))
            if i >= n_violators:
                T.append((b, "associatedMusicalArtist", a))              # reciprocal; the first n_violators artists are NOT reciprocated: they already violate the shape
    for j in range(n_band):
        T.append((f"Band{j}", "type", "Resource"))
    lines = "".join(f"<{NS}{s}> <{NS}{p}> <{NS}{o}> .\n" if p != "type" else f"<{NS}{s}> <{TYPE}> <{NS}{o}> .\n" for s, p, o in T)
    (tmp / "kg.nt").write_text(lines); (tmp / "shapes.ttl").write_text(SHAPE)
    (tmp / "e8.csv").write_text("Body,Head,Functional_variable,PCA_Confidence,PCA_valid,PCA_invalid\n?a  collaborator  ?c  ?c  associatedBand  ?b,?a  associatedBand  ?b,?a,0.62,0.6,0.4\n")
    return str(tmp / "kg.nt"), str(tmp / "shapes.ttl"), str(tmp / "e8.csv")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ec"); kg, shp, e8 = make_kg(tmp)
    res = build_ec("TOY", kg, shp, e8, n_q=110, seed=7, cap=100, log=lambda *a: None)
    write_ec(res, tmp / "build")
    return res, tmp


def test_questions_exclude_subjects_that_already_violate_and_the_gates_pass(built):
    res, tmp = built; rep = res["report"]
    assert rep["questions"] == 110 and rep["subjects_already_violating"] >= 1 and gates(rep) == []
    assert rep["share_of_random_objects_flagged_for_D"] > 0.99 and rep["questions_short_of_distractors"] == 0
    assert rep["rules_for_relation"] == 1 and rep["real_candidates"] > 0 and rep["residual_entity_names_in_masked_prompts"] == 0
    qids = {r["qid"] for r in res["index"]}; assert len(qids) == 110


def test_every_condition_exists_for_every_question_and_levels_are_nested(built):
    res, _ = built
    want = {"G1", "M0-NF", "M0-SF", "M0-RF"} | {f"{k}{m}-{a}" for k in KINDS for m in LEVELS for a in ("NF", "SF", "RF", "OF")}
    by_q = {}
    for r in res["index"]:
        by_q.setdefault(r["qid"], set()).add(r["cond"])
    assert all(c == want for c in by_q.values())


def test_detectable_distractors_are_removed_by_the_check_and_undetectable_ones_are_not(built):
    res, _ = built; uniq = res["unique"]
    inj = {(r["qid"], r["cond"]): r["n_injected_shown"] for r in res["index"]}
    D_nf = sum(inj[k] for k in inj if k[1] == "D8-NF"); D_sf = sum(inj[k] for k in inj if k[1] == "D8-SF"); D_of = sum(inj[k] for k in inj if k[1] == "D8-OF")
    U_nf = sum(inj[k] for k in inj if k[1] == "U8-NF"); U_sf = sum(inj[k] for k in inj if k[1] == "U8-SF")
    assert D_nf > 0 and D_sf == 0 and D_of == 0                    # the check removes every detectable distractor, as the oracle does
    assert U_nf > 0 and U_sf >= U_nf                               # it cannot see the undetectable ones (and by freeing slots taken by flagged real candidates it can even let MORE of them in)
    assert all(len(p) > 0 for p in uniq.values())


def test_random_filter_removes_as_many_candidates_as_the_check():
    real = [(("a", "r", "x1"), 0.9), (("a", "r", "x2"), 0.5)]; fakes = [(("a", "r", "f1"), 0.8), (("a", "r", "f2"), 0.7), (("a", "r", "f3"), 0.3)]
    flags = {f: True for f, _ in fakes}; flags[("a", "r", "x2")] = True
    sf = assemble(real, fakes, flags, "SF", "k"); rf = assemble(real, fakes, flags, "RF", "k"); of = assemble(real, fakes, flags, "OF", "k"); nf = assemble(real, fakes, flags, "NF", "k")
    assert len(nf) == 5 and len(sf) == 1 and len(rf) == 5 - 4 and len(of) == 2 and sf[0][0] == ("a", "r", "x1")
    assert [x[1] for x in nf] == sorted([x[1] for x in nf], reverse=True)                                # confidence order (P1) inside one relation
    assert assemble(real, fakes, flags, "RF", "k") == rf                                                 # deterministic


def test_drawn_distractors_are_never_true_facts_answers_or_self_loops_and_are_deterministic():
    G = {("s", REL, "b1"), ("b2", REV, "s")}; pool = [f"b{i}" for i in range(1, 40)] + ["s"]
    always = lambda f, coh: True
    a, _ = draw_fakes("q", "D", "s", {"b1"}, pool, G, always, [0.5], 1); b, _ = draw_fakes("q", "D", "s", {"b1"}, pool, G, always, [0.5], 1)
    assert a == b and len(a) == M_MAX
    for (s, r, o), c in a:
        assert o not in {"b1", "b2", "s"} and (s, r, o) not in G
    u, info = draw_fakes("q", "U", "s", {"b1"}, pool, G, always, [0.5], 1); assert u == [] and info["checked"] > 0           # kind U keeps only what the check does NOT flag


def test_end_to_end_with_the_stub_model_and_the_preregistered_analysis(built, tmp_path):
    res, tmp = built
    out = tmp / "responses.jsonl"
    run(str(tmp / "build"), ["TOY"], str(out), "stub", None, batch_size=8, log=lambda *a: None)
    R, rep = analyze_ec(str(tmp / "build"), "TOY", str(out), tmp_path / "an")
    assert (tmp_path / "an" / "EC_REPORT.md").exists() and (tmp_path / "an" / "EC_RESULTS.csv").exists()
    prim = R[R.primary]; assert len(prim) == 2 * len(LEVELS)
    # the stub copies the first (highest-confidence) candidate: the filter beats no filter when distractors outrank the real candidates
    m = rep["mean_hits"]; assert m["D8-OF"] >= m["D8-NF"] and m["D8-SF"] >= m["D8-NF"]
    assert "rho_star" in rep and read_prompts(str(tmp / "build"), ["TOY"])[1]


def test_a_shape_that_does_not_act_on_the_graph_stops_the_build(tmp_path):
    kg, shp, e8 = make_kg(tmp_path)
    (tmp_path / "shapes.ttl").write_text(SHAPE.replace("dbo:Resource", "dbo:NoSuchClass", 2))
    with pytest.raises(SystemExit, match="does not act"):
        build_ec("TOY", kg, shp, e8, n_q=110, seed=7, log=lambda *a: None)


def test_ec2_injects_the_true_answer_as_a_candidate_and_the_oracle_keeps_it(tmp_path):
    from nsrag.ec import KINDS_EC2, LEVELS_EC2
    kg, shp, e8 = make_kg(tmp_path)
    res = build_ec("TOY", kg, shp, e8, n_q=110, seed=7, cap=100, log=lambda *a: None, levels=LEVELS_EC2, kinds=KINDS_EC2, true_candidate=True)
    assert gates(res["report"]) == [] and res["report"]["true_candidate_injected"] and all(r["qid"].startswith("TOY-EC2_") for r in res["index"])
    want = {"G1", "M0-NF", "M0-SF", "M0-RF"} | {f"D{m}-{a}" for m in LEVELS_EC2 for a in ("NF", "SF", "RF", "OF")}
    by_q = {}
    for r in res["index"]:
        by_q.setdefault(r["qid"], {})[r["cond"]] = r
    assert all(set(c) == want for c in by_q.values())
    # the true answer is visible with no filter and with the oracle; the plain declared context (G1) has it only through the declared facts
    assert all(c["D4-OF"]["answer_in_ctx"] and c["M0-NF"]["answer_in_ctx"] for c in by_q.values())
    assert all(c["D4-SF"]["answer_in_ctx"] <= c["D4-NF"]["answer_in_ctx"] for c in by_q.values())
    write_ec(res, tmp_path / "build"); out = tmp_path / "resp.jsonl"
    run(str(tmp_path / "build"), ["TOY"], str(out), "stub", None, batch_size=8, log=lambda *a: None)
    R, rep = analyze_ec(str(tmp_path / "build"), "TOY", str(out), tmp_path / "an", levels=LEVELS_EC2, kinds=KINDS_EC2, true_candidate=True)
    assert len(R[R.primary]) == 8


def test_natural_audit_counts_flagged_and_correct_candidates_through_the_builder_hook(tmp_path, monkeypatch):
    """The audit logic on the toy graph, with the v24 builder replaced by a stub that calls the same read-only hook (the real builder needs the v20 artifacts)."""
    import nsrag.natural_audit as na
    kg, shp, e8 = make_kg(tmp_path)
    heads = [(f"art{i}", REL, "band0") for i in range(3)]
    # find real objects of three artists from the toy file so that the held-out fact exists
    import re
    txt = open(kg).read(); real = {}
    for m in re.finditer(rf"<{NS}(\w+)> <{NS}{REL}> <{NS}(\w+)>", txt):
        real.setdefault(m.group(1), m.group(2))
    subj = [s for s in sorted(real)][:4]
    rows = [{"question_id": f"Q{i}", "topic_entity": s, "relation": REL, "hard_answer": real[s], "gold_answers": [real[s]]} for i, s in enumerate(subj)]
    removed = {(s, REL, real[s]) for s in subj}
    def fake_build(name, kg_nt, e8_csv, artifacts, n_ext=0, seed=0, log=print, only=None, on_batch=None, n_rnd=0, cap_rnd=0):
        recs = {}
        for i, q in enumerate(rows):
            wrong = [o for o in sorted(set(real.values())) if o != real[q["topic_entity"]]][0]
            recs[q["question_id"]] = {"inferred": ([((q["topic_entity"], REL, real[q["topic_entity"]]), "INFERRED(conf=0.9)"), ((q["topic_entity"], REL, wrong), "INFERRED(conf=0.8)")] if i < 3 else [])}
        on_batch("EXT", 1, rows, removed, recs)
    monkeypatch.setattr(na, "build_kg", fake_build)
    S, df = na.natural_audit("TOY", kg, e8, "-", shp, only=("EXT",), log=lambda *a: None)
    e = S["EXT"]
    assert e["questions"] == 4 and e["questions_with_a_candidate"] == 3 and e["candidates_shown"] == 6 and e["correct_candidates"] == 3
    inc = df[(df["rank"] >= 0) & ~df.correct]
    assert set(inc[inc.flagged].qid) == set(inc[~inc.subject_already_violating].qid)          # a wrong candidate is flagged unless its subject ALREADY violates (no NEW violating entity possible)
    assert 0 < e["share_flagged_among_incorrect_candidates"] <= 1.0 and e["questions_whose_list_would_change"] >= 1
    assert e["share_flagged_among_correct_candidates"] is not None and S["delta_calls"] >= 7
    na.write_audit(S, df, tmp_path / "o", "TOY"); assert (tmp_path / "o" / "NATURAL_AUDIT_TOY.json").exists()


def test_natural_audit_all_shapes_reports_coverage_per_shape_and_answer_entity_candidates(tmp_path, monkeypatch):
    import re
    import nsrag.natural_audit as na
    kg, shp, e8 = make_kg(tmp_path)
    txt = open(kg).read(); real = {}
    for m in re.finditer(rf"<{NS}(\w+)> <{NS}{REL}> <{NS}(\w+)>", txt):
        real.setdefault(m.group(1), m.group(2))
    subj = sorted(real)[:4]
    rows = [{"question_id": f"Q{i}", "topic_entity": s, "relation": REL, "hard_answer": real[s], "gold_answers": [real[s]]} for i, s in enumerate(subj)]
    removed = {(s, REL, real[s]) for s in subj}; other = sorted(set(real.values()))
    def fake_build(name, kg_nt, e8_csv, artifacts, n_ext=0, seed=0, log=print, only=None, on_batch=None, n_rnd=0, cap_rnd=0):
        on_batch("EXT", 1, rows, removed, {q["question_id"]: {"inferred": [((q["topic_entity"], REL, [o for o in other if o != real[q["topic_entity"]]][0]), "INFERRED(conf=0.5)"),
                                                                            ((q["topic_entity"], "birthPlace", real[q["topic_entity"]]), "INFERRED(conf=0.4)")]} for q in rows})
    monkeypatch.setattr(na, "build_kg", fake_build)
    S, df = na.natural_audit("TOY", kg, e8, "-", shp, only=("EXT",), shape=None, log=lambda *a: None)
    e = S["EXT"]
    assert S["shapes_in_audit"] == ["MusicianBandShape", "OtherShape"] and "associatedBand" in S["relations_seen_by_shapes"] and "birthPlace" in S["relations_seen_by_shapes"]
    assert e["candidates_containing_the_answer_entity"] == 4 and e["candidates_shown"] == 8 and e["correct_candidates"] == 0
    assert e["candidates_on_relations_seen_by_a_shape"] == 8 and set(e["flagged_by_shape"]) <= {"MusicianBandShape", "OtherShape"}
    assert S["latency_ms_covered_relation"]["n"] == 8
    # truth reference: the held-out fact (removed from the incomplete graph) is in the complete graph only; the injected wrong object is in neither
    c = df[df["rank"] >= 0]
    assert c[c.answer_entity_in_candidate & (c.cand_relation == "birthPlace")].in_complete_graph.sum() == 0 and not c.in_incomplete_graph.any()
    assert "share_true_among_flagged" in e and e["candidates_true_in_complete_graph"] == 0
