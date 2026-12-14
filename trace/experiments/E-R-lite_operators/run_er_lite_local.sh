#!/usr/bin/env bash
# E-R-lite, execution locale CPU (aucun LLM). Protocole PROTOCOLE_ER_EC2R1_v1.md, section 2.
# Renseigner les chemins ci-dessous, puis : bash run_er_lite_local.sh   (YAGO3-10 puis DB100K ; FrenchRoyalty deja fait, peut etre refait pour controle)
set -euo pipefail
X=/media/hamza/multimedia/Hanovre/RAPATRIEMENT_VM_v2/extract
S="${S:?definir S : dossier contenant G6_OUT_v77/ et build/ (celui utilise pour E-U-lite)}"
N="${N:-$HOME/EF_POSTHOC/nsrag_v22}"
OUT="${OUT:-$HOME/ER_LITE_OUT_$(date -u +%Y%m%dT%H%M%SZ)}"; mkdir -p "$OUT"
KGS="${KGS:-YAGO3-10 DB100K}"
graph() { case "$1" in FrenchRoyalty) echo "$X/EnergyKG-THIRDWAVE/data/KG/FrenchRoyalty/french_royalty.nt";; *) echo "$X/EnergyKG-THIRDWAVE/data/KG/$1/$1.nt";; esac; }
cd "$(dirname "$0")"; sha256sum -c SHA256SUMS
python3 -c "import numpy, scipy; print('numpy', numpy.__version__, 'scipy', scipy.__version__)"
for kg in $KGS; do
  TQ=$(find "$X" "$HOME" -path "*artifacts/$kg/test_questions.json" 2>/dev/null | head -1 || true)
  echo "== $kg  graphe $(graph "$kg")  test_questions: ${TQ:-absent (ORIG approche, la porte le signale)}"
  extra=(); if [ -n "$TQ" ]; then extra=(--test-questions "$TQ"); fi
  rc=0; python3 -I er_lite.py --name "$kg" --kg-nt "$(graph "$kg")" --frozen-dir "$S/G6_OUT_v77" --build "$S/build" --nsrag-pkg "$N" --out "$OUT" "${extra[@]}" > "$OUT/er_lite_$kg.log" 2>&1 || rc=$?
  tail -n 40 "$OUT/er_lite_$kg.log"; echo "== $kg code retour $rc (0 porte passee, 2 porte echouee)"
  if [ $rc -eq 0 ]; then
    python3 -I build_er_prompts.py --kg "$kg" --frozen-dir "$S/G6_OUT_v77" --contexts "$OUT/ER_CONTEXTS_$kg.jsonl" --retriever RELFIRST --out "$OUT/ER_PROMPTS" | tail -n 20
  fi
done
(cd "$OUT" && sha256sum $(find . -type f ! -name SHA256SUMS | sort) > SHA256SUMS)
tar czf "$OUT.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")" && sha256sum "$OUT.tar.gz"
