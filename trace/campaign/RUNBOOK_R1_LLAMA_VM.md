# Runbook R1 (VM) — Llama-3.1-8B-Instruct, 8 arms. No signature required.
0. Model (fill once; the handle is the Kaggle-cache path under ~/.cache/kagglehub/models, or set NSRAG_MODEL_PATH to a local directory with config.json):
```
ls ~/.cache/kagglehub/models/*/*/* 2>/dev/null | head ; nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv
python3 -c "import json;print(json.load(open('$NSRAG_MODEL_PATH/config.json'))['architectures'])"   # only if NSRAG_MODEL_PATH is used
```
Variables:
```
BASE=~/consrag_v12; PKG=~/consrag_v12_v15_run/CoNSRAG_frozen_integrated_campaign_v1.5; NSRAG=~/nsrag_new9/nsrag_v22; BUILD=/home/admhamza/v24_run/build
H=danbth/llama-3-1-8b-instruct/Transformers/default/1      # found in ~/.cache/kagglehub/models (4 safetensors shards, LlamaForCausalLM)
READER="Llama-3.1-8B-Instruct (Kaggle danbth/llama-3-1-8b-instruct), 4-bit NF4"
G6=$BASE/G6_OUT_v79; FRZ=$BASE/FREEZE_R1_v79; PIL=$BASE/PILOT_SET_R1; PO=$BASE/PILOT_OUT_R1; CO=$BASE/CAMPAIGN_OUT_R1_llama
ARMS=G1,N1,PL,PS,SA,SP,G0,O
```
1. Freeze R1 (package + prompts + protocols):
```
mkdir -p $FRZ && cp -r $G6 $FRZ/ && cp -r $PKG $FRZ/package
cp $PKG/CoNSRAG_Integrated_Campaign_Protocol_v1.5.md $PKG/AMENDMENT_A2_COMPLETION.md $PKG/REPLICATION_LLAMA31_8B_PROTOCOL_R1_DRAFT.md $FRZ/
(cd $FRZ && find . -type f ! -name SHA256SUMS ! -path '*/__pycache__/*' | sort | xargs sha256sum > SHA256SUMS && sha256sum -c SHA256SUMS | grep -vc ': OK')   # must print 0
sha256sum $FRZ/SHA256SUMS
```
2. Pilot (same 50 qids per KG, 8 arms = 1 200 prompts), batch 1, 128 tokens:
```
python3 -E $PKG/make_pilot_set.py $G6 $PIL --arms=$ARMS | tail -3
python3 -E $PKG/prepare_note.py $FRZ $H $BASE/NOTE_PILOT_R1.md --batch 1 --max-new-tokens 128 --amendment "R1: Llama-3.1-8B-Instruct, 8 arms" --reader "$READER" --pilot-arms $ARMS
nohup python3 -E $PKG/run_pilot.py $PIL $PO $NSRAG $H --note $BASE/NOTE_PILOT_R1.md --batch 1 --max-new-tokens 128 > $BASE/pilot_R1.log 2>&1 &
```
Check at once (after ~3 min) that the backend is 4-bit; if it says fp16 the 8B model does not fit the T4 and the run must be stopped (`pkill -f run_pilot.py`):
`grep -m1 "model directory" $BASE/pilot_R1.log; python3 -c "import json;print(json.load(open('$PO/PILOT_RUN_CONFIG.json'))['backend_kind'])"` → must print `gpu-4bit`.
When finished: `cat $PO/PILOT_REPORT.json` and check `rendered_template_head` in `$PO/PILOT_RUN_CONFIG.json` (the Llama-3.1 template adds a fixed date line; it is recorded). Stop here if a threshold fails.
3. Campaign (only if technical_acceptance is true):
```
mkdir -p $CO
python3 -E $PKG/prepare_note.py $FRZ $H $BASE/NOTE_CAMPAIGN_R1.md --batch 1 --max-new-tokens 128 --campaign $PO/PILOT_REPORT.json --reader "$READER" --campaign-arms "$ARMS"
nohup python3 -E $PKG/run_campaign.py $G6 $CO $NSRAG $H --note $BASE/NOTE_CAMPAIGN_R1.md --freeze $FRZ --pilot-out $PO --max-new-tokens 128 --arms $ARMS > $BASE/campaign_R1.log 2>&1 &
sleep 90; head -6 $BASE/campaign_R1.log
```
4. Scoring and metrics (unchanged scripts):
```
python3 -E $PKG/score_campaign.py $G6 $CO $BUILD $NSRAG $BASE/SCORING_R1 --family $PKG/FAMILY_CONFIRMATORY_v1.5.json --g5-dir $BASE/G3G5_OUT_v77 --arms $ARMS
python3 -E $PKG/report_metrics.py $G6 $CO $BUILD $NSRAG $BASE/METRICS_R1 --a2 --arms $ARMS
```
