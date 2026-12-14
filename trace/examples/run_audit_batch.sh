#!/usr/bin/env bash
# UNATTENDED audit batch: every remaining audit, one KG after another, resumable, everything under ONE folder.  CPU only (no GPU, no LLM).
#
#   export RS="$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state"
#   cd ~/nsrag_v22 && nohup bash examples/run_audit_batch.sh > ~/audit_batch.out 2>&1 &          # then log out if you want
#   tail -f ~/audit_batch.out ;  column -t -s$'\t' ~/audit_batch/STATUS.tsv                        # progress
#
# RESEARCH-ARTEFACT GUARANTEES
#  * MANIFEST.json : code hash (every .py/.sh of this package), Python and library versions, SHA-256 of every input file of every KG.
#  * STATUS.tsv    : one line per step and per attempt: step, status, exit_code, seconds, started_at, finished_at, expected_output, exact command.
#    status = OK | FAIL | TIMEOUT | EMPTY_OUTPUT (exit 0 but the expected file is missing or empty: NEVER counted as success) | SKIP_DONE | STALE_RERUN
#  * RESUME is safe: a step is skipped only if it succeeded with the SAME code hash AND the SAME input hashes AND its expected output still exists and is non-empty.
#    Otherwise it is rerun and recorded as STALE_RERUN.  FORCE=1 reruns everything.
#  * A failing step is logged and the batch CONTINUES.  Raw outputs stay in results/<KG>/<step>/ ; each step's stdout+stderr in logs/<step>.log.
# Output : $OUT (default ~/audit_batch)  ->  MANIFEST.json, STATUS.tsv, logs/, results/, SUMMARY.md, AUDIT_REPLICATION_<KG>.csv, and $OUT.tar.gz
# ONLY   : run only the steps whose name matches a regex, into a SEPARATE folder, e.g.  OUT=~/audit_batch2 ONLY='_05_subsets|_09_deltarerank' bash examples/run_audit_batch.sh
# Env    : KGS="FrenchRoyalty YAGO3-10 DB100K"  SEEDS="42 7 11"  AUDIT_N=4000  N=500  STEP_TIMEOUT=14400  REPO  TOOLS  OUT  FORCE  SKIP_VERIFY=1  BATCH_SELFTEST=1
set -uo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"; cd "$HERE"; export PYTHONHASHSEED=0
OUT="${OUT:-$HOME/audit_batch}"; STEP_TIMEOUT="${STEP_TIMEOUT:-14400}"
mkdir -p "$OUT"/{logs,done,results}; STATUS="$OUT/STATUS.tsv"
[ -f "$STATUS" ] || printf "step\tstatus\texit_code\tseconds\tstarted_at\tfinished_at\texpected_output\tcommand\n" > "$STATUS"
CODE_HASH="$(cat $(find nsrag examples -type f \( -name '*.py' -o -name '*.sh' \) | sort) | sha256sum | cut -c1-16)"
INPUT_HASH="none"

step() {            # step <name> <expected-output-file|-> <command...>
  local name="$1" exp="$2"; shift 2
  if [ -n "${ONLY:-}" ] && ! [[ "$name" =~ $ONLY ]]; then return 0; fi          # ONLY='regex' : run just the matching steps (the others are neither run nor recorded)
  local stamp="$OUT/done/$name.ok" cmd; cmd="$(printf '%q ' "$@")"
  local now="$CODE_HASH:$INPUT_HASH:$(printf '%s' "$cmd" | sha256sum | cut -c1-8)"     # the COMMAND (seed, N, options) is part of the fingerprint: changing a parameter forces a rerun
  local pre="" t0 s0; s0="$(date -Is)"
  if [ -f "$stamp" ] && [ -z "${FORCE:-}" ]; then
    if [ "$(cat "$stamp")" = "$now" ] && { [ "$exp" = "-" ] || [ -s "$exp" ]; }; then
      printf "%s\tSKIP_DONE\t0\t0\t%s\t%s\t%s\t%s\n" "$name" "$s0" "$s0" "$exp" "$cmd" >> "$STATUS"; echo "   [skip ] $name"; return 0
    fi
    pre="STALE_RERUN"; echo "   [stale] $name : code, inputs or output changed since the last success -> rerun"
    printf "%s\tSTALE_RERUN\t0\t0\t%s\t%s\t%s\t%s\n" "$name" "$s0" "$s0" "$exp" "$cmd" >> "$STATUS"; rm -f "$stamp"
  fi
  t0=$(date +%s); echo "   [run  ] $name  ($(date +%H:%M:%S))"
  timeout "$STEP_TIMEOUT" "$@" > "$OUT/logs/$name.log" 2>&1; local rc=$?; local dt=$(( $(date +%s) - t0 )) st
  if [ $rc -eq 124 ]; then st=TIMEOUT; elif [ $rc -ne 0 ]; then st=FAIL; elif [ "$exp" != "-" ] && [ ! -s "$exp" ]; then st=EMPTY_OUTPUT; else st=OK; fi
  printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n" "$name" "$st" "$rc" "$dt" "$s0" "$(date -Is)" "$exp" "$cmd" >> "$STATUS"
  if [ "$st" = OK ]; then echo "$now" > "$stamp"; echo "   [ ok  ] $name  ${dt}s"; else rm -f "$stamp"; echo "   [${st}] $name  rc=$rc  (see $OUT/logs/$name.log)"; fi
}

if [ -n "${BATCH_SELFTEST:-}" ]; then            # tiny self-test of the step logic with dummy commands
  step selftest_ok "$OUT/st_ok.txt" bash -c "echo x > '$OUT/st_ok.txt'"
  step selftest_empty "$OUT/st_empty.txt" bash -c "true"
  step selftest_fail - bash -c "exit 3"
  step selftest_ok "$OUT/st_ok.txt" bash -c "echo x > '$OUT/st_ok.txt'"            # must be SKIP_DONE
  CODE_HASH="changed"; step selftest_ok "$OUT/st_ok.txt" bash -c "echo x > '$OUT/st_ok.txt'"   # code changed -> STALE_RERUN then OK
  cut -f1-4 "$STATUS"; exit 0
fi

: "${RS:?export RS=.../run_state first}"
REPO="${REPO:-$HOME/EnergyKG-THIRDWAVE}"; TOOLS="${TOOLS:-$REPO/tools}"
KGS="${KGS:-FrenchRoyalty YAGO3-10 DB100K}"; SEEDS="${SEEDS:-42 7 11}"; AUDIT_N="${AUDIT_N:-4000}"; N="${N:-500}"
echo "== batch start $(date -Is) | KGs: $KGS | seeds: $SEEDS | out: $OUT | code hash $CODE_HASH"; free -g | awk 'NR==2{print "   RAM libre : "$7" Go"}'

for KG in $KGS; do
  case "$KG" in DB100K) SF=db100k.ttl; FREE="--free-this" ;; YAGO3-10) SF=YAGO3-10.ttl; FREE="" ;; FrenchRoyalty) SF=FrenchRoyalty.ttl; FREE="" ;; *) echo "unknown KG $KG"; continue ;; esac
  SHAPES="${SHAPES_FILE_OVERRIDE:-$REPO/data/Constraints/$KG/$SF}"; E8="$TOOLS/E8_CSV/E8_PCA_valid_invalid_${KG}.csv"
  LOG="$RS/artifacts/$KG/copca_violated_target_log_extracted.jsonl"; QUEST="$RS/artifacts/$KG/test_questions.json"
  KGF="$(find "$HOME" -type f \( -name "$KG.nt" -o -name "$(echo "$KG" | tr 'A-Z' 'a-z').nt" -o -name "$(echo "$KG" | tr 'A-Z-' 'a-z_').nt" \) -size +1k 2>/dev/null | head -1)"
  [ "$KG" = FrenchRoyalty ] && [ -z "$KGF" ] && KGF="$(find "$HOME" -type f -name 'french_royalty.nt' 2>/dev/null | head -1)"
  miss=0; for v in KGF E8 SHAPES LOG; do [ -f "${!v}" ] || { echo "!! $KG : $v missing (${!v:-empty}) -> KG skipped"; miss=1; }; done; [ $miss = 1 ] && continue
  INPUT_HASH="$(sha256sum "$KGF" "$E8" "$SHAPES" "$LOG" $( [ -f "$QUEST" ] && echo "$QUEST" ) | sha256sum | cut -c1-16)"
  AN="$AUDIT_N"; [ "$KG" = FrenchRoyalty ] && AN="${AUDIT_N_FR:-1500}"
  R="$OUT/results/$KG"; mkdir -p "$R"; C="python3 -m nsrag.cli"; COMMON="--kg $KGF --e8 $E8 --shapes $SHAPES"
  python3 - "$OUT/MANIFEST.json" "$KG" "$CODE_HASH" "$KGF" "$E8" "$SHAPES" "$LOG" "$QUEST" << 'PY'
import hashlib, json, os, platform, sys, importlib.metadata as md
out, kg, code, *files = sys.argv[1:]
M = json.load(open(out)) if os.path.exists(out) else {"created": None, "kgs": {}}
M["python"] = platform.python_version(); M["platform"] = platform.platform(); M["code_hash"] = code
M["libraries"] = {p: md.version(p) for p in ("rdflib", "pyshacl", "numpy", "pandas", "scipy") if True}
def sha(f):
    h = hashlib.sha256()
    with open(f, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
M["kgs"][kg] = {os.path.basename(f) + f" ({lab})": {"path": f, "bytes": os.path.getsize(f), "sha256": sha(f)} for lab, f in zip(("kg", "e8", "shapes", "copca_log", "questions"), files) if os.path.exists(f)}
json.dump(M, open(out, "w"), indent=1)
PY
  echo; echo "== $KG  ($KGF)  inputs hash $INPUT_HASH"; echo "   shapes file : $SHAPES  ($(grep -c "sh:select" "$SHAPES") sh:select queries)"
  step "${KG}_01_provenance" "$R/provenance.json" bash -c "$C provenance --kg '$KGF' --name '$KG' > '$R/provenance.json'"
  step "${KG}_02_latency" "$R/latency/LATENCY.csv" $C latency $COMMON --random-heldout 300 --seed 42 $FREE --out "$R/latency"
  [ -z "${SKIP_VERIFY:-}" ] && step "${KG}_03_verify_copca_strict" "$R/verify_rules.csv" $C verify-copca --kg "$KGF" --e8 "$E8" --copca-violated "$LOG" --strict --dump "$R/verify_rules.csv"
  for S in $SEEDS; do
    step "${KG}_04_decomp_s$S" "$R/decomp_s$S/ESTIMATOR_DECOMPOSITION.csv" $C estimator-decomposition $COMMON --random-heldout "$N" --seed "$S" --out "$R/decomp_s$S"
  done
  [ -f "$QUEST" ] && step "${KG}_04_decomp_brink" "$R/decomp_brink/ESTIMATOR_DECOMPOSITION.csv" $C estimator-decomposition $COMMON --questions "$QUEST" --out "$R/decomp_brink"
  case "$KG" in
    DB100K) SUBS=(--subset "MB:MusicianBandShape" --subset "MG:MusicGenreShape" --subset "INV:BirthPlaceCountryShape,LocationTimeZoneShape" --subset "NULL:LanguageRegionShape,TeamLeagueShape") ;;
    YAGO3-10) SUBS=(--subset "ATH:AthleteCountryShape" --subset "BIRTH:BirthplaceCitizenshipShape" --subset "PLAYER:PlayerShape" --subset "POL:PoliticalCitizenshipShape") ;;
    *) SUBS=() ;;
  esac
  for S in $SEEDS; do
    step "${KG}_05_subsets_s$S" "$R/subsets_s$S/SHAPE_SUBSETS_P9.csv" $C shape-subsets $COMMON --random-heldout "$N" --seed "$S" $FREE "${SUBS[@]}" --out "$R/subsets_s$S"
  done
  for S in $SEEDS; do
    step "${KG}_09_deltarerank_s$S" "$R/deltarerank_s$S/DELTA_RERANK.csv" $C delta-rerank $COMMON --random-heldout "$N" --seed "$S" $FREE "${SUBS[@]}" --out "$R/deltarerank_s$S"
  done
  [ -f "$QUEST" ] && step "${KG}_09_deltarerank_brink" "$R/deltarerank_brink/DELTA_RERANK.csv" $C delta-rerank $COMMON --questions "$QUEST" $FREE "${SUBS[@]}" --out "$R/deltarerank_brink"
  for S in $SEEDS; do for M in object subject; do
    step "${KG}_06_audit_s${S}_$M" "$R/audit_s${S}_$M/SHAPE_AUDIT.csv" $C audit-shapes $COMMON --random-heldout "$AN" --seed "$S" $FREE --corrupt "$M" --negatives-per-fact 3 --out "$R/audit_s${S}_$M"
  done; done
  [ -f "$QUEST" ] && step "${KG}_07_leakage_brink" "$R/leakage_brink/LEAKAGE_DESCRIPTORS.csv" $C leakage $COMMON --questions "$QUEST" --copca-violated "$LOG" $FREE --out "$R/leakage_brink"
  for S in $SEEDS; do
    step "${KG}_08_leakage_s$S" "$R/leakage_s$S/LEAKAGE_DESCRIPTORS.csv" $C leakage $COMMON --random-heldout "$N" --seed "$S" --copca-violated "$LOG" $FREE --out "$R/leakage_s$S"
  done
  for S in $SEEDS; do
    step "${KG}_10_fusion_s$S" "$R/fusion_s$S/FUSION_PROBE.csv" $C fusion-probe $COMMON --random-heldout 1000 --seed "$S" $FREE --out "$R/fusion_s$S"
  done
  # G-a: equivalence of the evidence generator with the recorded v20 E2 contexts (needs the v20 run-state: artifacts/<KG> and checkpoints/v20)
  [ -d "$RS/checkpoints/v20" ] && [ -f "$RS/artifacts/$KG/groundings_E2.json" ] && step "${KG}_12_evidence_equivalence" "$R/evidence_equivalence/EQUIVALENCE_REPORT.json" $C evidence-equivalence --kg "$KGF" --e8 "$E8" --artifacts "$RS/artifacts/$KG" --checkpoints "$RS/checkpoints/v20" --name "$KG" --explain 15 --out "$R/evidence_equivalence"
  # G-b: masking and context placebo, audited on the v20 questions and contexts, with an OFFLINE donor pool for the placebo (no LLM call)
  [ -d "$RS/checkpoints/v20" ] && [ -f "$RS/artifacts/$KG/groundings_E2.json" ] && step "${KG}_13_controls_audit" "$R/controls_audit/CONTROLS_AUDIT.json" $C controls-audit --artifacts "$RS/artifacts/$KG" --checkpoints "$RS/checkpoints/v20" --name "$KG" --kg "$KGF" --e8 "$E8" --donors-from-groundings 3000 --out "$R/controls_audit"
  FN="${FUSION_CONFIRM_N:-3000}"; [ "$KG" = FrenchRoyalty ] && FN="${FUSION_CONFIRM_N_FR:-1500}"                      # CONFIRMATORY run: one fresh seed, large N (pre-declared; see examples/fusion_confirmatory.py)
  step "${KG}_11_fusion_confirm" "$R/fusion_confirm/FUSION_PROBE.csv" $C fusion-probe $COMMON --random-heldout "$FN" --seed "${FUSION_CONFIRM_SEED:-2027}" $FREE --out "$R/fusion_confirm"
  python3 examples/summarize_audit_batch.py "$OUT" > /dev/null 2>&1 || true          # refresh the summary after each KG (partial results are usable)
done

echo; echo "== summary"; python3 examples/summarize_audit_batch.py "$OUT"
echo "== statuses :"; awk -F'\t' 'NR>1{c[$2]++} END{for(k in c) printf "   %-14s %d\n", k, c[k]}' "$STATUS"
( cd "$(dirname "$OUT")" && tar -czf "$OUT.tar.gz" "$(basename "$OUT")" ) && sha256sum "$OUT.tar.gz" && ls -la "$OUT.tar.gz" | awk '{print $5" octets"}'
echo "== batch end $(date -Is)   Send: $OUT.tar.gz   (or SUMMARY.md + STATUS.tsv + MANIFEST.json)"
