# Rule-guided question answering over the THIRDWAVE Energy KG (pipelines A and B)

Research code for the original Energy KG experiments comparing fine-tuning with
and without chains of thought (CoTs) under four input conditions.

## Code organisation

| Stage | Files |
| --- | --- |
| `01_amie/` | KG conversion, AMIE mining and pipeline A's additional rule filters |
| `02_sparkle/` | Rule grounding and classification |
| `03_brink/` | A's template questions, B's GPT questions, and held-out rule splits |
| `04_cots/` | Original symbolic proof renderer and shared GPT natural-language CoTs |
| `05_finetuning/` | Shared dataset preparation, QLoRA training and evaluation |
| `06_expert_evaluation/` | Ten expert questions, masked-KG SPARQL, ORKG and GraphRAG comparisons |

AMIE and SPaRKLE share their original implementations. The `PIPELINE` setting
in `config.py` selects A or B. BRINK has separate scripts because its question
construction and split procedures differ. Both experiments use the same
natural-language CoT prompt and fine-tuning code.

| Pipeline | Rules supplied to SPaRKLE | Train | Validation | Test |
| --- | ---: | ---: | ---: | ---: |
| A (frozen, templates) | 175 | 1,733 | 207 | 482 |
| B (current, GPT-5.4) | 3,242 | 4,190 | 500 | 1,172 |

## Setup

From the repository root, with Python 3.11+, Java and a virtual environment:

```bash
python -m pip install -r requirements-local.txt
python 01_amie/install_amie.py
python stage_inputs.py /path/to/original/amie_energy
```

The input staging script checks the original dataset hashes recorded in
`input_manifest.json`. It places inputs under `data/A`, `data/B` and the
corresponding stage directories in `results/A` and `results/B`. These
directories are Git-ignored. The code archive requires the original KG
and frozen experimental inputs for exact reproduction.

## Reproduce the reported training experiments

```bash
python 05_finetuning/build_packages.py
```

This reconstructs both training packages from their recorded questions,
rule splits and incomplete graphs. The packages and ZIPs are written to
`results/05_finetuning/frozen_175` and
`results/05_finetuning/current_3242`.

Inside either package, use a CUDA-enabled environment and run:

```bash
python -m pip install -r requirements_gpu.txt
python prepare_cots.py --workers 4
python run_experiments.py check
python run_experiments.py train
python run_experiments.py report
```

The CoT generator uses GPT-5.4 snapshot
`gpt-5.4-2026-03-05`. Supply `OPENAI_API_KEY` in the environment or at
the hidden prompt. Existing compatible CoT caches can be reused.
`run_training.ipynb` provides the corresponding notebook entry point.

| Setting | Input |
| --- | --- |
| S1 | Question only |
| S2 | Question and up to five background facts |
| S3 | Question and up to 60 background facts, excluding the saved proof |
| S4 | Question, saved proof and background, up to 60 facts total |

Each setting uses identical prompts for No-CoT and CoT. The respective
supervision targets are the final answer and a natural-language CoT
followed by the final answer. S4 is the oracle context condition.
Training uses Llama 3.2 3B Instruct, 4-bit QLoRA, seed 42, a sequence
limit of 8,192 tokens, a generation limit of 2,048 tokens and at most
three epochs. The scorer saves full responses and reports Hits@Hard,
macro F1, exact-set accuracy and macro precision. The full training instructions are in
[05_finetuning/README.md](05_finetuning/README.md).

## Regenerate benchmark inputs

The following commands describe the original construction stages.
For a new dataset, supply its KG and ontology in the selected data
directory. A fresh run may yield different counts; the reported A/B
runs use the frozen inputs staged above.

### A — additional rule selection, template questions

```bash
python 01_amie/nt_to_amie.py data/A/energykg.nt data/A/energykg.tsv
PIPELINE=A python 01_amie/run_amie.py
AMIE_RULES_FILE=/path/to/A/rules_filtered.tsv python 01_amie/filter_rules.py
PIPELINE=A python 02_sparkle/sparkle_amie.py
PIPELINE=A python 02_sparkle/split_sparkle_output.py
python 03_brink/build_benchmark_a.py
python 04_cots/make_question_cots.py
python 03_brink/split_rules_a.py \
  --brink-dir results/A/03_brink/benchmark \
  --cots results/A/04_cots/symbolic/cots_train.jsonl \
  --kg-nt data/A/energykg.nt \
  --ontology data/A/thirdwave_ontology.ttl \
  --output results/A/03_brink/held_out_rules
```

The symbolic CoTs are an intermediate input to A's historical split
script. The final A/B supervision uses the shared GPT CoT generator.

### B — all confidence-filtered rules, GPT questions

```bash
python 01_amie/nt_to_amie.py data/B/energykg.nt data/B/energykg.tsv
PIPELINE=B python 01_amie/run_amie.py
PIPELINE=B AMIE_RULES_FILE=/path/to/B/rules_filtered.tsv python 02_sparkle/sparkle_amie.py
PIPELINE=B python 02_sparkle/split_sparkle_output.py
python 03_brink/build_benchmark_b.py
python 03_brink/split_rules_b.py \
  --brink-dir results/B/03_brink/benchmark \
  --kg-nt data/B/energykg.nt \
  --ontology data/B/thirdwave_ontology.ttl \
  --output results/B/03_brink/held_out_rules --audit-only
python 03_brink/generate_questions_b.py --stage check
python 03_brink/generate_questions_b.py --stage generate_all
```

The AMIE output path is printed at the end of mining. Pass that path as
`AMIE_RULES_FILE`. B's question generator uses the recorded BRINK v3
prompt and forward/reverse direction selection. Its cache supports
resuming GPT generation. The fixed A and B validation sizes in
`build_packages.py` reproduce the reported experiments.

## Expert evaluation

The [expert evaluation notebook](06_expert_evaluation/working-finetuned.ipynb)
runs the ten-question comparison on Kaggle using the published pipeline B
S1 and S3 CoT adapters. It compares ORKG, SPARQL on the masked THIRDWAVE
graph, base GraphRAG, fine-tuned GraphRAG, and the question-only S1 model.
All original notebook settings and questions are preserved. See
[the expert evaluation instructions](06_expert_evaluation/README.md)
for the graph inputs, setup and report files.

## Provenance

The local grounding and benchmark implementations draw on
[AMIE 4.0.0](https://github.com/dig-team/AMIE/releases/tag/v4.0.0),
[SPaRKLE](https://github.com/SDM-TIB/SPARKLE) and
[BRINK](https://github.com/boschresearch/brink). Existing algorithm
implementations and prompts were retained, with shared code and
repository-relative paths for the submission.
