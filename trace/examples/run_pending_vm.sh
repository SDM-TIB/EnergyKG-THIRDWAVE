#!/usr/bin/env bash
# Everything that is still to be measured on the VM for ONE KG (CPU only): provenance sheet, shape audit under BOTH corruptions, leakage control with the exact structural counters.
#   export RS="$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state"
#   bash examples/run_pending_vm.sh DB100K            # then YAGO3-10 ; optional 2nd arg: seeds (default "42 7 11") ; 3rd: random facts (default 500)
# Paths as in run_copca_check.sh (override with REPO, TOOLS, KG_FILE, E8, SHAPES, LOG).  Output: ~/pending_<KG>/ -> send pending_<KG>.tar.gz
set -uo pipefail
KG="${1:?DB100K|YAGO3-10|FrenchRoyalty}"; SEEDS="${2:-42 7 11}"; N="${3:-500}"; AUDIT_N="${AUDIT_N:-4000}"      # the shape audit needs MANY facts (violation rates of a few %): AUDIT_N random held-out facts
REPO="${REPO:-$HOME/EnergyKG-THIRDWAVE}"; TOOLS="${TOOLS:-$REPO/tools}"; : "${RS:?export RS=.../run_state first}"
case "$KG" in DB100K) SHAPE_FILE=db100k.ttl; FREE="--free-this" ;; YAGO3-10) SHAPE_FILE=YAGO3-10.ttl; FREE="" ;; FrenchRoyalty) SHAPE_FILE=FrenchRoyalty.ttl; FREE="" ;; *) echo "KG inconnu"; exit 2 ;; esac
SHAPES="${SHAPES:-$REPO/data/Constraints/$KG/$SHAPE_FILE}"; E8="${E8:-$TOOLS/E8_CSV/E8_PCA_valid_invalid_${KG}.csv}"
LOG="${LOG:-$RS/artifacts/$KG/copca_violated_target_log_extracted.jsonl}"
KG_FILE="${KG_FILE:-$(find "$HOME" -type f \( -name "$KG.nt" -o -name "$(echo "$KG" | tr 'A-Z' 'a-z').nt" \) -size +1k 2>/dev/null | head -1)}"
OUT="${OUT:-$HOME/pending_$KG}"; mkdir -p "$OUT"; cd "$(cd "$(dirname "$0")/.." && pwd)"; export PYTHONHASHSEED=0
for v in KG_FILE E8 SHAPES LOG; do [ -f "${!v}" ] || { echo "MANQUANT $v : ${!v:-<vide>}"; exit 3; }; done
echo "== $KG : fiche de provenance du graphe"; python3 -m nsrag.cli provenance --kg "$KG_FILE" --name "$KG" > "$OUT/provenance.json" && python3 -c "import json; d=json.load(open('$OUT/provenance.json')); print({k:v for k,v in d.items() if k not in ('file','official_copca_readme')})"
for MODE in object subject; do
  echo; echo "== $KG : audit des shapes, negatifs corrompus par l'$MODE  (verdict a rapporter sous les DEUX corruptions)"
  python3 -m nsrag.cli audit-shapes --kg "$KG_FILE" --e8 "$E8" --random-heldout "$AUDIT_N" --seed 42 --shapes "$SHAPES" --corrupt $MODE $FREE --negatives-per-fact 3 --out "$OUT/audit_$MODE" 2>&1 | cut -c1-210
done
for SEED in $SEEDS; do
  echo; echo "== $KG : fuite + compteurs structurels, graine $SEED"
  python3 -m nsrag.cli leakage --kg "$KG_FILE" --e8 "$E8" --random-heldout "$N" --seed "$SEED" --shapes "$SHAPES" --copca-violated "$LOG" $FREE --out "$OUT/leakage_seed$SEED" > "$OUT/leakage_seed$SEED.txt" 2>&1
  python3 - << PY
import pandas as pd
d = pd.read_csv("$OUT/leakage_seed$SEED/LEAKAGE_DESCRIPTORS.csv").iloc[0]
g = lambda k: int(d[[c for c in d.index if c.startswith(k)][0]])
print("  >=2 candidats", int(d.queries_with_2plus_candidates), "| regles distinctes (possible)", g("2plus_candidates_with_distinct"), "| meme ensemble (impossible)", g("2plus_candidates_all_same"),
      "| rang modifie si possible", g("rank_changed_where_possible"), "| si impossible (invariant)", g("rank_changed_where_impossible"), "| statuts DeltaSHACL mixtes", g("2plus_candidates_with_mixed"), "dont parmi les impossibles", g("same_rule_set_queries"))
PY
done
echo; ( cd "$(dirname "$OUT")" && tar -czf "$OUT.tar.gz" "$(basename "$OUT")" ) && sha256sum "$OUT.tar.gz" && echo "A envoyer : $OUT.tar.gz"
