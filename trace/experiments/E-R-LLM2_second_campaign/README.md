# Second campaign (RELFIRST and PPR, both readers)

Protocol ER-LLM2 v1.4, `PROTOCOL_ER_LLM2_v1.4.md`, SHA-256 `467b9ab1093b65fa230e3dffc8f0bd3272c833534025f58186a6a3063eaa5384`. Inputs: Kaggle dataset `hamzaadamouhan/er-llm2-inputs-v14` (`ER_LLM2_INPUTS_v1.4`, manifest SHA-256 `aec592dfc3fb7e8aaed0966315e8883cb40dd0e9662f248f9464b7c525f2dbda`), which also holds the protocol and `DEVIATIONS.md` (D1, D2).

| File | SHA-256 | Role | How it is identified |
|---|---|---|---|
| `er-llm2-v14_QWEN_executed.ipynb` | `e3317b3b...` | notebook of the Qwen run, saved with its outputs | its outputs name the run folder `ER2_QWEN_20261125T053409Z` and print the SHA-256 of the final archive, `6e16f79e...`, equal to the archived `ER2_QWEN_20261125T053409Z.zip` |
| `er-llm2-v1-4_LLAMA_r2.ipynb` | `7b797d01...` | notebook of the Llama run (version v1.4d-LLAMA-BATCH, revision r2), saved without outputs | revision r2 writes the analysis log with real line breaks and the heading `ANALYSE <cell> : RC <code>`, and drops the superseded final archive from the trace; `ER2_ANALYSIS.log` and `RUNTIME_TRACE.json` of `ER2_LLAMA_20261125T172152Z.zip` have exactly this form; version v1.4d without r2 writes literal `\n` and the heading `ANALYSE <cell>, RC <code>`. The executed version with outputs is kept on Kaggle (`kaggle.com/code/hamzaadamouhan/er-llm2-v1-4`, version history) |
| `tools/` | `SHA256SUMS` | analysis scripts copied into the Kaggle working folder (`er2_analyze.py`, `er2_family.py`, `metrics_e2fc7112.py`, prompt builders) | `sha256sum -c SHA256SUMS` gives 7 OK |

Run traces: Qwen from 2026-11-25T05:34:09Z, Batch mode; Llama from 2026-11-25T17:21:52Z to 2026-11-26T02:53:48Z, Batch mode, 11 tasks.

Still to add: `PROTOCOL_ER_LLM2_v1.4.md` and `DEVIATIONS.md` from the Kaggle input dataset, and the authorisation record (see `trace/docs/OPEN_ITEMS.md`).
