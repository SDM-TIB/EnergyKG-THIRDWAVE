# Runbook A2 (VM) — G0 (E0), O (E6), v24 bridge, then Qwen2.5-3B completion. No signature required.
Variables (adapt if needed):
```
BASE=~/consrag_v12; PKG=~/consrag_v12_v15_run/CoNSRAG_frozen_integrated_campaign_v1.5; NSRAG=~/nsrag_new9/nsrag_v22
H=pengzhengcurtis/qwen2.5-3b-instruct/PyTorch/default/1; BUILD=/home/admhamza/v24_run/build
G6=$BASE/G6_OUT_v79; FRZ=$BASE/FREEZE_v79; PIL=$BASE/PILOT_SET_v79; PO=$BASE/PILOT_OUT_v79; CO=$BASE/CAMPAIGN_OUT_v79
```
1. Freeze (hashes of the package, G6_OUT_v79 and the amendment/protocol):
```
mkdir -p $FRZ && cp -r $G6 $FRZ/ && cp -r $PKG $FRZ/package && cp $PKG/CoNSRAG_Integrated_Campaign_Protocol_v1.5.md $PKG/AMENDMENT_A2_COMPLETION.md $FRZ/
(cd $FRZ && find . -type f ! -name SHA256SUMS ! -path '*/__pycache__/*' | sort | xargs sha256sum > SHA256SUMS && wc -l SHA256SUMS && sha256sum -c SHA256SUMS | grep -vc ': OK')   # last number must be 0
sha256sum $FRZ/SHA256SUMS
```
2. Pilot of the new arms only (same 50 qids per KG as the v78 pilot), batch 1, 128 tokens:
```
python3 -E $PKG/make_pilot_set.py $G6 $PIL --arms=G0,O,G1v24,N1v24
python3 -E $PKG/prepare_note.py $FRZ $H $BASE/NOTE_PILOT_v79.md --batch 1 --max-new-tokens 128 --amendment "A2: pilot of G0,O,G1v24,N1v24"
nohup python3 -E $PKG/run_pilot.py $PIL $PO $NSRAG $H --note $BASE/NOTE_PILOT_v79.md --batch 1 --max-new-tokens 128 > $BASE/pilot_v79.log 2>&1 &
```
(600 prompts; when finished: `cat $PO/PILOT_REPORT.json`.)
3. If `technical_acceptance` is true: campaign note, then run ONLY the new prompts by resuming from the v78 answers (copied, not modified):
```
mkdir -p $CO && cp $BASE/CAMPAIGN_OUT_v78/campaign_answers_*.jsonl $CO/
python3 -E $PKG/prepare_note.py $FRZ $H $BASE/NOTE_CAMPAIGN_v79.md --batch 1 --max-new-tokens 128 --campaign $PO/PILOT_REPORT.json
nohup python3 -E $PKG/run_campaign.py $G6 $CO $NSRAG $H --note $BASE/NOTE_CAMPAIGN_v79.md --freeze $FRZ --pilot-out $PO --max-new-tokens 128 > $BASE/campaign_v79.log 2>&1 &
```
The first log line per KG must show `done` ≈ the v78 count and `to do` ≈ 3941 / 1460 / 5994.
4. Scoring (unchanged script) and metrics with the A2 contrasts:
```
python3 -E $PKG/score_campaign.py $G6 $CO $BUILD $NSRAG $BASE/SCORING_v79 --family $PKG/FAMILY_CONFIRMATORY_v1.5.json --g5-dir $BASE/G3G5_OUT_v77
python3 -E $PKG/report_metrics.py $G6 $CO $BUILD $NSRAG $BASE/METRICS_v79 --a2
```
Records: this runbook, the freeze SHA256SUMS, the two notes, PILOT_REPORT.json, repeat_audit_*.jsonl, SCORING_REPORT.json, METRICS_REPORT.json, A2_CONTRASTS.md.
