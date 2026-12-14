#!/usr/bin/env python3
"""
Deterministic preflight controller for the CoNSRAG integrated campaign.
No LLM calls are made. The script validates a user-supplied manifest and
optional JSON/CSV reports; it does not run rule mining, backward chaining,
SHACL, question generation, or any experiment itself.

Usage:
  python3 check_gates.py --manifest campaign_manifest.json --out gate_report.json

Manifest schema is documented in manifest_template.json.
Exit codes: 0 all configured gates pass; 2 one or more gates fail; 3 malformed input.
"""
import argparse, csv, hashlib, json, sys
from pathlib import Path
from collections import Counter

GATES = ["G0", "G1", "G2", "G3", "G4", "G5", "G6"]
OPTIONAL_ARMS = ["G1v", "N1v"]   # secondary visible-name arms (protocol par.2 "Secondary"): allowed, not required
REQUIRED_ARMS = ["G1", "N1", "N1-PL", "N1-PS", "N1-RFACT", "N1-SA", "N1-SP"]   # protocol v1.3, section 2 / 12 (annotation, no removal)

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def load_rows(path):
    p = Path(path)
    if p.suffix.lower() == ".json":
        x = load_json(p)
        if isinstance(x, dict):
            for k in ("questions", "rows", "records", "items"):
                if isinstance(x.get(k), list):
                    return x[k]
            raise ValueError(f"{p}: expected a list or one of questions/rows/records/items")
        if isinstance(x, list): return x
        raise ValueError(f"{p}: unsupported JSON structure")
    if p.suffix.lower() == ".csv":
        with open(p, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    raise ValueError(f"Unsupported table format: {p}")

def check_file_manifest(m, base):
    issues, checked = [], []
    for item in m.get("artifacts", []):
        rel = item.get("path")
        if not rel:
            issues.append("artifact entry missing path"); continue
        p = (base / rel).resolve() if not Path(rel).is_absolute() else Path(rel)
        if not p.is_file():
            issues.append(f"missing artifact: {rel}"); continue
        actual = sha256(p)
        expected = item.get("sha256")
        if expected and actual.lower() != expected.lower():
            issues.append(f"hash mismatch: {rel}: expected {expected}, got {actual}")
        checked.append({"path": str(p), "sha256": actual, "expected_sha256": expected})
    return issues, checked

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out", default="GATES_REPORT.json")
    ap.add_argument("--decisions", default=None, help="JSON of HUMAN decisions (eligibility exclusions, alias policy); every entry needs decided_by and date. Raw counters stay reported unchanged.")
    args = ap.parse_args()
    mp = Path(args.manifest).resolve()
    try: m = load_json(mp)
    except Exception as e:
        print(f"ERROR: cannot load manifest: {e}", file=sys.stderr); return 3
    base = mp.parent
    dec = {}
    if args.decisions:
        try: dec = load_json(args.decisions)
        except Exception as e:
            print(f"ERROR: cannot load decisions: {e}", file=sys.stderr); return 3
    signed = lambda d: bool(d.get("decided_by")) and bool(d.get("date"))
    results = {g: {"status": "NOT_CONFIGURED", "checks": [], "issues": []} for g in GATES}
    def record(g, name, ok, detail):
        results[g]["checks"].append({"name": name, "pass": bool(ok), "detail": detail})
        if not ok: results[g]["issues"].append(f"{name}: {detail}")
    # G0: reproducibility/artifact freeze
    art_issues, hashes = check_file_manifest(m, base)
    record("G0", "protocol_version", bool(m.get("protocol_version")), m.get("protocol_version"))
    record("G0", "code_revision", bool(m.get("code_revision")), m.get("code_revision"))
    record("G0", "environment_lock", bool(m.get("environment_lock")), m.get("environment_lock"))
    ap_ = dec.get("analysis_parameters") or {}
    em = ap_.get("equivalence_margin_hits_at_hard")
    record("G0", "equivalence_margin_signed_before_freeze", signed(ap_) and isinstance(em, (int, float)) and 0 < em < 0.5 and all(isinstance(ap_.get(k), str) and ap_.get(k).strip() for k in ("metric", "practical_interpretation", "justification")), {"margin": em, "signed": signed(ap_), "needs": ["metric", "practical_interpretation", "justification"]})
    record("G0", "artifact_hashes", not art_issues and bool(m.get("artifacts")), {"checked":len(hashes),"issues":art_issues})
    results["G0"]["artifact_hashes"] = hashes
    sf = m.get("shape_files", [])
    record("G0", "shape_files_compared_to_official", isinstance(sf, list) and len(sf) > 0 and all(r.get("official_commit") and r.get("where_and_targets_equivalent") is True and r.get("sha256_local") for r in sf),
           {"graphs": [r.get("graph") for r in sf] if isinstance(sf, list) else None})
    # Load question table if configured
    qrows, qpath = None, m.get("question_manifest")
    if qpath:
        try: qrows = load_rows((base / qpath).resolve() if not Path(qpath).is_absolute() else qpath)
        except Exception as e: results["G3"]["issues"].append(f"cannot load question_manifest: {e}")
    # G1: split / graph integrity summary fields from deterministic audit
    integrity = m.get("integrity", {})
    for key in ("duplicate_qids", "split_overlap_count", "removed_head_leakage_count", "missing_required_body_count"):
        val = integrity.get(key)
        record("G1", key, val == 0, val)
    # G2: rule and grounding traceability
    rules = m.get("rule_grounding_audit", {})
    for key in ("untraced_candidate_count", "missing_rule_provenance_count", "missing_grounding_id_count", "forbidden_body_leakage_count"):
        val = rules.get(key)
        record("G2", key, val == 0, val)
    # G3: question quality and leak audit
    if qrows is not None:
        qids = [str(r.get("qid", "")) for r in qrows]
        record("G3", "unique_nonempty_qids", all(qids) and len(qids)==len(set(qids)), {"n":len(qids),"unique":len(set(qids))})
        required = m.get("required_question_fields", ["kg","topic","relation","gold_answers","split","prompt_hash"])
        missing = [{"qid":r.get("qid"),"fields":[k for k in required if k not in r or r[k] in (None,"")]} for r in qrows]
        record("G3", "required_fields", not any(x["fields"] for x in missing), missing[:20])
    else:
        record("G3", "question_manifest", False, "question_manifest missing or unreadable")
    q_audit = m.get("question_audit", {})
    for key in ("answer_leakage_count", "alias_leakage_count", "relation_mismatch_count", "unreproducible_answer_set_count"):
        val = q_audit.get(key)
        ok, detail = (val == 0), val
        if key == "answer_leakage_count" and not ok and isinstance(val, int):
            # raw counter is kept; a signed eligibility decision may exclude the cited qids from the CONFIRMATORY analysis only
            cited = set(q_audit.get("answer_equals_topic_cited_qids") or [])
            excl = {d.get("question_id") for d in dec.get("eligibility", []) if signed(d) and d.get("decision") == "exclude_from_confirmatory_analysis"}
            if cited and cited <= excl and q_audit.get("answer_name_leak_non_topic_count") == 0 and len(cited) == val:
                ok, detail = True, {"raw_count": val, "accepted_by_signed_eligibility_decision": sorted(cited)}
        if key == "alias_leakage_count" and val is None:
            pol = dec.get("alias_policy") or {}
            if pol.get("status") == "NOT_EVALUABLE_ACCEPTED_AS_LIMITATION" and signed(pol):
                ok, detail = True, {"raw": None, "status": "NOT_EVALUABLE (accepted as documented limitation)", "compensatory_checks": pol.get("compensatory_checks"), "decided_by": pol.get("decided_by")}
        record("G3", key, ok, detail)
    # G4: backward chaining / coverage counters reconcile
    bc = m.get("backward_chaining_audit", {})
    for key in ("candidate_trace_mismatch_count", "proof_trace_mismatch_count", "counter_reconciliation_errors"):
        val = bc.get(key)
        record("G4", key, val == 0, val)
    for key in ("n_questions", "n_with_any_candidate", "n_with_target_relation_candidate", "n_with_gold_answer_candidate", "n_with_valid_proof"):
        val = bc.get(key)
        record("G4", key, isinstance(val, int) and val >= 0, val)
    # G5: SHACL implementation and eligible qids whose evidence/prompt changes
    sh = m.get("shacl_audit", {})
    for key in ("fixture_test_failures", "signature_canonicalization_errors", "baseline_delta_accounting_errors"):
        val = sh.get(key)
        record("G5", key, val == 0, val)
    covered = sh.get("covered_candidate_count")
    tested = sh.get("tested_candidate_count")
    record("G5", "shape_coverage_counts", isinstance(covered,int) and isinstance(tested,int) and 0 <= covered <= tested, {"covered":covered,"tested":tested})
    changed = sh.get("distinct_qids_in_semantic_stratum", sh.get("distinct_qids_prompt_changed"))   # v1.4 par. 13.2: stratum = qids with >=1 flagged candidate (ORIG+EXT+RND)
    minimum = m.get("shacl_min_distinct_prompt_changed_qids")
    # v1.5 par. 14: below k_min the semantic contrast is DESCRIPTIVE ONLY; this is accepted only by a SIGNED per-KG decision and never makes the KG confirmatory.
    kg_name = m.get("kg") or (qrows[0].get("kg") if qrows else None) or (mp.parent.name if mp.parent.name in ("FrenchRoyalty", "YAGO3-10", "DB100K") else None)
    sce = [d for d in dec.get("semantic_contrast_eligibility", []) if signed(d) and d.get("kg") == kg_name and d.get("status") == "DESCRIPTIVE_ONLY_BELOW_K_MIN"]
    meets = isinstance(changed,int) and isinstance(minimum,int) and changed >= minimum
    below = isinstance(changed,int) and isinstance(minimum,int) and changed < minimum
    semantic_status = "CONFIRMATORY_ELIGIBLE" if meets else ("DESCRIPTIVE_ONLY_SIGNED" if (below and sce) else ("NON_TESTABLE_UNDECIDED" if below else "UNKNOWN"))
    record("G5", "minimum_semantic_stratum_qids", meets or (below and bool(sce)),
           {"kg": kg_name, "changed":changed,"minimum":minimum,"semantic_contrast": semantic_status, "note": "pass below k_min only via a signed decision; the KG is then descriptive for SA-SP, never confirmatory"})
    eligible_qids = sh.get("semantic_stratum_qids", sh.get("prompt_changed_qids", []))
    record("G5", "semantic_stratum_qids_unique", isinstance(eligible_qids,list) and len(eligible_qids)==len(set(eligible_qids)) and (changed is None or len(eligible_qids)==changed), {"declared":changed,"listed":len(eligible_qids) if isinstance(eligible_qids,list) else None})
    shapes = sh.get("shapes", [])
    record("G5", "shape_qualification", isinstance(shapes, list) and len(shapes) > 0 and all(x.get("semantic_review") is True and x.get("false_flag_rate_reported") is True for x in shapes),
           {"shapes": [x.get("name") for x in shapes] if isinstance(shapes, list) else None})
    # G6: paired condition/control checks
    pair = m.get("paired_prompt_audit", {})
    for key in ("qid_set_mismatch_count", "settings_mismatch_count", "context_budget_mismatch_count", "control_construction_errors", "unintended_prompt_differences_count",
                "status_placebo_multiset_mismatch_count", "v24_reproduction_hash_mismatch_count"):
        val = pair.get(key)
        record("G6", key, val == 0, val)
    record("G6", "pl_ps_controls_reproduced", pair.get("pl_ps_controls_reproduced") is True, pair.get("pl_ps_controls_reproduced"))
    # v1.5 par. 16.2: RFACT may be WITHDRAWN only by a signed human decision; otherwise it must be defined and audited.
    rd = dec.get("rfact_decision") or {}
    rfact_withdrawn = signed(rd) and rd.get("status") == "RFACT_WITHDRAWN"
    record("G6", "rfact_control_defined_and_audited", rfact_withdrawn or (pair.get("rfact_control_defined") is True and pair.get("rfact_control_errors") == 0),
           {"withdrawn_by_signed_decision": rfact_withdrawn, "defined": pair.get("rfact_control_defined"), "errors": pair.get("rfact_control_errors")})
    arms = list(m.get("arms", []))
    required_arms = [a for a in REQUIRED_ARMS if not (rfact_withdrawn and a == "N1-RFACT")]
    if rfact_withdrawn: arms = [a for a in arms if a != "N1-RFACT"]
    record("G6", "all_required_arms_present", set(required_arms) <= set(arms) <= set(required_arms) | set(OPTIONAL_ARMS) and len(arms) == len(set(arms)), {"declared": arms, "required": required_arms, "optional_allowed": OPTIONAL_ARMS})
    # Gate status: PASS only if checks exist and all pass; partial metadata never silently passes.
    for g in GATES:
        checks = results[g]["checks"]
        if not checks: results[g]["status"] = "NOT_CONFIGURED"
        elif all(c["pass"] for c in checks): results[g]["status"] = "PASS"
        else: results[g]["status"] = "FAIL"
    required_gates = m.get("required_gates", GATES)
    overall = "PASS" if all(results.get(g,{}).get("status")=="PASS" for g in required_gates) else "FAIL"
    # Decision policy (protocol section 9): G5 failing ONLY on the prompt-change minimum permits a campaign without a confirmatory SHACL claim.
    failed = [g for g in required_gates if results.get(g, {}).get("status") != "PASS"]
    g5_only_min = (failed == ["G5"] and [c["name"] for c in results["G5"]["checks"] if not c["pass"]] == ["minimum_semantic_stratum_qids"])
    decision = ("READY_FOR_PREREGISTERED_CAMPAIGN" if overall == "PASS" else
                "PROCEED_WITHOUT_CONFIRMATORY_SHACL_CLAIM (SHACL contrast non-testable; reconstruction and controls only)" if g5_only_min else
                "DO_NOT_START_LLM_CAMPAIGN; inspect failed/unconfigured gates")
    report = {
        "protocol_version": m.get("protocol_version"),
        "manifest": str(mp),
        "llm_calls_made": 0,
        "overall_status": overall,
        "decision": decision,
        "gates": results,
        "kg": kg_name, "semantic_contrast_status": semantic_status,
        "notes": [
            "This controller validates supplied audit summaries; it does not independently run KG, rule, grounding, SHACL or prompt-generation logic.",
            "A PASS is only as reliable as the audit files and deterministic checks that generated the manifest fields.",
            "If G5 fails, a natural-candidate confirmatory SHACL claim is non-testable under this protocol; do not manufacture examples or duplicate qids."
        ]
    }
    Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"overall_status":overall,"decision":report["decision"],"gate_status":{g:results[g]["status"] for g in GATES},"report":args.out}, indent=2))
    return 0 if overall=="PASS" else 2

if __name__ == "__main__":
    sys.exit(main())
