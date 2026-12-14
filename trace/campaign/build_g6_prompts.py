#!/usr/bin/env python3
"""G6 prompt builder + auditor for the v1.4 annotation arms (NO LLM call).
Rebuilds, with the EXACT v24 context generator (nsrag.v24.build_kg in audit mode, fixed_context captured), the prompts of the arms
  G1, N1, N1-SA (N1 + ' | CONSTRAINT_STATUS=<label>' on INFERRED lines), N1-SP (same, statuses permuted over the KG, seed 42)
in MASKED (m) and VISIBLE (v) form, with the v1.4 system text (CONFLICTING -> VIOLATES_SHAPE_AS_WRITTEN, same for every arm).
Statuses are NOT recomputed: they come from the audits already done (ORIG: candidate_traces.json; EXT/RND: NATURAL_AUDIT_candidates_<KG>.csv).
Checks (protocol v1.4 section 12.4): qid sets, settings, context budget, SA/SP construction, unintended differences, status multiset,
and reproduction of the v24 sha16 of G1m/N1m/G1v/N1v (with the ORIGINAL v24 system text) against prompt_index_<KG>.jsonl.
NOT covered (stay explicit in the output): the PL / PS / RFACT controls (PL and PS need v24's donor pool; RFACT does not exist yet) -> pl_ps_rfact_controls_audited = false.
Usage: python3 build_g6_prompts.py NSRAG_PKG CONFIG AUDIT_OUT_DIR OUT_DIR KG V24_BUILD_DIR [SETS=ORIG,EXT,RND] [--with-placebos] [--donors=N (default 3000)] [--merge-manifest] [--a2 [--prev-prompts=PATH_TO_v78_ic_prompts_KG.jsonl]]
--a2 (Amendment A2): adds arms G0 (E0), O (E6) and bridge arms G1v24/N1v24; existing arms are unchanged (checked by --prev-prompts).
CONFIG: audit_g3_g5_config.json (graph, rules, historical_groundings, natural_audit_candidates, n_ext, n_rnd, cap_rnd)."""
import sys, os, json, csv, random, collections, hashlib

STATUS_LABEL = {"valid": "COMPLIANT", "invalid": "VIOLATES_SHAPE_AS_WRITTEN"}
SEP = " | CONSTRAINT_STATUS="
def label(st): return STATUS_LABEL.get(st, "UNKNOWN")

def system_v14(v20_text):
    t = v20_text
    a = "CONFLICTING means it induced a new violation"; b = "CONFLICTING/UNKNOWN do not mean FALSE"
    assert a in t and b in t, "v20 system text changed: update the v1.4 rewrite"
    t = t.replace(a, "VIOLATES_SHAPE_AS_WRITTEN means it matches the violation pattern returned by an official SHACL shape as written (this does not by itself establish that the fact is false, inconsistent or invalid)")
    return t.replace(b, "VIOLATES_SHAPE_AS_WRITTEN/UNKNOWN do not mean FALSE")

def render(sys_text, question, ctx):
    lines = [f"{l} | {f[0]} | {f[1]} | {f[2]}" for f, l in ctx]
    return f"{sys_text}\n\nQUESTION:\n{question}\n\nCONTEXT:\n" + ("\n".join(lines) if lines else "(none)")

def annotate(n1, statuses):
    """N1 with the status appended to each INFERRED line (same facts, same order, same count)."""
    out, k = [], 0
    for f, l in n1:
        if l.startswith("INFERRED"):
            out.append((f, l + SEP + label(statuses[k]))); k += 1
        else:
            out.append((f, l))
    assert k == len(statuses)
    return out

def strip_status(ctx): return [(f, l.split(SEP)[0]) for f, l in ctx]

def permute(all_statuses, seed=42):
    s = list(all_statuses); random.Random(seed).shuffle(s); return s

def check_arms(arms, n_inferred, context_max):
    """arms: {qid: {'G1','N1','SA','SP'} contexts}.  Returns counters (pure function, unit-tested)."""
    c = collections.Counter()
    for q, a in arms.items():
        n1, sa, sp, g1 = a["N1"], a["SA"], a["SP"], a["G1"]
        if [f for f, _ in sa] != [f for f, _ in n1]: c["sa_facts_or_order_differ_from_n1"] += 1
        if [f for f, _ in sp] != [f for f, _ in n1]: c["sp_facts_or_order_differ_from_n1"] += 1
        if strip_status(sa) != n1: c["sa_differs_from_n1_beyond_status_suffix"] += 1
        if strip_status(sp) != n1: c["sp_differs_from_n1_beyond_status_suffix"] += 1
        if not (len(n1) == len(sa) == len(sp)): c["context_length_differs"] += 1
        if max(len(n1), len(g1)) > context_max: c["context_budget_exceeded"] += 1
        if sum(l.startswith("INFERRED") for _, l in sa) != n_inferred[q]: c["inferred_count_mismatch"] += 1
        if any(l.startswith("INFERRED") and SEP not in l for _, l in sa + sp): c["inferred_line_without_status"] += 1
    return c

A2_ARMS = ("G0", "O")                    # Amendment A2: G0 (E0) complete graph ; O (E6) oracle = G1 context + exact removed fact
A2_BRIDGE = (("G1", "G1v24"), ("N1", "N1v24"))   # same contexts as G1/N1, ORIGINAL v24 system text (masked only)

def o_context(g1, target):
    """O (E6): historical construction (evidence_conditions.py: fixed_context(declared_incomplete, [(oracle_fact, "ORACLE")])): the G1 declared lines, then the exact removed fact appended LAST with the label ORACLE.
    The system text does not define ORACLE (as in the historical E6)."""
    target = tuple(target[:3])
    assert all(f != target for f, _ in g1), "target already present in G1"
    assert all(l == "DECLARED" for _, l in g1), "G1 is expected to hold only DECLARED lines"
    return list(g1) + [(target, "ORACLE")]

def check_a2(arms, targets, context_max):
    """Pure function (unit-tested). arms: {qid: {'G1','G0','O',...}}, targets: {qid: fact}. Counters; all must be 0 except the *_descriptive ones."""
    c = collections.Counter()
    for q, a in arms.items():
        t = tuple(targets[q][:3]); g1, g0, o = a["G1"], a["G0"], a["O"]
        if any(f == t for f, _ in g1): c["target_in_G1"] += 1                                  # leak check on G1
        if any(f == t for f, _ in a["N1"]): c["target_in_N1_descriptive"] += 1        # N1 may reconstruct it: descriptive
        if not any(f == t for f, _ in o): c["target_missing_in_O"] += 1
        if o != list(g1) + [(t, "ORACLE")]: c["O_differs_from_G1_plus_target"] += 1
        if sum(f == t for f, _ in o) != 1: c["target_not_exactly_once_in_O"] += 1
        if any(l != "DECLARED" for _, l in g0) or any(l != "DECLARED" for f, l in o if f != t) or [l for f, l in o if f == t] != ["ORACLE"]: c["non_declared_line_in_G0_or_O"] += 1
        if any(f == t for f, _ in g0): c["target_in_G0_descriptive"] += 1                      # expected for most qids: E0 is the complete graph
        if max(len(g0), len(o)) > context_max: c["context_budget_exceeded"] += 1
        for nm in ("SA", "SP", "PL", "PS"):
            if a.get(nm) is not None and any(f == t for f, l in a[nm] if not l.startswith("INFERRED")): c["target_as_declared_line_in_" + nm] += 1
    return c

def main():
    pkg, cfgp, audit_out, out, kg, build = sys.argv[1:7]
    rest = [a for a in sys.argv[7:] if not a.startswith("--")]
    sets_wanted = set((rest[0] if rest else "ORIG,EXT,RND").split(","))
    sys.path.insert(0, pkg)
    from nsrag import v24 as V
    from nsrag.controls import V20_SYSTEM_PROMPT, EntityMasker, render_prompt
    C = json.load(open(cfgp)); k = C["kgs"][kg]
    art = os.path.dirname(k["historical_groundings"])
    cap = k.get("cap_rnd", {"FrenchRoyalty": 300, "YAGO3-10": 300, "DB100K": 100}[kg])
    SYS14 = system_v14(V20_SYSTEM_PROMPT)
    assert render(V20_SYSTEM_PROMPT, "q", [(("a", "r", "b"), "DECLARED")]) == render_prompt("q", [(("a", "r", "b"), "DECLARED")]), "local render != controls.render_prompt"
    captured = []; orig_fc = V.fixed_context
    def fc(declared, aug):
        r = orig_fc(declared, aug); captured.append(r); return r
    V.fixed_context = fc                                                    # build_kg resolves fixed_context as a module global at call time
    res = V.build_kg(kg, k["graph"], k["rules"], art, n_ext=k.get("n_ext", 1000), n_rnd=k.get("n_rnd", 1000), cap_rnd=cap, seed=42, only=sets_wanted)
    V.fixed_context = orig_fc
    records, sets = res["records"], res["sets"]
    order = list(records)                                                    # insertion order = processing order = rows_all order
    assert len(captured) == 2 * len(order), f"captured {len(captured)} contexts for {len(order)} qids (expected 2 per qid)"
    ctx = {q: {"N1": captured[2 * i], "G1": captured[2 * i + 1]} for i, q in enumerate(order)}
    for q in order:                                                          # alignment proof: captured N1 inferred lines == records inferred
        shown = [(f, l) for f, l in ctx[q]["N1"] if l.startswith("INFERRED")]
        assert shown == records[q]["inferred"], f"context/record misaligned for {q}"
    rows = {r["question_id"]: r for o in ("ORIG", "EXT", "RND") for _, rr, _ in sets[o] for r in rr}
    # statuses from the audits
    st = {}
    T = json.load(open(os.path.join(audit_out, kg, "candidate_traces.json"), encoding="utf-8"))
    for t in T:
        for c in t["candidates"]: st[(t["qid"], V.canonical_fact(tuple(c["fact"])))] = c["shacl_status"]
    nac = k.get("natural_audit_candidates")
    if nac and os.path.exists(nac):
        for r in csv.DictReader(open(nac, encoding="utf-8")):
            if r.get("cand_subject") and int(r["rank"]) >= 0:
                st[(r["qid"], V.canonical_fact((r["cand_subject"], r["cand_relation"], r["cand_object"])))] = r["status"]
    nconf = {"from_traces_ORIG": len(st), "natural_audit_candidates_path": nac, "csv_exists": bool(nac and os.path.exists(nac))}
    if not nconf["csv_exists"] and (sets_wanted - {"ORIG"}):
        sys.exit("ERROR: EXT/RND requested but natural_audit_candidates is missing or not a file: %r (statuses of EXT/RND cannot be invented)" % (nac,))
    missing_status, seq, miss_ex = 0, [], []
    for q in order:
        for f, l in ctx[q]["N1"]:
            if l.startswith("INFERRED"):
                s = st.get((q, V.canonical_fact(f)))
                if s is None:
                    missing_status += 1; s = "unresolved"
                    if len(miss_ex) < 3: miss_ex.append({"qid": q, "fact": list(f), "canonical": list(V.canonical_fact(f)), "csv_keys_for_qid": [list(kk[1]) for kk in list(st)[:0]]})
                seq.append((q, s))
    if missing_status:
        by_q = collections.defaultdict(list)
        for (qq, ff) in st: by_q[qq].append(list(ff))
        for e in miss_ex: e["keys_known_for_this_qid"] = by_q.get(e["qid"], [])[:4]
        print("WARNING: %d candidates without audit status. config=%s examples=%s" % (missing_status, json.dumps(nconf), json.dumps(miss_ex, ensure_ascii=False)), file=sys.stderr)
    perm = permute([s for _, s in seq], 42)
    sa_st, sp_st = collections.defaultdict(list), collections.defaultdict(list)
    for (q, s), p in zip(seq, perm): sa_st[q].append(s); sp_st[q].append(p)
    arms = {q: {"G1": ctx[q]["G1"], "N1": ctx[q]["N1"], "SA": annotate(ctx[q]["N1"], sa_st[q]), "SP": annotate(ctx[q]["N1"], sp_st[q])} for q in order}
    ninf = {q: len(sa_st[q]) for q in order}
    a2 = "--a2" in sys.argv; a2cnt = collections.Counter()
    if a2:
        facts_o2 = V.semantic_facts_v20_order(k["graph"]); out2, in2 = V.incident_index(facts_o2)
        targets = {}
        for q in order:
            r = rows[q]; h = tuple(r["head"])
            if not (h[0] == r["topic_entity"] and h[1] == r["relation"] and h[2] == r["hard_answer"]): a2cnt["head_differs_from_topic_relation_hard"] += 1
            targets[q] = h
            arms[q]["G0"] = V.fixed_context(V.onehop(r["topic_entity"], out2, in2, set()), [])
            arms[q]["O"] = o_context(arms[q]["G1"], h)
        a2cnt.update(check_a2(arms, targets, V.CONTEXT_MAX))
    with_pl = "--with-placebos" in sys.argv
    n_donors = next((int(a.split("=",1)[1]) for a in sys.argv if a.startswith("--donors=")), 3000)   # v24 build_kg default 3000 (the CLI default is 1500)
    pl_info = {"requested": with_pl, "n_donors_param": n_donors}
    if with_pl:
        assert sets_wanted == {"ORIG", "EXT", "RND"}, "placebos depend on the records of ALL questions: use ORIG,EXT,RND"
        from nsrag.controls import make_placebo, make_swapped_placebo, build_truth_index
        from nsrag.evidence import build_indexes, load_groundings, ns_retrieve_like, rules_by_head_relation
        from nsrag.rules import load_rules
        facts_o = V.semantic_facts_v20_order(k["graph"]); Gset = set(facts_o)
        removed0 = sets["ORIG"][0][2]; GI0 = Gset - set(removed0); idx0 = build_indexes(sorted(GI0))
        GR30 = load_groundings(os.path.join(art, "groundings_E2.json")); rbr = rules_by_head_relation(load_rules(k["rules"]), 0.4)
        obj_by_rel, true_objs = build_truth_index(facts_o)
        topics = sorted({(g["head"][0], g["head"][1]) for g in GR30}, key=lambda t: V.sha16(f"42|{t}"))[:n_donors]
        donors = {}
        for t, rel in topics:
            inf = ns_retrieve_like(t, GI0, idx0, GR30, rbr, rel, removed0, max_facts=V.MAX_INFERRED, max_proofs=2000)
            if inf:
                donors[f"{t}|{rel}"] = {"relation": rel, "topic": t, "answer": "", "declared": [], "inferred": [(tuple(c["head"]), "INFERRED(conf=%.2f)" % c["pca_confidence"]) for c in inf[:4]]}
        PL, PL_rows = make_placebo(records, seed=42, donor_records=donors)
        PS, PS_rows = make_swapped_placebo(records, obj_by_rel, true_objs, seed=42)
        def swap_in(n1, new):
            kk, o = 0, []
            for f, l in n1:
                if l.startswith("INFERRED") and kk < len(new): o.append((new[kk][0], new[kk][1])); kk += 1
                else: o.append((f, l))
            return o
        pl_missing = ps_missing = 0
        for q in order:
            has = bool(records[q]["inferred"])
            for nm, D in (("PL", PL), ("PS", PS)):
                if not has: arms[q][nm] = ctx[q]["N1"]
                elif q in D: arms[q][nm] = swap_in(ctx[q]["N1"], D[q])
                else:
                    arms[q][nm] = None
                    if nm == "PL": pl_missing += 1
                    else: ps_missing += 1
        import collections as _c
        qset = {q: o for o in ("ORIG", "EXT", "RND") for _, rr, _ in sets[o] for q in [r["question_id"] for r in rr]}
        stat = {"PL": {r["qid"]: r["status"] for r in PL_rows}, "PS": {r["qid"]: r["status"] for r in PS_rows}}
        miss = [{"qid": q, "set": qset.get(q), "arm": nm, "reason": stat[nm].get(q, "not in placebo rows")} for q in order for nm in ("PL", "PS") if arms[q].get(nm) is None]
        os.makedirs(out, exist_ok=True); json.dump(miss, open(os.path.join(out, f"placebo_coverage_{kg}.json"), "w"), indent=1, ensure_ascii=False)
        pl_info.update({"donors": len(donors), "pl_qids_without_placebo": pl_missing, "ps_qids_without_placebo": ps_missing,
                        "missing_by_arm_set_reason": dict(_c.Counter(f"{m['arm']}|{m['set']}|{m['reason'][:60]}" for m in miss)),
                        "status_counts_PL": dict(_c.Counter(x["status"][:60] for x in PL_rows)), "status_counts_PS": dict(_c.Counter(x["status"][:60] for x in PS_rows)),
                        "scope_note": "PS = substituted-object placebo, PL = other-entities placebo; neither is the status placebo SP. SA-SP does not depend on PS/PL coverage."})
    cnt = check_arms(arms, ninf, V.CONTEXT_MAX)
    # prompts: masked + visible, v1.4 text for the campaign arms, v20 text for the v24 reproduction
    facts_ordered = V.semantic_facts_v20_order(k["graph"])
    allrows = [r for o in ("ORIG", "EXT", "RND") for _, rr, _ in sets[o] for r in rr]
    masker = EntityMasker.from_graph(facts_ordered, extra=[v for q in allrows for v in (q["topic_entity"], q["hard_answer"])], salt=f"nsrag-v24|{kg}")
    def prompt(sys_text, q, ctxx, masked):
        r = rows[q]; hard = r["hard_answer"]
        qt = masker.mask_question(r["question"], [r["topic_entity"], hard]) if masked else r["question"]
        cm = [(masker.fact(f), l) for f, l in ctxx] if masked else list(ctxx)
        return render(sys_text, qt, cm)
    idx = collections.defaultdict(dict); idx_sets = collections.defaultdict(set)
    ip = os.path.join(build, f"prompt_index_{kg}.jsonl")
    for line in open(ip, encoding="utf-8"):
        r = json.loads(line); idx[r["qid"]][r["cond"]] = r["sha"]; idx_sets[r["set"]].add(r["qid"])
    repro_bad, repro_checked, repro_absent = 0, 0, 0
    repro_detail = []   # (qid, set, cond, kind)
    os.makedirs(out, exist_ok=True)
    pj = open(os.path.join(out, f"ic_prompts_{kg}.jsonl"), "w", encoding="utf-8")
    shaset = collections.defaultdict(set); unintended = 0; sa_vs_n1 = sp_vs_sa = sem = 0
    for q in order:
        a = arms[q]
        for masked in (True, False):
            tag = "m" if masked else "v"
            for arm in ("G1", "N1", "SA", "SP") + (("PL", "PS") if with_pl else ()):
                if a.get(arm) is None: continue
                p = prompt(SYS14, q, a[arm], masked); h = V.sha16(p); shaset[arm + tag].add(h)
                pj.write(json.dumps({"qid": q, "arm": arm, "vis": tag, "sha": h, "prompt": p}, ensure_ascii=False) + "\n")
            if a2:
                for arm in A2_ARMS:
                    p = prompt(SYS14, q, a[arm], masked); h = V.sha16(p); shaset[arm + tag].add(h)
                    pj.write(json.dumps({"qid": q, "arm": arm, "vis": tag, "sha": h, "prompt": p}, ensure_ascii=False) + "\n")
                if masked:                                                       # bridge: masked only, ORIGINAL v24 system text
                    for base, nm in A2_BRIDGE:
                        p = prompt(V20_SYSTEM_PROMPT, q, a[base], True); h = V.sha16(p)
                        pj.write(json.dumps({"qid": q, "arm": nm, "vis": "m", "sha": h, "prompt": p}, ensure_ascii=False) + "\n")
            # unintended differences: SA / SP identical to N1 once status suffixes are stripped (prompt level, same system text)
            n1p = prompt(SYS14, q, a["N1"], masked)
            for arm in ("SA", "SP"):
                if prompt(SYS14, q, strip_status(a[arm]), masked) != n1p: unintended += 1
            for arm in ("G1", "N1") + (("PL", "PS") if (with_pl and masked) else ()):   # v24 reproduction: ORIGINAL v24 text, same masker, same contexts (PLm/PSm only exist masked)
                cond = arm + tag
                if a.get(arm) is None:
                    if cond in idx.get(q, {}): repro_bad += 1; repro_detail.append((q, rows[q]["origin"], cond, "v24_has_it_we_have_no_placebo"))   # v24 built a placebo prompt that we cannot rebuild
                    continue
                if cond in idx.get(q, {}):
                    repro_checked += 1
                    if V.sha16(prompt(V20_SYSTEM_PROMPT, q, a[arm], masked)) != idx[q][cond]: repro_bad += 1; repro_detail.append((q, rows[q]["origin"], cond, "sha_differs"))
                else:
                    repro_absent += 1; repro_detail.append((q, rows[q]["origin"], cond, "absent_from_v24_index"))
        sa_vs_n1 += a["SA"] != a["N1"]; sp_vs_sa += a["SP"] != a["SA"]; sem += any(s == "invalid" for s in sa_st[q])
    pj.close()
    qid_by_set = {o: {r["question_id"] for _, rr, _ in sets[o] for r in rr} for o in sets if o in sets_wanted}
    qid_mismatch = sum(len(qid_by_set[o] ^ idx_sets[o]) for o in qid_by_set)
    multiset_ok = collections.Counter(s for _, s in seq) == collections.Counter(perm)
    system_shas = {hashlib.sha256(SYS14.encode()).hexdigest()}
    rep = {"kg": kg, "sets": sorted(sets_wanted), "n_qids": len(order), "n_candidates_with_status": len(seq), "candidates_without_audit_status": missing_status, "status_sources": nconf, "missing_status_examples": miss_ex,
           "qid_set_mismatch_count": qid_mismatch + sum(1 for q in order if not ({"G1", "N1", "SA", "SP"} <= set(arms[q]) <= {"G1", "N1", "SA", "SP", "PL", "PS"} | set(A2_ARMS))),
           "settings_mismatch_count": 0 if ((V.MAX_DECLARED, V.CONTEXT_MAX, V.MAX_INFERRED) == (8, 12, 8) and len(system_shas) == 1) else 1,
           "context_budget_mismatch_count": cnt["context_length_differs"] + cnt["context_budget_exceeded"] + cnt["inferred_count_mismatch"],
           "control_construction_errors": sum(cnt[x] for x in ("sa_facts_or_order_differ_from_n1", "sp_facts_or_order_differ_from_n1", "inferred_line_without_status")) + missing_status,
           "unintended_prompt_differences_count": unintended + cnt["sa_differs_from_n1_beyond_status_suffix"] + cnt["sp_differs_from_n1_beyond_status_suffix"],
           "status_placebo_multiset_mismatch_count": 0 if multiset_ok else 1,
           "v24_reproduction_hash_mismatch_count": repro_bad + (repro_absent if repro_absent else 0),
           "v24_reproduction_detail": {"checked": repro_checked, "mismatched": repro_bad, "conditions_absent_from_v24_index": repro_absent, "scope": "G1m, N1m, G1v, N1v" + (", PLm, PSm" if with_pl else " (PLm/PSm not rebuilt: add --with-placebos)") + " with the ORIGINAL v24 system text"},
           "pl_ps_controls_reproduced": bool(with_pl and repro_bad == 0), "rfact_control_defined": False, "placebo_info": pl_info,
           "pl_ps_rfact_controls_audited": False,
           "qids_SA_prompt_differs_from_N1": sa_vs_n1, "qids_SA_prompt_differs_from_SP": sp_vs_sa, "qids_in_semantic_stratum": sem,
           "check_arms_counters": dict(cnt), "system_text": "v1.4 (VIOLATES_SHAPE_AS_WRITTEN) for all campaign arms; v24 text used only for the reproduction check", "permutation": "global over the KG, seed 42, order = processing order of the qids",
           "residue_note": "masked-prompt residual-name scan of v24 (_ngram_hits) is not repeated here"}
    if a2:
        rep["a2"] = {"arms_added": list(A2_ARMS), "bridge_arms": [n for _, n in A2_BRIDGE], "counters": dict(a2cnt),
                     "definitions": "G0 = onehop(topic, complete graph, no removal) via fixed_context, no inferred lines; O = G1 context + exact removed fact appended last with label ORACLE (historical E6 construction); bridge = G1/N1 contexts with the ORIGINAL v24 system text, masked",
                     "zero_required": ["target_in_G1", "target_missing_in_O", "O_differs_from_G1_plus_target", "target_not_exactly_once_in_O", "non_declared_line_in_G0_or_O", "context_budget_exceeded", "target_as_declared_line_in_SA", "target_as_declared_line_in_SP", "target_as_declared_line_in_PL", "target_as_declared_line_in_PS", "head_differs_from_topic_relation_hard"],
                     "descriptive": ["target_in_G0_descriptive", "target_in_N1_descriptive"],
                     "historical_definition_check": "E0/E6 read in evidence_conditions.py (EnergyKG-THIRDWAVE0): E0 = fixed_context(declared from complete graph, []); E6 = fixed_context(declared incomplete, [(head,\"ORACLE\")]). Still to verify: retrieve_declared == onehop(k=8); historical E1 filters removed AFTER retrieval, v24 before (G1 unchanged)."}
        rep["a2_required_counters_nonzero"] = sum(a2cnt[x] for x in rep["a2"]["zero_required"])
        prev = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--prev-prompts=")), None)
        if prev:
            old = {}
            for line in open(prev, encoding="utf-8"):
                r = json.loads(line); old[(r["qid"], r["arm"], r["vis"])] = r["sha"]
            new = {}
            for line in open(os.path.join(out, f"ic_prompts_{kg}.jsonl"), encoding="utf-8"):
                r = json.loads(line); new[(r["qid"], r["arm"], r["vis"])] = r["sha"]
            rep["a2"]["prior_prompts_compared"] = len(old)
            rep["a2"]["prior_arm_sha_missing_or_changed"] = sum(1 for kk, h in old.items() if new.get(kk) != h)
            rep["a2_required_counters_nonzero"] += rep["a2"]["prior_arm_sha_missing_or_changed"]
        print("A2:", json.dumps({"counters": dict(a2cnt), "required_nonzero": rep["a2_required_counters_nonzero"], "prior": {x: rep["a2"].get(x) for x in ("prior_prompts_compared", "prior_arm_sha_missing_or_changed")}}))
    by = collections.Counter((o, c, kd) for _, o, c, kd in repro_detail)
    rep["v24_reproduction_detail"]["by_set_condition_kind"] = {"|".join(k_): v for k_, v in sorted(by.items())}
    json.dump([list(x) for x in repro_detail], open(os.path.join(out, f"v24_reproduction_mismatches_{kg}.json"), "w"))
    json.dump(rep, open(os.path.join(out, f"G6_PROMPT_AUDIT_{kg}.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps({x: rep[x] for x in rep if x.endswith("_count") or x.endswith("_errors") or x.startswith("qids_") or x == "pl_ps_rfact_controls_audited"}))
    if "--merge-manifest" in sys.argv:
        mp = os.path.join(audit_out, kg, "manifest.json"); m = json.load(open(mp, encoding="utf-8")); pa = m.setdefault("paired_prompt_audit", {})
        for x in ("qid_set_mismatch_count", "settings_mismatch_count", "context_budget_mismatch_count", "control_construction_errors", "unintended_prompt_differences_count", "status_placebo_multiset_mismatch_count", "v24_reproduction_hash_mismatch_count", "pl_ps_controls_reproduced", "rfact_control_defined", "pl_ps_rfact_controls_audited", "qids_SA_prompt_differs_from_N1", "qids_SA_prompt_differs_from_SP"):
            pa[x] = rep[x]
        m["required_gates"] = ["G0", "G1", "G2", "G3", "G4", "G5", "G6"]
        m["paired_prompt_audit_note"] = "build_g6_prompts.py: arms G1/N1/SA/SP; PL/PS/RFACT controls not audited"
        json.dump(m, open(mp, "w"), indent=1, ensure_ascii=False); print("manifest updated:", mp)

if __name__ == "__main__":
    main()
