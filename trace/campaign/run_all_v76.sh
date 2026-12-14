#!/usr/bin/env bash
# ONE pass: preflight -> audits G0-G5 (3 KGs in parallel) -> G6 (3 KGs in parallel) -> gates. NO LLM call anywhere.
# Usage: bash run_all_v76.sh [--evidence-only] [--allow-unsigned]
#   --evidence-only : only writes COLLISION_EVIDENCE and the DB100K_TEST_000101 evidence (read-only, a few minutes), then stops.
#   --allow-unsigned: skip the signature preflight (dry run; the gates will then FAIL on purpose).
# Edit the 5 variables below if your folders differ. Needs RAM for 3 parallel jobs (DB100K is the heavy one): use RUN_SEQUENTIAL=1 if memory is tight.
NEW="$(cd "$(dirname "$0")" && pwd)"            # folder of the v1.5 scripts
BASE="$HOME/consrag_v12"                         # where the local config, decisions and data live
NSRAG="$HOME/nsrag_new9/nsrag_v22"
V24="$HOME/v24_run/build"
CFG_LOCAL="$BASE/audit_g3_g5_config.local.json"
DEC="$BASE/decisions_v76.json"; COL="$BASE/collision_decisions_v76.json"; REV="$BASE/semantic_reviews_v76.json"
OUT="$BASE/G3G5_OUT_v77"; G6="$BASE/G6_OUT_v77"; LOGS="$BASE/logs_v77"; CFG="$BASE/audit_g3_g5_config.v77.json"
KGS="FrenchRoyalty YAGO3-10 DB100K"
mkdir -p "$OUT" "$G6" "$LOGS"; cd "$HOME" || exit 1
EVID=0; UNS=0; for a in "$@"; do [ "$a" = "--evidence-only" ] && EVID=1; [ "$a" = "--allow-unsigned" ] && UNS=1; done

# ---- 0. evidence for the human decisions (read-only) ----
python3 -I - "$CFG_LOCAL" "$BASE" <<'PY' 2>&1 | tee "$LOGS/evidence.log"
import json, sys, os, re
cfg = json.load(open(sys.argv[1])); base = sys.argv[2]
nt = os.path.expanduser(cfg["kgs"]["YAGO3-10"]["graph"]); want = {
 "Rafał_Szwed": ["http://yago-knowledge.org/resource/Rafał_Szwed", "http://yago-knowledge.org/resource/pl/Rafał_Szwed"],
 "Przemysław_Norko": ["http://yago-knowledge.org/resource/Przemysław_Norko", "http://yago-knowledge.org/resource/pl/Przemysław_Norko"],
 "Cafercan_Aksu": ["http://yago-knowledge.org/resource/Cafercan_Aksu", "http://yago-knowledge.org/resource/de/Cafercan_Aksu"]}
import urllib.parse as up
keys = {}
for n, iris in want.items():
    for i in iris: keys[i] = n; keys[up.quote(i, safe=":/")] = n
hits = {i: [] for i in keys}; cnt = {i: 0 for i in keys}
with open(nt, encoding="utf-8", errors="replace") as f:
    for line in f:
        for i in keys:
            if ("<" + i + ">") in line:
                cnt[i] += 1
                if len(hits[i]) < 8: hits[i].append(line.strip())
with open(os.path.join(base, "COLLISION_EVIDENCE_YAGO3-10.txt"), "w", encoding="utf-8") as o:
    for n, iris in want.items():
        o.write(f"=== {n}\n")
        for i in iris:
            tot = cnt[i] + (cnt[up.quote(i, safe=':/')] if up.quote(i, safe=':/') != i else 0)
            o.write(f"  {i}: {tot} triples (subject or object)\n")
            for l in hits[i] + (hits[up.quote(i, safe=':/')] if up.quote(i, safe=':/') != i else []): o.write("     " + l + "\n")
print("written", os.path.join(base, "COLLISION_EVIDENCE_YAGO3-10.txt"))
PY
if [ "$EVID" = 1 ]; then echo "evidence-only: stop"; exit 0; fi

# ---- 1. preflight: signatures + paths; derived config ----
python3 -I - "$CFG_LOCAL" "$CFG" "$DEC" "$COL" "$REV" "$UNS" <<'PY' || { echo "PREFLIGHT FAILED: nothing was run"; exit 2; }
import json, sys, os
cl, cout, dec, col, rev, uns = sys.argv[1:7]; uns = uns == "1"; bad = []
cfg = json.load(open(cl))
for kg, c in cfg["kgs"].items():
    n = c.get("natural_audit_candidates")
    if not (n and os.path.isfile(os.path.expanduser(n))): bad.append(f"{kg}: natural_audit_candidates missing/not a file: {n!r}")
    for k in ("graph", "questions", "rules", "shapes"):
        if not os.path.exists(os.path.expanduser(c.get(k, ""))): bad.append(f"{kg}: {k} not found")
signed = lambda d: isinstance(d, dict) and d.get("decided_by") and d.get("date")
if not uns:
    D = json.load(open(dec)) if os.path.exists(dec) else {}
    if not D: bad.append("decisions file missing")
    for e in D.get("eligibility", []):
        if not signed(e): bad.append(f"eligibility unsigned: {e.get('question_id')}")
    for e in D.get("semantic_contrast_eligibility", []):
        if not signed(e): bad.append(f"semantic_contrast_eligibility unsigned: {e.get('kg')}")
    for k in ("alias_policy", "rfact_decision", "analysis_parameters"):
        if not signed(D.get(k)): bad.append(f"{k} unsigned")
    if (D.get("rfact_decision") or {}).get("status") not in ("RFACT_WITHDRAWN",): bad.append("rfact_decision.status must be RFACT_WITHDRAWN (otherwise RFACT must be defined first: a new protocol amendment)")
    if (D.get("alias_policy") or {}).get("status") != "NOT_EVALUABLE_ACCEPTED_AS_LIMITATION": bad.append("alias_policy.status must be NOT_EVALUABLE_ACCEPTED_AS_LIMITATION (or provide an alias source and re-audit)")
    for e in D.get("eligibility", []):
        if e.get("decision") not in ("exclude_from_confirmatory_analysis",): bad.append(f"eligibility decision not allowed: {e.get('question_id')}")
    need = {"YAGO3-10", "DB100K"} - {e.get("kg") for e in D.get("semantic_contrast_eligibility", []) if e.get("status") == "DESCRIPTIVE_ONLY_BELOW_K_MIN"}
    if need: bad.append(f"semantic_contrast_eligibility DESCRIPTIVE_ONLY_BELOW_K_MIN missing for {sorted(need)}")
    ap = D.get("analysis_parameters") or {}
    if not isinstance(ap.get("equivalence_margin_hits_at_hard"), (int, float)) or not (0 < ap["equivalence_margin_hits_at_hard"] < 0.5) or not all(isinstance(ap.get(k), str) and ap[k].strip() for k in ("metric", "practical_interpretation", "justification")): bad.append("analysis_parameters incomplete")
    C = json.load(open(col)) if os.path.exists(col) else {}
    for kg, S in C.items():
        for n, v in S.items():
            if not (v.get("decision") in ("accept", "reject") and v.get("by") and v.get("date") and isinstance(v.get("rationale"), str) and len(v["rationale"].strip()) >= 20): bad.append(f"collision decision invalid (need accept|reject, by, date, rationale>=20 chars): {kg}/{n}")
    R = json.load(open(rev)) if os.path.exists(rev) else {}
    if not R: bad.append("semantic_reviews file missing")
    for kg, S in R.items():
        if kg.startswith("_"): continue
        for s, v in S.items():
            if not (v.get("reviewed") is True and v.get("by") and v.get("date") and v.get("verdict")): bad.append(f"shape not reviewed/signed: {kg}/{s}")
cfg["collision_decisions"] = col; cfg["semantic_reviews"] = rev
json.dump(cfg, open(cout, "w"), indent=1)
print("derived config:", cout)
if bad: print("\n".join("BLOCKING: " + b for b in bad)); sys.exit(1)
print("PREFLIGHT PASS")
PY

# ---- 2. audits G0-G5, parallel ----
for k in $KGS; do rm -f "$OUT/$k/manifest.json" "$LOGS/audit_$k.rc" "$LOGS/g6_$k.rc" "$G6/G6_PROMPT_AUDIT_$k.json" "$BASE/gate_report_${k}_v77.json"; done   # no stale evidence can be mistaken for a fresh result
run_kg() { python3 -I "$NEW/audit_g3_g5.py" "$NSRAG" "$CFG" "$OUT" "$1" > "$LOGS/audit_$1.log" 2>&1; echo $? > "$LOGS/audit_$1.rc"; }
if [ "${RUN_SEQUENTIAL:-0}" = 1 ]; then for k in $KGS; do run_kg $k; done; else for k in $KGS; do run_kg $k & done; wait; fi
for k in $KGS; do
  rc=$(cat "$LOGS/audit_$k.rc" 2>/dev/null || echo 999); echo "audit $k rc=$rc"
  if [ "$rc" != 0 ] || [ ! -f "$OUT/$k/manifest.json" ]; then echo "BLOQUANT: audit $k failed (rc=$rc) or manifest missing: stop, see $LOGS/audit_$k.log"; exit 3; fi
done

# ---- 3. G6, parallel (DB100K with the v24 donor parameter) ----
g6_kg() { extra=""; [ "$1" = DB100K ] && extra="--donors=1500"; python3 "$NEW/build_g6_prompts.py" "$NSRAG" "$CFG" "$OUT" "$G6" "$1" "$V24" ORIG,EXT,RND --with-placebos $extra --merge-manifest > "$LOGS/g6_$1.log" 2>&1; echo $? > "$LOGS/g6_$1.rc"; }
if [ "${RUN_SEQUENTIAL:-0}" = 1 ]; then for k in $KGS; do g6_kg $k; done; else for k in $KGS; do g6_kg $k & done; wait; fi
for k in $KGS; do
  rc=$(cat "$LOGS/g6_$k.rc" 2>/dev/null || echo 999); echo "g6 $k rc=$rc"
  if [ "$rc" != 0 ] || [ ! -f "$G6/G6_PROMPT_AUDIT_$k.json" ]; then echo "BLOQUANT: G6 $k failed (rc=$rc) or report missing: stop, see $LOGS/g6_$k.log"; exit 4; fi
done

# ---- 4. gates (read every report; no abort) ----
for k in $KGS; do python3 "$NEW/check_gates.py" --manifest "$OUT/$k/manifest.json" --decisions "$DEC" --out "$BASE/gate_report_${k}_v77.json" > "$LOGS/gates_$k.log" 2>&1; done
python3 -I - "$BASE" <<'PY'
import json, sys
for kg in ("FrenchRoyalty", "YAGO3-10", "DB100K"):
    r = json.load(open(f"{sys.argv[1]}/gate_report_{kg}_v77.json")); print(f"\n== {kg}: {r['overall_status']} | semantic contrast: {r.get('semantic_contrast_status')} | {r['decision']}")
    print("   ", {g: v["status"] for g, v in r["gates"].items()})
    for g, v in r["gates"].items():
        for c in v["checks"]:
            if not c["pass"]: print("    FAIL", g, c["name"], str(c["detail"])[:140])
PY
echo "Done. Send me: $LOGS/*.log, $G6/G6_PROMPT_AUDIT_*.json, $G6/placebo_coverage_*.json, $BASE/gate_report_*_v77.json, COLLISION_EVIDENCE_YAGO3-10.txt"
