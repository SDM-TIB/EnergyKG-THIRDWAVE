#!/usr/bin/env bash
# Natural audit WITHOUT any LLM on the three graphs (CPU only, read-only).  Each graph is audited independently with its OWN official shape file, UNMODIFIED.
# DB100K: only MusicianBandShape (the one admitted by the shape audit, as in the first audit).  FrenchRoyalty and YAGO3-10: ALL shapes of the file, reported PER SHAPE
# (restrict afterwards to an admitted subset from NATURAL_AUDIT_candidates_<KG>.csv: column shapes_flagged; no shape is added, removed or edited here).
#   CHECK=1 bash examples/run_natural_audit_multi.sh      # paths/config only, nothing computed
#   cd ~/nsrag_new9/nsrag_v22 && export RS="$COPCA_BRINK_ROOT/campaigns/v20_natural/run_state" && nohup bash examples/run_natural_audit_multi.sh > ~/audit_multi.out 2>&1 &
# Environment: RS (required) OUT (~/natural_audit_multi) KGS ("FrenchRoyalty YAGO3-10"; DB100K was done: add it to re-run) SETS_<KG> (default "ORIG EXT") N_EXT 1000 SEED 42 CHECK EXTERNAL_DATA E8DIR TOOLS
set -u
cd "$(dirname "$0")/.." || exit 1
OUT="${OUT:-$HOME/natural_audit_multi}"; KGS="${KGS:-FrenchRoyalty YAGO3-10}"; N_EXT="${N_EXT:-1000}"; SEED="${SEED:-42}"
DATA="${EXTERNAL_DATA:-$HOME/EnergyKG-THIRDWAVE0/data}"; REPO="${REPO:-$HOME/EnergyKG-THIRDWAVE}"; TOOLS="${TOOLS:-$REPO/tools}"; E8DIR="${E8DIR:-$TOOLS/E8_CSV}"
log() { echo "$(date -u +%FT%TZ)  $*"; }
kgfile() { case "$1" in FrenchRoyalty) echo "$DATA/KG/FrenchRoyalty/french_royalty.nt";; *) echo "$DATA/KG/$1/$1.nt";; esac; }
shapesfile() { for f in "$DATA/Constraints/$1/$1.ttl" "$DATA/Constraints/$1/db100k.ttl" "$DATA/Constraints/$1/french_royalty.ttl"; do [ -f "$f" ] && { echo "$f"; return; }; done; echo "$DATA/Constraints/$1/$1.ttl"; }
e8file() { for d in "$E8DIR" "$TOOLS/E8_CSV" "$HOME/E8_CSV"; do f="$d/E8_PCA_valid_invalid_$1.csv"; [ -f "$f" ] && { echo "$f"; return; }; done; echo "$HOME/E8_CSV/E8_PCA_valid_invalid_$1.csv"; }
shapenames() { case "$1" in DB100K) echo "MusicianBandShape";; *) echo "";; esac; }          # empty = every shape of the official file
setsof() { v="SETS_${1//-/_}"; echo "${!v:-ORIG EXT}"; }
ncap() { case "$1" in YAGO3-10) echo "400 300";; DB100K) echo "1000 100";; *) echo "1000 300";; esac; }
[ -n "${RS:-}" ] || { echo "RS must point to the v20 run_state"; exit 1; }
bad=0; mkdir -p "$OUT/logs"
for kg in $KGS; do
  for f in "$(kgfile "$kg")" "$(shapesfile "$kg")" "$(e8file "$kg")" "$RS/artifacts/$kg/groundings_E2.json" "$RS/artifacts/$kg/test_questions.json"; do [ -f "$f" ] && echo "ok       $f" || { echo "MISSING  $f"; bad=1; }; done
done
[ $bad -eq 0 ] || { echo "STOP: a required input is missing (nothing was computed)"; exit 1; }
df -BG --output=avail "$HOME" | tail -1
if [ -n "${CHECK:-}" ]; then echo "CHECK passed: $KGS  sets: $(for k in $KGS; do echo -n "$k=[$(setsof $k)] "; done)"; exit 0; fi
for kg in $KGS; do
  sha256sum "$(kgfile "$kg")" "$(shapesfile "$kg")" "$(e8file "$kg")" "$RS/artifacts/$kg/groundings_E2.json" "$RS/artifacts/$kg/test_questions.json" > "$OUT/inputs_$kg.sha256" 2>/dev/null
  set -- $(ncap "$kg"); sn="$(shapenames "$kg")"; sa=""; [ -n "$sn" ] && sa="--shape-names $sn"
  log "== $kg (sets: $(setsof "$kg"); shapes: ${sn:-ALL})"
  python3 -m nsrag.cli natural-audit --name "$kg" --kg "$(kgfile "$kg")" --e8 "$(e8file "$kg")" --artifacts "$RS/artifacts/$kg" --shapes "$(shapesfile "$kg")" $sa --sets "$(setsof "$kg")" --n-ext "$N_EXT" --n-rnd "$1" --cap-rnd "$2" --seed "$SEED" --out "$OUT" > "$OUT/logs/audit_$kg.log" 2>&1
  rc=$?; tail -n 12 "$OUT/logs/audit_$kg.log" | cut -c1-200; [ $rc -eq 0 ] && log "$kg OK" || log "$kg FAILED (rc=$rc), see $OUT/logs/audit_$kg.log"
done
tar -czf "$OUT.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")" && log "archive: $OUT.tar.gz"
