# Expert evaluation on ten questions

Open [working-finetuned.ipynb](working-finetuned.ipynb) in Kaggle.
This is the working evaluation notebook for the published pipeline B
CoT adapters. The original cells, question definitions, SPARQL queries,
model revisions, prompts and inference settings are preserved.

## Comparisons

| System | Input |
| --- | --- |
| ORKG SPARQL | Original ORKG snapshot, contribution-level queries |
| THIRDWAVE SPARQL | Masked graph |
| GraphRAG + base model | Question and retrieved facts from the masked graph |
| GraphRAG + fine-tuned S3 | Same question and retrieved facts as the base GraphRAG system |
| Fine-tuned S1 | Question only |
| Base model, question only | Optional control |

The benchmark contains eight questions with answer links deliberately
masked in THIRDWAVE (Q01–Q08) and two questions with answers retained
(Q09–Q10). The full THIRDWAVE graph supplies reference answers. The
notebook checks that masked answers disappear from direct SPARQL and
that supporting facts remain. GraphRAG retrieves up to 60 facts using
breadth-first traversal with a four-hop limit, a node-degree cap of 300,
and ranking by target relation, relation hints and distance. The
question definitions supply site anchors, paper scopes and relation
hints. ORKG uses site and paper labels followed by contribution-level
property queries.

Both GraphRAG systems use the same retrieved context, tokenizer and
generation limits. The S3 and S1 adapters are the published pipeline B
checkpoints with the exact revisions specified in the Settings cell.

## Run in Kaggle

1. Import the notebook.
2. Attach the existing Energy KG Kaggle Dataset, or create a dataset
   containing the two graph files below with the listed filenames.
3. Enable Internet and a GPU T4. Run all cells. The first cell installs
   the required package versions.
4. Set `RUN_LLM = False` in Settings for graph-only execution. Keep
   the default output directory for the final ZIP export cell.

The graph files can be retrieved from the original research workspace.

| Dataset filename | Original workspace path | Triples |
| --- | --- | ---: |
| `thirdwave.nt` | `ENERGY_KG_PIPELINE/data/energykg.nt` | 131,840 |
| `orkg.nt` | `SPARQL_QUERIES/orkg_export/releases/v1/orkg_kg.nt` | 197,799 |

Expected SHA-256 checksums:

```text
thirdwave.nt  1e3dcc784739b1021697e1374b02438708eb0e22c1c5773ec968f93609fac989
orkg.nt       b757d5d15958290876af6befc6505ee5c29551ed14b5aa20db5c548fa976a901
```

The Settings cell supports explicit paths or automatic graph discovery
under `/kaggle/input`. Generation is greedy with up to 768 new tokens
and a 90-second per-answer time limit. Answers are cached after each
question to support resuming.

## Outputs

The notebook produces a side-by-side HTML and CSV comparison, complete
model responses, reference answers, the context facts, exact prompts,
removed links, and graph checks. Its automatic label-recall and
citation checks assist qualitative expert review. The final cell
packages the outputs as `energy_kg_results.zip`.

The submission contains the notebook source. Graph inputs and generated
evaluation outputs are external data.
