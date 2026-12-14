# CoNSRAG integrated campaign v1.5, PRE-FREEZE WORKING VERSION, NOT AUTHORISED FOR ANY LLM CALL

## Current state (read this first)
- Protocol: `CoNSRAG_Integrated_Campaign_Protocol_v1.5.md` (amendments §12 v1.3, §13 v1.4, §14 to §16 v1.5; history stays in the amendments). Required gates: G0 to G6 (the freeze needs all seven, not G0 to G4).
- Done on the VM (reports pasted, not re-run for v1.5): v24 reproduction G1m/N1m/G1v/N1v/PLm/PSm = 0 mismatches on the three KGs (DB100K PL/PS with `--donors=1500`).
- Open: RFACT decision (16.2), equivalence margin δ (16.1), signed decisions (exclusion DB100K_TEST_000101, alias policy, YAGO collisions, descriptive status of YAGO3-10/DB100K), human semantic review of shapes, re-run of audit G0 to G5 and G6 for v1.5, pilot, authorisation note.
- Order of work and commands: `RUNBOOK_TO_FREEZE.md`. Prior results vs plan: `CONSISTENCY_MATRIX_v1.5.md`.
- The nsrag package is not modified: its label strings still say CONFLICTING; `build_g6_prompts.py` replaces them by VIOLATES_SHAPE_AS_WRITTEN when it builds prompts. The campaign runner must use that text (to verify at the pilot).

## Development log (historical; not a to-do list)

- `CoNSRAG_Integrated_Campaign_Protocol_v1.5.md`: protocol; decisions of section 10 recorded; (historical wording; v1.5 requires G0 to G6).
- `check_gates.py`: deterministic preflight controller; no LLM calls, runs no pipeline stage. It checks the audit summaries in the manifest (template counters are null on purpose: an unfilled audit fails, it never passes by default) and prints a decision (`READY_FOR_PREREGISTERED_CAMPAIGN`, `PROCEED_WITHOUT_CONFIRMATORY_SHACL_CLAIM` when only the prompt-change minimum of G5 fails, or `DO_NOT_START_LLM_CAMPAIGN`).
- `manifest_template.json`: template; intentionally fails G0 until hashes and metadata are filled.

A PASS is only as reliable as the audit reports that fill the manifest. Do not change the SHACL minimum after seeing outputs.

```bash
python3 -I check_gates.py --manifest campaign_manifest.json --out GATES_REPORT.json
```
- `shacl_engine_equivalence.py` + `SHACL_ENGINE_EQUIVALENCE_REPORT.json`: executed test of the shape projection (28 controlled cases).
- `provenance_audit.py` + `provenance_audit_config.json`: read-only G0 to G2 provenance audit (graph role, which rule file the groundings came from, which graph they were computed on, copies identical?). Run on the VM: `python3 -I provenance_audit.py ~/nsrag_v22 provenance_audit_config.json PROVENANCE_AUDIT.json E8_DIR` (E8_DIR = directory with the E8_PCA_valid_invalid_<KG>.csv used as H).
- `EVIDENCE_REGISTER_v1.2.md` + `PROVENANCE_AUDIT_2.json`: what the VM audit establishes and does not (G0 to G2 evidence; no PASS declared).
- `audit_g3_g5.py` + `audit_g3_g5_config.json`: deterministic G3/G4/G5 evidence from per-question and per-candidate traces; writes one `manifest.json` per KG for `check_gates.py` (ORIG sets only; no PASS declared).

- `test_join_derivability.py NSRAG_PKG_DIR`: regression test (toy join). Shows `prove_goal(..., max_proofs=1)` wrongly reports a joined sub-goal as not derivable; audit_g3_g5.py v4 validates derivability with the retrieval cap (2000). Cause of the 2 YAGO3-10 / 11 DB100K "intermediate_atom_not_derivable_from_G_I" cases in the v3 run (every affected candidate already had >=1 valid proof).
- audit_g3_g5.py v4: answer-leak test uses word boundaries; a gold answer equal to the topic itself is counted apart (`answer_equals_topic_named_in_text_count`) and lists `leaked_entities`.

- audit_g3_g5.py v5 integrates three independent functions: `audit_g0_shape_provenance` (reads `shape_report` = SHAPES_VS_COPCA_REPORT.json from the config; fills manifest `shape_files`, True only if the LOADED shape file hash equals the compared file), `audit_g1_split_integrity` (cross-split overlap of removed heads; needs `extra_question_sets` {name: questions.json} in the KG config, else null), `audit_g3_answer_and_alias_leakage` (answer / alias / answer=topic, word boundaries; alias count null unless >=90% of gold entities have an external alias source: graph labels, question `aliases`, or `alias_file`). They detect only; exclusions are logged in the eligibility manifest.
- `answer_leakage_count` is strict: it includes answer=topic cases until an exclusion is logged.
- Tests: `python3 -I test_g0_g1_g3.py audit_g3_g5.py NSRAG_PKG` (controlled cases) and `python3 -I smoke_e2e.py PKG_DIR NSRAG_PKG NEW_EMPTY_WORKDIR` (end-to-end on a synthetic KG).

- audit_g3_g5.py v6.2 (per-call timeout `delta_reference_call_timeout_s` 600 s; + time budget: `delta_reference_time_budget_s`, default 900 s per KG, then stops and reports `stopped_by_time_budget`; optional 4th argument = comma-separated KGs to run) computes the three G5 implementation checks: `fixture_test_failures` (runs the package's tests/test_constraints.py; needs pytest), `baseline_delta_accounting_errors` (fast delta vs pySHACL full reference on a deterministic sample of covered candidates, flagged first; `delta_reference_sample`, default 15; null if nothing to check), `signature_canonicalization_errors` (shape known, focus canonical name round-trips and does not collide). Each report states its scope. It also writes `shape_review_sheet.json` per KG (SPARQL, relations, flags, false-flag rate) for the HUMAN semantic review; `semantic_review` becomes true only if `semantic_reviews` (config path) holds `{KG:{shape:{reviewed:true,...}}}`.

- audit_g3_g5.py v7: (a) alias forms equal to the TOPIC's own name are not leaks (YAGO3-10_TEST_000024/000040 flagged `A_Coruña_(comarca)` in v6 were this false positive); (b) delta accounting uses a cheap whole-graph SPARQL re-evaluation as primary reference (pySHACL full reference timed out at 600 s on YAGO3-10 and DB100K: `delta_reference_pyshacl` is true only for FrenchRoyalty); (c) canonicalization collisions now list their IRIs, whether they are encoding variants of one entity, and whether any touches a flagged candidate (YAGO3-10 v6: 3 collisions, none among flagged focus nodes).

- audit_g3_g5.py v7.1: the SPARQL whole-graph reference re-evaluates only the shapes covering the candidate relation (a triple of another relation cannot create a violation of a shape that does not use it); v7 took ~75 s per candidate on YAGO3-10 (13/15 within the 900 s budget) and timed out on DB100K. Reference scope is stated in the report (`references`).

- audit_g3_g5.py v7.2: canonicalization collisions can be ACCEPTED by a logged human decision (`collision_decisions` config file; template `collision_decisions.template.json`, decision null by default); only unaccepted collisions count as errors, and a collision touching a flagged candidate can never be accepted. YAGO3-10: the 3 collisions are `resource/X` vs `resource/<lang>/X` IRIs.

- PROTOCOL v1.3 (committee decision): SHACL annotates, it never removes evidence from the LLM context. Arms N1-SF/N1-RFILT are replaced by N1-SA (CONSTRAINT_STATUS annotation, same candidates) and N1-SP (status placebo = permuted statuses). check_gates.py REQUIRED_ARMS and the manifest template are updated (G6 key `status_placebo_multiset_mismatch_count`). The audit's counts are unchanged: `distinct_qids_prompt_changed` now means the SEMANTIC stratum (qids with a CONFLICTING candidate). See protocol §12.

- `audit_g6_status_arms.py NSRAG_PKG AUDIT_OUT_DIR OUT.json [--merge-manifests]`: partial G6 (no LLM): builds the N1 / N1-SA / N1-SP candidate blocks from the audited traces with `nsrag.context.build_context` and checks that SA keeps exactly N1's candidates in order (nothing removed), that SP statuses are a permutation of SA's (same multiset) and that label formats match. Fills only `status_placebo_multiset_mismatch_count`; declared facts, full prompts and v24 reproduction hashes stay null. On the v6 traces: SA differs from SP in 7/80 (FrenchRoyalty), 16/31 (YAGO3-10) and 0/131 (DB100K) questions with candidates, so the semantic contrast SA vs SP is empty for DB100K.

- `SEMANTIC_REVIEW_DRAFT.md`: draft reading of every shape (type E = FILTER EXISTS, flags a consistent pattern; type N = FILTER NOT EXISTS, missing companion fact) for the human semantic review. Not a decision.
- dump_v24_question_sets.py: regenerates ORIG/EXT/RND question sets (heads) exactly as v24.build_kg, no contexts, no LLM; checks qid sets vs prompt_index; output feeds extra_question_sets (G1).
- run_semantic_strata_ext_rnd.py: semantic stratum on EXT/RND with the v24 generator (natural_audit, MAX_INFERRED 8). audit_g3_g5.py audits ORIG only; extra_question_sets feed G1 only.
- PROTOCOL v1.4: status renamed VIOLATES_SHAPE_AS_WRITTEN; semantic stratum over ORIG∪EXT∪RND per KG; confirmatory only if >=k_min after ORIG recount (config max_candidates now 8). nsrag label strings (context.py STATUS, controls.py/rag.py system text) still say CONFLICTING: to patch in the G6 tool, not edited yet.
- audit_g3_g5.py: config key natural_audit_candidates (per KG, NATURAL_AUDIT_candidates_<KG>.csv from run_semantic_strata_ext_rnd.py) adds EXT/RND flagged qids to distinct_qids_prompt_changed (v1.4 §13.2 pooled stratum); stratum_by_set reported.
- check_gates.py: --decisions decisions.template.json (signed eligibility exclusions + alias policy; raw counters unchanged); G5 now uses distinct_qids_in_semantic_stratum / semantic_stratum_qids (field distinct_qids_prompt_changed kept as DEPRECATED alias, not a measured prompt difference). audit adds answer_equals_topic_cited_qids.
- build_g6_prompts.py (+ test_g6_pure.py): G6 builder/auditor for arms G1/N1/SA/SP with v1.4 system text, statuses from the audits, v24 sha16 reproduction of G1m/N1m/G1v/N1v; PL/PS/RFACT NOT covered (check pl_ps_rfact_controls_audited stays false => G6 FAIL). check_gates.py requires that flag. Run on the VM (needs v24 build + audit outputs).
- build_g6_prompts.py --with-placebos: rebuilds PL/PS exactly like v24 (donors 3000, seed 42) and checks PLm/PSm shas vs the v24 index; check_gates G6: pl_ps_controls_reproduced + rfact_control_defined_and_audited (RFACT has no implementation: definition needed in protocol).
- diagnose_v24_repro.py: offline diff rebuilt prompts (ic_prompts_<KG>.jsonl) vs v24 prompt_index/unique_prompts (no rebuild needed). build_g6_prompts.py: qid_set check fixed when placebo arms present; writes v24_reproduction_mismatches_<KG>.json.
- build_g6_prompts.py: --donors=N (default 3000; nsrag CLI v24-build default is 1500). DB100K PLm mismatches (324) = donor pool; G1/N1/PS reproduce.
- v1.5 (§14): option A signed per KG via decisions.semantic_contrast_eligibility; check_gates.py reports semantic_contrast_status.

- Folder/protocol renamed v1.5 (history v1.2 to v1.4 is kept as amendments §12 to §14 inside the protocol). CONSISTENCY_MATRIX_v1.5.md: prior results -> a-priori expectation -> how the campaign tests it. Protocol §15 adds pre-specified sensitivities and the allowed / forbidden claims.
- build_g6_prompts.py --merge-manifest now sets required_gates to G0..G6, so check_gates.py cannot report PASS without G6.
- Tests: `python3 test_g6_pure.py build_g6_prompts.py` (argument = path of the script under test; prints 'OK: G6 pure functions'); `python3 -I smoke_e2e.py PKG_DIR NSRAG_PKG WORK_DIR` (WORK_DIR new, empty).
- v1.5 §16 (hypothesis wording, equivalence margin, RFACT withdrawal, pilot rules, extensions) + RUNBOOK_TO_FREEZE.md; check_gates.py: G0 equivalence_margin_signed_before_freeze, G6 RFACT withdrawal via signed rfact_decision.
- classify_contrasts.py: four exclusive result states from the signed delta (protocol 16.1); tested on synthetic data only. check_gates.py: G1v/N1v allowed as optional arms; freeze rule aligned with 16.6.
- run_all_v76.sh (one pass: evidence, preflight, audits and G6 in parallel, gates), semantic_reviews.template.json, protocol §17 (placebo coverage/exposure), audit_g3_g5.py writes manifest.kg, build_g6 writes placebo_coverage_<KG>.json.
