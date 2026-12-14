#!/usr/bin/env bash
# Rebuild the result plots from frozen files. Outputs go to plots/ (not versioned).
#   bash scripts/make_figures.sh               preliminary study (files in Git)
#   PACKAGE=/path bash scripts/make_figures.sh also the controlled-distractor plot (needs freeze_v1.5/05_exploratoire of the Figshare package)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
OUT="$ROOT/plots"
mkdir -p "$OUT"
python3 preliminary/scripts/make_figures.py preliminary/results preliminary/figures
python3 scripts/plots/plot_preliminary.py preliminary/results "$OUT"
echo "Preliminary study: preliminary/figures/*.png, plots/preliminary_conditions.pdf and its values in JSON"

if [ -n "${PACKAGE:-}" ]; then
  X="$PACKAGE/freeze_v1.5/05_exploratoire"
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  tar -xzf "$X/ec2_run.tar.gz" -C "$TMP" ec2_run/ec/analysis/EC_RESULTS.csv
  unzip -q -o "$X/EC2_LLAMA_20261119T091913Z.zip" -d "$TMP"
  LL="$(find "$TMP" -path '*ec2_analysis_llama/EC_RESULTS.csv' | head -n 1)"
  python3 scripts/plots/plot_distractors.py "$TMP/ec2_run/ec/analysis/EC_RESULTS.csv" "$LL" "$OUT/distractors.pdf"
  echo "Controlled distractors: plots/distractors.pdf"
else
  echo "PACKAGE not set: controlled-distractor plot skipped"
fi
