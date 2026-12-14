# CoNSRAG-IC — Replication protocol R1 (second reader: Llama-3.1-8B-Instruct) — DRAFT, not in force

Status: draft for the authors. No signature is required (Amendment A2, 2026-10-18): it takes effect once recorded with its configuration note and hashes, before any Llama call. It runs the 8 arms of A2 (G1, N1, PL, PS, SA, SP, G0, O). It is an extension in the sense of protocol v1.5 §16.4: it does not modify v1.5, its prompts, its family or its results.

## R1.1 Question
Do the four confirmatory states of v1.5 §19.3 (SA−N1 on three KGs, SA−SP on FrenchRoyalty) replicate with a different reader? The first reader (Qwen2.5-3B-Instruct, 4-bit) is a single small model; this is the limit (c) of §19.4.

## R1.2 What is NOT changed (frozen by reference)
- The prompts: the `vis m` prompts of the 8 arms (G1, N1, PL, PS, SA, SP, G0, O) of `G6_OUT_v79` (`ic_prompts_<KG>.jsonl`, sha256 in `FREEZE_v79/SHA256SUMS`); the six v77 arms are byte-identical to `G6_OUT_v77`. The Qwen-only bridge arms G1v24/N1v24 are NOT run (`run_campaign.py --arms`). No prompt is rewritten for the new model.
- The family `FAMILY_CONFIRMATORY_v1.5.json` (same four contrasts, same populations), δ = 0.03 as signed, Holm over these four contrasts **within the replication**; no pooling with Qwen, no meta-test across readers.
- Scoring: `score_campaign.py` and `classify_contrasts.py`, unchanged (hash recorded).
- Greedy decoding, batch 1, max_new_tokens 128 (amendment A1 of v1.5).

## R1.3 What is new and must be fixed before the pilot
1. Model identity: handle, revision/commit and weight shas (to be filled from the machine), 4-bit NF4 if memory requires it on the T4; the quantisation is part of the reader and is stated as such.
2. Chat template: user turn only, as for Qwen. The rendered head/tail of the template (including any default system header and date string) is recorded in the note; if the template injects a variable date, it is fixed to a constant.
3. Stop tokens / end-of-turn handling for Llama-3.1 verified in the pilot (a response must stop cleanly; truncation threshold unchanged, ≤ 5 %).
4. Pilot: the same 50 qids per KG (same sampling rule as `make_pilot_set.py`, restricted to the 8 arms), thresholds unchanged (parseable ≥ 0.9; repeatability ≥ 0.95; grounded ≥ 0.5; ≥ 10 non-UNKNOWN; truncated ≤ 5 %). A failed threshold gives a diagnosis and, if needed, a numbered amendment before the campaign, exactly as A1 did for Qwen.
5. Signed authorisation note with the effective configuration (`prepare_note.py`, `run_campaign.py` reused with the new handle).

## R1.4 Reading rule (fixed now)
Each contrast gets its own state under the same rules. "Replicated" = same state as the Qwen state for that contrast; "not replicated" = any other state, reported per contrast. No claim is made from agreement of means alone. A SUPPORTED state with Llama would be reported as a finding for that reader, not as a correction of the Qwen result. Because the Qwen family produced no SUPPORTED contrast and few discordant pairs (§19.4a), power to detect small effects is limited for both readers; the replication is reported with its pair counts.

## R1.5 Secondary (descriptive, outside the family)
Per-arm UNKNOWN, empty and truncated shares; SA−N1 UNKNOWN shift (exploratory in §19.5, now checked on a second reader); N1−G1 and placebo contrasts as in v1.5 §17.

## R1.6 Cost and feasibility (to be measured, not assumed)
The 8 arms of G6_OUT_v79, masked prompts (about 17 000 unique prompts). An 8B model at 4-bit on a T4 is expected to be slower than the 3B reader; the pilot measures throughput and the campaign runs under `nohup` with resume, as before.

## R1.7 Order
R1 recorded → freeze of the new package hashes → pilot (Llama) → technical acceptance → configuration note (no signature) → campaign → scoring (unchanged code) → classification → section R2 appended with results.
