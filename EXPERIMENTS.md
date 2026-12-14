# Experiments, files used and files produced

Each section describes one experiment: what it measures, the files it reads, the script that runs it, the files it writes and its main values. Package paths (`freeze_v1.5/...`, `post_freeze/...`) refer to the Figshare package listed in [`ARTIFACT_INVENTORY.csv`](ARTIFACT_INVENTORY.csv). Repository paths refer to this branch. The claim identifiers `CLxx` are those of `trace/results_freeze/2026-11-23/claim_evidence_matrix_v7.csv` (34 claims, all verified at the freeze); the closure package v1.6 (`post_freeze/gel_v1_6.zip`) extends the matrix to 123 claims.

## 1. Inputs shared by both studies

| Input | Content | Files | Check |
|---|---|---|---|
| Graphs | FrenchRoyalty, YAGO3-10, DB100K: 8,420 / 1,088,920 / 683,902 entity-valued facts (G+); 12,265 / 1,202,021 / 787,933 distinct RDF triples (D_ref) | `data/KG/` (FrenchRoyalty in Git), `freeze_v1.5/02_entrees/*.nt` | SHA-256 in [`data/README.md`](data/README.md); `python3 -I trace/scripts/diagnose_graph_counts.py <graph>.nt` |
| Rules | 312 / 236 / 4,146 mined rules; 208 / 54 / 1,708 with PCA confidence of at least 0.4 | `data/Rules/` | `trace/campaign/provenance_audit.py`, `trace/campaign/PROVENANCE_AUDIT_2.json`; claims CL01, CL02 |
| SHACL shapes | 1 / 4 / 6 shapes | `data/Constraints/` | SHA-256 in `data/README.md` |
| Licences | origin and licence of each input | [`data/LICENSES.md`](data/LICENSES.md) | |

## 2. Preliminary study (campaigns A and B)

| Experiment | Files used | Script | Files produced | Main values |
|---|---|---|---|---|
| Conditions E0 to E7, four retrievers (onehop, ToG, PoG, StructGPT), two readers, 100 ORIG questions per graph, 192 cells per campaign (19,200 evaluations) | `data/` | `preliminary/src/main.py` (see [`preliminary/README.md`](preliminary/README.md)) | `preliminary/results/CAMPAIGN_A_MASTER_RESULTS.csv`, `CAMPAIGN_B_MASTER_RESULTS.csv`, `results/<KG>/fingerprints.txt` | mean Hits@Hard E0 / E1 / E2, campaign A: FrenchRoyalty 0.365 / 0.109 / 0.215 |
| Plots | the two master tables | `scripts/plots/plot_preliminary.py`, `preliminary/scripts/make_figures.py` (both called by `scripts/make_figures.sh`) | `plots/preliminary_conditions.pdf` and `_values.json`, `preliminary/figures/*.png` | every plotted value in the JSON file |
| SHACL gate rejections | `preliminary/results/SHACL_REJECTION_DIAGNOSTIC.csv` | read directly | same file | 4, 11 and 0 of 218, 74 and 164 candidate lines rejected |
| Historical audit of the rejections | `freeze_v1.5/06_historique/scientific_archive_20260918_083916_tar.gz`, file `AUDIT_C_SCOPE_onehop_Qwen2.5-3B.csv` | claim CL25 | same file | 80 of 89 rejections due to violations already present before the candidates (campaign A, FrenchRoyalty, onehop, Qwen) |
| Bridge with the frozen study | `preliminary/results/CAMPAIGN_*_MASTER_RESULTS.csv`; `freeze_v1.5/03_campagne/SCORING_v79/SCORES_<KG>.csv`; `freeze_v1.5/05_exploratoire/SCORES_<KG>.csv`; `freeze_v1.5/04_descriptif/RQ2v2_per_question_<KG>.csv`; gate G-c `freeze_v1.5/02_entrees/L3_G-c_20261122T142518Z.tar.gz` | `trace/campaign/bridge_preliminary_frozen.py` (written in December 2026, not part of the frozen campaign) | JSON on standard output | same 100 ORIG questions; E2 minus E1 (onehop, A and B) against N1 minus G1 (ONEHOP, ORIG): FrenchRoyalty +0.09 / +0.13 against +0.08 / +0.12, DB100K +0.05 / +0.06 against +0.05 / +0.09, YAGO3-10 +0.01 / 0.00 against +0.04 / +0.01 (Qwen / Llama) |

## 3. Frozen study: questions, candidates and prompts

| Step | Files used | Script | Files produced | Main values |
|---|---|---|---|---|
| Removal (ORIG, EXT, RND), proof of candidates, ranking, prompt assembly | section 1 inputs | `trace/nsrag/v24.py` (SHA-256 `709732c2`), `trace/nsrag/evidence.py`, `trace/nsrag/constraints.py`, `trace/campaign/build_g6_prompts.py` | `freeze_v1.5/02_entrees/ic_prompts_<KG>.jsonl`, `prompt_index_<KG>.jsonl` | 3,791 questions (1,131 / 560 / 2,100); 44,954 prompts; claims CL04, CL05 |
| Prompt check | the frozen prompts | `scripts/check_prompts.py` | report on standard output | 0 mismatch |
| Settings | budgets, reader settings, statistics | `trace/campaign/CoNSRAG_Integrated_Campaign_Protocol_v1.5.md`, `trace/campaign/FAMILY_CONFIRMATORY_v1.5.json`, `trace/results_freeze/2026-11-23/FREEZE_SCOPE_final.md` (section 4) | | claims CL33, CL34 |

Example question: `FrenchRoyalty_TEST_000090` in `freeze_v1.5/02_entrees/ic_prompts_FrenchRoyalty.jsonl`.

## 4. Frozen study: runs with a reader

| Experiment | Files used | Script | Files produced | Main values |
|---|---|---|---|---|
| Frozen campaign, ONEHOP: G0, G1, N1, SA, O per graph and reader | prompts of section 3 | `trace/campaign/run_campaign.py`, `trace/campaign/score_campaign.py` | `freeze_v1.5/03_campagne/SCORING_v79/` (Qwen), `freeze_v1.5/05_exploratoire/SCORES_<KG>.csv` (Llama) | claims CL07 to CL10 |
| Confirmatory contrasts C1 to C4, Holm | `freeze_v1.5/03_campagne/CONTRASTS_CONFIRMATORY.json`, `36caf29a_CONTRASTS_CONFIRMATORY.json` (Llama) | `trace/campaign/classify_contrasts.py` | classification JSON | pairs changed 64 / 3 / 30; claims CL26 to CL28 |
| Answers without the answer in context | `freeze_v1.5/03_campagne/SCORING_v79`, `freeze_v1.5/04_descriptif` | `trace/results_freeze/2026-11-23/checks/cl11_v79.py` | `checks/CL11_v79.json` | no hit without the answer in context (613 / 356 / 1,492 G1 questions); claim CL11 |
| Origin of the answer identifier (E-U-lite) | N1 answers | `trace/experiments/E-U-lite/eu_lite.py` | `freeze_v1.5/05_exploratoire/EU_LITE_QUESTIONS.csv` | 101 N1 successes; claim CL32 |
| Second campaign: RELFIRST and PPR, both readers (E-R-LLM2) | prompts built for both operators | `trace/experiments/E-R-LLM2_second_campaign/` (executed notebooks, `tools/er2_analyze.py`, `er2_family.py`) | `post_freeze/ER2_QWEN_20261125T053409Z.zip`, `post_freeze/ER2_LLAMA_20261125T172152Z.zip` (`ER2_ANALYSIS/`, `FAMILY.json`); 48 cells recomputed in `post_freeze/gel_v1_6.zip` | R0c, I, R0, R1, R2 with Holm over planned cells |
| Exposure by ONEHOP and RELFIRST, both readers (E-R-LLM) | 502 questions | `trace/experiments/E-R-LLM_exposure/` (executed notebooks, `tools/er_score_analyze.py`); `freeze_v1.5/07_recalculs/cl31.py` | `freeze_v1.5/05_exploratoire/ER_QWEN_20261118T224350Z.zip`, `ER_LLAMA_20261119T055813Z.zip` | 183 / 146 (Qwen), 246 / 235 (Llama); claim CL31 |
| Filtering of flagged natural candidates (E-F) | natural candidates with statuses | `trace/experiments/E-F_filtering/ef_analyze.py`, `trace/experiments/E-F_posthoc/` | `freeze_v1.5/03_campagne/EF_FINAL_DELIVERY1.zip`, `freeze_v1.5/05_exploratoire/EF_R1_LLAMA_DELIVERY.zip` | 28 / 24 / 21 hits; p = 0.927 and 0.274; Llama 48 / 47 / 42; claim CL29 |
| Controlled distractors (E-C2) | 291 DB100K questions | `trace/nsrag/ec.py`, `trace/nsrag/ec_analysis.py`; plot `scripts/plots/plot_distractors.py` (`PACKAGE=... bash scripts/make_figures.sh`) | `freeze_v1.5/05_exploratoire/ec2_run.tar.gz`, `EC2_LLAMA_20261119T091913Z.zip`; `plots/distractors.pdf` | 165 of 291 true answers flagged; claim CL30 |

## 5. Frozen study: analyses without a reader

| Experiment | Files used | Script | Files produced | Main values |
|---|---|---|---|---|
| Availability of the answer in G0 and G1 contexts (E-AV) | prompts and graphs | `trace/experiments/E-AV_availability/er_dispo.py` | `freeze_v1.5/04_descriptif/ED_DISPO_QUESTIONS_<KG>.csv` | 414 / 198 / 1,183 answers lost by incompleteness; 199 / 158 / 309 lost to the budget; claims CL12, CL13 |
| Losses at ranking and at the line cap (E-P) | candidates and contexts | `trace/experiments/E-P_ranking_losses/ep_pertes.py` | `freeze_v1.5/04_descriptif/EP_RESULTS_20261119.zip` | 9, 0 and 18 more answers lost; claim CL21 |
| Candidates produced, answer produced and shown | candidates and contexts | `trace/experiments/E-GP_heads_by_stratum/rq2_recompute.py` | `freeze_v1.5/04_descriptif/RQ2v2_per_question_<KG>.csv` | 23 / 3 / 38 answers reintroduced after incompleteness; claims CL14, CL15 |
| Lost answers within two hops (E-AV2) | graphs and lost answers | `trace/experiments/E-AV2_two_hops/er_dispo2.py` | `freeze_v1.5/04_descriptif/EGP_EAV2_OUT_20261119T110613Z.tar.gz` | 48.1 / 48.5 / 78.4 % within two hops; claim CL16 |
| Exposure by RELFIRST and PPR (E-R-lite) | graphs and questions | `trace/experiments/E-R-lite_operators/er_lite.py` (SHA-256 `8b915b2d`) | `freeze_v1.5/04_descriptif/ER_LITE_OUT_20261118T223135Z.tar.gz`, `ER_LITE_OUT_20261122T155335Z.tar.gz` | claims CL17, CL34 |
| Generated heads by stratum (E-GP) | removed facts and rule proofs | `trace/experiments/E-GP_heads_by_stratum/ep_pool_v1_1.py` | `freeze_v1.5/04_descriptif/EGP11_OUT_20261119T120003Z.tar.gz`, `EGP11_OUT_20261119T123045Z.tar.gz`, `EGP11_YAGO_RND_n400_20261122T134808Z.tar.gz` | depth-one proof in 516 of 516 removed-head-only cases; no generated head carries 84.1 / 99.3 / 98.6 % of RND lost answers; alternative heads for 10, 2 and 53 answers; claims CL18 to CL20 |
| N1 minus G1 by stratum, 90 % intervals | `freeze_v1.5/03_campagne/SCORES_<KG>.csv`, `freeze_v1.5/05_exploratoire/SCORES_<KG>.csv`, `RQ2v2_per_question_<KG>.csv` (column `set`) | `trace/nsrag/stats.py` (bootstrap, seed 42) | | |
| Insertion delta against full SHACL re-evaluation (E-V-lite) | sampled candidates, graphs, shapes | `trace/experiments/E-V-lite_differential_validation/ev_lite.py`, `DB100K_completion/ev_controle_reste.py` | `freeze_v1.5/04_descriptif/EV_<KG>_*.zip`; DB100K completion `post_freeze/EV_DB100K_COMPLETION2_20261207T063059Z.zip` | 375 of 375 sampled candidates agree (220 / 44 / 111); median 4.18 to 13.25 ms; claims CL22 (292 at the freeze, 375 after the completion), CL23 |
| Status coverage of shown candidate lines | `freeze_v1.5/02_entrees/ic_prompts_<KG>.jsonl` | `trace/nsrag/natural_audit.py` | | NOT-COVERED 68.3 / 55.3 / 93.0 %; claim CL24 |

## 6. Package and compute

| Item | Values | Files | Script |
|---|---|---|---|
| Signed freeze | 67 files | `trace/results_freeze/2026-11-23/MANIFEST_SHA256.txt` | `sha256sum -c` (see [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md)) |
| Claim matrices | 34 claims at the freeze; 123 in the closure package | `trace/results_freeze/2026-11-23/claim_evidence_matrix_v7.csv`; `post_freeze/gel_v1_6.zip` | |
| Compute | 41.29 T4-hours, 98,504 logged prompts, 33.97 CPU-hours | `post_freeze/gel_v1_6.zip` (register `04_ressources/RESOURCES_v27.csv`); `post_freeze/LOGS_RESSOURCES_v27.zip` | `python3 -I trace/scripts/check_resources_register.py RESOURCES_v27.csv LOGS_RESSOURCES_v27/logs` |
