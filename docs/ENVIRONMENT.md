# Execution environment

Each run records its own environment in its archive (`CAMPAIGN_RUN_CONFIG.json`, `EF_RUN_CONFIG.json`, `RUNTIME_TRACE.json`). The values below are taken from those records and from the diagnostic of the virtual machine; when a value is not recorded, it is not given.

## Machines

| Machine | Hardware | Software | Used for |
|---|---|---|---|
| Virtual machine (Google Cloud), Linux 6.8 | 16 vCPU, 58 GB RAM, NVIDIA Tesla T4 (15,360 MiB, driver 580.178.04) | Python 3.10.12; torch 2.14.0, transformers 5.16.1, bitsandbytes 0.50.2, accelerate 1.14.0, rdflib 7.6.0 | frozen campaign and its audits (see each `CAMPAIGN_RUN_CONFIG.json`) |
| Kaggle notebooks | 2 x NVIDIA Tesla T4 | Python 3.13.16, Linux 6.18; torch 2.14.0+cu130, transformers 5.16.1, bitsandbytes 0.50.2 (second campaign; other Kaggle runs record their own versions) | second campaign (RELFIRST, PPR) and exploratory runs |
| Author workstation (4 cores, CPU only) | | Python 3, no GPU | analyses without a reader; DB100K completion of the differential validation |
| Preparation of this branch (December 2026) | CPU only | Python 3.13 | assembly and checks of this branch; `trace/tests` run here (139 passed, 11 skipped) |

Versions are given only for the runs that recorded them. The frozen campaign ran under Python 3.10.12 on the virtual machine; Python 3.13 concerns the second campaign on Kaggle and the preparation of this branch, not the frozen campaign.

## Readers

Both readers run in 4-bit NF4 quantization (bitsandbytes), greedy decoding (`do_sample=False`), batch size 1, at most 128 new tokens. Weights are loaded from Kaggle model handles. The SHA-256 below are those recorded in `RUNTIME_TRACE.json` of the second campaign; a copy of the weights with other hashes is not the copy that was run.

**Qwen2.5-3B-Instruct**, handle `pengzhengcurtis/qwen2.5-3b-instruct/PyTorch/default/1`

| File | SHA-256 |
|---|---|
| `config.json` | `eed00b17e22553979d090fa492e587e92885e328914c8e0b0b78f0a0d3576b3b` |
| `model-00001-of-00002.safetensors` | `67347b23fb4165b652eb6611f5e1f2a06dfcddba8e909df1b2b0b1857bee06c2` |
| `model-00002-of-00002.safetensors` | `a40d941d0e7e0b966ad8b62bb6d6b7c88cce1299197b599d9d0a4ce59aabfc1d` |
| `model.safetensors.index.json` | `bc8aaa0c87d4335177e01c765f1de0db81661c67c1a72fbfb0d521b09f5ddc56` |

**Llama-3.1-8B-Instruct**, handle `danbth/llama-3-1-8b-instruct/transformers/default/1`

| File | SHA-256 |
|---|---|
| `config.json` | `29e4c210b0d6ac178b16b2a255a568bdb23b581e50ca1ef6a6d071dd85704e6e` |
| `model-00001-of-00004.safetensors` | `2b1879f356aed350030bb40eb45ad362c89d9891096f79a3ab323d3ba5607668` |
| `model-00002-of-00004.safetensors` | `09d433f650646834a83c580877bd60c6d1f88f7755305c12576b5c7058f9af15` |
| `model-00003-of-00004.safetensors` | `fc1cdddd6bfa91128d6e94ee73d0ce62bfcdb7af29e978ddcab30c66ae9ea7fa` |
| `model-00004-of-00004.safetensors` | `92ecfe1a2414458b4821ac8c13cf8cb70aed66b5eea8dc5ad9eeb4ff309d6d7b` |
| `model.safetensors.index.json` | `146776fce3f6db1103aa6f249e65ee5544c5923ce6f971b092eee79aa6e5d37b` |

The Llama 3.1 weights are distributed under the Llama 3.1 Community License; they are not redistributed here.

## SHACL validation

pySHACL is used only to check the insertion delta against full re-evaluation (experiment E-V-lite). The shape files carry the projection `SELECT $this` instead of `SELECT ($this AS ?this)`: with the original projection, pySHACL stops with "Cannot use AS to re-bind potentially pre-bound variables such as this" (see `data/README.md`). The cause is the projection in the shapes, not the Python version; the note in `requirements.txt` of the preliminary study, which attributes the error to Python 3.12, is superseded by this explanation.
