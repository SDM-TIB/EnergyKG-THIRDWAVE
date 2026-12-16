# Reproducibility

The material has two parts: this branch (code, protocols, freeze documents, small results) and a Figshare package (inputs, prompts, answers, scores, analyses and logs). [`ARTIFACT_INVENTORY.csv`](ARTIFACT_INVENTORY.csv) lists its 75 archives with their SHA-256. Three levels are offered; each needs less than the next. A script being present does not mean that the experiment was rerun independently.

## Setup

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r trace/requirements.txt matplotlib
# download the Figshare item https://doi.org/10.6084/m9.figshare.35342074 and unpack it into PACKAGE/ (folders freeze_v1.5/ and post_freeze/)
```

## Level 1: check (no GPU, minutes)

```bash
python3 trace/scripts/verify_package.py PACKAGE
(cd PACKAGE/freeze_v1.5 && sha256sum -c "$OLDPWD/trace/results_freeze/2026-11-23/MANIFEST_SHA256.txt")
python3 -I scripts/check_prompts.py PACKAGE/freeze_v1.5/02_entrees/ic_prompts_*.jsonl
```

The first command checks every archive of the inventory, the second the 67 files of the signed freeze of 23 November 2026, the third the 44,954 frozen prompts against the prompt code of this branch.

## Level 2: recompute from frozen outputs (no GPU, under one hour)

[`EXPERIMENTS.md`](EXPERIMENTS.md) gives, for each experiment, the input files, the script and the output files. Examples:

```bash
P=PACKAGE/freeze_v1.5
PACKAGE=PACKAGE bash scripts/make_figures.sh                     # all plots (preliminary study, controlled distractors)
python3 -I trace/results_freeze/2026-11-23/checks/cl11_v79.py $P/03_campagne/SCORING_v79 $P/04_descriptif   # answers without the answer in context
python3 -I trace/campaign/classify_contrasts.py DECISIONS.json CONTRASTS.json OUT.json                     # confirmatory contrasts
python3 -I trace/campaign/bridge_preliminary_frozen.py preliminary/results $P/03_campagne/SCORING_v79 $P/05_exploratoire $P/04_descriptif   # bridge between the two studies
python3 -I trace/scripts/check_resources_register.py RESOURCES_v27.csv LOGS_DIR                           # compute totals
```

Names in capitals are files of the unpacked archives; each script states its inputs in its header. The claim matrices record each verification: `trace/results_freeze/2026-11-23/claim_evidence_matrix_v7.csv` (34 claims at the freeze) and the matrix of the closure package `post_freeze/gel_v1_6.zip` (123 claims).

## Level 3: rerun (GPU)

The frozen study ran on NVIDIA T4 GPUs ([`docs/ENVIRONMENT.md`](docs/ENVIRONMENT.md): versions and SHA-256 of the model weights).

1. Place the graphs, rules and shapes as described in [`data/README.md`](data/README.md) and check their SHA-256.
2. Build questions, candidates and prompts with `trace/nsrag/v24.py` and `trace/campaign/build_g6_prompts.py`; the builder compares the regenerated prompts with `prompt_index_<KG>.jsonl`.
3. Run the readers with `trace/campaign/run_campaign.py` and score with `trace/campaign/score_campaign.py`; compare with `freeze_v1.5/03_campagne/`.
4. Analyses without a reader (`trace/experiments/E-AV_availability`, `E-AV2_two_hops`, `E-GP_heads_by_stratum`, `E-P_ranking_losses`, `E-R-lite_operators`, `E-V-lite_differential_validation`) need no GPU.
5. The preliminary study is rerun from `preliminary/` (see its README).

4-bit inference on another GPU, driver or library version can change a small number of greedy generations: rerun outputs are compared with the frozen outputs, not assumed equal. Campaigns A and B of the preliminary study already differ on three Llama conditions (`preliminary/docs/KNOWN_LIMITATIONS.md`, item 12).

## Compute

The logged runs used 41.29 T4-hours for 98,504 prompts, and 33.97 CPU-hours over 42 runs (register `RESOURCES_v27.csv`, closure package v1.6). Six v78 arms (11,107 prompts) were not logged and are outside these totals. The 51 logs cited by the register are in `LOGS_RESSOURCES_v27.zip`; `trace/scripts/check_resources_register.py` checks their hashes and recomputes the totals from the seconds of the register.
