"""Gate G-b: entity masking and context placebo (nsrag/controls.py)."""
from nsrag.controls import EntityMasker, audit_controls, make_placebo


def _graph():
    F = []
    for i in range(40):
        F += [(f"Person_{i}", "gender", "female" if i % 2 else "male"), (f"Person_{i}", "hasSpouse", "Yes"), (f"Person_{i}", "child", f"Person_{(i + 1) % 40}"), (f"Person_{i}", "type", "Person")]
    F += [("child", "type", "Property")]                                    # a node that merely shares a relation's name
    return F


def test_pseudonyms_are_injective_fixed_length_stable_and_depend_on_the_salt():
    m1 = EntityMasker.from_graph(_graph(), salt="A"); m2 = EntityMasker.from_graph(_graph(), salt="A"); m3 = EntityMasker.from_graph(_graph(), salt="B")
    ps = [m1.pseudonym(e) for e in m1.entities]
    assert len(set(ps)) == len(ps) and len({len(p) for p in ps}) == 1
    assert all(m1.pseudonym(e) == m2.pseudonym(e) for e in m1.entities)             # stable across instances with the same salt
    assert any(m1.pseudonym(e) != m3.pseudonym(e) for e in m1.entities)             # the salt changes them
    assert all(m1.unmask_token(m1.pseudonym(e)) == e for e in m1.entities)          # round trip


def test_values_and_relations_are_never_masked_and_names_equal_to_a_relation_stay_clear():
    m = EntityMasker.from_graph(_graph())
    assert {"female", "male", "Yes", "Person", "Property"} <= m.literals            # objects of relations with very few distinct objects
    assert m.pseudonym("female") == "female" and m.pseudonym("Yes") == "Yes"
    assert m.fact(("Person_3", "gender", "female")) == (m.pseudonym("Person_3"), "gender", "female")
    assert "child" not in m._fwd                                                    # a node named like a relation is not masked (and never rewrites the word `child` in a question)


def test_question_text_masks_only_the_entities_of_the_question():
    m = EntityMasker.from_graph(_graph() + [("Charlotte_of_Cyprus", "child", "Person_0")], extra=["Charlotte_of_Cyprus"])
    q = "Who is a child of Charlotte_of_Cyprus?"
    mq = m.mask_question(q, ["Charlotte_of_Cyprus", "Person_0"])
    assert mq == f"Who is a child of {m.pseudonym('Charlotte_of_Cyprus')}?" and "child" in mq                  # the ordinary word `child` is untouched
    assert m.mask_question("Who is a child of Charlotte of Cyprus?", ["Charlotte_of_Cyprus"]) == f"Who is a child of {m.pseudonym('Charlotte_of_Cyprus')}?"       # the spaced variant is masked too
    assert m.question_residues(mq, ["Charlotte_of_Cyprus"]) == [] and m.question_residues(q, ["Charlotte_of_Cyprus"]) != []
    assert m.fact_residues(("Person_1", "child", "Person_2")) != [] and m.fact_residues(m.fact(("Person_1", "child", "Person_2"))) == []


def _records():
    R = {}
    for i in range(12):
        rel = "child" if i < 8 else "spouse"
        R[f"q{i}"] = {"relation": rel, "topic": f"T{i}", "answer": f"A{i}", "declared": [(f"T{i}", "gender", "female")],
                      "inferred": [((f"T{i}", "successor", f"X{i}"), "INFERRED(conf=0.42)"), ((f"T{i}", "knows", f"Y{i}"), "INFERRED(conf=0.80)")] if i != 5 else []}
    R["q99"] = {"relation": "child", "topic": "T99", "answer": "A99", "declared": [], "inferred": [((f"T99", "successor", "X99"), "INFERRED(conf=0.55)")]}
    return R


def test_placebo_has_the_same_count_confidences_and_target_relation_and_shares_no_entity_with_the_question():
    R = _records(); P, rows = make_placebo(R, seed=1)
    for qid, pl in P.items():
        r = R[qid]
        assert len(pl) == len(r["inferred"]) and sorted(l for _, l in pl) == sorted(l for _, l in r["inferred"])        # same count, same confidence values (format and confidence cue)
        forb = {r["topic"], r["answer"]} | {x for f in r["declared"] for x in (f[0], f[2])} | {x for f, _ in r["inferred"] for x in (f[0], f[2])}
        assert not any(f[0] in forb or f[2] in forb for f, _ in pl)                                                   # no entity in common with the question: no leak, no relevance
    st = {r["qid"]: r for r in rows}
    assert st["q5"]["status"].startswith("no real candidate")                                                         # nothing to replace: identical in every arm
    assert all(R[d]["relation"] == R[q]["relation"] for q, x in st.items() if x["status"] == "ok" for d in x["donor_ids"])      # donors share the TARGET relation
    assert all(d != q for q, x in st.items() if x["status"] == "ok" for d in x["donor_ids"])
    assert make_placebo(R, seed=1)[0] == P and make_placebo(R, seed=2)[0] != P                                       # deterministic given the seed


def test_placebo_prefers_the_same_fact_relation_slot_by_slot_and_excludes_when_there_is_no_eligible_donor():
    R = _records(); P, rows = make_placebo(R, seed=3)
    for qid, pl in P.items():
        assert sorted(f[1] for f, _ in pl) == sorted(f[1] for f, _ in R[qid]["inferred"])                              # `successor` replaced by `successor`, `knows` by `knows`
    lone = {"a": {"relation": "only", "topic": "T", "answer": "A", "declared": [], "inferred": [(("T", "r", "X"), "INFERRED(conf=0.5)")]}}
    P2, rows2 = make_placebo(lone, seed=1)
    assert P2 == {} and rows2[0]["status"].startswith("EXCLUDED")                                                      # no other question of that relation: excluded, never filled from another relation
    donors = {"d": {"relation": "only", "topic": "Z", "answer": "", "declared": [], "inferred": [(("Z", "r", "W"), "INFERRED(conf=0.9)")]}}
    P3, _ = make_placebo(lone, seed=1, donor_records=donors)
    assert P3["a"][0][0] == ("Z", "r", "W") and P3["a"][0][1] == "INFERRED(conf=0.5)"                                  # an offline donor pool makes it possible; the confidence stays the real one


def test_audit_counts_residues_and_overlaps():
    R = _records(); m = EntityMasker(set(x for r in R.values() for f in r["declared"] + [i for i, _ in r["inferred"]] for x in (f[0], f[2])) | {r["topic"] for r in R.values()} | {r["answer"] for r in R.values()})
    P, rows = make_placebo(R, seed=1); Qs = {k: {"question": f"Who is a child of {r['topic']}?", "answer": r["answer"], "topic": r["topic"]} for k, r in R.items()}
    a = audit_controls(R, m, P, rows, Qs)
    assert a["masking"]["injective"] and a["masking"]["strings_with_a_residual_entity_name"] == 0 and a["masking"]["round_trip_failures"] == 0
    assert a["placebo"]["count_mismatch"] == a["placebo"]["confidence_values_mismatch"] == a["placebo"]["donor_relation_mismatch"] == a["placebo"]["questions_where_a_placebo_fact_shares_an_entity_with_the_question"] == 0


def test_a_value_is_a_binary_or_ternary_category_not_a_named_entity_with_world_knowledge():
    """A threshold of 25 distinct objects wrongly kept languages and currencies in clear (YAGO3-10: 34 questions); the threshold is 5."""
    F = [(f"P{i}", "hasGender", "male" if i % 2 else "female") for i in range(60)]
    F += [(f"C{i}", "hasCurrency", f"Currency_{i % 12}") for i in range(60)]
    m = EntityMasker.from_graph(F)
    assert {"male", "female"} <= m.literals and not any(x.startswith("Currency_") for x in m.literals)
    assert m.pseudonym("Currency_3") != "Currency_3"                          # a currency is masked: the model must not answer from world knowledge


def test_the_rendered_prompt_is_the_v20_prompt_and_the_prompt_audit_catches_a_leak():
    import hashlib
    from nsrag.controls import V20_PROMPT_SHA256, V20_SYSTEM_PROMPT, audit_prompts, render_prompt
    assert hashlib.sha256(V20_SYSTEM_PROMPT.encode()).hexdigest() == V20_PROMPT_SHA256                        # the digest recorded in V20_PROTOCOL_MANIFEST.json
    assert render_prompt("Q?", []).endswith("QUESTION:\nQ?\n\nCONTEXT:\n(none)")
    R = _records(); m = EntityMasker(set(x for r in R.values() for f in r["declared"] + [i for i, _ in r["inferred"]] for x in (f[0], f[2])) | {r["topic"] for r in R.values()} | {r["answer"] for r in R.values()})
    P, _ = make_placebo(R, seed=1); Qs = {k: {"question": f"Who is a child of {r['topic']}?", "answer": r["answer"], "topic": r["topic"]} for k, r in R.items()}
    ctx_n1 = {k: [(f, "DECLARED") for f in r["declared"]] + list(r["inferred"]) for k, r in R.items()}; ctx_g1 = {k: [(f, "DECLARED") for f in r["declared"]] for k, r in R.items()}
    a = audit_prompts(ctx_g1, ctx_n1, P, m, Qs)
    assert a["residual_entity_names"] == {"G1": 0, "N1": 0, "PL": 0} and a["system_prompt_sha256_matches_manifest"]
    assert a["declared_lines_identical_N1_vs_PL"] == a["line_count_identical_N1_vs_PL"] == a["label_multiset_identical_N1_vs_PL"] == a["questions"]
    assert a["answer_in_prompt"]["PL"] == a["answer_in_prompt"]["G1"]                                          # the placebo adds no exposure to the answer
    # a masker that FORGETS an entity must be caught: X0 (a candidate object of q0) is removed from the pseudonym table, so it appears in clear in the final prompts
    m2 = EntityMasker(m.entities); m2._fwd = {k: v for k, v in m._fwd.items() if k != "X0"}
    leak = audit_prompts(ctx_g1, ctx_n1, P, m2, Qs)
    assert leak["residual_entity_names"]["N1"] > 0 and any("X0" in h for _, _, h in leak["residue_examples"])
    assert a["residual_entity_names"]["N1"] == 0                                                              # and the correct masker is clean


def test_a_self_loop_placebo_fact_appears_exactly_where_the_real_candidate_is_a_self_loop():
    R = {f"q{i}": {"relation": "r", "topic": f"T{i}", "answer": f"A{i}", "declared": [], "inferred": [((f"T{i}", "k", f"X{i}"), "INFERRED(conf=0.50)")]} for i in range(6)}
    R["q0"]["inferred"] = [(("T0", "k", "T0"), "INFERRED(conf=0.50)")]                              # a real self-loop candidate
    donors = {f"d{j}": {"relation": "r", "topic": f"D{j}", "answer": "", "declared": [], "inferred": [((f"D{j}", "k", f"D{j}" if j % 2 else f"Y{j}"), "INFERRED(conf=0.50)")]} for j in range(8)}
    P, rows = make_placebo(R, seed=3, donor_records=donors)
    for q, pl in P.items():
        assert all((f[0] == f[2]) == (R[q]["inferred"][i][0][0] == R[q]["inferred"][i][0][2]) for i, (f, _) in enumerate(pl))


def test_the_swapped_object_placebo_keeps_the_subject_relation_and_confidence_and_never_creates_a_true_fact():
    from nsrag.controls import make_swapped_placebo
    R = {"q": {"relation": "child", "topic": "T", "answer": "A", "declared": [(("T", "gender", "female"))],
               "inferred": [(("T", "successor", "S1"), "INFERRED(conf=0.42)"), (("T", "knows", "K1"), "INFERRED(conf=0.80)")]}, "none": {"relation": "child", "topic": "U", "answer": "B", "declared": [], "inferred": []}}
    objs = {"successor": [f"S{i}" for i in range(1, 30)], "knows": [f"K{i}" for i in range(1, 30)]}
    true = {("T", "successor"): {"S1", "S2"}, ("T", "knows"): {"K1", "A"}}                        # known true objects of (subject, relation): never used as substitutes
    P, rows = make_swapped_placebo(R, objs, true, seed=1)
    pl = P["q"]
    assert [(f[0], f[1], lab) for f, lab in pl] == [("T", "successor", "INFERRED(conf=0.42)"), ("T", "knows", "INFERRED(conf=0.80)")]          # same subject, relation, confidence
    assert pl[0][0][2] not in {"S1", "S2"} and pl[1][0][2] not in {"K1", "A"} and pl[0][0][2] != pl[1][0][2]
    assert next(x for x in rows if x["qid"] == "none")["status"].startswith("no real candidate")
    assert make_swapped_placebo(R, objs, true, seed=1)[0] == P and make_swapped_placebo(R, objs, true, seed=2)[0] != P
    P2, rows2 = make_swapped_placebo(R, {"successor": ["S1"], "knows": ["K1"]}, true, seed=1)
    assert P2 == {} and next(x for x in rows2 if x["qid"] == "q")["status"].startswith("EXCLUDED")                                         # no eligible substitute: excluded, never invented


def test_an_identifier_is_never_a_value_however_few_distinct_objects_its_relation_has():
    F = [(f"S{i}", "format", f"Q{[10872, 19088, 43445][i % 3]}") for i in range(60)] + [(f"S{i}", "flag", "AutoplayTrue" if i % 2 else "AutoplayFalse") for i in range(60)]
    m = EntityMasker.from_graph(F)
    assert {"AutoplayTrue", "AutoplayFalse"} <= m.literals and not any(x.startswith("Q") for x in m.literals)
    assert m.pseudonym("Q10872") != "Q10872"                                                      # a Wikidata-style identifier is masked: an LLM may have memorised it


def test_prompt_audit_with_the_swapped_arm_uses_one_common_population_and_adds_no_answer_exposure():
    from nsrag.controls import audit_prompts, make_swapped_placebo
    R = _records(); m = EntityMasker(set(x for r in R.values() for f in r["declared"] + [i for i, _ in r["inferred"]] for x in (f[0], f[2])) | {r["topic"] for r in R.values()} | {r["answer"] for r in R.values()} | {f"Z{i}" for i in range(40)})
    P, _ = make_placebo(R, seed=1); Qs = {k: {"question": f"Who is a child of {r['topic']}?", "answer": r["answer"], "topic": r["topic"]} for k, r in R.items()}
    objs = {"successor": [f"Z{i}" for i in range(20)], "knows": [f"Z{i}" for i in range(20, 40)]}
    PS, _ = make_swapped_placebo(R, objs, {}, seed=1)
    ctx_n1 = {k: [(f, "DECLARED") for f in r["declared"]] + list(r["inferred"]) for k, r in R.items()}; ctx_g1 = {k: [(f, "DECLARED") for f in r["declared"]] for k, r in R.items()}
    a = audit_prompts(ctx_g1, ctx_n1, P, m, Qs, swapped=PS)
    assert a["questions"] == a["questions_with_a_PS_arm"] and a["residual_entity_names"]["PS"] == 0
    assert a["answer_in_prompt"]["PS"] == a["answer_in_prompt"]["G1"] == a["answer_in_prompt"]["PL"]
    assert a["ps_facts_about_the_question_topic"] == a["ps_facts"] > 0


def test_a_symmetric_partner_is_never_used_as_a_substitute_object():
    """If (X, hasNeighbor, S) is in the graph, (S, hasNeighbor, X) is almost certainly true: X must not be proposed as a substitute for a candidate about S."""
    from nsrag.controls import build_truth_index, make_swapped_placebo
    G = [("X", "hasNeighbor", "S")] + [(f"A{i}", "hasNeighbor", f"B{i}") for i in range(40)]
    objs, true = build_truth_index(G)
    assert "X" in true[("S", "hasNeighbor")]                                                    # the symmetric partner is excluded
    R = {"q": {"relation": "hasNeighbor", "topic": "S", "answer": "Z", "declared": [], "inferred": [(("S", "hasNeighbor", "Y"), "INFERRED(conf=0.50)")]}}
    for seed in range(60):
        P, _ = make_swapped_placebo(R, objs, true, seed=seed)
        assert P["q"][0][0][2] != "X"


def test_the_swapped_placebo_preserves_which_candidates_agree_on_an_object():
    """In the real context two candidates often share ONE object (60 % / 67 % / 37 % of the multi-candidate questions): a consensus cue.  PS must keep that pattern, and keep distinct objects distinct."""
    from nsrag.controls import make_swapped_placebo
    objs = {"isCitizenOf": [f"C{i}" for i in range(40)], "livesIn": [f"C{i}" for i in range(40)], "knows": [f"K{i}" for i in range(40)]}
    R = {"q": {"relation": "gender", "topic": "T", "answer": "A", "declared": [], "inferred": [(("T", "isCitizenOf", "C1"), "INFERRED(conf=0.54)"), (("T", "livesIn", "C1"), "INFERRED(conf=0.44)"), (("T", "knows", "K9"), "INFERRED(conf=0.30)")]}}
    for seed in range(40):
        P, rows = make_swapped_placebo(R, objs, {}, seed=seed); pl = P["q"]
        assert pl[0][0][2] == pl[1][0][2] != "C1"                    # the two candidates that agreed still agree
        assert pl[2][0][2] != pl[0][0][2] and pl[2][0][2] != "K9"    # a different real object stays different
        assert rows[0]["pattern_preserved"] is True
