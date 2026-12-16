# TRACE: Tracing Rule-based And Constraint-annotated Evidence in Graph-based RAG under Controlled Knowledge Incompleteness

TRACE removes facts from a reference graph in a controlled way, proposes rule-derived candidate facts, labels each candidate with the result of an incremental SHACL check, and follows every question through four stages: is the answer still in the graph, is it in the bounded context, is it derived by a rule, and does the reader return it.

Archives too large for Git (prompts, answers, scores, analyses, logs) are deposited on Figshare: [10.6084/m9.figshare.35342074](https://doi.org/10.6084/m9.figshare.35342074). [`ARTIFACT_INVENTORY.csv`](ARTIFACT_INVENTORY.csv) lists them with their SHA-256.

## Two studies

| | Preliminary study | Frozen study |
|---|---|---|
| Folder | [`preliminary/`](preliminary/) | [`trace/`](trace/) |
| Questions | 100 per graph (ORIG) | 3,791: ORIG, EXT, RND |
| Evidence selection | onehop, ToG, PoG, StructGPT | ONEHOP, RELFIRST, PPR |
| Conditions | E0 to E7 | G0, G1, N1, SA, SP, SF, SFP, O |
| Readers | Qwen2.5-3B, Llama-3.1-8B | Qwen2.5-3B-Instruct (confirmatory), Llama-3.1-8B-Instruct (exploratory) |
| Runs | campaigns A and B, 192 cells each | frozen campaign and a second campaign, each under a protocol fixed before execution |
| Results | `preliminary/results/` (in Git) | `trace/results_freeze/2026-11-23/` and Figshare archives |

Both studies read the same graphs, rules and shapes from [`data/`](data/README.md).

## Where to start

| File | Content |
|---|---|
| [`EXPERIMENTS.md`](EXPERIMENTS.md) | each experiment with the files it uses, the script that runs it and the files it produces |
| [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) | check the package, recompute the numbers, rerun the pipeline |
| [`ARTIFACT_INVENTORY.csv`](ARTIFACT_INVENTORY.csv) | Figshare archives with their SHA-256 |
| [`docs/ENVIRONMENT.md`](docs/ENVIRONMENT.md) | hardware, software and model weights |
| [`trace/docs/OPEN_ITEMS.md`](trace/docs/OPEN_ITEMS.md) | what the package does not yet contain |

## Quick check (no GPU, no data)

```bash
git clone --branch trace https://github.com/SDM-TIB/EnergyKG-THIRDWAVE.git
cd EnergyKG-THIRDWAVE
python3 -m venv .venv && . .venv/bin/activate
pip install -r trace/requirements.txt matplotlib
python -m pytest trace/tests -q
bash scripts/make_figures.sh            # plots of the preliminary study; distractor plot if PACKAGE is set
```

## Licence and citation

MIT ([`LICENSE`](LICENSE)) for the code and documentation of this repository. Graphs, rules and shapes keep the terms of their original distributions ([`data/LICENSES.md`](data/LICENSES.md)); the Figshare item is under CC BY 4.0 for the files produced by the author, while third-party inputs and the facts they contribute keep their own licences. Model weights are not redistributed. Citation: [`CITATION.cff`](CITATION.cff).

Work carried out within the THIRDWAVE project (Horizon Europe, Marie Sklodowska-Curie Actions, grant agreement 101236394), TIB and L3S Research Center, Hannover, and University of Yaounde I.
