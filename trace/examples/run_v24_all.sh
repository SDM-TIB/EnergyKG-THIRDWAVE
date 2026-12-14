#!/usr/bin/env bash
# ONE launch for everything that remains: preflight, final prompts, pilot, campaign, analysis, archive.   Unattended, resumable, with exit gates.
#
#   cd ~/nsrag_new6/nsrag_v22 && export RS="$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state"
#   nohup bash examples/run_v24_all.sh > ~/v24_all.out 2>&1 &
#
# Re-running the SAME command resumes where it stopped (finished stages are skipped, the LLM resumes prompt by prompt).
# Stages:  preflight | build | pilot | run | analyze | package      e.g.  bash examples/run_v24_all.sh analyze      (analysis of whatever is answered so far)
# Stop cleanly at any time:  touch $OUT/STOP      The campaign is time-budgeted: MAX_HOURS (default 12).
#
# NSRAG_QUANT=fp16 : declared fallback if bitsandbytes (4-bit) does not work on this machine (Qwen2.5-3B in fp16 fits the T4).
# Environment (all optional):  OUT  KGS  MAX_HOURS  BATCH  HANDLE  N_EXT  N_RND_<KG>  CAP_RND_<KG>  DONORS  SEED  EXTERNAL_DATA  FORCE  PAUSE_AFTER_PILOT=1 (stop after the pilot to read the 50 answers)
set -u
cd "$(dirname "$0")/.." || exit 1
OUT="${OUT:-$HOME/v24_run}"; KGS="${KGS:-FrenchRoyalty YAGO3-10 DB100K}"; MAX_HOURS="${MAX_HOURS:-12}"; BATCH="${BATCH:-8}"; SEED="${SEED:-42}"
HANDLE="${HANDLE:-pengzhengcurtis/qwen2.5-3b-instruct/PyTorch/default/1}"            # Qwen2.5-3B: the model whose weights are in the cache of this VM
N_EXT="${N_EXT:-1000}"; DONORS="${DONORS:-1500}"
REPO="${REPO:-$HOME/EnergyKG-THIRDWAVE}"; TOOLS="${TOOLS:-$REPO/tools}"                                  # same defaults as run_audit_batch.sh (they worked on this VM)
DATA="${EXTERNAL_DATA:-$HOME/EnergyKG-THIRDWAVE0/data}"; E8DIR="${E8DIR:-$TOOLS/E8_CSV}"
STAGE="${1:-all}"; BACKEND="${BACKEND:-hf}"
mkdir -p "$OUT/stages" "$OUT/logs" "$OUT/build"; mkdir -p "$OUT/protocol"; if [ -f docs/Protocole_v24_declare_avant_execution.md ]; then cp docs/Protocole_v24_declare_avant_execution.md "$OUT/protocol/"; ( cd "$OUT/protocol" && sha256sum Protocole_v24_declare_avant_execution.md > SHA256SUMS.txt ); fi
STATUS="$OUT/STATUS.tsv"; [ -f "$STATUS" ] || printf 'stage\tstatus\tseconds\tstarted_at\n' > "$STATUS"
log() { printf '%s  %s\n' "$(date -u +%FT%TZ)" "$*"; }
nrows() { case "$1" in FrenchRoyalty) echo "${N_RND_FrenchRoyalty:-1000}";; YAGO3-10) echo "${N_RND_YAGO3_10:-400}";; DB100K) echo "${N_RND_DB100K:-1000}";; esac; }
cap() { case "$1" in FrenchRoyalty) echo "${CAP_RND_FrenchRoyalty:-300}";; YAGO3-10) echo "${CAP_RND_YAGO3_10:-300}";; DB100K) echo "${CAP_RND_DB100K:-100}";; esac; }
kgfile() { case "$1" in FrenchRoyalty) echo "$DATA/KG/FrenchRoyalty/french_royalty.nt";; *) echo "$DATA/KG/$1/$1.nt";; esac; }
e8file() { for d in "$E8DIR" "$TOOLS/E8_CSV" "$HOME/E8_CSV"; do f="$d/E8_PCA_valid_invalid_$1.csv"; [ -f "$f" ] && { echo "$f"; return; }; done; echo "$HOME/E8_CSV/E8_PCA_valid_invalid_$1.csv"; }
stage_done() { [ -f "$OUT/stages/$1.ok" ] && [ -z "${FORCE:-}" ]; }
finish() { printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" >> "$STATUS"; [ "$2" = OK ] && touch "$OUT/stages/$1.ok"; log "stage $1 -> $2 (${3}s)"; }
wants() { [ "$STAGE" = all ] || [ "$STAGE" = "$1" ]; }

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ preflight
if wants preflight && ! stage_done preflight; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); log "== preflight"
  python3 - "$OUT" "$DATA" "$KGS" "$HANDLE" "${RS:-}" << 'EOF'
import json, sys, os, shutil, hashlib, subprocess, glob
out, data, kgs, handle, rs = sys.argv[1], sys.argv[2], sys.argv[3].split(), sys.argv[4], sys.argv[5]
rep, bad = {}, []
def chk(k, ok, info="", critical=True):
    rep[k] = {"ok": bool(ok), "info": str(info)}
    print(("OK   " if ok else "FAIL ") + k, info, flush=True)
    if not ok and critical: bad.append(k)
try:
    smi = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True, timeout=20).stdout.strip(); chk("gpu", bool(smi), smi)
except Exception as e: chk("gpu", False, e)
free = shutil.disk_usage(os.path.expanduser("~")).free / 2**30; chk("disk_free_gib>=6", free >= 6, f"{free:.1f} GiB free")
for m in ("torch", "transformers", "kagglehub", "bitsandbytes", "pandas", "numpy", "scipy", "rdflib", "sklearn"):
    try: mod = __import__(m); chk(f"import {m}", True, getattr(mod, "__version__", ""))
    except Exception as e: chk(f"import {m}", False, e)
try:
    import torch; chk("cuda_available", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "")
except Exception as e: chk("cuda_available", False, e)
wdir = os.path.expanduser("~/.cache/kagglehub/models/" + handle)
names = os.listdir(wdir) if os.path.isdir(wdir) else []
wsize = sum(os.path.getsize(os.path.join(wdir, f)) for f in names if f.endswith((".safetensors", ".bin")) and os.path.isfile(os.path.join(wdir, f)))
chk("model_directory", os.path.isdir(wdir), wdir)
chk("model_files (config + tokenizer + weights >= 4 GB, nothing incomplete)", "config.json" in names and any(f.startswith("tokenizer") for f in names) and wsize >= 4e9 and not any(f.endswith((".incomplete", ".tmp", ".lock")) for f in names), f"{wsize / 2**30:.1f} GiB of weights in {len(names)} files")
# data fingerprints against the manifest recorded by the v20 campaign
man = glob.glob(os.path.join(rs, "artifacts", "v20", "V20_PROTOCOL_MANIFEST.json")) if rs else []
if man:
    M = json.load(open(man[0])); sf = M.get("source_files", {})
    for kg in kgs:
        for kind in ("kg", "rules"):
            key = f"{kg}:{kind}"
            if key not in sf: continue
            path = (os.path.join(data, "KG", kg, os.path.basename(sf[key]["path"])) if kind == "kg" else os.path.join(data, "Rules", os.path.basename(sf[key]["path"])))
            if not os.path.exists(path): chk(f"sha256 {key}", False, f"missing {path}"); continue
            h = hashlib.sha256(open(path, "rb").read()).hexdigest(); chk(f"sha256 {key}", h == sf[key]["sha256"], f"{h[:12]} vs manifest {sf[key]['sha256'][:12]}")
else: chk("v20_manifest_found", False, "RS not set or manifest missing: data fingerprints NOT checked", critical=False)
for kg in kgs:
    a = os.path.join(rs, "artifacts", kg); chk(f"artifacts {kg}", os.path.isfile(os.path.join(a, "groundings_E2.json")) and os.path.isfile(os.path.join(a, "test_questions.json")), a)
json.dump(rep, open(os.path.join(out, "PREFLIGHT.json"), "w"), indent=1)
if bad: print("PREFLIGHT FAILED:", bad); sys.exit(1)
EOF
  rc=$?; finish preflight $([ $rc -eq 0 ] && echo OK || echo FAIL) $(( $(date +%s) - t0 )) "$st"; [ $rc -eq 0 ] || { log "STOP: preflight failed (see $OUT/PREFLIGHT.json)"; exit 1; }
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ build (CPU, in parallel)
if wants build && ! stage_done build; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); log "== build the final prompts (CPU, one process per KG)"
  pids=""
  for kg in $KGS; do
    ck=""; [ -d "${RS:-/nonexistent}/checkpoints/v20" ] && ck="--checkpoints $RS/checkpoints/v20"
    python3 -m nsrag.cli v24-build --name "$kg" --kg "$(kgfile "$kg")" --e8 "$(e8file "$kg")" --artifacts "$RS/artifacts/$kg" $ck --n-ext "$N_EXT" --n-rnd "$(nrows "$kg")" --cap-rnd "$(cap "$kg")" \
       --donors "$DONORS" --seed "$SEED" --out "$OUT/build" > "$OUT/logs/build_$kg.log" 2>&1 &
    pids="$pids $!"
  done
  rc=0; for p in $pids; do wait "$p" || rc=1; done
  for kg in $KGS; do [ -f "$OUT/build/BUILD_REPORT_$kg.json" ] || { log "missing build report for $kg"; rc=1; }; done
  finish build $([ $rc -eq 0 ] && echo OK || echo FAIL) $(( $(date +%s) - t0 )) "$st"; [ $rc -eq 0 ] || { log "STOP: build failed or a gate failed (see $OUT/logs/build_*.log)"; exit 1; }
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ pilot (GPU) with exit gate
if wants pilot && ! stage_done pilot; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); log "== pilot: 50 prompts, batch 1 against batch $BATCH"
  python3 -m nsrag.cli v24-pilot --build "$OUT/build" --kgs "$(echo $KGS | tr ' ' ' ')" --handle "$HANDLE" --backend "$BACKEND" --n 50 --batch "$BATCH" --out "$OUT" > "$OUT/logs/pilot.log" 2>&1
  rc=$?
  if [ $rc -ne 0 ]; then log "the pilot CRASHED (exit code $rc); last lines of $OUT/logs/pilot.log:"; tail -n 25 "$OUT/logs/pilot.log" | cut -c1-220; fi
  if [ $rc -eq 0 ]; then
    python3 - "$OUT" << 'EOF'
import json, sys
r = json.load(open(sys.argv[1] + "/PILOT_REPORT.json"))
ok = bool(r["quality_gate_ok"])
open(sys.argv[1] + "/BATCH_USED", "w").write(str(r["recommended_batch_size"]))
if not ok: print("PILOT QUALITY GATE FAILED:", r["quality_gate_failures"])
print(f"pilot: parseable {r['parseable_share']}, batching safe {r['batching_is_safe']} (identical {r['share_identical']}), {r['prompts_per_second_batched']} prompts/s batched, "
      f"{r['prompts_per_second_batch1']} prompts/s alone, projected {r['projected_hours_for_all_unique_prompts']} h for {r['total_unique_prompts']} unique prompts; "
      f"non-UNKNOWN answers {r['non_unknown_answers']}, grounded share {r['grounded_share_of_non_unknown']}, hit rate when the context holds the answer {r['hit_rate_when_the_context_contains_the_answer']}")
sys.exit(0 if ok else 2)
EOF
    rc=$?
  fi
  finish pilot $([ $rc -eq 0 ] && echo OK || echo FAIL) $(( $(date +%s) - t0 )) "$st"; [ $rc -eq 0 ] || { log "STOP: pilot gate failed (see $OUT/logs/pilot.log, $OUT/PILOT_REPORT.json and $OUT/PILOT_ANSWERS.jsonl)"; exit 1; }
  if [ -n "${PAUSE_AFTER_PILOT:-}" ]; then log "PAUSED after the pilot as requested: read $OUT/PILOT_REPORT.json and $OUT/PILOT_ANSWERS.jsonl, then run:  bash examples/run_v24_all.sh run"; exit 0; fi
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ campaign (GPU), time-budgeted, with automatic retries
if wants run && ! stage_done run; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); b="$(cat "$OUT/BATCH_USED" 2>/dev/null || echo "$BATCH")"; budget=$(python3 -c "print(int(float('$MAX_HOURS')*3600))")
  log "== campaign: model $HANDLE, batch $b, budget ${MAX_HOURS} h"
  for attempt in 1 2 3; do
    left=$(( budget - ( $(date +%s) - t0 ) )); [ "$left" -le 60 ] && break
    [ -f "$OUT/STOP" ] && { log "STOP file found: ending the campaign cleanly"; break; }
    python3 -m nsrag.cli v24-run --build "$OUT/build" --kgs "$KGS" --responses "$OUT/responses.jsonl" --handle "$HANDLE" --backend "$BACKEND" --batch "$b" --max-seconds "$left" >> "$OUT/logs/run.log" 2>&1
    rc=$?; tail -n 3 "$OUT/logs/run.log" | cut -c1-200
    [ $rc -eq 0 ] && break
    log "campaign attempt $attempt failed (rc=$rc); retrying with batch 1"; b=1; sleep 20
  done
  remaining=$(python3 - "$OUT" "$KGS" << 'EOF'
import sys, json
from nsrag.llm_local import read_prompts, done_digests
out, kgs = sys.argv[1], sys.argv[2].split()
u, order = read_prompts(out + "/build", kgs); d = done_digests(out + "/responses.jsonl"); print(len([h for h in order if h not in d]))
EOF
)
  log "unique prompts still unanswered: $remaining"
  finish run "$([ "${remaining:-1}" = 0 ] && echo OK || echo PARTIAL)" $(( $(date +%s) - t0 )) "$st"
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ analysis (CPU) on whatever is answered
if wants analyze; then
  t0=$(date +%s); st=$(date -u +%FT%TZ); log "== analysis (pre-registered, mechanical)"
  python3 -m nsrag.cli v24-analyze --build "$OUT/build" --kgs "$KGS" --responses "$OUT/responses.jsonl" --out "$OUT/analysis" > "$OUT/logs/analyze.log" 2>&1; rc=$?
  tail -n 14 "$OUT/logs/analyze.log"; finish analyze $([ $rc -eq 0 ] && echo OK || echo FAIL) $(( $(date +%s) - t0 )) "$st"
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ archive
if wants package; then
  log "== package"
  python3 - "$OUT" "$KGS" "$HANDLE" "$MAX_HOURS" "$BATCH" "$SEED" << 'EOF'
import json, sys, platform, hashlib, glob, subprocess, datetime, os
out, kgs, handle, hours, batch, seed = sys.argv[1:7]
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
code = {os.path.relpath(f): sha(f) for f in sorted(glob.glob("nsrag/*.py"))}
proto = "docs/Protocole_v24_declare_avant_execution.md"
man = {"finished_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "kgs": kgs.split(), "model_handle": handle, "max_hours": hours, "batch_requested": batch, "seed": seed, "python": platform.python_version(),
       "code_sha256": hashlib.sha256(json.dumps(code, sort_keys=True).encode()).hexdigest(), "protocol_sha256": sha(proto) if os.path.exists(proto) else None, "files": code}
try: man["gpu"] = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
except Exception: pass
json.dump(man, open(out + "/RUN_MANIFEST.json", "w"), indent=1)
EOF
  rm -f "$OUT.tar.gz"; tar --exclude='*.tmp' -czf "$OUT.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")"
  if [ -s "$OUT.tar.gz" ]; then sha256sum "$OUT.tar.gz"; ls -l "$OUT.tar.gz" | awk '{print $5" octets"}'; log "SEND: $OUT.tar.gz   (or: analysis/V24_REPORT.md + PILOT_REPORT.json + STATUS.tsv + build/BUILD_REPORT_*.json)"
  else log "ERROR: the archive $OUT.tar.gz was NOT created; the results are intact in $OUT (send analysis/V24_REPORT.md, PILOT_REPORT.json, STATUS.tsv, build/BUILD_REPORT_*.json)"; fi
fi
log "== done"
