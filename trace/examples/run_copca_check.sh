#!/usr/bin/env bash
# Fidelity check of the CoPCA re-implementation, then the leakage control, for ONE knowledge graph.  CPU only (no GPU, no LLM).
#
#   export RS=$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state         # run-state holding artifacts/<KG>/copca_violated_target_log_extracted.jsonl
#   bash examples/run_copca_check.sh DB100K            # or YAGO3-10 / FrenchRoyalty ;   optional: 2nd arg = random facts (500), 3rd = rules for the quick test (100)
#
# Paths are derived from the campaign repository; override with REPO, TOOLS, KG_FILE, E8, SHAPES, LOG if yours differ.
set -euo pipefail
KG="${1:?usage: run_copca_check.sh DB100K|YAGO3-10|FrenchRoyalty [n_random] [quick_rules] [seed]}"; N="${2:-500}"; QUICK="${3:-100}"; SEED="${4:-42}"
REPO="${REPO:-$HOME/EnergyKG-THIRDWAVE}"; TOOLS="${TOOLS:-$REPO/tools}"; : "${RS:?export RS=.../run_state first}"
case "$KG" in DB100K) SHAPE_FILE=db100k.ttl ;; YAGO3-10) SHAPE_FILE=YAGO3-10.ttl ;; FrenchRoyalty) SHAPE_FILE=FrenchRoyalty.ttl ;; *) echo "unknown KG $KG"; exit 2 ;; esac
SHAPES="${SHAPES:-$REPO/data/Constraints/$KG/$SHAPE_FILE}"
E8="${E8:-$TOOLS/E8_CSV/E8_PCA_valid_invalid_${KG}.csv}"
LOG="${LOG:-$RS/artifacts/$KG/copca_violated_target_log_extracted.jsonl}"
QUESTIONS="$RS/artifacts/$KG/test_questions.json"
KG_FILE="${KG_FILE:-$(find "$HOME" -type f \( -name "$KG.nt" -o -name "$(echo "$KG" | tr 'A-Z' 'a-z').nt" -o -name "$(echo "$KG" | tr 'A-Z-' 'a-z_').nt" \) -size +1k 2>/dev/null | head -1)}"
OUT="${OUT:-$HOME/copca_check_${KG}_seed${SEED}}"; mkdir -p "$OUT"
HERE="$(cd "$(dirname "$0")/.." && pwd)"; cd "$HERE"; export PYTHONHASHSEED=0

echo "== $KG"; ok=1
for v in KG_FILE E8 SHAPES LOG; do f="${!v}"; if [ -f "$f" ]; then printf "  %-8s %s\n" "$v" "$f"; else printf "  %-8s MISSING: %s\n" "$v" "${f:-<empty: set $v>}"; ok=0; fi; done
[ "$ok" = 1 ] || { echo "Fix the missing path(s) above (export KG_FILE=/path/to/$KG.nt ...), then rerun."; exit 3; }
python3 -c "import nsrag, rdflib, pyshacl, numpy, pandas, scipy, sklearn, networkx" 2>/dev/null || { echo "Missing Python dependency: pip install -r requirements.txt  (run from $HERE)"; exit 4; }
free -g | awk 'NR==2{printf "  RAM libre : %s Go (DB100K demande plusieurs Go : le graphe est charge deux fois, en Python et en rdflib)\n",$7}'

echo; echo "== 1/3 quick fidelity test on the first $QUICK rules (also gives the timing)"
T0=$(date +%s)
python3 -m nsrag.cli verify-copca --kg "$KG_FILE" --e8 "$E8" --copca-violated "$LOG" --max-rules "$QUICK" | tee "$OUT/verify_quick.json" | python3 -c "import sys,json; d=json.load(sys.stdin); print('  rules',d['rules'],'| log entities',d['violating_entities_in_log'],'| identical share',d['share_identical'])"
DT=$(( $(date +%s) - T0 ))
TOTAL=$(python3 -c "from nsrag.rules import load_rules; print(len(load_rules('$E8')))")
echo "  duree : ${DT} s pour $QUICK regles -> estimation du calcul complet ($TOTAL regles) : environ $(( DT * TOTAL / QUICK / 60 )) min (hors chargement du graphe)"

echo; echo "== 2/3 fidelity on ALL rules  (PCA_valid / PCA_invalid must be 1.0) + where the disagreements are"
python3 -m nsrag.cli verify-copca --kg "$KG_FILE" --e8 "$E8" --copca-violated "$LOG" --dump "$OUT/verify_rules.csv" | tee "$OUT/verify_full.json" | python3 -c "
import sys, json
d = json.load(sys.stdin)
print('  identical share        :', d['share_identical'])
print('  budget exhausted rules :', d['n_budget_exhausted'], '(not counted as reproduced)')
k = d['kg_file']; print('  KG file                : raw lines', k['raw_lines'], '| entity IRIs', k['distinct_entity_iris'], 'vs local names', k['distinct_entity_local_names'],
      '| colliding entity names', k['colliding_entity_local_names'], '| colliding relation names', k['colliding_relation_local_names'], '| renamed (rel, ent)', k['renamed_relations'], k['renamed_entities'])
print('  mismatch by head relation (relation, rules, mismatching):', d['mismatch_by_head_relation'][:6])
print('  mismatch by number of body atoms:', d['mismatch_by_body_atoms'])
print('  direction of count differences (recomputed greater / smaller):', {c: (v['recomputed_greater'], v['recomputed_smaller']) for c, v in d['direction_of_count_differences'].items()})
print('  PCA_valid rules crossing tau :', d['PCA_valid_threshold_crossings_at_tau'])
"

echo; echo "== 3/3 leakage control on $N random held-out facts (seed $SEED): regimes A, X1, X2, X3, X4"
python3 -m nsrag.cli leakage --kg "$KG_FILE" --e8 "$E8" --random-heldout "$N" --seed "$SEED" --shapes "$SHAPES" --copca-violated "$LOG" --out "$OUT/leakage" | tee "$OUT/leakage.txt"
echo; echo "Done. Send $OUT/verify_full.json, $OUT/verify_rules.csv, $OUT/leakage/LEAKAGE_CONTROL.csv and $OUT/leakage/LEAKAGE_REGIME_DIFFERENCES.csv"
