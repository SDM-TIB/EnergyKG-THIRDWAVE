# Preliminary study: campaigns A and B

Three graphs (FrenchRoyalty, DB100K, YAGO3-10), four retrievers (onehop, ToG, PoG, StructGPT), two readers (Qwen2.5-3B, Llama-3.1-8B), eight evidence conditions, 100 test questions per graph. Each campaign has 192 cells (19,200 evaluations). Campaign B repeats campaign A on a second machine. This study motivated the protocol of the frozen study in `../trace/`.

## Conditions

| Condition | Graph | Added evidence |
|---|---|---|
| E0 | complete | none (ceiling) |
| E1 | incomplete | none (baseline) |
| E2 | incomplete | rule candidates with PCA confidence of at least 0.4 |
| E3 | incomplete | rule candidates without the confidence threshold |
| E4 | incomplete | random facts (volume control) |
| E5 | complete | rule candidates as in E2 |
| E6 | incomplete | the removed fact (oracle) |
| E7 | incomplete | E2 candidates kept only if they add no SHACL violation (gate) |

Metrics follow BRINK: Hits@Any, Hits@Hard (the answer whose supporting fact was removed), HHR = Hits@Hard / Hits@Any, and per-question F1.

## Layout

```text
src/        pipeline (entry point src/main.py)
tests/      unit tests (no data, no GPU)
results/    CAMPAIGN_A_MASTER_RESULTS.csv, CAMPAIGN_B_MASTER_RESULTS.csv, A vs B comparison,
            SHACL rejection counts, split fingerprints per graph
figures/    figures rebuilt by scripts/make_figures.py
docs/       methodology, known limitations, scientific status, reproducibility notes
scripts/    environment setup, detached launch, figure script
```

Inputs are read from `../data/` (shared with the frozen study). Set `DATA_ROOT_OVERRIDE` to use another folder with the same layout.

## Run

From this folder:

```bash
pip install -r requirements.txt
python -m pytest tests -q                                      # 19 tests
python src/main.py --dataset FrenchRoyalty --max-questions 5   # smoke test
python src/main.py --dataset all --retriever all               # full split, both readers
bash scripts/launch.sh --dataset DB100K --retriever all        # detached run on a VM
```

`python src/main.py --help` lists every option. Before comparing a new run with the reported numbers, compare the printed `pool_sha256` and `split_sha256` with `results/<KG>/fingerprints.txt`.

## Figures

```bash
python scripts/make_figures.py                                  # figures/*.png from results/
python ../scripts/plots/plot_preliminary.py results ../plots          # conditions E0 to E7, both campaigns
```

Both scripts read only the committed result tables. The per-question timings of the campaigns are not committed, so no timing figure is provided.

## Known differences between A and B

Llama is higher in campaign B on E0, E5 and E6 (+0.07 to +0.10 mean Hits@Hard); Qwen differs by less than 0.02 without a consistent sign. The cause is not isolated (`docs/KNOWN_LIMITATIONS.md`, item 12; `results/CAMPAIGN_A_vs_B_COMPARISON.csv`).
