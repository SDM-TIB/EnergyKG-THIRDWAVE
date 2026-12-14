# Analyses of the frozen study

One folder per analysis. Each folder keeps the scripts of the package that was executed, with the `SHA256SUMS` of that package; `sha256sum -c SHA256SUMS` inside a folder checks the copies (files of the package that are not scripts are not copied here). The outputs are in the archives listed in `ARTIFACT_INVENTORY.csv`; `../../EXPERIMENTS.md` gives the files used and produced by each analysis.

| Folder | Analysis | Reader |
|---|---|---|
| `E-AV_availability` | answer in the context of G0 and G1; losses by incompleteness and by budget | none |
| `E-AV2_two_hops` | lost answers within two hops | none |
| `E-GP_heads_by_stratum` | generated heads carrying the answer, by stratum; RQ2v2 recomputation | none |
| `E-P_ranking_losses` | losses at ranking and at the line cap | none |
| `E-R-lite_operators` | exposure by RELFIRST and PPR (`er_lite.py`, SHA-256 `8b915b2d`) | none |
| `E-V-lite_differential_validation` | insertion delta against full re-evaluation; DB100K completion | none |
| `E-F_filtering`, `E-F_posthoc` | filtering of flagged natural candidates | Qwen (confirmatory), Llama |
| `E-C2_distractors` | protocols of the controlled-distractor experiment; code in `trace/nsrag/ec.py` and `ec_analysis.py`; executed Llama notebook | Qwen, Llama |
| `E-U-lite` | origin of the answer identifier in successful N1 answers | none |
| `E-R-LLM2_second_campaign` | RELFIRST and PPR with both readers | Qwen, Llama |
| `E-R-LLM_exposure` | exposure by ONEHOP and RELFIRST, executed notebooks | Qwen, Llama |
