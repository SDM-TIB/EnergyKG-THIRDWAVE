# Frozen study (TRACE): ORIG, EXT and RND

This folder holds the code, protocols and frozen results of the frozen study. Results were frozen on 23 November 2026 (`results_freeze/2026-11-23/`, 67 files listed with their SHA-256). The archives too large for Git are on Figshare and listed in `../ARTIFACT_INVENTORY.csv`.

## Design

| | FrenchRoyalty | YAGO3-10 | DB100K |
|---|---:|---:|---:|
| Entity-valued facts of the reference graph | 8,420 | 1,088,920 | 683,902 |
| Rules (PCA confidence of at least 0.4) | 208 | 54 | 1,708 |
| SHACL shapes | 1 | 4 | 6 |
| Questions ORIG / EXT / RND | 100 / 31 / 1,000 | 100 / 60 / 400 | 100 / 1,000 / 1,000 |

- Removal. ORIG and EXT remove facts that are heads of rule groundings (at most 30 groundings per rule); RND removes facts at random. ORIG reuses the 100 questions of the preliminary study.
- Retrieval. ONEHOP, RELFIRST or PPR selects eight declared facts.
- Candidates. Rules are proved by backward chaining on the incomplete graph (depth 3); candidates are ranked and appended, for at most twelve context lines.
- Status. Each candidate is labelled COMPLIANT or VIOLATES_SHAPE_AS_WRITTEN from the SHACL results it adds to the incomplete graph. Nothing is removed from the context.
- Conditions. G0 (complete graph), G1 (incomplete graph), N1 (G1 plus candidates), SA (N1 with statuses), SP (statuses permuted), SF (flagged lines removed), SFP (as many unflagged lines removed at random), O (removed fact added).
- Readers. Qwen2.5-3B-Instruct (confirmatory) and Llama-3.1-8B-Instruct (exploratory), 4-bit NF4, greedy decoding, at most 128 new tokens, entity identifiers masked.

## Layout

```text
nsrag/            generator and pipeline (v24.py, SHA-256 709732c2), SHACL delta, statistics
campaign/         protocol v1.5, confirmatory family, prompt builder, run, scoring and audit scripts
experiments/      one folder per analysis, with the SHA256SUMS of the executed package (see experiments/README.md)
examples/         launch scripts used on the VM
results_freeze/   signed freeze: scope, claim matrix (34 claims), manifest, checks
scripts/          package check (verify_package.py), assembly, graph counts, compute register check
docs/             protocols declared before execution, open items, development notes of nsrag
tests/            unit tests (no data, no GPU)
```

## Prompts

All arms share one instruction block (`campaign/build_g6_prompts.py`, function `system_v14`, built from `nsrag.controls.V20_SYSTEM_PROMPT`), followed by the question and the context lines. Only the bridge arms G1v24 and N1v24 keep the v24 text. `../scripts/check_prompts.py` checks every frozen prompt against this code and against its recorded hash. On the frozen files `freeze_v1.5/02_entrees/ic_prompts_<KG>.jsonl` (44,954 prompts) it reports 0 mismatch. The prompt builder also regenerates the G1 and N1 prompts and compares their hashes with `prompt_index_<KG>.jsonl`.

## Run

From the repository root:

```bash
pip install -r trace/requirements.txt
python -m pytest trace/tests -q                    # 139 passed, 11 skipped without data
python trace/scripts/verify_package.py PACKAGE     # Figshare archives against ARTIFACT_INVENTORY.csv
```

`../REPRODUCIBILITY.md` gives the three levels (check, recompute, rerun) and `../EXPERIMENTS.md` the files and script of each experiment.

## Limits

- pySHACL was not run on YAGO3-10 at the freeze (freeze scope, section 6).
- The official shape files project `SELECT ($this AS ?this)`, which some pySHACL and rdflib versions reject; the SPARQL path used by the campaign accepts both forms. The error was not reproduced with pySHACL 0.40.2, rdflib 7.6.0 and Python 3.13.
- A rerun with 4-bit inference on another GPU or library version can change a small number of greedy generations; reruns are compared with the frozen outputs.
- `docs/OPEN_ITEMS.md` lists what the package does not yet contain.
