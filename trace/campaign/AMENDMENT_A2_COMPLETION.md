# CoNSRAG-IC v1.5 — Amendment A2: completion of the campaign, v24 system-text bridge, chaining with the second reader

Status: decided by the author (Hamza) on 2026-10-18, after the v78 scoring (section 19). **No signature, signed note or joint signature is required** (traceability is carried by recorded decisions, configuration notes, versions, hashes and results). Technical controls remain mandatory: non-regression tests, hash checks of existing arms, audit of the new prompts.

## A2.1 Purpose
Answer on ONE prompt set and ONE reader the questions of the old plan: cost of incompleteness, recovery by reconstruction, gap to the oracle, SHACL step. v78 has six arms and no complete-graph or oracle arm.

## A2.2 Status of v78
The completed campaign replaces v78 as the reference campaign of the paper and is "v78 + new arms". The six v78 arms are NOT regenerated: same prompts (same sha), same configuration, same reader; their answers are reused and section 19 stays valid and stays in the freeze as the first run. The v78 results were seen before A2: all additions are therefore declared descriptive.

## A2.3 Terminology ("new name (old name)")
| Current name | Old | Definition |
|---|---|---|
| G0 (E0) | E0 | complete graph, no reconstruction |
| G1 (E1) | E1 | incomplete graph, no candidates |
| N1 (E2) | E2 | incomplete graph + reconstructed candidates |
| O (E6) | E6 | oracle: G1 context + the exact removed fact |
| N1-SA (SA), N1-SP (SP), N1-PL (PL), N1-PS (PS) | new | annotation, permuted statuses, other-entities placebo, substituted-object placebo |
Bridge arms: **G1 (E1, v24 system text)** = `G1v24`, **N1 (E2, v24 system text)** = `N1v24`, to be distinguished from G1/N1 of v78 (v1.4 system text).

## A2.4 Construction (implemented in build_g6_prompts.py --a2)
- G0: `fixed_context(onehop(topic, complete graph, removed=∅), [])`: the first 8 incident facts (sorted by relation, subject, object), no inferred lines. The target fact is present only if it falls in these 8 (share reported, descriptive).
- O: historical E6 construction (`fixed_context(declared_incomplete, [(head, "ORACLE")])`): the G1 declared lines, then the exact removed fact (`head` of the question) appended last with the label `ORACLE`. By design the answer is in the O context. The system text does not define the label ORACLE (same as the historical E6).
- Bridge: the G1 and N1 contexts rendered with the ORIGINAL v24 system text, masked only; their sha equal the v24 `G1m`/`N1m` index entries.
- All arms: same questions, same masker, v1.4 system text (except the bridge), reader Qwen2.5-3B-Instruct 4-bit, greedy, 128 tokens.
- **Historical conformity**: E0 and E6 were read in `evidence_conditions.py` (E0: declared facts of the complete graph, no augmentation; E6: declared facts of the incomplete graph + `[(head, "ORACLE")]`), and G0/O follow them. Remaining to check: that the historical `retrieve_declared` equals `onehop` (k=8), and the known difference that the historical E1 filters removed facts after retrieval (v24 filters before; G1 is unchanged from v78). Any difference is documented in section 20.

## A2.5 Analyses (Hits@Hard, HHR, F1; paired bootstrap 95% over questions)
Descriptive (outside the frozen family of section 19): incompleteness cost M(G0)−M(G1); reconstruction gain M(N1)−M(G1); oracle gap M(O)−M(N1); also M(O)−M(G1), M(G0)−M(N1). SHACL annotation M(SA)−M(N1) and status assignment M(SA)−M(SP) keep the status and limits fixed in section 19. Bridge: G1v24 vs G1 and N1v24 vs N1 on the same questions (effect of the system text), to be read against the gap with the old A/B campaigns.

## A2.6 Controls (mandatory, no signature)
1. `test_a2_pure.py` and `test_g6_pure.py` pass.
2. Builder run on the 3 real graphs with `--a2 --prev-prompts=<v78 ic_prompts_KG.jsonl>`: `a2_required_counters_nonzero = 0` and `prior_arm_sha_missing_or_changed = 0` (existing six arms byte-identical); `target_in_G1 = 0`, `target_missing_in_O = 0`.
3. Existing audit counters of G6 unchanged (0 mismatches, v24 reproduction 0).
4. New freeze (new SHA256SUMS); configuration note produced by `prepare_note.py` (no signature).
5. Pilot of G0 and O on the same 50 qids per KG, same technical thresholds; then run only the missing prompts (resume by sha).
6. Scoring with unchanged scripts (`score_campaign.py`, `report_metrics.py --a2`); results in a new section 20.

## A2.7 Order
Check E0/E6 definitions → builder (done, tested synthetically) → regression on real graphs → 8-arm G6 + freeze → pilot G0/O → complete Qwen campaign + bridge → section 20 → Llama-3.1-8B (R1) on the 8 arms (+ bridge if useful), same family.

## A2.8 Not changed
No v78 prompt, threshold, δ, family or result; section 19 is not reinterpreted; G0, O and the bridge are never confirmatory.

## A2.9 Erratum on the v79 Qwen notes
`prepare_note.py` wrote, in `NOTE_PILOT_v79.md` and `NOTE_CAMPAIGN_v79.md`, the pilot arms as "G1,N1,PL,PS,SA,SP" and the truncation criterion as "48 tokens", although the v79 pilot covered G0, O, G1v24, N1v24 and used 128 tokens. The effective configuration lines (handle, backend, transformers, max_new_tokens=128, temperature=0, batch=1) were correct and are the ones checked by `run_pilot.py`/`run_campaign.py`; `PILOT_RUN_CONFIG.json`, `PILOT_REPORT.json` and `CAMPAIGN_RUN_CONFIG.json` give the true settings. `prepare_note.py` now takes `--reader`, `--pilot-arms`, `--campaign-arms` and writes the real max_new_tokens (used for R1).
