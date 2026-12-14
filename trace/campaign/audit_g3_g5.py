#!/usr/bin/env python3
"""Deterministic audit for G3 (questions), G4 (backward chaining) and G5 (differential SHACL) -- NO LLM, read-only, declares NO gate PASS.

It computes counters FROM per-question / per-candidate traces and writes the traces, so every counter can be rebuilt from the manifest.  An unknown value is null, never 0.
Primary configuration (protocol v1.3; v1.2 rule/grounding choices unchanged): rules H (E8), groundings RECOMPUTED on G_I (= complete graph minus the test heads), proofs on G_I only, candidate generator ns_retrieve_like.
Scope: the ORIG question sets (the test questions of v20).  The EXT / RND sets of the controlled design are built by v24 and are NOT covered here (stated in the report).

Usage (python3 -I, from a directory without Python files):
  python3 -I audit_g3_g5.py NSRAG_PACKAGE_DIR CONFIG.json OUT_DIR
CONFIG.json: {"tau":0.4,"cap":30,"max_candidates":4,"max_proofs":200,"prove_budget":40,"k_min":20,"code_revision":"...",
  "kgs":{"DB100K":{"graph":P,"questions":P,"rules":P (E8),"shapes":P (ttl),"historical_groundings":P (optional)}, ...}}
OUT_DIR/<KG>/: question_manifest.json, candidate_traces.json, audit_report.json, manifest.json (check_gates.py input; fields not computed here stay null)
"""
import sys, json, hashlib, re, collections, time, os
pkg, cfg_path, out_dir = sys.argv[1:4]
sys.path.insert(0, pkg)
import rdflib
from nsrag.evidence import MAX_PROOF_DEPTH, prove_goal, build_indexes, canonical_fact, ground_rule_pool, ns_retrieve_like, rules_by_head_relation, rules_flat, semantic_facts_v20_order, load_groundings
from nsrag.rules import load_rules
from nsrag.kg import local_name
cfg = json.load(open(cfg_path)); TAU = cfg.get("tau", 0.4); CAP = cfg.get("cap", 30); MAXC = cfg.get("max_candidates", 4); MAXP = cfg.get("max_proofs", 200); BUD = cfg.get("prove_budget", 40); KMIN = cfg.get("k_min", 20); PLIM = cfg.get("proof_check_limit")   # None = examine ALL proofs kept (<= max_proofs)
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def sj(x): return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
def norm(s): return re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", str(s))).strip().lower()
def ground(a): return not any(str(x).startswith("?") for x in a)

# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
# Independent audit functions (G0, G1, G3-leakage).  They only PRODUCE evidence; check_gates.py decides.  Unknown => None (+ explanation), never 0.
# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
import unicodedata
def _fold(s): return "".join(ch for ch in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(ch))
def audit_g0_shape_provenance(kg, shapes_path, report_path):
    """Compare the shape file LOADED by this audit with the official CoPCA file, using SHAPES_VS_COPCA_REPORT.json.  Returns (record_or_None, not_computed_note)."""
    if not report_path: return None, "G0 shape_files: no shape_report configured"
    rep = json.load(open(report_path, encoding="utf-8")); g = rep.get("graphs", {}).get(kg)
    if not g: return None, "G0 shape_files: %s absent from the shape report" % kg
    loaded = sha(shapes_path)
    rec = {"graph": kg, "local_path": str(shapes_path), "sha256_local": loaded, "official_repo": rep.get("official_repo"), "official_commit": rep.get("official_commit"), "official_path": g.get("official_path"), "sha256_official": g.get("sha256_official"),
           "report_sha256_local": g.get("sha256_local"), "loaded_file_is_the_compared_file": loaded == g.get("sha256_local"), "byte_identical": g.get("byte_identical"),
           "where_and_targets_equivalent": bool(g.get("semantically_equivalent_where_and_targets")) and loaded == g.get("sha256_local"),
           "method": "per-shape SPARQL WHERE + targets compared (projection form and line endings ignored); engine equivalence in SHACL_ENGINE_EQUIVALENCE_REPORT.json",
           "limits": "equivalence of WHERE clauses and targets only; NOT a proof of identical behaviour of every SHACL engine; byte identity is %s" % g.get("byte_identical")}
    return rec, None
def audit_g1_split_integrity(R, heads_by_set):
    """heads_by_set: {set_name: [canonical head,...]} (ORIG always present).  split_overlap_count = number of removed heads present in more than one question set.
    Returns (split_overlap_count_or_None, detail).  With a single set the cross-split overlap is NOT computable -> None."""
    detail = {"sets": {k: len(v) for k, v in heads_by_set.items()}, "duplicate_heads_within_set": {k: len(v) - len(set(v)) for k, v in heads_by_set.items()}}
    if len(heads_by_set) < 2: detail["note"] = "only one question set supplied (extra_question_sets absent): cross-split overlap not computed"; return None, detail
    names = sorted(heads_by_set); ov = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ov["%s&%s" % (a, b)] = sorted(set(heads_by_set[a]) & set(heads_by_set[b]))
    detail["overlaps"] = {k: {"count": len(v), "heads": [list(h) for h in v[:50]]} for k, v in ov.items()}
    return len({h for v in ov.values() for h in v}), detail
def _alias_forms(label):
    out = {norm(label), norm(_fold(label))}
    out |= {norm(re.sub(r"\s*\(.*?\)", "", str(label)))}
    return {x for x in out if len(x) >= 3}
def audit_g3_answer_and_alias_leakage(Q, R, data_graph, alias_file=None, min_coverage=0.9):
    """Answer / alias citation in the question text (word boundaries).  DETECTS only; exclusion is a documented methodological decision (manifest), never automatic.
    Alias sources: (1) 'aliases'/'answer_aliases' fields of the question, (2) label-like literals of the graph (label/prefLabel/altLabel/name), (3) optional alias_file {entity:[aliases]}.
    Orthographic variants (underscores, accents, parentheticals) are always tested.  alias_leakage_count is None unless >= min_coverage of the distinct non-topic gold entities have at least one EXTERNAL alias source."""
    ext = collections.defaultdict(set)
    if data_graph is not None:
        for sub, pr, ob in data_graph:
            if isinstance(ob, rdflib.Literal) and local_name(str(pr)).lower() in {"label", "preflabel", "altlabel", "name", "alias", "hiddenlabel"}:
                ext[local_name(str(sub))].add(str(ob))
    if alias_file:
        for k, v in json.load(open(alias_file, encoding="utf-8")).items(): ext[canonical_fact((k, "x", "y"))[0]].update(map(str, v))
    qmap = {q["question_id"]: q for q in Q}; per_q = {}; gold_entities = set(); covered = set()
    for r in R:
        q = qmap[r["qid"]]; txt = norm(q.get("question", "")); head_s = r["removed_triple"][0]
        golds = {canonical_fact((g, "x", "y"))[0] for g in r["gold_answers"]}
        by_q_alias = {canonical_fact((g, "x", "y"))[0] for g in ()}
        found = {"entity_name": [], "alias": [], "answer_equals_topic": False}
        for g in sorted(golds):
            forms_name = {norm(g)}
            forms_alias = set(_alias_forms(g)) - _alias_forms(head_s) - {norm(head_s)}      # an orthographic variant that equals the TOPIC's own name (e.g. A_Coruña_(comarca) -> 'a coruña' for topic A_Coruña) is not a leak
            forms_alias |= {x for a in ext.get(g, ()) for x in _alias_forms(a)} - _alias_forms(head_s) - {norm(head_s)}
            for a in (q.get("aliases") or q.get("answer_aliases") or {}).get(g, []) if isinstance(q.get("aliases") or q.get("answer_aliases"), dict) else []: forms_alias |= _alias_forms(a)
            if g != head_s: gold_entities.add(g); covered.add(g) if (ext.get(g) or isinstance(q.get("aliases") or q.get("answer_aliases"), dict)) else None
            hit = lambda f: re.search(r"(?<![a-z0-9])" + re.escape(f) + r"(?![a-z0-9])", txt)
            n_hit = any(len(f) >= 3 and hit(f) for f in forms_name); a_hit = any(hit(f) for f in forms_alias - forms_name)
            if g == head_s:
                if n_hit or a_hit: found["answer_equals_topic"] = True
            else:
                if n_hit: found["entity_name"].append(g)
                elif a_hit: found["alias"].append(g)
        per_q[r["qid"]] = found
    coverage = (len(covered) / len(gold_entities)) if gold_entities else None
    alias_count = sum(bool(v["alias"]) for v in per_q.values()) if (coverage is not None and coverage >= min_coverage) else None
    return {"alias_leakage_count": alias_count, "alias_source_coverage": coverage, "alias_min_coverage_required": min_coverage, "alias_sources": ["question fields", "graph label literals", "optional alias_file", "orthographic variants (always)"],
            "answer_name_cited_qids": sorted(k for k, v in per_q.items() if v["entity_name"]), "alias_cited_qids": sorted(k for k, v in per_q.items() if v["alias"]), "answer_equals_topic_cited_qids": sorted(k for k, v in per_q.items() if v["answer_equals_topic"]),
            "per_question": {k: v for k, v in per_q.items() if v["entity_name"] or v["alias"] or v["answer_equals_topic"]},
            "decision": "NONE taken here: flagged questions are listed; exclusion is decided and logged in the eligibility manifest"}


import subprocess
_FIX_CACHE = {}
def audit_g5_fixture_tests(pkg, timeout=3600):
    """Run tests/test_constraints.py of the package (delta rule == pySHACL reference, projection forms, targets...).  Returns (failures_or_None, detail)."""
    if pkg in _FIX_CACHE: return _FIX_CACHE[pkg]
    tp = os.path.join(pkg, "tests", "test_constraints.py")
    if not os.path.exists(tp): _FIX_CACHE[pkg] = (None, {"note": "tests/test_constraints.py not found"}); return _FIX_CACHE[pkg]
    try: r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_constraints.py"], cwd=pkg, capture_output=True, text=True, timeout=timeout)
    except Exception as e: _FIX_CACHE[pkg] = (None, {"note": "pytest could not run: %r" % e}); return _FIX_CACHE[pkg]
    out = r.stdout + r.stderr; g = lambda w: (int(m.group(1)) if (m := re.search(r"(\d+) %s" % w, out)) else 0)
    if "No module named pytest" in out or not re.search(r"\d+ (passed|failed|error)", out): _FIX_CACHE[pkg] = (None, {"note": "pytest unavailable or output not understood", "tail": out[-400:]}); return _FIX_CACHE[pkg]
    det = {"passed": g("passed"), "failed": g("failed"), "errors": g("error"), "skipped": g("skipped"), "returncode": r.returncode, "tail": out.strip().splitlines()[-1][:200], "tests_file_sha256": sha(tp)}
    _FIX_CACHE[pkg] = (det["failed"] + det["errors"] if det["passed"] + det["failed"] + det["errors"] > 0 else None, det); return _FIX_CACHE[pkg]
import signal
class _CallTimeout(Exception): pass
def _alarm(sig, frm): raise _CallTimeout()
def _sparql_full_new(au, f, shapes=None):
    """Reference 1 (cheap): re-evaluate every shape's SELECT on the WHOLE graph after adding the fact and diff with the baseline (no semi-naive seeding)."""
    t = au._triple(f)
    if t is None: return {"status": "unresolved", "new": []}
    if t in au.rdf: return {"status": "valid", "new": []}
    base = au.violations(); au.rdf.add(t)
    names = [n_ for n_ in au.queries if shapes is None or n_ in shapes]       # only the shapes whose patterns use the candidate relation can gain a violation from this triple
    try: after = {(sh_, x) for sh_ in names for x in au._select(sh_) if au._is_target(sh_, x)}
    finally: au.rdf.remove(t)
    new = sorted(after - {b for b in base if b[0] in names}); return {"status": "invalid" if new else "valid", "new": new}
def audit_g5_delta_accounting(au, ctr_list, sample_size, time_budget_s=900, call_timeout_s=600, use_pyshacl=False):
    """baseline/delta accounting: the fast semi-naive delta must equal (1) a whole-graph SPARQL re-evaluation and, if use_pyshacl, (2) the pySHACL full reference, on a deterministic SAMPLE of covered candidates
    (flagged first).  Each call has a timeout; whatever was not completed is reported, never counted as 0.  Returns (errors_or_None, detail)."""
    cov = sorted([x for x in ctr_list if x["covered_by_shapes"]], key=lambda x: (0 if x["shacl_status"] == "invalid" else 1, x["fact"]))
    sample = cov[:sample_size]; errs = []; done = 0; t0_ = time.time(); stopped = timed_out = False; n_py = 0
    for x in sample:
        if done >= 1 and time.time() - t0_ > time_budget_s: stopped = True; break
        f = tuple(x["fact"]); fast = au.delta_new(f)
        signal.signal(signal.SIGALRM, _alarm); signal.alarm(int(call_timeout_s))
        try:
            ref = _sparql_full_new(au, f, set(x["covered_by_shapes"]))
            if fast != ref: errs.append({"fact": list(f), "reference": "sparql_full", "fast": fast, "ref": ref})
            if use_pyshacl:
                full = au.delta_new_full(f); n_py += 1
                if fast != full: errs.append({"fact": list(f), "reference": "pyshacl_full", "fast": fast, "ref": full})
        except _CallTimeout: stopped = timed_out = True; break
        finally: signal.alarm(0)
        done += 1; print("   delta reference %d/%d (%.0f s)" % (done, len(sample), time.time() - t0_), flush=True)
    return (len(errs) if done else None), {"covered_candidates": len(cov), "checked_sample": done, "checked_with_pyshacl": n_py, "references": ["sparql_full_on_covered_shapes"] + (["pyshacl_full"] if use_pyshacl else []), "stopped_by_time_budget": stopped, "last_call_timed_out": timed_out,
            "time_budget_s": time_budget_s, "call_timeout_s": call_timeout_s, "sample_rule": "flagged first, then sorted by fact", "mismatches": errs[:10], "scope": "sample only; extend sample_size for a full check"}
def audit_g5_signature_canonicalization(au, signatures, flagged_focus=(), accepted=None):
    """Violation signatures (shape, focus): shape must be a known shape; the focus canonical name must round-trip to its IRI and not collide with another IRI."""
    shapes = set(au.queries); focus = {f for _, f in signatures}; bad = []
    for sh_, f in sorted(signatures):
        if sh_ not in shapes: bad.append(["unknown_shape", sh_, f])
        elif f not in au.term or au._ent(au.term[f]) != f: bad.append(["no_roundtrip", sh_, f])
    seen = collections.defaultdict(set)
    for t in set(au.rdf.subjects()) | set(au.rdf.objects()):
        if isinstance(t, rdflib.URIRef):
            n = au._ent(t)
            if n in focus: seen[n].add(str(t))
    import urllib.parse as up
    coll = [n for n, v in seen.items() if len(v) > 1]
    norm_iri = lambda i: unicodedata.normalize("NFC", up.unquote(i))
    det = {n: {"iris": sorted(seen[n]), "same_entity_up_to_percent_encoding_or_unicode_normalisation": len({norm_iri(i) for i in seen[n]}) == 1} for n in coll}
    hit = sorted(set(coll) & set(flagged_focus))
    accepted = accepted or {}; unaccepted = [n for n in coll if not (accepted.get(n, {}).get("decision") == "accept" and n not in hit)]   # an accepted collision must not touch a flagged candidate
    return len(bad) + len(unaccepted), {"accepted_collisions": {n: accepted[n] for n in coll if n in accepted and n not in unaccepted}, "unaccepted_collisions": unaccepted, "signatures_checked": len(signatures), "problems": bad[:10], "colliding_focus_names": coll[:10], "collision_details": det, "collisions_among_FLAGGED_candidate_focus_nodes": hit,
                                  "note": "counted as errors until a human decides; if every collision is an encoding variant of one entity and none touches a flagged candidate, document it in the eligibility manifest"}

os.makedirs(out_dir, exist_ok=True)
import platform, importlib.metadata as md
ENV = {"python": platform.python_version(), "auditor_sha256": sha(os.path.abspath(__file__)), "config_sha256": sha(cfg_path), "code_archive_sha256": sha(cfg["code_archive"]) if cfg.get("code_archive") else None,
       "packages": {k: (md.version(k) if k in {d.metadata["Name"].lower() for d in md.distributions()} else None) for k in ("rdflib", "pyshacl", "pandas", "numpy", "scipy")}}
_h = hashlib.sha256()
for _f in sorted(os.path.join(dp, fn) for dp, _, fns in os.walk(os.path.join(pkg, "nsrag")) for fn in fns if fn.endswith(".py")):
    _h.update(os.path.relpath(_f, pkg).encode()); _h.update(sha(_f).encode())
ENV["package_dir"] = os.path.abspath(pkg); ENV["package_py_files_sha256"] = _h.hexdigest()   # identifies the code actually imported, whichever archive it came from
CODE_REV = "package:%s;auditor:%s;config:%s" % (ENV["package_py_files_sha256"], ENV["auditor_sha256"], ENV["config_sha256"])
ONLY = set(sys.argv[4].split(",")) if len(sys.argv) > 4 else None   # optional: comma-separated KG names
for kg, c in cfg["kgs"].items():
    if ONLY and kg not in ONLY: continue
    print("[%s] start" % kg, flush=True)
    t0 = time.time(); od = os.path.join(out_dir, kg); os.makedirs(od, exist_ok=True)
    not_computed = ["EXT and RND question sets (built by v24)", "fixture_test_failures (run tests/test_constraints.py and record it)", "signature_canonicalization_errors", "baseline_delta_accounting_errors",
                    "semantic review of the shapes (human)", "prompt_hash (needs the G6 prompt builder)", "split_overlap_count (single ORIG split here)"]
    facts = semantic_facts_v20_order(c["graph"]); G = set(facts)
    Q = json.load(open(c["questions"], encoding="utf-8")); removed = {canonical_fact(q["head"]) for q in Q}
    GI = G - removed; gi_list = [f for f in facts if f in GI]; idx = build_indexes(sorted(GI))
    rules = load_rules(c["rules"], nan_policy="pca"); rbr = rules_by_head_relation(rules, TAU); rf = rules_flat(rules, TAU); rtext = {r["rule_id"]: r for r in rf}
    GR_rows = ground_rule_pool(gi_list, rf, CAP); key = lambda g: (g["rule_id"], tuple(g["head"]), tuple(tuple(b) for b in g["body"]))
    grset = {key(g) for g in GR_rows}; grheads = {(g["rule_id"], tuple(g["head"])) for g in GR_rows}
    gr_info = {"rows": len(GR_rows), "sha256_of_sorted_rows": sj(sorted(map(list, [(k[0], list(k[1]), [list(b) for b in k[2]]) for k in grset]), key=str)), "computed_on": "G_I", "cap_per_rule": CAP, "tau": TAU}
    if c.get("historical_groundings"):
        H = {key(g) for g in load_groundings(c["historical_groundings"])}; gr_info["equals_historical_table"] = (H == grset); gr_info["only_in_historical"] = len(H - grset); gr_info["only_in_recomputation"] = len(grset - H)
    forbidden_body = sum(any(tuple(b) in removed for b in g["body"]) for g in GR_rows); body_missing = sum(any(tuple(b) not in GI for b in g["body"]) for g in GR_rows)
    # complete-graph objects for the gold-answer reconstruction
    objs = collections.defaultdict(set)
    for s, r, o in facts: objs[(s, r)].add(o)
    # SHACL
    import warnings; warnings.filterwarnings("ignore")
    data = rdflib.Graph(); data.parse(str(c["graph"]), format="nt"); shapes = rdflib.Graph(); shapes.parse(str(c["shapes"]), format="turtle")
    from nsrag.constraints import ShapeAuditor
    au = ShapeAuditor(data, shapes, removed=removed); shape_names = sorted(au.queries); shape_rels = {s: {pl for _, pl, _ in au.patterns.get(s, [])} for s in shape_names}
    rows, traces = [], []; shp_stat = {s: {"candidates_covered": 0, "candidates_flagged": 0, "true_heads_covered": 0, "true_heads_flagged": 0, "qids_changed": []} for s in shape_names}
    deriv_cache, reason_counts, proof_examples = {}, collections.Counter(), []; proofs_touch_all = 0
    proofs_total_all = proofs_examined_all = proofs_invalid_all = 0; cand_tot = cov_tot = 0; ct_mismatch = pt_mismatch = untraced = missing_prov = missing_gid = 0
    for q in Q:
        qid = q["question_id"]; topic, rel, hard = q["topic_entity"], q["relation"], q["hard_answer"]; head = canonical_fact(q["head"])
        gold = {str(x) for x in (q.get("gold_answers") or [])} | {str(hard)}
        cands = ns_retrieve_like(topic, GI, idx, GR_rows, rbr, rel, removed, max_facts=MAXC, max_proofs=MAXP, prove_budget=BUD) if GR_rows else []
        ctr, flagged_q, changed_by = [], False, set()   # v1.3: flagged candidates are ANNOTATED (CONFLICTING), never removed; the OFFLINE 'would-be removed' list is kept only to count the semantic stratum
        for cd in cands:
            f = tuple(cd["head"]); rid = cd["rule_id"]; r = rtext.get(rid)
            bad = []
            if r is None: bad.append("rule_id_not_in_rule_file"); missing_prov += 1
            elif r["text"] != cd["rule_text"]: bad.append("rule_text_differs")
            if f in GI or f in removed: bad.append("candidate_in_G_I_or_removed")
            if (rid, f) not in grheads: bad.append("no_grounding_row"); untraced += 1
            if r is not None and not rbr.get(local_name(f[1])): bad.append("no_rule_for_head_relation")
            examined = cd["proofs"] if PLIM is None else cd["proofs"][:PLIM]; proofs_total_all += len(cd["proofs"]); proofs_examined_all += len(examined)
            p_valid = p_invalid = p_touch = 0
            for pr in examined:
                reasons, touch = set(), False
                for s in pr["proof"]:
                    rr = rtext.get(s["rule_id"]); a = tuple(s["body_atom"])
                    if rr is None: reasons.add("rule_not_in_rule_file")
                    elif rr["text"] != s["rule_text"]: reasons.add("rule_text_differs")
                    if not ground(a): reasons.add("body_atom_not_ground")
                    elif a not in GI:                       # an intermediate (derived) atom: it must itself be derivable from G_I by the rules
                        if a in removed: touch = True        # sub-goal equal to a hidden head: re-DERIVED from G_I, never read from the graph (not shown in the prompt)
                        if a not in deriv_cache: deriv_cache[a] = bool(prove_goal(a, idx, rbr, MAX_PROOF_DEPTH, MAXP))   # EXISTENCE test: max_proofs=1 truncates join candidates and wrongly reports 'not derivable' (see toy_join test); same cap as retrieval
                        if not deriv_cache[a]: reasons.add("intermediate_atom_not_derivable_from_G_I")
                p_touch += touch
                if reasons:
                    p_invalid += 1
                    for rs in reasons: reason_counts[rs] += 1
                    if len(proof_examples) < 25: proof_examples.append({"qid": qid, "candidate": list(f), "rule_id": rid, "reasons": sorted(reasons), "steps": [{"rule_id": s["rule_id"], "body_atom": list(s["body_atom"])} for s in pr["proof"]]})
                else: p_valid += 1
            proofs_invalid_all += p_invalid; proofs_touch_all += p_touch
            pbad = p_invalid
            if bad: ct_mismatch += 1
            if pbad: pt_mismatch += 1
            st = au.delta_new(f); newv = [list(x) for x in st["new"]]
            covered_by = [s for s in shape_names if f[1] in shape_rels[s]]
            for s in covered_by:
                shp_stat[s]["candidates_covered"] += 1
                if any(x[0] == s for x in st["new"]): shp_stat[s]["candidates_flagged"] += 1; changed_by.add(s)
            cand_tot += 1; cov_tot += bool(covered_by)
            ctr.append({"fact": list(f), "rule_id": rid, "pca": cd["pca_confidence"], "proof_count": cd["proof_count"], "trace_problems": bad, "proof_problems": pbad, "proofs_examined": len(examined), "proofs_valid": p_valid, "proofs_touching_removed_head": p_touch, "target_relation": local_name(f[1]) == local_name(rel),
                        "answer_entity": bool(gold & {f[0], f[2]}), "shacl_status": st["status"], "shacl_new_violations": newv, "covered_by_shapes": covered_by})
            flagged_q = flagged_q or st["status"] == "invalid"
        # false-flag measurement on the TRUE hidden head (a true fact: a flag is a false flag)
        sth = au.delta_new(head)
        for s in shape_names:
            if head[1] in shape_rels[s]:
                shp_stat[s]["true_heads_covered"] += 1
                if any(x[0] == s for x in sth["new"]): shp_stat[s]["true_heads_flagged"] += 1
        before_list = [tuple(x["fact"]) for x in ctr]; after_list = [tuple(x["fact"]) for x in ctr if x["shacl_status"] != "invalid"]; list_changed = before_list != after_list
        for s in changed_by: shp_stat[s]["qids_changed"].append(qid)
        topic_ok = canonical_fact((topic, "x", "y"))[0] == head[0]; rel_ok = local_name(rel) == head[1]
        gold_rec = {canonical_fact((g, "x", "y"))[0] for g in gold}; true_gold = objs.get((head[0], head[1]), set())
        txt = norm(q.get("question", "")); leak_all = sorted(g for g in gold_rec if len(norm(g)) >= 3 and re.search(r"(?<![a-z0-9])" + re.escape(norm(g)) + r"(?![a-z0-9])", txt)); leak = [g for g in leak_all if g != head[0]]; leak_topic_only = bool(leak_all) and not leak   # word-boundary match; a gold answer equal to the topic itself is reported separately (self-loop gold)
        has_any = bool(ctr); has_tr = any(x["target_relation"] for x in ctr); has_gold_any = any(x["answer_entity"] for x in ctr); has_gold = any(x["answer_entity"] and x["target_relation"] for x in ctr); has_valid = any(x["proofs_valid"] > 0 and not x["trace_problems"] for x in ctr)
        cat = "no_candidate" if not has_any else "candidates_only_on_other_relations" if not has_tr else "target_relation_candidate"   # exclusive; answer-entity exposure is an ORTHOGONAL flag (below)
        rows.append({"qid": qid, "kg": kg, "topic": topic, "relation": rel, "removed_triple": list(head), "gold_answers": sorted(gold), "split": "ORIG", "question_source": q.get("question_source"),
                     "evidence_hash": sj([ctr_["fact"] for ctr_ in ctr]), "category": cat, "n_candidates": len(ctr), "has_target_relation_candidate": has_tr, "has_answer_entity_in_any_candidate": has_gold_any, "has_answer_entity_in_target_relation_candidate": has_gold, "has_valid_proof": has_valid,
                     "has_flagged_candidate": flagged_q, "candidate_list_changed_by_shacl": list_changed, "candidates_before": [list(x) for x in before_list], "candidates_after_shacl": [list(x) for x in after_list], "prompt_changed_by_shacl": None, "flags": {"topic_not_head_subject": not topic_ok, "relation_not_head_relation": not rel_ok, "question_text_contains_answer": bool(leak), "answer_equals_topic_named_in_text": leak_topic_only, "leaked_entities": leak,
                                                                      "gold_answers_differ_from_complete_graph_objects": gold_rec != true_gold, "gold_answer_set_relation": ("equal" if gold_rec == true_gold else "gold_strict_subset_of_graph_objects" if gold_rec < true_gold else "gold_has_entities_absent_from_graph_objects" if gold_rec & true_gold else "disjoint"), "head_in_G_I": head in GI}})
        traces.append({"qid": qid, "candidates": ctr})
    R = rows
    cnt = collections.Counter(r["category"] for r in R)
    heads_by_set = {"ORIG": [tuple(r["removed_triple"]) for r in R]}
    for nm, pth in (c.get("extra_question_sets") or {}).items(): heads_by_set[nm] = [canonical_fact(q_["head"]) for q_ in json.load(open(pth, encoding="utf-8"))]
    g1_overlap, g1_detail = audit_g1_split_integrity(R, heads_by_set)
    g3x = audit_g3_answer_and_alias_leakage(Q, R, data, c.get("alias_file"))
    g0_rec, g0_note = audit_g0_shape_provenance(kg, c["shapes"], cfg.get("shape_report"))
    if g1_overlap is None: not_computed.append("split_overlap_count: " + g1_detail.get("note", ""))
    if g3x["alias_leakage_count"] is None: not_computed.append("alias_leakage_count: alias source coverage %s < %s (no external alias/label source for most gold entities)" % (g3x["alias_source_coverage"], g3x["alias_min_coverage_required"]))
    if g0_note: not_computed.append(g0_note)
    question_audit = {"answer_leakage_count": sum(r["flags"]["question_text_contains_answer"] or r["flags"]["answer_equals_topic_named_in_text"] for r in R),   # strict: topic-equal cases stay counted until an exclusion is logged in the eligibility manifest
                      "answer_name_leak_non_topic_count": sum(r["flags"]["question_text_contains_answer"] for r in R), "answer_equals_topic_named_in_text_count": sum(r["flags"]["answer_equals_topic_named_in_text"] for r in R), "answer_equals_topic_cited_qids": sorted(r["qid"] for r in R if r["flags"]["answer_equals_topic_named_in_text"]), "answer_name_leak_non_topic_qids": sorted(r["qid"] for r in R if r["flags"]["question_text_contains_answer"]), "alias_leakage_count": g3x["alias_leakage_count"], "relation_mismatch_count": sum(r["flags"]["relation_not_head_relation"] or r["flags"]["topic_not_head_subject"] for r in R),
                      "unreproducible_answer_set_count": sum(r["flags"]["gold_answers_differ_from_complete_graph_objects"] for r in R)}
    # counters rebuilt a second time from the traces and compared with the first pass
    t_any = sum(bool(t["candidates"]) for t in traces); t_tr = sum(any(x["target_relation"] for x in t["candidates"]) for t in traces); t_gold = sum(any(x["answer_entity"] for x in t["candidates"]) for t in traces); t_gold_tr = sum(any(x["answer_entity"] and x["target_relation"] for x in t["candidates"]) for t in traces)
    t_valid = sum(any(x["proofs_valid"] > 0 and not x["trace_problems"] for x in t["candidates"]) for t in traces)
    bc = {"n_questions": len(R), "n_with_any_candidate": sum(r["n_candidates"] > 0 for r in R), "n_with_target_relation_candidate": sum(r["has_target_relation_candidate"] for r in R),
          "n_with_gold_answer_candidate": sum(r["has_answer_entity_in_any_candidate"] for r in R), "n_with_gold_answer_in_target_relation_candidate": sum(r["has_answer_entity_in_target_relation_candidate"] for r in R), "n_with_valid_proof": sum(r["has_valid_proof"] for r in R),
          "candidate_trace_mismatch_count": ct_mismatch, "proof_trace_mismatch_count": pt_mismatch, "proofs_total": proofs_total_all, "proofs_examined": proofs_examined_all, "proofs_invalid_among_examined": proofs_invalid_all, "proofs_touching_removed_head_as_derived_subgoal": proofs_touch_all, "invalid_proof_reasons": dict(reason_counts), "structural_note": "n_with_gold_answer_in_target_relation_candidate is structurally 0 (hidden head and facts of G_I are never candidates); exposure = n_with_gold_answer_candidate", "proof_validation": "exhaustive" if PLIM is None or proofs_examined_all == proofs_total_all else "partial"}
    bc["counter_reconciliation_errors"] = int(bc["n_with_any_candidate"] != t_any) + int(bc["n_with_target_relation_candidate"] != t_tr) + int(bc["n_with_gold_answer_candidate"] != t_gold) + int(bc["n_with_gold_answer_in_target_relation_candidate"] != t_gold_tr) + int(bc["n_with_valid_proof"] != t_valid) + int(sum(cnt.values()) != len(R)) + int(cand_tot != sum(len(t["candidates"]) for t in traces))
    flagged_qids = sorted(r["qid"] for r in R if r["has_flagged_candidate"]); changed = sorted(r["qid"] for r in R if r["candidate_list_changed_by_shacl"])
    allc = [x for t_ in traces for x in t_["candidates"]]
    sigs = {tuple(v) for x in allc for v in x["shacl_new_violations"]} | set(au.violations())
    fix_fail, fix_det = audit_g5_fixture_tests(os.path.abspath(pkg)) if cfg.get("run_fixture_tests", True) else (None, {"note": "run_fixture_tests false"})
    _cd = json.load(open(cfg["collision_decisions"], encoding="utf-8")).get(kg, {}) if cfg.get("collision_decisions") and os.path.exists(cfg["collision_decisions"]) else {}
    sig_err, sig_det = audit_g5_signature_canonicalization(au, sigs, {v[1] for x in allc for v in x["shacl_new_violations"]}, _cd)
    dlt_err, dlt_det = audit_g5_delta_accounting(au, allc, c.get("delta_reference_sample", cfg.get("delta_reference_sample", 15)), c.get("delta_reference_time_budget_s", cfg.get("delta_reference_time_budget_s", 900)), c.get("delta_reference_call_timeout_s", cfg.get("delta_reference_call_timeout_s", 600)), bool(c.get("delta_reference_pyshacl", cfg.get("delta_reference_pyshacl", False))))
    if fix_fail is None: not_computed.append("fixture_test_failures: " + str(fix_det.get("note")))
    _ext_strata = {}
    _nac = c.get("natural_audit_candidates")
    if _nac and os.path.exists(_nac):                      # EXT/RND strata from run_semantic_strata_ext_rnd.py (v24 generator, same ΔSHACL)
        import csv as _csv
        for _r in _csv.DictReader(open(_nac, encoding="utf-8")):
            if str(_r.get("flagged")).lower() == "true" and _r.get("set") in ("EXT", "RND"):
                _ext_strata.setdefault(_r["set"], set()).add(_r["qid"])
    elif not _nac:
        not_computed.append("semantic stratum EXT/RND: natural_audit_candidates not configured (ORIG only)")
    reviews = json.load(open(cfg["semantic_reviews"], encoding="utf-8")).get(kg, {}) if cfg.get("semantic_reviews") and os.path.exists(cfg["semantic_reviews"]) else {}
    shacl = {"fixture_test_failures": fix_fail, "fixture_test_detail": fix_det, "signature_canonicalization_errors": sig_err, "signature_detail": sig_det, "baseline_delta_accounting_errors": dlt_err, "baseline_delta_detail": dlt_det, "covered_candidate_count": cov_tot, "tested_candidate_count": cand_tot,
             "distinct_qids_in_semantic_stratum": len(flagged_qids) + sum(len(v) for v in _ext_strata.values()), "semantic_stratum_qids": sorted(set(flagged_qids) | set().union(*_ext_strata.values()) if _ext_strata else set(flagged_qids)), "distinct_qids_prompt_changed": len(flagged_qids) + sum(len(v) for v in _ext_strata.values()), "distinct_qids_prompt_changed_note": "DEPRECATED NAME = semantic stratum size (qids with >=1 flagged candidate, ORIG+EXT+RND). It is NOT a measured prompt difference; the real SA-vs-N1 / SA-vs-SP prompt comparison is produced by G6.", "prompt_changed_qids": changed, "stratum_by_set": dict({"ORIG": len(changed)}, **{k: len(v) for k, v in _ext_strata.items()}), "stratum_extra_sets_qids": {k: sorted(v) for k, v in _ext_strata.items()}, "scope": "v1.4 par. 13.2: ORIG (this audit) + EXT/RND from the natural-audit CSV when configured (natural_audit_candidates); ORIG only otherwise",
             "definition": "v1.3: SEMANTIC STRATUM = qids with at least one candidate whose ΔSHACL status is invalid (shown as VIOLATES_SHAPE_AS_WRITTEN from protocol v1.4; CONFLICTING in v1.3 text) (annotation in N1-SA; nothing is removed). distinct_qids_prompt_changed keeps its name and equals the number of such qids. Real prompt comparison (SA vs N1, SA vs SP) is done at G6.", "distinct_qids_with_flagged_candidate": len(flagged_qids), "qids_with_flagged_candidate": flagged_qids, "distinct_qids_candidate_list_changed": len(changed),
             "shapes": [{"name": s, "file_sha256": sha(c["shapes"]), "relations_in_pattern": sorted(shape_rels[s]), "semantic_review": bool(reviews.get(s, {}).get("reviewed") is True), "semantic_review_record": reviews.get(s), "false_flag_rate_reported": shp_stat[s]["true_heads_covered"] > 0,
                         "candidates_covered": shp_stat[s]["candidates_covered"], "candidates_flagged": shp_stat[s]["candidates_flagged"], "true_hidden_heads_covered": shp_stat[s]["true_heads_covered"],
                         "true_hidden_heads_flagged": shp_stat[s]["true_heads_flagged"], "false_flag_rate_on_true_hidden_heads": (shp_stat[s]["true_heads_flagged"] / shp_stat[s]["true_heads_covered"]) if shp_stat[s]["true_heads_covered"] else None,
                         "qids_changed": sorted(shp_stat[s]["qids_changed"])} for s in shape_names]}
    integrity = {"duplicate_qids": len(R) - len({r["qid"] for r in R}), "split_overlap_count": g1_overlap, "removed_head_leakage_count": sum(r["flags"]["head_in_G_I"] for r in R), "missing_required_body_count": body_missing}
    rga = {"untraced_candidate_count": untraced, "missing_rule_provenance_count": missing_prov, "missing_grounding_id_count": untraced, "forbidden_body_leakage_count": forbidden_body}
    by_src = collections.defaultdict(lambda: collections.Counter())
    for r in R: by_src[r["question_source"]][r["category"]] += 1
    report = {"kg": kg, "purpose": "evidence for G3/G4/G5; NOT a gate PASS", "seconds": round(time.time() - t0, 1), "environment": ENV, "config": {"tau": TAU, "cap": CAP, "max_candidates": MAXC, "max_proofs": MAXP, "prove_budget": BUD, "k_min": KMIN, "code_revision": cfg.get("code_revision")},
              "inputs": {k: {"path": c[k], "sha256": sha(c[k])} for k in ("graph", "questions", "rules", "shapes")}, "graph": {"facts": len(G), "test_heads": len(removed), "G_I_facts": len(GI)},
              "groundings_on_G_I": gr_info, "category_counts": dict(cnt), "category_definitions": {"no_candidate": "no candidate in the list", "candidates_only_on_other_relations": "candidates exist, none on the question relation", "target_relation_candidate": "at least one candidate on the question relation (necessarily a DIFFERENT object than the hidden answer: the hidden head and the facts already in G_I are never candidates, so `answer entity in a target-relation candidate` is structurally 0 and is NOT a finding)", "answer_entity_exposure": "orthogonal flag: a gold answer entity appears (as subject or object) in a candidate of ANY relation"}, "category_counts_by_question_source": {k: dict(v) for k, v in by_src.items()},
              "integrity": integrity, "g1_detail": g1_detail, "g3_leakage_detail": g3x, "g0_shape_provenance": g0_rec, "rule_grounding_audit": rga, "question_audit": question_audit, "backward_chaining_audit": bc, "shacl_audit": shacl,
              "g5_prompt_change_vs_k_min": {"k_min": KMIN, "distinct_qids_in_semantic_stratum": shacl["distinct_qids_in_semantic_stratum"], "meets_floor": shacl["distinct_qids_in_semantic_stratum"] >= KMIN, "note": "ORIG + EXT/RND if configured (see shacl_audit.scope); floor is a feasibility label, not a power guarantee"},
              "flagged_qids": {k: sorted(r["qid"] for r in R if r["flags"][k]) for k in R[0]["flags"]} if R else {}, "proof_problem_examples": proof_examples, "not_computed": not_computed}
    sheet = {"kg": kg, "instructions": "Human review. Copy to the semantic_reviews file as {KG: {shape: {reviewed: true, by, date, verdict, notes}}}; set reviewed true ONLY after judging that the shape encodes a real constraint and what a flag means for a candidate fact.",
             "shapes": [{"name": s_["name"], "sparql": au.queries[s_["name"]], "relations": s_["relations_in_pattern"], "candidates_covered": s_["candidates_covered"], "candidates_flagged": s_["candidates_flagged"],
                         "true_hidden_heads_covered": s_["true_hidden_heads_covered"], "true_hidden_heads_flagged": s_["true_hidden_heads_flagged"], "false_flag_rate_on_true_hidden_heads": s_["false_flag_rate_on_true_hidden_heads"], "reviewed": None} for s_ in shacl["shapes"]]}
    json.dump(sheet, open(os.path.join(od, "shape_review_sheet.json"), "w"), indent=1, ensure_ascii=False)
    json.dump(R, open(os.path.join(od, "question_manifest.json"), "w"), indent=1, ensure_ascii=False)
    json.dump(traces, open(os.path.join(od, "candidate_traces.json"), "w"), indent=1, ensure_ascii=False)
    json.dump(report, open(os.path.join(od, "audit_report.json"), "w"), indent=1, ensure_ascii=False)
    man = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "manifest_template.json")))
    man["code_revision"] = CODE_REV; man["environment"] = ENV; man["kg"] = kg
    man["artifacts"] = [{"path": c[k], "sha256": sha(c[k])} for k in ("graph", "rules", "shapes")] + [{"path": os.path.join(od, "question_manifest.json"), "sha256": sha(os.path.join(od, "question_manifest.json"))}]
    man["question_manifest"] = os.path.join(od, "question_manifest.json"); man["required_question_fields"] = ["qid", "kg", "topic", "relation", "removed_triple", "gold_answers", "split"]
    man["integrity"], man["rule_grounding_audit"], man["question_audit"], man["backward_chaining_audit"] = integrity, rga, question_audit, bc
    man["shacl_audit"] = {k: v for k, v in shacl.items() if k != "scope"}; man["shacl_min_distinct_prompt_changed_qids"] = KMIN
    man["shacl_audit"]["shapes"] = [{"name": s["name"], "semantic_review": s["semantic_review"], "false_flag_rate_reported": s["false_flag_rate_reported"]} for s in shacl["shapes"]]
    man["shape_files"] = [g0_rec] if g0_rec else []; man["required_gates"] = ["G0", "G1", "G2", "G3", "G4", "G5"]
    man["note"] = "Generated by audit_g3_g5.py: fields it cannot compute are null/False (G0 shape_files, G6 audits, fixtures, semantic review). Do not edit counters by hand."
    json.dump(man, open(os.path.join(od, "manifest.json"), "w"), indent=1, ensure_ascii=False)
    print(kg, "| n", len(R), "| categories", dict(cnt), "| changed qids", len(changed), "| trace/proof mismatches", ct_mismatch, pt_mismatch, "| reconciliation errors", bc["counter_reconciliation_errors"], "|", report["seconds"], "s")
