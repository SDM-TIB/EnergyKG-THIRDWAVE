#!/usr/bin/env bash
# ONE launch for the two experiments that remain:
#   E-C   : at which rate of DETECTABLE errors does a constraint filter pay off?  (DB100K, shape MusicianBandShape, injected distractors; Qwen2.5-3B, batch 1)   protocol: docs/Protocole_E-C_declare_avant_execution.md
#   LLAMA : the SAME final prompts of the v24 campaign on DB100K (question sets ORIG and EXT), answered by Llama-3.1-8B, to see whether the v24 result depends on the model.
#
#   cd ~/nsrag_new8/nsrag_v22      (the folder where the new package was unpacked)
#   DRYRUN=1 bash examples/run_next_all.sh        # 15-30 min, stub model, no GPU: finds the bugs on the REAL data before the long run
#   nohup bash examples/run_next_all.sh > ~/next_all.out 2>&1 &
#
# Re-running the SAME command resumes where it stopped (finished stages are skipped, the LLM resumes prompt by prompt).
# Stages: preflight | fetch | ecbuild | ecrun | ecanalyze | llamapilot | llamarun | llamaanalyze | package      e.g.  bash examples/run_next_all.sh ecanalyze
# Stop cleanly at any time:  touch $OUT/STOP.        Skip one experiment:  DO_EC=0  or  DO_LLAMA=0.
# The Llama weights (about 16 GB) are downloaded IN THE BACKGROUND while the E-C prompts are built (CPU).
#
# Environment (all optional):  OUT V24 DATA TOOLS E8DIR N_Q CAP_EC SEED MAX_HOURS_EC MAX_HOURS_LLAMA QWEN_HANDLE LLAMA_HANDLE LLAMA_SETS BATCH_LLAMA DO_EC DO_LLAMA VARIANT NSRAG_QUANT FORCE DRYRUN
set -u
cd "$(dirname "$0")/.." || exit 1
VARIANT="${VARIANT:-ec1}"   # ec1 = E-C (docs/Protocole_E-C...) ; ec2 = E-C2 (docs/Protocole_E-C2...: true answer injected as a candidate, 1/2/4/8 distractors)
if [ "$VARIANT" = ec2 ]; then DEF_OUT="$HOME/ec2_run"; DEF_NQ=300; DEF_LLAMA=0; else DEF_OUT="$HOME/next_run"; DEF_NQ=400; DEF_LLAMA=1; fi
OUT="${OUT:-$DEF_OUT}"; V24="${V24:-$HOME/v24_run}"; SEED="${SEED:-42}"; KG="DB100K"
N_Q="${N_Q:-$DEF_NQ}"; CAP_EC="${CAP_EC:-100}"; MAX_HOURS_EC="${MAX_HOURS_EC:-5}"; MAX_HOURS_LLAMA="${MAX_HOURS_LLAMA:-12}"
QWEN_HANDLE="${QWEN_HANDLE:-pengzhengcurtis/qwen2.5-3b-instruct/PyTorch/default/1}"
LLAMA_HANDLE="${LLAMA_HANDLE:-danbth/llama-3-1-8b-instruct/Transformers/default/1}"
LLAMA_SETS="${LLAMA_SETS:-ORIG EXT}"; BATCH_LLAMA="${BATCH_LLAMA:-8}"; DO_EC="${DO_EC:-1}"; DO_LLAMA="${DO_LLAMA:-$DEF_LLAMA}"
DATA="${EXTERNAL_DATA:-$HOME/EnergyKG-THIRDWAVE0/data}"; REPO="${REPO:-$HOME/EnergyKG-THIRDWAVE}"; TOOLS="${TOOLS:-$REPO/tools}"; E8DIR="${E8DIR:-$TOOLS/E8_CSV}"
BACKEND="${BACKEND:-hf}"; LIMIT_ARG=""
if [ -n "${DRYRUN:-}" ]; then BACKEND=stub; N_Q=120; OUT="${OUT_DRY:-$HOME/next_run_dry}"; LIMIT_ARG="--limit 300"; DO_LLAMA_FETCH=0; fi
STAGE="${1:-all}"
mkdir -p "$OUT/stages" "$OUT/logs" "$OUT/ec" "$OUT/llama" "$OUT/protocol"
for f in docs/Protocole_E-C_declare_avant_execution.md docs/Protocole_E-C2_declare_avant_execution.md docs/Protocole_v24_declare_avant_execution.md; do [ -f "$f" ] && cp "$f" "$OUT/protocol/"; done
( cd "$OUT/protocol" && sha256sum *.md > SHA256SUMS.txt 2>/dev/null )
STATUS="$OUT/STATUS.tsv"; [ -f "$STATUS" ] || printf 'stage\tstatus\tseconds\tstarted_at\n' > "$STATUS"
log() { printf '%s  %s\n' "$(date -u +%FT%TZ)" "$*"; }
stage_done() { [ -f "$OUT/stages/$1.ok" ] && [ -z "${FORCE:-}" ]; }
finish() { printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" >> "$STATUS"; [ "$2" = OK ] && touch "$OUT/stages/$1.ok"; log "stage $1 -> $2 (${3}s)"; }
wants() { [ "$STAGE" = all ] || [ "$STAGE" = "$1" ]; }
kgfile() { echo "$DATA/KG/DB100K/DB100K.nt"; }
shapesfile() { echo "$DATA/Constraints/DB100K/db100k.ttl"; }
e8file() { for d in "$E8DIR" "$TOOLS/E8_CSV" "$HOME/E8_CSV"; do f="$d/E8_PCA_valid_invalid_DB100K.csv"; [ -f "$f" ] && { echo "$f"; return; }; done; echo "$HOME/E8_CSV/E8_PCA_valid_invalid_DB100K.csv"; }
weights_dir() { echo "$HOME/.cache/kagglehub/models/$1"; }
weights_ok() { d="$(weights_dir "$1")"; [ -f "$d/config.json" ] && python3 - "$d" "$2" << 'EOF'
import os, sys
d, need = sys.argv[1], float(sys.argv[2])
names = os.listdir(d)
size = sum(os.path.getsize(os.path.join(d, f)) for f in names if f.endswith((".safetensors", ".bin")) and os.path.isfile(os.path.join(d, f)))
bad = any(f.endswith((".incomplete", ".tmp", ".lock")) for f in names)
sys.exit(0 if (size >= need and any(f.startswith("tokenizer") for f in names) and not bad) else 1)
EOF
}

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ preflight
if wants preflight && ! stage_done preflight; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); log "== preflight"
  python3 - "$OUT" "$V24" "$(kgfile)" "$(shapesfile)" "$(e8file)" "$QWEN_HANDLE" "$LLAMA_HANDLE" "$DO_EC" "$DO_LLAMA" "${DRYRUN:-}" << 'EOF'
import json, sys, os, shutil, subprocess
out, v24, kg, shapes, e8, qwen, llama, do_ec, do_llama, dry = sys.argv[1:11]
rep, bad = {}, []
def chk(k, ok, info="", critical=True):
    rep[k] = {"ok": bool(ok), "info": str(info)}; print(("OK   " if ok else "FAIL ") + k, info, flush=True)
    if not ok and critical: bad.append(k)
if not dry:
    try:
        smi = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True, timeout=20).stdout.strip(); chk("gpu", bool(smi), smi)
    except Exception as e: chk("gpu", False, e)
    for m in ("torch", "transformers", "kagglehub", "bitsandbytes"):
        try: mod = __import__(m); chk(f"import {m}", True, getattr(mod, "__version__", ""))
        except Exception as e: chk(f"import {m}", False, e)
for m in ("pandas", "numpy", "scipy", "rdflib", "pyshacl"):
    try: mod = __import__(m); chk(f"import {m}", True, getattr(mod, "__version__", ""))
    except Exception as e: chk(f"import {m}", False, e)
free = shutil.disk_usage(os.path.expanduser("~")).free / 2**30
home = os.path.expanduser("~/.cache/kagglehub/models/")
llama_present = os.path.isfile(os.path.join(home, llama, "config.json"))
need = 6 if (llama_present or do_llama != "1" or dry) else 22
chk(f"disk_free_gib>={need}", free >= need, f"{free:.1f} GiB free" + ("" if free >= need else "  (Llama-3.1-8B needs about 16 GB; free space, for instance the old checkpoints, or run with DO_LLAMA=0)"))
if do_ec == "1":
    for k, p in (("DB100K graph", kg), ("DB100K shapes", shapes), ("DB100K E8 rules", e8)): chk(k, os.path.isfile(p), p)
if do_llama == "1" or do_ec == "1":
    for f in ("build/unique_prompts_DB100K.jsonl", "build/prompt_index_DB100K.jsonl"): chk(f"v24 {f}", os.path.isfile(os.path.join(v24, f)), os.path.join(v24, f))
if not dry and do_ec == "1":
    d = os.path.join(home, qwen); chk("qwen weights", os.path.isfile(os.path.join(d, "config.json")), d)
if not dry and do_llama == "1" and not llama_present:
    cred = os.path.isfile(os.path.expanduser("~/.kaggle/kaggle.json")) or (os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY")) or os.environ.get("KAGGLE_API_TOKEN")
    chk("kaggle credentials (set / not set, value never printed)", bool(cred), "set" if cred else "NOT set: ~/.kaggle/kaggle.json or KAGGLE_USERNAME + KAGGLE_KEY, or put the weights in the cache yourself")
json.dump(rep, open(os.path.join(out, "PREFLIGHT.json"), "w"), indent=1)
if bad: print("PREFLIGHT FAILED:", bad); sys.exit(1)
EOF
  rc=$?; finish preflight $([ $rc -eq 0 ] && echo OK || echo FAIL) $(( $(date +%s) - t0 )) "$st"; [ $rc -eq 0 ] || { log "STOP: preflight failed (see $OUT/PREFLIGHT.json)"; exit 1; }
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ fetch the Llama weights (background in 'all' mode)
fetch_llama() {
  t0=$(date +%s); st=$(date -u +%FT%TZ); log "== fetch: $LLAMA_HANDLE"
  if weights_ok "$LLAMA_HANDLE" 14e9; then log "weights already in the cache"; finish fetch OK 0 "$st"; return 0; fi
  python3 - "$LLAMA_HANDLE" > "$OUT/logs/fetch.log" 2>&1 << 'EOF'
import sys, kagglehub
print(kagglehub.model_download(sys.argv[1]), flush=True)
EOF
  rc=$?; tail -n 3 "$OUT/logs/fetch.log" | cut -c1-200
  if [ $rc -eq 0 ] && weights_ok "$LLAMA_HANDLE" 14e9; then finish fetch OK $(( $(date +%s) - t0 )) "$st"; else finish fetch FAIL $(( $(date +%s) - t0 )) "$st"; return 1; fi
}
FETCH_PID=""
if [ "$STAGE" = all ] && [ "$DO_LLAMA" = 1 ] && [ -z "${DRYRUN:-}" ] && ! stage_done fetch; then fetch_llama & FETCH_PID=$!; fi
if [ "$STAGE" = fetch ]; then fetch_llama; exit $?; fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ E-C : build the prompts (CPU)
if [ "$DO_EC" = 1 ] && wants ecbuild && ! stage_done ecbuild; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); log "== E-C build: $N_Q questions, cap $CAP_EC (CPU; loads the graph and the constraint engine)"
  python3 -m nsrag.cli ec-build --name "$KG" --kg "$(kgfile)" --shapes "$(shapesfile)" --e8 "$(e8file)" --n-q "$N_Q" --cap "$CAP_EC" --seed "$SEED" --variant "$VARIANT" --out "$OUT/ec/build" > "$OUT/logs/ecbuild.log" 2>&1
  rc=$?; tail -n 25 "$OUT/logs/ecbuild.log" | cut -c1-220
  finish ecbuild $([ $rc -eq 0 ] && echo OK || echo FAIL) $(( $(date +%s) - t0 )) "$st"; [ $rc -eq 0 ] || { log "STOP: the E-C build failed or a gate failed (see $OUT/logs/ecbuild.log)"; exit 1; }
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ E-C : answers (GPU, Qwen2.5-3B, batch 1 as in v24)
if [ "$DO_EC" = 1 ] && wants ecrun && ! stage_done ecrun; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); budget=$(python3 -c "print(int(float('$MAX_HOURS_EC')*3600))"); log "== E-C run: model $QWEN_HANDLE, batch 1, budget ${MAX_HOURS_EC} h"
  for attempt in 1 2 3; do
    left=$(( budget - ( $(date +%s) - t0 ) )); [ "$left" -le 60 ] && break
    [ -f "$OUT/STOP" ] && { log "STOP file found"; break; }
    python3 -m nsrag.cli v24-run --build "$OUT/ec/build" --kgs "$KG" --responses "$OUT/ec/responses.jsonl" --handle "$QWEN_HANDLE" --backend "$BACKEND" --batch 1 --max-seconds "$left" $LIMIT_ARG >> "$OUT/logs/ecrun.log" 2>&1
    rc=$?; tail -n 3 "$OUT/logs/ecrun.log" | cut -c1-200
    [ $rc -eq 0 ] && break
    log "E-C run attempt $attempt failed (rc=$rc); retrying"; sleep 20
  done
  remaining=$(python3 - "$OUT/ec" "$KG" << 'EOF'
import sys
from nsrag.llm_local import read_prompts, done_digests
out, kg = sys.argv[1], sys.argv[2]
u, order = read_prompts(out + "/build", [kg]); d = done_digests(out + "/responses.jsonl"); print(len([h for h in order if h not in d]))
EOF
)
  log "E-C unique prompts still unanswered: $remaining"
  if [ -n "${DRYRUN:-}" ]; then finish ecrun OK $(( $(date +%s) - t0 )) "$st"; else finish ecrun "$([ "${remaining:-1}" = 0 ] && echo OK || echo PARTIAL)" $(( $(date +%s) - t0 )) "$st"; fi
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ E-C : analysis (CPU)
if [ "$DO_EC" = 1 ] && wants ecanalyze; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); log "== E-C analysis (pre-registered, mechanical)"
  python3 -m nsrag.cli ec-analyze --build "$OUT/ec/build" --name "$KG" --responses "$OUT/ec/responses.jsonl" --variant "$VARIANT" --out "$OUT/ec/analysis" > "$OUT/logs/ecanalyze.log" 2>&1; rc=$?
  tail -n 16 "$OUT/logs/ecanalyze.log" | cut -c1-230; finish ecanalyze $([ $rc -eq 0 ] && echo OK || echo FAIL) $(( $(date +%s) - t0 )) "$st"
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ LLAMA : wait for the weights, pilot (GPU) with exit gate
if [ "$DO_LLAMA" = 1 ] && [ -n "$FETCH_PID" ]; then log "waiting for the Llama download (pid $FETCH_PID)"; wait "$FETCH_PID" || log "the Llama download FAILED (see $OUT/logs/fetch.log)"; fi
if [ "$DO_LLAMA" = 1 ] && wants llamapilot && ! stage_done llamapilot; then
  t0=$(date +%s); st=$(date -u +%FT%TZ)
  if [ -z "${DRYRUN:-}" ] && ! weights_ok "$LLAMA_HANDLE" 14e9; then log "STOP: the Llama weights are not in the cache (run:  bash examples/run_next_all.sh fetch; see $OUT/logs/fetch.log)"; finish llamapilot FAIL 0 "$st"; exit 1; fi
  log "== Llama pilot: 50 prompts of the v24 DB100K build (sets: $LLAMA_SETS), batch 1 against batch $BATCH_LLAMA"
  NSRAG_SETS="$LLAMA_SETS" python3 -m nsrag.cli v24-pilot --build "$V24/build" --kgs "$KG" --handle "$LLAMA_HANDLE" --backend "$BACKEND" --n 50 --batch "$BATCH_LLAMA" --out "$OUT/llama" > "$OUT/logs/llamapilot.log" 2>&1
  rc=$?
  if [ $rc -ne 0 ]; then log "the pilot CRASHED (exit code $rc); last lines:"; tail -n 25 "$OUT/logs/llamapilot.log" | cut -c1-220; fi
  if [ $rc -eq 0 ]; then
    python3 - "$OUT/llama" << 'EOF'
import json, sys
r = json.load(open(sys.argv[1] + "/PILOT_REPORT.json")); ok = bool(r["quality_gate_ok"])
open(sys.argv[1] + "/BATCH_USED", "w").write(str(r["recommended_batch_size"]))
if not ok: print("PILOT QUALITY GATE FAILED:", r["quality_gate_failures"])
print(f"pilot: parseable {r['parseable_share']}, batching safe {r['batching_is_safe']} (identical {r['share_identical']}), {r['prompts_per_second_batched']} prompts/s batched, {r['prompts_per_second_batch1']} alone, "
      f"projected {r['projected_hours_for_all_unique_prompts']} h for {r['total_unique_prompts']} unique prompts; non-UNKNOWN {r['non_unknown_answers']}, grounded {r['grounded_share_of_non_unknown']}, hit rate when the context holds the answer {r['hit_rate_when_the_context_contains_the_answer']}, backend {r['backend_kind']}")
sys.exit(0 if ok else 2)
EOF
    rc=$?
  fi
  finish llamapilot $([ $rc -eq 0 ] && echo OK || echo FAIL) $(( $(date +%s) - t0 )) "$st"; [ $rc -eq 0 ] || { log "STOP: Llama pilot gate failed (see $OUT/logs/llamapilot.log, $OUT/llama/PILOT_REPORT.json, PILOT_ANSWERS.jsonl)"; exit 1; }
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ LLAMA : campaign (GPU), time-budgeted
if [ "$DO_LLAMA" = 1 ] && wants llamarun && ! stage_done llamarun; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); b="$(cat "$OUT/llama/BATCH_USED" 2>/dev/null || echo 1)"; budget=$(python3 -c "print(int(float('$MAX_HOURS_LLAMA')*3600))")
  log "== Llama run: $LLAMA_HANDLE, sets $LLAMA_SETS, batch $b, budget ${MAX_HOURS_LLAMA} h"
  for attempt in 1 2 3; do
    left=$(( budget - ( $(date +%s) - t0 ) )); [ "$left" -le 60 ] && break
    [ -f "$OUT/STOP" ] && { log "STOP file found"; break; }
    NSRAG_SETS="$LLAMA_SETS" python3 -m nsrag.cli v24-run --build "$V24/build" --kgs "$KG" --responses "$OUT/llama/responses.jsonl" --handle "$LLAMA_HANDLE" --backend "$BACKEND" --batch "$b" --max-seconds "$left" $LIMIT_ARG >> "$OUT/logs/llamarun.log" 2>&1
    rc=$?; tail -n 3 "$OUT/logs/llamarun.log" | cut -c1-200
    [ $rc -eq 0 ] && break
    log "Llama run attempt $attempt failed (rc=$rc); retrying with batch 1"; b=1; sleep 20
  done
  remaining=$(NSRAG_SETS="$LLAMA_SETS" python3 - "$V24" "$OUT/llama" "$KG" << 'EOF'
import sys
from nsrag.llm_local import read_prompts, done_digests
v24, out, kg = sys.argv[1:4]
u, order = read_prompts(v24 + "/build", [kg]); d = done_digests(out + "/responses.jsonl"); print(len([h for h in order if h not in d]))
EOF
)
  log "Llama unique prompts still unanswered: $remaining"
  if [ -n "${DRYRUN:-}" ]; then finish llamarun OK $(( $(date +%s) - t0 )) "$st"; else finish llamarun "$([ "${remaining:-1}" = 0 ] && echo OK || echo PARTIAL)" $(( $(date +%s) - t0 )) "$st"; fi
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ LLAMA : analysis (CPU), the pre-registered v24 rules on DB100K
if [ "$DO_LLAMA" = 1 ] && wants llamaanalyze; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); log "== Llama analysis (v24 pre-registered rules, DB100K, sets $LLAMA_SETS)"
  python3 -m nsrag.cli v24-analyze --build "$V24/build" --kgs "$KG" --responses "$OUT/llama/responses.jsonl" --out "$OUT/llama/analysis" > "$OUT/logs/llamaanalyze.log" 2>&1; rc=$?
  tail -n 12 "$OUT/logs/llamaanalyze.log" | cut -c1-230; finish llamaanalyze $([ $rc -eq 0 ] && echo OK || echo FAIL) $(( $(date +%s) - t0 )) "$st"
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ archive
if wants package; then
  log "== package"
  python3 - "$OUT" "$QWEN_HANDLE" "$LLAMA_HANDLE" "$N_Q" "$CAP_EC" "$SEED" "$LLAMA_SETS" << 'EOF'
import json, sys, platform, hashlib, glob, subprocess, datetime, os
out, qwen, llama, nq, cap, seed, sets = sys.argv[1:8]
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
code = {os.path.relpath(f): sha(f) for f in sorted(glob.glob("nsrag/*.py"))}
protos = {os.path.basename(p): sha(p) for p in glob.glob("docs/Protocole_*.md")}
man = {"finished_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "qwen_handle": qwen, "llama_handle": llama, "n_questions_ec": nq, "cap_ec": cap, "seed": seed, "llama_sets": sets, "python": platform.python_version(),
       "code_sha256": hashlib.sha256(json.dumps(code, sort_keys=True).encode()).hexdigest(), "protocols_sha256": protos, "files": code}
try: man["gpu"] = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
except Exception: pass
json.dump(man, open(out + "/RUN_MANIFEST.json", "w"), indent=1)
EOF
  rm -f "$OUT.tar.gz"; tar --exclude='*.tmp' -czf "$OUT.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")"
  if [ -s "$OUT.tar.gz" ]; then sha256sum "$OUT.tar.gz"; ls -l "$OUT.tar.gz" | awk '{print $5" octets"}'; log "SEND: $OUT.tar.gz"
  else log "ERROR: the archive $OUT.tar.gz was NOT created; the results are intact in $OUT"; fi
fi
log "== done"
