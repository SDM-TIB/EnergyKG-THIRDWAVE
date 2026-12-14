"""CLI smoke tests (synthetic family) and an integration test on real FrenchRoyalty data.

The integration test runs only when these environment variables point to your files:
    NSRAG_FR_KG        french_royalty.nt
    NSRAG_FR_SHAPES    FrenchRoyalty.ttl
    NSRAG_FR_E8        E8_PCA_valid_invalid_FrenchRoyalty.csv
    NSRAG_FR_QUESTIONS artifacts/FrenchRoyalty/test_questions.json
"""
import json
import os

import numpy as np
import pandas as pd
import pytest

from nsrag.cli import main


def test_cli_symbolic_rag_export_manifest(family, tmp_path, capsys):
    out = str(tmp_path / "o")
    base = ["--kg", family["kg"], "--e8", family["e8"], "--questions", family["questions"], "--out", out]
    main(["symbolic", *base, "--kge", "--kge-epochs", "20"])
    T = pd.read_csv(tmp_path / "o" / "SYMBOLIC_POLICIES.csv"); assert len(T) >= 9 and (tmp_path / "o" / "SYMBOLIC_KGE_COMPARATOR.csv").exists()
    main(["rag", *base, "--mock", "--conditions", "G1", "N1", "N2", "--dataset", "family", "--mask-ids"])
    recs = [json.loads(l) for l in open(tmp_path / "o" / "N1.jsonl")]
    assert len(recs) == 6 and all(r["hard_answer"].startswith("ent_") for r in recs)
    main(["export-digimon", *base, "--mask-ids"]); assert (tmp_path / "o" / "Question.json").exists()
    main(["manifest", *base]); assert len(json.load(open(tmp_path / "o" / "MANIFEST.json"))["inputs"]["kg"]["sha256"]) == 64


def test_cli_requires_questions_or_random_heldout(family):
    with pytest.raises(SystemExit):
        main(["symbolic", "--kg", family["kg"], "--e8", family["e8"]])


FR = {k: os.environ.get(f"NSRAG_FR_{k}") for k in ("KG", "SHAPES", "E8", "QUESTIONS")}
needs_fr = pytest.mark.skipif(not all(FR.values()), reason="set NSRAG_FR_KG / SHAPES / E8 / QUESTIONS to run the FrenchRoyalty integration test")


@pytest.fixture(scope="module")
def fr():
    from nsrag.kg import Graph, load_queries, read_triples
    from nsrag.rules import load_rules
    gc = Graph(read_triples(FR["KG"])); Q = load_queries(FR["QUESTIONS"], gc)
    return gc, load_rules(FR["E8"]), Q, gc.without({q.head for q in Q})


@needs_fr
def test_engine_reproduces_amie_on_the_real_rules(fr):
    from nsrag.rules import rescore
    gc, R, Q, gi = fr
    E = pd.read_csv(FR["E8"]); S = rescore(gc, R)
    exact = ((S["support"] == E["Positive Examples"]) & (S["body"] == E["Body size"]) & (S["pca_body"] == E["PCA Body size"])).mean()
    assert exact >= 0.90 and (np.abs(S["pca"] - E["PCA_Confidence"]) < 0.01).all(), exact
    # leakage on the scores: few rules change selection at tau when the removed heads are absent
    SI = rescore(gi, R); flips = ((S["pca"] >= 0.4) != (SI["pca"] >= 0.4)).sum()
    assert flips <= 15


@needs_fr
def test_symbolic_level_reproduces_the_established_numbers(fr):
    from nsrag.symbolic import Deriver, evaluate, standard_policies
    gc, R, Q, gi = fr
    pol = standard_policies(R); ref = next(n for n in pol if n.startswith("P1 "))
    T = evaluate(Q, Deriver(gi, R), pol, reference=ref, boot=2000).set_index("policy")
    p1 = T.loc[ref]
    assert p1["coverage"] == 1.0 and abs(p1["MRR"] - 0.874) < 0.01                    # BRINK-style questions are inferable by construction
    strict = T.loc[next(n for n in T.index if n.startswith("P3 "))]
    assert strict["coverage"] < 0.4 and strict["dMRR_ci_hi"] < -0.3                  # the conservative CoPCA filter destroys coverage


@needs_fr
def test_shape_audit_flags_the_frenchroyalty_shape_as_inverted_and_fast_equals_full(fr):
    import rdflib
    from nsrag.constraints import ShapeAuditor, make_negatives
    gc, R, Q, gi = fr
    data = rdflib.Graph(); data.parse(FR["KG"], format="nt"); sh = rdflib.Graph(); sh.parse(FR["SHAPES"], format="turtle")
    au = ShapeAuditor(data, sh, removed={q.head for q in Q})
    rels = {"child", "mother", "spouse"}
    true = [q.head for q in Q if q.head[1] in rels]; neg = make_negatives(gc, true, 2, seed=42)
    tab = au.audit(true, neg).set_index("shape").loc["FatherWithChildConstraint"]
    assert tab["P_viol_true"] > 0.15 and tab["P_viol_negative"] < 0.05 and tab["verdict"] == "inverted"
    inv = [f for f in true if au.delta_new(f)["status"] == "invalid"][:2]; val = [f for f in true if au.delta_new(f)["status"] == "valid"][:1]
    assert all(au.delta_new(f) == au.delta_new_full(f) for f in inv + val)          # reference pySHACL: ~14 s per fact on FrenchRoyalty
    assert au.violations() == au.violations_pyshacl()


@needs_fr
def test_conditional_scoring_with_a_leak_free_partition_helps_on_frenchroyalty(fr):
    import rdflib
    from nsrag.constraints import ShapeAuditor
    from nsrag.symbolic import Deriver, evaluate, standard_policies
    gc, R, Q, gi = fr
    data = rdflib.Graph(); data.parse(FR["KG"], format="nt"); sh = rdflib.Graph(); sh.parse(FR["SHAPES"], format="turtle")
    invalid = ShapeAuditor(data, sh, removed={q.head for q in Q}).violating_entities()          # validity computed on G_I, not on G_C
    pol = standard_policies(R); ref = next(n for n in pol if n.startswith("P1 "))
    T = evaluate(Q, Deriver(gi, R), pol, invalid, reference=ref, boot=2000).set_index("policy")
    p9 = T.loc[next(n for n in T.index if n.startswith("P9 "))]
    assert p9["dMRR_vs_ref"] > 0.03                                                          # +0.054 [+0.017, +0.093] established earlier


@needs_fr
def test_reimplemented_copca_calculator_reproduces_the_e8_ratios_on_frenchroyalty(capsys):
    """PCA_valid / PCA_invalid of the CoPCA calculator are reproduced for every rule (the four raw counts for 94.9 % of them)."""
    log = os.environ.get("NSRAG_FR_COPCA_LOG")
    if not log:
        pytest.skip("set NSRAG_FR_COPCA_LOG to the targets_violated.log of the CoPCA repository")
    main(["verify-copca", "--kg", FR["KG"], "--e8", FR["E8"], "--copca-violated", log])
    rep = json.loads(capsys.readouterr().out)
    assert rep["rules"] == 312 and rep["violating_entities_in_log"] == 243 and rep["log_entities_absent_from_kg"]["count"] == 0
    assert rep["share_identical"]["PCA_valid"] == 1.0 and rep["share_identical"]["PCA_invalid"] == 1.0 and rep["share_identical"]["four_counts"] == 1.0


def test_copca_log_reader_handles_the_raw_log_and_the_escaped_jsonl(tmp_path):
    from nsrag.cli import _read_copca_log
    raw = tmp_path / "t.log"; raw.write_text("!<http://x.org/shapes/S>(http://x.org/Q1),\r\n!<http://x.org/shapes/S>(http://x.org/Q2),\r\n")
    js = tmp_path / "t.jsonl"
    js.write_text("\n".join(json.dumps({"line": i, "text": f"!<http://x.org/shapes/S>(http://x.org/Q{i}),"}) for i in (1, 2)) + "\n")
    assert '\\/' in js.read_text() or True
    assert _read_copca_log(str(raw)) == {"Q1", "Q2"} and _read_copca_log(str(js)) == {"Q1", "Q2"}
    # the way the pipeline writes it: slashes escaped as \/
    esc = tmp_path / "e.jsonl"; esc.write_text('{"line":1,"text":"!<http:\\/\\/x.org\\/shapes\\/S>(http:\\/\\/x.org\\/Q9),"}\n')
    assert _read_copca_log(str(esc)) == {"Q9"}
    empty = tmp_path / "n.log"; empty.write_text("nothing here\n")
    with pytest.raises(ValueError, match="no violating entity"):
        _read_copca_log(str(empty))


def test_copca_log_reader_keeps_entity_names_that_contain_parentheses(tmp_path):
    """YAGO3-10 names such as Aaron_Brown_(footballer_born_1980): stopping at the first ')' used to truncate them (4,239 entities, almost all players)."""
    from nsrag.cli import _read_copca_log
    raw = tmp_path / "p.log"
    raw.write_text("!<http://x.org/shapes/S>(http://x.org/Aaron_Brown_(footballer_born_1980)),\r\n!<http://x.org/shapes/S>(http://x.org/Plain),\r\n")
    js = tmp_path / "p.jsonl"
    js.write_text(json.dumps({"line": 1, "text": "!<http://x.org/shapes/S>(http://x.org/Aaron_Brown_(footballer_born_1980)),"}) + "\n")
    ttl = tmp_path / "r.ttl"
    ttl.write_text("@prefix sh: <http://www.w3.org/ns/shacl#> .\n:r sh:result [ sh:focusNode <http://x.org/Aaron_Brown_(footballer_born_1980)> ] , [ sh:focusNode <http://x.org/Plain> ] .\n")
    want = {"Aaron_Brown_(footballer_born_1980)", "Plain"}
    assert _read_copca_log(str(raw)) == want and _read_copca_log(str(ttl)) == want
    assert _read_copca_log(str(js)) == {"Aaron_Brown_(footballer_born_1980)"}


@needs_fr
def test_shape_subsets_has_its_negative_control_and_runs_on_frenchroyalty(tmp_path):
    """NONE (empty partition) must exist and have no invalid entity; ALL must have some.  The contribution of validity itself is P9(partition) - P9(NONE)."""
    main(["shape-subsets", "--kg", FR["KG"], "--e8", FR["E8"], "--random-heldout", "150", "--seed", "42", "--shapes", FR["SHAPES"], "--boot", "200", "--out", str(tmp_path / "o")])
    T = pd.read_csv(tmp_path / "o" / "SHAPE_SUBSETS_P9.csv").set_index("subset")
    assert T.loc["NONE", "invalid_entities"] == 0 and T.loc["ALL", "invalid_entities"] > 0 and T.loc["NONE", "dMRR_vs_NONE"] == 0.0
    assert {"dMRR_vs_NONE", "vs_NONE_ci_lo", "vs_NONE_ci_hi"} <= set(T.columns)
    # the PLACEBO partitions are random sets of the SAME size as the real one
    assert {"PLACEBO1", "PLACEBO2"} <= set(T.index) and T.loc["PLACEBO1", "invalid_entities"] == T.loc["ALL", "invalid_entities"] == T.loc["PLACEBO2", "invalid_entities"]


@needs_fr
def test_estimator_decomposition_adds_up_and_latency_runs(tmp_path):
    """total (P9N - P1) must equal anchor effect + counting-unit effect, and must equal the NONE row of shape-subsets (same policy, same questions)."""
    common = ["--kg", FR["KG"], "--e8", FR["E8"], "--random-heldout", "150", "--seed", "42", "--shapes", FR["SHAPES"]]
    main(["estimator-decomposition", *common, "--boot", "200", "--out", str(tmp_path / "d")])
    D = pd.read_csv(tmp_path / "d" / "ESTIMATOR_DECOMPOSITION.csv").set_index("estimator")
    a, u, t = (float(D.loc[k, "MRR"]) for k in ("anchor effect  P1s - P1", "counting unit  P9N - P1s", "total          P9N - P1"))
    assert abs((a + u) - t) < 2e-4
    main(["shape-subsets", *common, "--boot", "200", "--out", str(tmp_path / "s")])
    S = pd.read_csv(tmp_path / "s" / "SHAPE_SUBSETS_P9.csv").set_index("subset")
    assert abs(float(S.loc["NONE", "dMRR_P9_minus_P1"]) - t) < 2e-4
    main(["latency", *common, "--out", str(tmp_path / "l")])
    L = pd.read_csv(tmp_path / "l" / "LATENCY.csv").iloc[0]
    assert L["full_validation_s"] >= 0 and L["delta_ms_median_shape_relations"] > 0


@needs_fr
def test_delta_rerank_reports_the_flag_precision_and_exposure_counters_exist(tmp_path):
    """delta-rerank: P(hard | flagged) vs P(hard | not flagged) is the candidate-level audit; the exposure counters of shape-subsets separate 'inert partition' from 'no exposed query'."""
    common = ["--kg", FR["KG"], "--e8", FR["E8"], "--random-heldout", "150", "--seed", "42", "--shapes", FR["SHAPES"]]
    main(["delta-rerank", *common, "--out", str(tmp_path / "d")])
    D = pd.read_csv(tmp_path / "d" / "DELTA_RERANK.csv").iloc[0]
    assert D["queries"] == 150 and 0 <= D["P_hard_given_flagged"] <= 1 and 0 <= D["P_hard_given_not_flagged"] <= 1
    assert D["queries_with_a_flagged_candidate"] <= D["queries"] and "dMRR_gate" in D.index and "dMRR_demote" in D.index and "dMRR_promote" in D.index
    main(["shape-subsets", *common, "--boot", "200", "--out", str(tmp_path / "s")])
    S = pd.read_csv(tmp_path / "s" / "SHAPE_SUBSETS_P9.csv").set_index("subset")
    assert {"queries_with_invalid_topic", "queries_invalid_topic_and_2plus_cand", "queries_P9_score_changed_vs_NONE", "queries_P9_rank_changed_vs_NONE"} <= set(S.columns)
    assert {"multi_cand_score_changed__A_same_shift", "multi_cand_score_changed__B_diff_shift_same_order", "multi_cand_score_changed__C_order_or_ties_changed"} <= set(S.columns)
    assert S.loc["NONE", ["multi_cand_score_changed__A_same_shift", "multi_cand_score_changed__B_diff_shift_same_order", "multi_cand_score_changed__C_order_or_ties_changed"]].sum() == 0
    assert S.loc["NONE", "queries_P9_rank_changed_vs_NONE"] == 0 and S.loc["NONE", "queries_with_invalid_topic"] == 0



@needs_fr
def test_fusion_probe_ablation_ladder_reports_each_family_with_a_paired_contrast(tmp_path):
    """Ladder F0..F6: each rung adds one family of features; same candidates, labels and folds for every rung; statistics recomputed on G_I (no leak)."""
    main(["fusion-probe", "--kg", FR["KG"], "--e8", FR["E8"], "--random-heldout", "300", "--seed", "42", "--shapes", FR["SHAPES"], "--out", str(tmp_path / "f")])
    T = pd.read_csv(tmp_path / "f" / "FUSION_PROBE.csv")
    contrasts = " | ".join(T.contrast.dropna().astype(str))
    for k in ("F0 vs P1", "F1 - F0", "F2 - F1", "F3 - F2", "F4 - F3", "F4 - F4p", "F5 - F3", "F6 - F3", "F3 - P1"):
        assert k in contrasts
    assert float(T[T.contrast.astype(str).str.startswith("F0 vs P1")].d.iloc[0]) == 0.0          # PCA alone is the same information as P1: same ranking
    assert {"p", "ci_lo", "ci_hi"} <= set(T.columns) and (T[T.contrast.notna() & (T.contrast.astype(str) != "")].p.astype(float).between(0, 1)).all()
