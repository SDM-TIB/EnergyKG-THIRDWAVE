#!/usr/bin/env python3
"""G0-G2 provenance audit (READ-ONLY, no LLM, no network).  Answers, per KG and from the files themselves:
  (1) which graph file is the COMPLETE graph (do all test heads belong to it?) and what G_I = complete minus test heads looks like;
  (2) which rule file the earlier groundings came from (rule_id/rule_text of groundings_E2.json against each candidate rule CSV);
  (3) on which graph the earlier groundings were computed (do their body facts include removed heads?);
  (4) whether copies of the same artifact in several directories are byte-identical;
  (5) PARTIAL consistency checks of test_questions.json (unique ids/heads, topic = head subject, hard_answer in head and in gold answers); not a full validation of every field.
It declares no gate PASS: it produces evidence for G0-G2 and states what is NOT established.

Usage (python3 -I, from a directory without Python files; the package and the config are arguments):
  python3 -I provenance_audit.py NSRAG_PACKAGE_DIR CONFIG.json OUT.json [E8_DIR]
  E8_DIR (optional): directory holding E8_PCA_valid_invalid_<KG>.csv, the rule files used as H; added as rule label 'E8' for each KG.
CONFIG.json: {"tau":0.4, "kgs":{"DB100K":{"graph":P,"questions":P,"groundings":P,"rules":{"label":P,...},"copies":{"graph":[P..],"questions":[..],"groundings":[..],"rules:label":[..]}}, ...}}
"""
import sys, json, hashlib, collections
pkg, cfg_path, out = sys.argv[1:4]; e8_dir = sys.argv[4] if len(sys.argv) > 4 else None
sys.path.insert(0, pkg)
from nsrag.evidence import canonical_fact, semantic_facts_v20_order, rules_flat, load_groundings
from nsrag.rules import load_rules
from nsrag import m3
cfg = json.load(open(cfg_path))
if e8_dir:
    import os
    for _kg, _c in cfg["kgs"].items():
        _p = os.path.join(e8_dir, f"E8_PCA_valid_invalid_{_kg}.csv")
        if not os.path.exists(_p): sys.exit(f"E8 file not found: {_p}")
        _c["rules"]["E8"] = _p
TAU = cfg.get("tau", 0.4)
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def copies(paths, ref):
    r = []
    for p in paths:
        try: r.append({"path": p, "sha256": sha(p), "identical_to_reference": sha(p) == ref})
        except OSError as e: r.append({"path": p, "error": str(e)})
    return r
import csv, os, tempfile
import pandas as pd
def lenient_csv(p):
    """Rewrite a rule CSV with other column names into the E8-like layout (Body, Head, PCA only) so that m3.compare can read it; None if body/head columns cannot be found."""
    df = pd.read_csv(p); low = {c.lower().replace(" ", "_"): c for c in df.columns}
    b, h = low.get("body"), low.get("head")
    pc = next((low[k] for k in low if k in ("pca_confidence",)), None)
    if not (b and h and pc): return None
    out = pd.DataFrame({"Body": df[b], "Head": df[h]})
    for col, k in (("Head Coverage", "head_coverage"), ("Std_Confidence", "std_confidence")): out[col] = pd.to_numeric(df[low[k]], errors="coerce").fillna(0) if k in low else 0.0
    out["PCA_Confidence"] = pd.to_numeric(df[pc], errors="coerce")
    for col in ("Positive Examples", "Body size", "PCA Body size"): out[col] = 0
    fv = low.get("functional_variable") or low.get("functional_var"); out["Functional_variable"] = df[fv] if fv else "?a"
    out["PCA_valid"] = ""; out["PCA_invalid"] = ""
    fd, tmp = tempfile.mkstemp(suffix=".csv"); os.close(fd); out.to_csv(tmp, index=False); return tmp
report = {"purpose": "provenance evidence for G0-G2; NOT a gate PASS", "tau": TAU, "kgs": {}}
for kg, c in cfg["kgs"].items():
    R = report["kgs"][kg] = {"not_established": []}
    # ---- (1) graph role, (5) questions
    facts = semantic_facts_v20_order(c["graph"]); G = set(facts)
    Q = json.load(open(c["questions"], encoding="utf-8"))
    heads = [canonical_fact(q["head"]) for q in Q]; removed = set(heads)
    ids = [q["question_id"] for q in Q]; fids = [q.get("fact_id") for q in Q]
    R["graph"] = {"path": c["graph"], "sha256": sha(c["graph"]), "semantic_facts": len(G), "copies": copies(c.get("copies", {}).get("graph", []), sha(c["graph"])),
                  "test_heads": len(removed), "test_heads_in_graph": len(removed & G), "role": None}
    R["graph"]["role"] = "COMPLETE graph (contains every test head); G_I = this graph minus the test heads" if removed <= G else "NOT the complete graph: some test heads are absent"
    R["graph"]["G_I_facts"] = len(G - removed)
    R["questions"] = {"path": c["questions"], "sha256": sha(c["questions"]), "records": len(Q), "unique_question_ids": len(set(ids)), "unique_fact_ids": len(set(fids)), "unique_heads": len(removed),
                      "duplicated_heads": len(heads) - len(removed), "topic_in_head_subject": sum(canonical_fact(q["head"])[0] == canonical_fact((q["topic_entity"], "x", "y"))[0] for q in Q),
                      "hard_answer_in_head": sum(q["hard_answer"] in (canonical_fact(q["head"])[0], canonical_fact(q["head"])[2]) for q in Q),
                      "hard_answer_in_gold": sum(q["hard_answer"] in map(str, q.get("gold_answers", [])) or any(canonical_fact((q["hard_answer"], "x", "y"))[0] == canonical_fact((g, "x", "y"))[0] for g in q.get("gold_answers", [])) for q in Q),
                      "by_question_source": dict(collections.Counter(q.get("question_source") for q in Q)), "by_id_prefix": dict(collections.Counter("_".join(i.split("_")[:-1]) for i in ids)),
                      "copies": copies(c.get("copies", {}).get("questions", []), sha(c["questions"]))}
    GI = G - removed
    # ---- (2),(3) groundings
    GR = load_groundings(c["groundings"])
    body_removed = sum(any(canonical_fact(b) in removed for b in g["body"]) for g in GR)
    body_not_in_gi = sum(any(canonical_fact(b) not in GI for b in g["body"]) for g in GR)
    body_not_in_g = sum(any(canonical_fact(b) not in G for b in g["body"]) for g in GR)
    head_in_removed = sum(canonical_fact(g["head"]) in removed for g in GR); head_in_gi = sum(canonical_fact(g["head"]) in GI for g in GR)
    R["groundings"] = {"path": c["groundings"], "sha256": sha(c["groundings"]), "rows": len(GR), "copies": copies(c.get("copies", {}).get("groundings", []), sha(c["groundings"])),
                       "rows_with_body_fact_in_graph_G": len(GR) - body_not_in_g, "rows_whose_body_uses_a_removed_test_head": body_removed, "rows_with_body_fact_not_in_G_I": body_not_in_gi,
                       "rows_with_head_equal_to_a_test_head": head_in_removed, "rows_with_head_already_in_G_I": head_in_gi,
                       "graph_used_for_groundings": None}
    # A head equal to a test head is EXPECTED under either graph (a rule derives the hidden fact from bodies in G_I): it is not evidence of leakage nor of the complete graph.
    # Only a BODY that uses a removed head would show that the complete graph was used.  The decisive test is the recomputation below.
    R["groundings"]["graph_used_for_groundings"] = ("COMPLETE graph: some bodies use a removed test head" if body_removed else
                                                     "no body uses a removed test head (compatible with G_I and with the complete graph); see recomputation_vs_file for the decisive test")
    if body_not_in_g: R["not_established"].append(f"{body_not_in_g} grounding rows have a body fact absent from the graph file: the groundings were not computed on this file")
    # ---- rule files
    gids = {g["rule_id"]: g["rule_text"] for g in GR}; R["rules"] = {}; lenient = {}
    _txt = collections.defaultdict(set)
    for g in GR: _txt[g["rule_id"]].add(g["rule_text"])
    R["groundings"]["rule_ids_in_file"] = len(_txt); R["groundings"]["rule_ids_with_several_texts"] = sum(len(v) > 1 for v in _txt.values())
    for lab, p in c["rules"].items():
        info = {}
        try:
            rules = load_rules(p, nan_policy="pca", info=info); rf = rules_flat(rules, TAU)
            text = {r["rule_id"]: r["text"] for r in rules_flat(rules, 0.0)}
            same = sum(text.get(i) == t for i, t in gids.items()); missing = sum(i not in text for i in gids)
            R["rules"][lab] = {"path": p, "sha256": sha(p), "copies": copies(c.get("copies", {}).get("rules:" + lab, []), sha(p)), "rules": len(rules), f"rules_pca_ge_{TAU}": len(rf), "footer_rows_dropped": info.get("footer_rows_dropped"),
                               "grounding_rule_ids": len(gids), "grounding_rule_text_equal_at_same_id": same, "grounding_rule_ids_absent_from_file": missing,
                               "groundings_match_this_file": bool(gids) and same == len(gids)}
        except Exception as e:
            try: cols = list(pd.read_csv(p, nrows=0).columns)
            except Exception: cols = None
            R["rules"][lab] = {"path": p, "sha256": sha(p), "error": type(e).__name__ + ": " + str(e)[:200], "columns": cols}
            len_p = lenient_csv(p)
            if len_p:
                try:
                    rl = load_rules(len_p, nan_policy="pca"); R["rules"][lab].update({"lenient_load": True, "rules": len(rl), f"rules_pca_ge_{TAU}": len(rules_flat(rl, TAU))}); lenient[lab] = len_p
                except Exception as e2: R["rules"][lab]["lenient_load_error"] = str(e2)[:150]
            cols_l = [c.lower() for c in (cols or [])]
            if "rule_id" in cols_l and "text" in cols_l:
                df = pd.read_csv(p); idc, txc = df.columns[cols_l.index("rule_id")], df.columns[cols_l.index("text")]
                tm = dict(zip(df[idc].astype(str), df[txc].astype(str))); same = sum(tm.get(i) == tx for i, tx in gids.items())
                R["rules"][lab]["grounding_rule_text_equal_at_same_rule_id"] = same; R["rules"][lab]["grounding_rule_ids"] = len(gids); R["rules"][lab]["groundings_match_this_file"] = bool(gids) and same == len(gids)
    labs = [l for l, v in R["rules"].items() if "error" not in v or l in lenient]
    pth = lambda l: lenient.get(l, c["rules"][l])
    R["rule_set_comparisons"] = {f"{a}|{b}": m3.compare(pth(a), pth(b), TAU, a, b) for i, a in enumerate(labs) for b in labs[i + 1:]}
    for k in ("all_rules", f"pca_ge_{TAU}"):
        for v in R["rule_set_comparisons"].values(): v[k].pop("head_relations_only_a", None); v[k].pop("head_relations_only_b", None)
    matched = [l for l, v in R["rules"].items() if v.get("groundings_match_this_file")]
    # ---- decisive test: recompute the grounding table (cap per rule as in v20) on G and on G_I with the matching rule file and compare it with the file
    if matched and cfg.get("recompute", True):
        from nsrag.evidence import ground_rule_pool, MAX_GROUNDINGS_PER_RULE
        rf_lab = "E8" if "E8" in matched else matched[0]; rf = rules_flat(load_rules(c["rules"][rf_lab], nan_policy="pca"), TAU); cap = cfg.get("cap", MAX_GROUNDINGS_PER_RULE)
        key = lambda g: (g["rule_id"], tuple(g["head"]), tuple(tuple(b) for b in g["body"]))
        fcount = collections.Counter(key(g) for g in GR); fileset = set(fcount)
        rec = {"rule_file": rf_lab, "cap_per_rule": cap, "rows_in_file": len(GR), "distinct_in_file": len(fileset), "duplicate_rows_in_file": len(GR) - len(fileset)}
        for name, fl in (("complete_graph", facts), ("incomplete_graph_G_I", [f for f in facts if f in GI])):
            pc = collections.Counter(key(g) for g in ground_rule_pool(fl, rf, cap)); pool = set(pc)
            rec[name] = {"rows": len(pool), "common_with_file": len(pool & fileset), "only_in_file": len(fileset - pool), "only_in_recomputation": len(pool - fileset), "identical_to_file": pool == fileset, "identical_with_multiplicities": pc == fcount, "rows_incl_duplicates": sum(pc.values())}
        rec["verdict"] = ("file == recomputation on the COMPLETE graph" if rec["complete_graph"]["identical_to_file"] and not rec["incomplete_graph_G_I"]["identical_to_file"] else
                          "file == recomputation on G_I" if rec["incomplete_graph_G_I"]["identical_to_file"] and not rec["complete_graph"]["identical_to_file"] else
                          "file equals both recomputations (the cap never distinguishes the graphs)" if rec["complete_graph"]["identical_to_file"] else "file equals NEITHER recomputation exactly: see the overlaps")
        R["recomputation_vs_file"] = rec
    R["groundings"]["rule_files_matching_the_groundings"] = matched
    if not matched: R["not_established"].append("no candidate rule file reproduces the rule_id->rule_text map of the groundings")
    R["not_established"].append("whether this rule set is the CoPCA-authored H of the paper (provenance of the mining run) -- needs the CoPCA output/log, not only a snapshot")
json.dump(report, open(out, "w"), indent=1, ensure_ascii=False)
for kg, R in report["kgs"].items():
    print(kg, "|", R["graph"]["role"], "| GI facts", R["graph"]["G_I_facts"], "| groundings:", R["groundings"]["graph_used_for_groundings"][:60], "| rule files matching:", R["groundings"]["rule_files_matching_the_groundings"])
