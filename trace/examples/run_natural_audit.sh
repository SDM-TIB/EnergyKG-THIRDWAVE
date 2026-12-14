#!/usr/bin/env bash
# Natural audit WITHOUT any LLM (CPU only): what would the differential SHACL check do to the candidates the v24 campaign really shows?  Read-only: nothing of the v24 results is touched.
#   cd ~/nsrag_new9/nsrag_v22 && export RS="$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state" && nohup bash examples/run_natural_audit.sh > ~/audit_nat.out 2>&1 &
# Environment: RS (required: the v20 run_state with artifacts/DB100K) OUT (~/natural_audit) SETS ("EXT"; e.g. "ORIG EXT") N_EXT 1000 SEED 42 EXTERNAL_DATA E8DIR TOOLS
set -u
cd "$(dirname "$0")/.." || exit 1
OUT="${OUT:-$HOME/natural_audit}"; SETS="${SETS:-EXT}"; N_EXT="${N_EXT:-1000}"; SEED="${SEED:-42}"; KG=DB100K
DATA="${EXTERNAL_DATA:-$HOME/EnergyKG-THIRDWAVE0/data}"; REPO="${REPO:-$HOME/EnergyKG-THIRDWAVE}"; TOOLS="${TOOLS:-$REPO/tools}"; E8DIR="${E8DIR:-$TOOLS/E8_CSV}"
e8=""; for d in "$E8DIR" "$TOOLS/E8_CSV" "$HOME/E8_CSV"; do [ -f "$d/E8_PCA_valid_invalid_$KG.csv" ] && { e8="$d/E8_PCA_valid_invalid_$KG.csv"; break; }; done
[ -n "${RS:-}" ] && [ -f "$RS/artifacts/$KG/groundings_E2.json" ] || { echo "RS must point to the v20 run_state (artifacts/$KG/groundings_E2.json not found)"; exit 1; }
[ -n "$e8" ] || { echo "E8 CSV not found"; exit 1; }
mkdir -p "$OUT/logs"; df -BG --output=avail "$HOME" | tail -1
python3 -m nsrag.cli natural-audit --name "$KG" --kg "$DATA/KG/$KG/$KG.nt" --e8 "$e8" --artifacts "$RS/artifacts/$KG" --shapes "$DATA/Constraints/$KG/db100k.ttl" --shape-names MusicianBandShape --sets "$SETS" --n-ext "$N_EXT" --seed "$SEED" --out "$OUT" > "$OUT/logs/audit.log" 2>&1
rc=$?; tail -n 45 "$OUT/logs/audit.log" | cut -c1-200
[ $rc -eq 0 ] && tar -czf "$OUT.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")" && echo "archive: $OUT.tar.gz" || echo "FAILED (rc=$rc), see $OUT/logs/audit.log"
