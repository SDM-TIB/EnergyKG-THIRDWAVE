#!/usr/bin/env bash
# M3 : rules learned on the complete graph against rules learned WITHOUT the ORIG test heads (docs/Protocole_M3_declare_avant_execution.md).  CPU only, no LLM.  Nothing historical is overwritten.
#   CHECK=1 bash examples/run_m3.sh                      # prerequisites only: nothing is mined
#   cd ~/nsrag_new9/nsrag_v22 && export RS="$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state" && nohup bash examples/run_m3.sh > ~/m3.out 2>&1 &
# Stages: check | prepare | mine | convert | compare | replay | package      e.g.  bash examples/run_m3.sh compare
# Environment: RS (required) OUT (~/m3_run) KGS ("FrenchRoyalty YAGO3-10 DB100K", smallest first) AMIE_JAR (~/amie/amie3.5.1.jar) JAVA_OPTS (e.g. -Xmx16g) AMIE_MAX_HOURS (6, per mining run) CAP_REPLAY (100) CHECK FORCE
set -u
cd "$(dirname "$0")/.." || exit 1
OUT="${OUT:-$HOME/m3_run}"; KGS="${KGS:-FrenchRoyalty YAGO3-10 DB100K}"; AMIE_JAR="${AMIE_JAR:-$HOME/amie/amie3.5.1.jar}"; JAVA_OPTS="${JAVA_OPTS:-}"; AMIE_MAX_HOURS="${AMIE_MAX_HOURS:-6}"; CAP_REPLAY="${CAP_REPLAY:-100}"
AMIE_PARAMS="-minhc 0.1 -minc 0.3 -minpca 0.4 -maxad 3"
DATA="${EXTERNAL_DATA:-$HOME/EnergyKG-THIRDWAVE0/data}"; REPO="${REPO:-$HOME/EnergyKG-THIRDWAVE}"; TOOLS="${TOOLS:-$REPO/tools}"; E8DIR="${E8DIR:-$TOOLS/E8_CSV}"
STAGE="${1:-all}"; mkdir -p "$OUT/stages" "$OUT/logs" "$OUT/protocol" "$OUT/mined" "$OUT/results"
log() { echo "$(date -u +%FT%TZ)  $*"; }
wants() { [ "$STAGE" = all ] || [ "$STAGE" = "$1" ]; }
done_() { [ -f "$OUT/stages/$1.ok" ] && [ -z "${FORCE:-}" ]; }
mark() { touch "$OUT/stages/$1.ok"; }
kgfile() { case "$1" in FrenchRoyalty) echo "$DATA/KG/FrenchRoyalty/french_royalty.nt";; *) echo "$DATA/KG/$1/$1.nt";; esac; }
e8file() { for d in "$E8DIR" "$TOOLS/E8_CSV" "$HOME/E8_CSV"; do f="$d/E8_PCA_valid_invalid_$1.csv"; [ -f "$f" ] && { echo "$f"; return; }; done; echo "$HOME/E8_CSV/E8_PCA_valid_invalid_$1.csv"; }
qfile() { echo "${RS:-/nonexistent}/artifacts/$1/test_questions.json"; }
[ -f docs/Protocole_M3_declare_avant_execution.md ] && cp docs/Protocole_M3_declare_avant_execution.md "$OUT/protocol/" && ( cd "$OUT/protocol" && sha256sum *.md > SHA256SUMS.txt )

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ prerequisites
if wants check; then
  bad=0; log "== prerequisites"
  [ -n "${RS:-}" ] || { echo "RS must point to the v20 run_state"; bad=1; }
  command -v java > /dev/null 2>&1 && java -version 2>&1 | head -n 1 | sed 's/^/java: /' || { echo "MISSING java (Java 9 or higher is required by AMIE 3)"; bad=1; }
  [ -f "$AMIE_JAR" ] && echo "ok       $AMIE_JAR" || { echo "MISSING  $AMIE_JAR  (https://github.com/dig-team/amie/releases/tag/v3.5.1)"; bad=1; }
  case "$(basename "$AMIE_JAR")" in *3.5.1*) ;; *) echo "WARNING: the jar name does not say 3.5.1 (the protocol targets AMIE 3.5.1)";; esac
  for kg in $KGS; do for f in "$(kgfile "$kg")" "$(e8file "$kg")" "$(qfile "$kg")"; do [ -f "$f" ] && echo "ok       $f" || { echo "MISSING  $f"; bad=1; }; done; done
  df -BG --output=avail "$HOME" | tail -1 | sed 's/^/free disk (GiB): /'
  [ $bad -eq 0 ] || { log "STOP: prerequisites missing, nothing was done"; exit 1; }
  if [ -n "${CHECK:-}" ]; then
    [ -f "$AMIE_JAR" ] && java -jar "$AMIE_JAR" -h > "$OUT/amie_help.txt" 2>&1; log "CHECK passed (amie_help.txt written). Parameters: $AMIE_PARAMS. Budget per mining run: ${AMIE_MAX_HOURS} h"; exit 0
  fi
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ AMIE inputs (the test heads are removed BEFORE mining)
if wants prepare; then
  for kg in $KGS; do done_ "prepare_$kg" && continue; log "== prepare $kg"
    python3 -m nsrag.cli m3 prepare --name "$kg" --kg "$(kgfile "$kg")" --questions-json "$(qfile "$kg")" --out "$OUT/input" > "$OUT/logs/prepare_$kg.log" 2>&1 && mark "prepare_$kg" || { log "STOP: prepare $kg failed (see $OUT/logs/prepare_$kg.log)"; exit 1; }
    tail -n 12 "$OUT/logs/prepare_$kg.log" | cut -c1-200
  done
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ AMIE 3.5.1 on the complete graph (F) and on the amputated graph (A)
if wants mine; then
  [ -n "${CHECK:-}" ] && exit 0
  java -version > "$OUT/java_version.txt" 2>&1; [ -f "$AMIE_JAR" ] && { sha256sum "$AMIE_JAR" > "$OUT/amie_jar.sha256"; java -jar "$AMIE_JAR" -h > "$OUT/amie_help.txt" 2>&1; }
  for kg in $KGS; do for lab in full amputated; do
    done_ "mine_${kg}_$lab" && continue; t0=$(date +%s); log "== AMIE $kg $lab ($AMIE_PARAMS, budget ${AMIE_MAX_HOURS} h)"
    timeout "$(python3 -c "print(int(float('$AMIE_MAX_HOURS')*3600))")" java $JAVA_OPTS -jar "$AMIE_JAR" $AMIE_PARAMS "$OUT/input/${kg}_$lab.tsv" > "$OUT/mined/raw_${kg}_$lab.txt" 2> "$OUT/logs/amie_${kg}_$lab.log" || true
    [ -d "$OUT/mined" ] || mkdir -p "$OUT/mined"
    if grep -q "=>" "$OUT/mined/raw_${kg}_$lab.txt" 2> /dev/null && grep -qi "rules mined\|Total time" "$OUT/mined/raw_${kg}_$lab.txt"; then
      mark "mine_${kg}_$lab"; log "$kg $lab done in $(( $(date +%s) - t0 )) s: $(grep -c '=>' "$OUT/mined/raw_${kg}_$lab.txt") rules"
    else
      log "STOP: AMIE did not finish for $kg $lab (time budget, memory or error); no partial rule set is used. See $OUT/logs/amie_${kg}_$lab.log"; exit 1
    fi
  done; done
fi

# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ conversion, comparison, replay
if wants convert; then
  for kg in $KGS; do for lab in full amputated; do
    python3 -m nsrag.cli m3 convert --raw "$OUT/mined/raw_${kg}_$lab.txt" --out-csv "$OUT/mined/rules_${kg}_$lab.csv" > "$OUT/logs/convert_${kg}_$lab.log" 2>&1 || { log "STOP: conversion failed ($kg $lab)"; exit 1; }
    cat "$OUT/logs/convert_${kg}_$lab.log"
  done; done
fi
if wants compare; then
  mkdir -p "$OUT/results"
  for kg in $KGS; do
    python3 -m nsrag.cli m3 compare --csv-a "$OUT/mined/rules_${kg}_full.csv" --csv-b "$OUT/mined/rules_${kg}_amputated.csv" --label-a F --label-b A --out-json "$OUT/results/compare_F_vs_A_$kg.json" > /dev/null 2>&1 && log "$kg F vs A (PRIMARY) written"
    python3 -m nsrag.cli m3 compare --csv-a "$(e8file "$kg")" --csv-b "$OUT/mined/rules_${kg}_full.csv" --label-a H --label-b F --out-json "$OUT/results/compare_H_vs_F_$kg.json" > /dev/null 2>&1 && log "$kg H vs F (tool and parameters) written"
    python3 -m nsrag.cli m3 compare --csv-a "$(e8file "$kg")" --csv-b "$OUT/mined/rules_${kg}_amputated.csv" --label-a H --label-b A --out-json "$OUT/results/compare_H_vs_A_$kg.json" > /dev/null 2>&1 && log "$kg H vs A written"
    python3 -I -c "import json,sys; r=json.load(open(sys.argv[1])); print(json.dumps({k:r[k] for k in ('all_rules','pca_ge_0.4')}, indent=1))" "$OUT/results/compare_F_vs_A_$kg.json" | cut -c1-200
  done
fi
if wants replay; then
  mkdir -p "$OUT/results"
  for kg in $KGS; do log "== replay $kg (cap $CAP_REPLAY)"
    python3 -m nsrag.cli m3 replay --kg "$(kgfile "$kg")" --questions-json "$(qfile "$kg")" --rules "H=$(e8file "$kg")" "F=$OUT/mined/rules_${kg}_full.csv" "A=$OUT/mined/rules_${kg}_amputated.csv" --cap "$CAP_REPLAY" --out-json "$OUT/results/replay_$kg.json" > "$OUT/logs/replay_$kg.log" 2>&1 || { log "replay $kg FAILED (see $OUT/logs/replay_$kg.log)"; continue; }
    tail -n 30 "$OUT/logs/replay_$kg.log" | cut -c1-200
  done
fi
if wants package; then
  python3 - "$OUT" << 'PY'
import hashlib, json, os, sys
out = sys.argv[1]; man = {}
for root, _, files in os.walk(out):
    for f in sorted(files):
        p = os.path.join(root, f)
        if p.endswith(".tsv") and "/input/" in p:
            man[os.path.relpath(p, out)] = "(input file, hash in M3_PREPARE_<KG>.json)"; continue
        h = hashlib.sha256(); h.update(open(p, "rb").read()); man[os.path.relpath(p, out)] = h.hexdigest()
json.dump({"amie_parameters": "-minhc 0.1 -minc 0.3 -minpca 0.4 -maxad 3", "files": man}, open(os.path.join(out, "M3_MANIFEST.json"), "w"), indent=1)
PY
  tar -czf "$OUT.tar.gz" -C "$(dirname "$OUT")" --exclude='input' "$(basename "$OUT")" && log "archive: $OUT.tar.gz (input TSV files excluded: they are large and reproducible from the prepare step)"
fi
log "== done"
