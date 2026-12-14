#!/usr/bin/env bash
# E-D local CPU : disponibilite de la reponse dans le graphe avant budget. Aucun LLM.
set -euo pipefail
X="${X:?Definir X vers le dossier extract contenant EnergyKG-THIRDWAVE/}"
S="${S:?Definir S vers le dossier contenant G6_OUT_v77/ et build/}"
N="${N:-$HOME/EF_POSTHOC/nsrag_v22}"
PKG_DIR="${PKG_DIR:-$HOME/ED_LOCAL_v1/ED_LOCAL_v1}"
TQ_ROOT="${TQ_ROOT:-}"
KGS="${KGS:-FrenchRoyalty YAGO3-10 DB100K}"
OUT="${OUT:-$HOME/ED_OUT_$(date -u +%Y%m%dT%H%M%SZ)}"
cd "$PKG_DIR"; sha256sum -c SHA256SUMS
test -d "$S/G6_OUT_v77" && test -d "$S/build" && test -d "$N/nsrag" || { echo "ERREUR: S ou N incorrect"; exit 2; }
mkdir -p "$OUT"
graph() { case "$1" in
  FrenchRoyalty) echo "$X/EnergyKG-THIRDWAVE/data/KG/FrenchRoyalty/french_royalty.nt" ;;
  YAGO3-10) echo "$X/EnergyKG-THIRDWAVE/data/KG/YAGO3-10/YAGO3-10.nt" ;;
  DB100K) echo "$X/EnergyKG-THIRDWAVE/data/KG/DB100K/DB100K.nt" ;; esac; }
for kg in $KGS; do
 G="$(graph "$kg")"; test -s "$G" || { echo "GRAPHE ABSENT: $G"; exit 2; }
 EXTRA=(); if [ -n "$TQ_ROOT" ]; then TQ="$TQ_ROOT/$kg/test_questions.json"; test -s "$TQ" || { echo "absent: $TQ"; exit 2; }; EXTRA=(--test-questions "$TQ"); fi
 echo "===== $kg ====="
 set +e
 python3 -I er_dispo.py --name "$kg" --kg-nt "$G" --frozen-dir "$S/G6_OUT_v77" --build "$S/build" --nsrag-pkg "$N" --out "$OUT" "${EXTRA[@]}" > "$OUT/ed_${kg}.log" 2>&1
 RC=$?; set -e
 tail -n 40 "$OUT/ed_${kg}.log"; echo "Code retour E-D $kg: $RC (0=porte passee; 2=porte echouee)"
done
(cd "$OUT" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
tar czf "${OUT}.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")"; sha256sum "${OUT}.tar.gz"; echo "SORTIES: $OUT"
