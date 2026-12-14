#!/usr/bin/env bash
# Read-only diagnostic of the VM: HOW the LLM is served, WHICH code runs the campaign (v20 repository or nsrag), and the PROVENANCE of the AMIE 3 rules (for M3).
# It changes nothing, installs nothing, never prints the VALUE of a key or token (only whether the variable is set), and writes everything to one report.
#   bash examples/vm_diagnostic.sh                       -> ~/vm_diagnostic.txt
#   CAMPAIGN_DIR=~/EnergyKG-THIRDWAVE0 RS="$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state" bash examples/vm_diagnostic.sh
# Every section says what it found AND what it could not find: "NOT FOUND" is information, not an error.
OUT="${OUT:-$HOME/vm_diagnostic.txt}"; : > "$OUT"
say()  { printf '%s\n' "$*" | tee -a "$OUT" >/dev/null; }
sec()  { say ""; say "=================== $* ==================="; }
run()  { say "\$ $*"; { eval "$@" 2>&1 | head -${LINES_MAX:-25}; } | tee -a "$OUT" >/dev/null; }
have() { command -v "$1" >/dev/null 2>&1; }
CAMPAIGN_DIR="${CAMPAIGN_DIR:-$(ls -d "$HOME"/EnergyKG-THIRDWAVE* 2>/dev/null | head -1)}"
RS="${RS:-}"

sec "0. When and where"
run "date -u +%FT%TZ; uname -srm; nproc; free -g | sed -n 1,2p"
run "df -h \"$HOME\" | tail -1"

sec "1. GPU"
if have nvidia-smi; then run "nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version --format=csv"; else say "NOT FOUND: nvidia-smi (no NVIDIA driver visible)"; fi

sec "2. Python environment (versions that decide how the model is loaded)"
run "python3 -V; which python3"
run "python3 -m pip list 2>/dev/null | grep -i -E '^(torch|transformers|bitsandbytes|accelerate|vllm|kagglehub|requests|pandas|numpy|rdflib|scikit-learn|llama[-_]cpp|ollama|openai) '"

sec "3. Is an LLM SERVER running? (vLLM / Ollama / text-generation / llama.cpp / uvicorn)"
run "ps -eo pid,etime,args | grep -i -E 'vllm|ollama|text-generation|llama|uvicorn|tgi' | grep -v grep | cut -c1-200"
if have ss; then run "ss -ltnp 2>/dev/null | grep -E ':(8000|8080|11434|5000|8001) ' | cut -c1-160"; fi
for u in "http://localhost:8000/v1/models" "http://localhost:11434/api/tags"; do
  if have curl; then say "\$ curl -s -m 3 $u"; r=$(curl -s -m 3 "$u" 2>/dev/null | head -c 400); say "${r:-NOT REACHABLE}"; fi
done

sec "4. How v20 is told to run the model (variable NAMES; a key is reported only as set / not set)"
for v in LLM_BACKEND MODEL_TO_RUN API_BASE_URL API_MODEL_NAME DATASET_TO_RUN RETRIEVER_TO_RUN PROTOCOL_VERSION DATA_ROOT_OVERRIDE CUDA_VISIBLE_DEVICES PYTHONHASHSEED COPCA_BRINK_ROOT; do
  say "$v=${!v:-<unset>}"; done
say "LLM_API_KEY: $( [ -n "${LLM_API_KEY:-}" ] && echo 'set (value not shown)' || echo 'not set' )"
say "(v20 default when LLM_BACKEND is unset: LOCAL transformers, models Qwen2.5-3B and Llama-3.1-8B, weights from Kaggle through kagglehub, 4-bit when a GPU is present)"
run "find \"$HOME\"/.cache/kagglehub/models -maxdepth 5 -type d 2>/dev/null | head -14; du -sh \"$HOME\"/.cache/kagglehub 2>/dev/null"
say "(v20 expects BOTH handles: Qwen2.5-3B = pengzhengcurtis/..., Llama-3.1-8B = danbth/llama-3-1-8b-instruct/...; a missing one means that model must be downloaded again)"
run "du -x -h --max-depth=1 \"$HOME\" 2>/dev/null | sort -h | tail -8"

sec "5. WHICH code runs the campaign: v20 repository or nsrag?"
say "campaign repository guessed: ${CAMPAIGN_DIR:-NOT FOUND}"
if [ -n "$CAMPAIGN_DIR" ] && have git; then run "git -C \"$CAMPAIGN_DIR\" log -1 --format='%H %ad %s' 2>&1; git -C \"$CAMPAIGN_DIR\" status --short 2>&1 | head -8"; fi
say "-- the campaign root named by COPCA_BRINK_ROOT (the run_state of v20 lives under it)"
if [ -n "${COPCA_BRINK_ROOT:-}" ] && [ -d "$COPCA_BRINK_ROOT" ]; then
  run "ls -la \"$COPCA_BRINK_ROOT\" | head -20"
  if have git; then run "git -C \"$COPCA_BRINK_ROOT\" log -1 --format='%H %ad %s' 2>&1; git -C \"$COPCA_BRINK_ROOT\" status --short 2>&1 | head -6"; fi
  run "find \"$COPCA_BRINK_ROOT\" -maxdepth 3 -type f \\( -name 'main.py' -o -name 'run*.py' -o -name 'run*.sh' -o -name '*.ipynb' \\) 2>/dev/null | head -12"
  M="$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state/artifacts/v20/V20_PROTOCOL_MANIFEST.json"
  if [ -f "$M" ]; then say "-- V20_PROTOCOL_MANIFEST.json ($(wc -c < "$M") bytes), first lines:"; LINES_MAX=70 run "python3 -m json.tool \"$M\" 2>/dev/null | head -70"; else say "NOT FOUND: $M"; fi
fi
say "-- python processes now running and the directory each one runs from:"
for pid in $(pgrep -f 'python' 2>/dev/null | head -12); do printf '%s  cwd=%s  %s\n' "$pid" "$(readlink /proc/$pid/cwd 2>/dev/null)" "$(tr '\0' ' ' < /proc/$pid/cmdline 2>/dev/null | cut -c1-150)" | tee -a "$OUT" >/dev/null; done
say "-- shell history: how the experiments were launched (last matches)"
run "grep -h -E 'main.py|nsrag|run_audit_batch|v20|MODEL_TO_RUN|LLM_BACKEND' \"$HOME\"/.bash_history 2>/dev/null | tail -15 | cut -c1-200"
say "-- is nsrag installed / where?"
for d in "$HOME"/nsrag_new/nsrag_v22 "$HOME"/nsrag_v22; do [ -d "$d/nsrag" ] && run "cd \"$d\" && python3 -c \"import nsrag; print('nsrag importable from', nsrag.__file__)\" 2>&1 | head -2"; done
say "(nsrag is NOT a pip package: it runs from its own directory, so a failed import elsewhere is normal)"
run "ls -d \"$HOME\"/nsrag* 2>/dev/null"
if [ -n "$RS" ]; then
  say "-- run_state: $RS"
  run "ls \"$RS\" | head; ls \"$RS\"/checkpoints/v20 2>/dev/null | head"
  run "find \"$RS\" -maxdepth 4 -iname '*manifest*' 2>/dev/null | head -8"
  run "find \"$RS\" -name 'E2_*.jsonl' 2>/dev/null | head -3"
else say "RS not given: pass RS=\"\$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state\" to inspect the recorded run"; fi

sec "6. AMIE 3 provenance (M3): what can and cannot be recovered"
if have java; then run "java -version 2>&1 | head -2"; else say "NOT FOUND: java"; fi
run "find \"$HOME\" /opt /usr/local -maxdepth 5 \\( -iname '*amie*.jar' -o -iname '*amie*' -type d \\) 2>/dev/null | head -8"
run "grep -h -i -E 'amie|minpca|minhc|maxad|\\.jar' \"$HOME\"/.bash_history 2>/dev/null | tail -10 | cut -c1-220"
if [ -n "$CAMPAIGN_DIR" ]; then
  run "ls -la \"$CAMPAIGN_DIR\"/data/Rules 2>/dev/null"
  say "-- NOTE: the row count includes any AMIE footer lines; a header that differs between files means a different export pipeline or AMIE version"
  say "-- header of each rule file (the AMIE 3 output format: Body, Head, Head Coverage, Std_Confidence, PCA_Confidence, Positive Examples, Body size, PCA Body size, Functional_variable)"
  for f in "$CAMPAIGN_DIR"/data/Rules/*.csv; do [ -f "$f" ] && say "$(basename "$f"): $(head -1 "$f" | tr -d '\r') | rules: $(( $(wc -l < "$f") - 1 )) | lowest PCA confidence: $(python3 - "$f" << 'PY'
import sys, pandas as pd
try:
    d = pd.read_csv(sys.argv[1]); c = next(x for x in d.columns if x.lower().replace(' ', '_') == 'pca_confidence'); print(round(float(pd.to_numeric(d[c], errors='coerce').min()), 4))
except Exception as e: print('unreadable', e)
PY
)"; done
  say "-- SHA-256 of the rule files and of the knowledge graphs (the fingerprints M3 needs)"
  say "\$ sha256sum <rule files> <knowledge graphs>   (hash, then the file name; nothing is truncated)"; for f in "$CAMPAIGN_DIR"/data/Rules/*.csv "$CAMPAIGN_DIR"/data/KG/*/*.nt; do [ -f "$f" ] && say "$(sha256sum "$f" | cut -c1-64)  ${f#$CAMPAIGN_DIR/}"; done
fi
say ""
say "WHAT THIS CANNOT SHOW: a historical AMIE command that was never recorded.  If no jar, no history line and no log is found above, the original parameters (-minpca, -minhc, -maxad, -mins, ...) are NOT RECOVERABLE from this machine:"
say "they must be asked of the authors of CoPCA / BRINK, and a re-run can only establish a NEW, reproducible protocol; it does not prove the old rules were produced with the same parameters."
say ""; say "report written to $OUT"
echo "report written to $OUT"
