# Evidence register — frozen inputs of the integrated campaign (v1.2)

Generated from `PROVENANCE_AUDIT_2.json` (read-only audit on the VM, no LLM). It records what the files establish and what they do not. It declares no gate PASS.

## 1. Inputs to freeze (SHA-256)

| KG | Complete graph (`.nt`) | Facts | Test heads | $G_I$ facts | Questions (`v20_natural`) | Rules H (E8) | Rules ≥ τ=0.4 | Historical groundings |
|---|---|---:|---:|---:|---|---|---:|---|
| DB100K | `c1fae19c3bf00a79…` | 683902 | 231 | 683671 | 231 `fd086551f15ba9a7…` | `cddfd978066ac24c…` (4146 rules) | 1708 | 18025 rows `7576ab2b4e22df74…` |
| YAGO3-10 | `4f8aceeca47d16e1…` | 1088920 | 100 | 1088820 | 100 `cc6f988629fc624d…` | `51fbba7608fba735…` (236 rules) | 54 | 944 rows `dac2f4bbaeebbe31…` |
| FrenchRoyalty | `12a3f2df8f2c9e49…` | 8420 | 100 | 8320 | 100 `108c6d1c21943a55…` | `fb1a4544baeb1365…` (312 rules) | 208 | 2811 rows `14d9e2e73f91c84e…` |

Full hashes are in `PROVENANCE_AUDIT_2.json`. Question sets of `smoke_v2` and `v19-smoke-10q` differ from the reference set (different hashes) and are **excluded**; `v20_natural`, `v20-smoke-10q` and the top-level `run_state` are byte-identical.

## 2. Established

- **Graph role.** Each `.nt` is the COMPLETE graph: all test heads (231 / 100 / 100) are in it. $G_I$ = complete graph minus the test heads, rebuilt deterministically (v20 fact order). Copies in `EnergyKG-THIRDWAVE`, `EnergyKG-THIRDWAVE0` and `CoPCA-main` are byte-identical.
- **Rules.** The E8 CSVs reproduce the `rule_id → rule_text` map of the historical groundings for 100 % of the rule ids (1311 / 48 / 187); no rule id has two texts. The source snapshot has the same rules as E8 (Jaccard 1.0, mean |ΔPCA| = 0); `rules_copca_original_audit.csv` carries the same texts at the same ids.
- **Groundings.** Historical tables have no duplicate row. No grounding body uses a removed test head (0 rows in all three KGs). **Recomputing the table (cap 30 per rule, τ=0.4, E8 rules) on the complete graph and on $G_I$ gives the file exactly, multiplicities included, in both cases**: the historical table is identical to the table computed on $G_I$ and therefore leak-free *by content*; the graph that was really used at the time is not identifiable from this test.
- **Questions.** Ids, fact ids and heads are unique; topic = head subject; hard answer is in the head and in the gold answers (partial consistency checks).

## 3. Not established (must stay in the paper's limitations)

- Which graph the historical groundings were computed on (both recomputations coincide). *For the new campaign, groundings are produced directly on $G_I$ and logged.*
- That the E8 rule set is the CoPCA-authored $H$ of the original mining run (needs the CoPCA output/log, not a snapshot).
- Shape file loaded by the DB100K natural audit; v24 used no shapes (see protocol §5b).

## 4. Question composition (to report, not to correct)

| KG | Questions | LLM-phrased | template_fallback | share fallback |
|---|---:|---:|---:|---:|
| DB100K | 231 | 189 | 42 | 18.2 % |
| YAGO3-10 | 100 | 66 | 34 | 34.0 % |
| FrenchRoyalty | 100 | 52 | 48 | 48.0 % |

The wording is identical across arms for a given question, so arm contrasts are not affected; a stratified sensitivity analysis (LLM vs template wording) is added to the analysis plan.
