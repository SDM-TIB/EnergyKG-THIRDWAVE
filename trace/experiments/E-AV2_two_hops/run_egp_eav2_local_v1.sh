#!/usr/bin/env bash
# E-GP (groundings, tete, preuve) et E-AV2 (deux sauts), poste local CPU. Aucun LLM.
set -euo pipefail
X="${X:?Definir X vers le dossier extract}"
S="${S:?Definir S vers le dossier contenant G6_OUT_v77/ et build/}"
N="${N:-$HOME/EF_POSTHOC/nsrag_v22}"
PKG_DIR="${PKG_DIR:-$HOME/EGP_EAV2_LOCAL_v1/EGP_EAV2_LOCAL_v1}"
ART_ROOT="${ART_ROOT:-$X/CoPCA_BRINK_GraphRAG/run_state/artifacts}"   # <KG>/groundings_E2.json, <KG>/test_questions.json
E8_DIR="${E8_DIR:-$X/EnergyKG-THIRDWAVE/tools/E8_CSV}"              # E8_PCA_valid_invalid_<KG>.csv
KGS="${KGS:-FrenchRoyalty YAGO3-10 DB100K}"
SETS="${SETS:-ORIG,EXT}"                                              # RND a part : SETS=RND
WHAT="${WHAT:-EAV2 EGP}"
OUT="${OUT:-$HOME/EGP_EAV2_OUT_$(date -u +%Y%m%dT%H%M%SZ)}"
cd "$PKG_DIR"; sha256sum -c SHA256SUMS
mkdir -p "$OUT"
graph() { case "$1" in
  FrenchRoyalty) echo "$X/EnergyKG-THIRDWAVE/data/KG/FrenchRoyalty/french_royalty.nt" ;;
  YAGO3-10) echo "$X/EnergyKG-THIRDWAVE/data/KG/YAGO3-10/YAGO3-10.nt" ;;
  DB100K) echo "$X/EnergyKG-THIRDWAVE/data/KG/DB100K/DB100K.nt" ;; esac; }
for kg in $KGS; do
 G="$(graph "$kg")"; test -s "$G" || { echo "GRAPHE ABSENT: $G"; exit 2; }
 for w in $WHAT; do
  set +e
  if [ "$w" = EAV2 ]; then
   echo "===== E-AV2 $kg ====="
   python3 -I er_dispo2.py --name "$kg" --kg-nt "$G" --frozen-dir "$S/G6_OUT_v77" --build "$S/build" --nsrag-pkg "$N" --out "$OUT" \
     --test-questions "$ART_ROOT/$kg/test_questions.json" > "$OUT/eav2_${kg}.log" 2>&1
  else
   echo "===== E-GP $kg ($SETS) ====="
   test -s "$ART_ROOT/$kg/groundings_E2.json" && test -s "$E8_DIR/E8_PCA_valid_invalid_${kg}.csv" || { echo "ENTREES E-GP ABSENTES pour $kg"; set -e; continue; }
   python3 -I ep_pool.py --pkg "$N" --kg "$kg" --nt "$G" --rules "$E8_DIR/E8_PCA_valid_invalid_${kg}.csv" --artifacts "$ART_ROOT/$kg" \
     --out "$OUT/EGP_${SETS//,/_}" --sets "$SETS" --rq2 "rq2/RQ2v2_per_question_${kg}.csv" --ed "ed/ED_DISPO_QUESTIONS_${kg}.csv" > "$OUT/egp_${kg}_${SETS//,/_}.log" 2>&1
  fi
  RC=$?; set -e
  tail -n 30 "$OUT/$( [ "$w" = EAV2 ] && echo "eav2_${kg}.log" || echo "egp_${kg}_${SETS//,/_}.log" )"
  echo "Code retour $w $kg: $RC (0=porte passee; 2=porte echouee)"
 done
done
(cd "$OUT" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
tar czf "${OUT}.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")"; sha256sum "${OUT}.tar.gz"; echo "SORTIES: $OUT"
