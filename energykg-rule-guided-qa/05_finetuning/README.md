# Energy KG rule-filtering experiment

Each recipient runs this package on its own dataset. The package identity and verified split counts are in `data/manifest.json`. The two archives use the same code, model settings, context policy, CoT generation prompt and evaluator.

| Setup | Input shared by No-CoT and MetaMine |
|---|---|
| S1 | Question only |
| S2 | Question and up to 5 nearby graph facts, with the designated proof facts removed |
| S3 | Question and up to 60 nearby graph facts, with the designated proof facts removed |
| S4 | Question and the saved proof, plus the same S3 background in a 60-fact total budget |

S2 uses the first five S3 facts. Context comes from each dataset's incomplete graph. S4 is the oracle condition. It replaces background facts at the end of the list if total context would exceed 60. S2 and S3 can still contain alternative evidence. Both modes use identical system and user messages. No-CoT learns the final answer. MetaMine learns the English evidence, rule and conclusion inside `<think>…</think>`, followed by the same final answer. The reference proof supervises the explanation in all four training setups, including S1.

## Run from a terminal

Use a Python environment with CUDA and PyTorch. From the extracted root, run these commands in order.

```bash
python prepare_cots.py --workers 4
python -m pip install -r requirements_gpu.txt
python run_experiments.py check
python run_experiments.py train
python run_experiments.py report
```

Alternatively, open `run_training.ipynb` in the package directory and run its cells in order. Once the dependencies are installed, the exact same entry points can be used in VS Code. To inspect a GPT generation sample first, run `python prepare_cots.py --limit 5` and open the JSONL under `gpt/`. Completing the first step fills `prepared/S1/` through `prepared/S4/`. The package includes the source proofs and No-CoT inputs. GPT generation needs an OpenAI API key in the terminal or the `OPENAI_API_KEY` environment variable. Generated rows are cached after each validated response. Run the same command to resume.

Both packages use GPT-5.4 snapshot `gpt-5.4-2026-03-05` to render one CoT per train or validation question. The same CoT is reused in all four setups. CoT generation checks the answer string, format and declared premise coverage. Only the proof, its rule and the hard answer are sent to the CoT teacher.

Training uses Llama 3.2 3B Instruct in 4-bit with the existing QLoRA settings and seed 42. The limit is 8,192 tokens for the complete sequence, including up to 2,048 generated tokens at test. Validation loss selects the checkpoint over at most three epochs, with early stopping patience two. The runner checks that the entire assistant response is supervised, including the CoT. Each package runs four setups times two modes on its fixed held-out test set. Optional `--setups S3` runs one context condition.

## Outputs and metrics

Each run writes the complete model generations and answer scores under `runs/<setup>/<run-id>/<mode>/`. The answer scorer reports Hits@Hard, macro F1, exact-set Accuracy, and macro Precision using the final answer after the CoT. Test references are stored in separate JSONL files and used by scoring after generation.


`runs/comparison.json` reports MetaMine minus No-CoT by setup. Use the **S3 gap** as the main comparison, then compare S3 with S4 for the effect of supplying the proof. The `report` stage builds this summary after training.

## Reading the two packages together

The old archive reuses its frozen 175-rule questions and held-out rule map. The current archive reuses its 3,242-rule run and GPT-written questions. Validation is carved from source training at the same fraction, with related queries kept together. Each archive preserves its own held-out test set. The frozen inputs use different question wording, directions, available evidence and sample sizes from the current inputs. The comparison measures the effect of changing the full dataset pipeline. A causal estimate of rule filtering alone would also require matching those factors. The manifest records inherited query overlap. The extra `shared_test` scores restrict evaluation to questions with the same withheld triple and direction in both test sets.

Use a separate result directory or package extraction for each person.
