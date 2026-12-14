# Runbook to the freeze (no LLM call before step 9)

Work dir on the VM: ~/consrag_v12. Python: `python3 -I` from a directory without .py files where the tool says so. Every step writes a log; keep it with the archive.

| # | Step | Who | Evidence kept | Passes when |
|---|---|---|---|---|
| 1 | Unzip v1.5 over ~/consrag_v12 (keep audit_g3_g5_config.local.json) | you | `ls -l` of the tools | scripts present |
| 2 | Decide RFACT (16.2), equivalence margin δ (16.1), YAGO/DB100K descriptive status (14), exclusion DB100K_TEST_000101, alias policy, 3 YAGO collisions | Hamza + Germaine (+ committee) | `decisions_v76.json`, `collision_decisions_v76.json` signed (decided_by, date) | no `null` left |
| 3 | Human semantic review of every shape (SEMANTIC_REVIEW_DRAFT.md is only a draft) | you / domain expert | `semantic_reviews.json` | each shape `reviewed: true` with verdict |
| 4 | Re-run the audit G0–G5 with the local config | VM | `G3G5_OUT_v76/<KG>/manifest.json` | audit prints no error |
| 5 | G6 for the 3 KGs with placebos and manifest merge (DB100K `--donors=1500`) | VM | `G6_PROMPT_AUDIT_<KG>.json`, logs | all counters 0, `pl_ps_controls_reproduced` true |
| 6 | `check_gates.py --manifest <KG>/manifest.json --decisions decisions_v76.json` for each KG | VM | `gate_report_<KG>.json` | G0–G6 PASS (G5: FrenchRoyalty confirmatory; others DESCRIPTIVE_ONLY_SIGNED) |
| 7 | Freeze (event 2 of §16.6; not an authorisation): protocol, manifests, decisions, hashes, code revision, environment lock; tag the archive | you + me | one clean zip, no `__pycache__` | hashes verified |
| 8 | Pilot (16.3): 50 qids per KG (frozen seed), ACTIVE arms of the final manifest only, answers discarded | VM GPU | throughput, parse rate, no unintended differences | per 16.3 |
| 9 | Authorisation (event 3 of §16.6): note (date, who) then the campaign | you | note in the archive | steps 1–8 done |

Commands (copy/paste; adapt the folder names):

```bash
# 4. audit (one KG at a time is fine: 4th argument = KG names, comma-separated)
cd ~ && python3 -I ~/consrag_v12/audit_g3_g5.py ~/nsrag_new9/nsrag_v22 ~/consrag_v12/audit_g3_g5_config.local.json ~/consrag_v12/G3G5_OUT_v76 2>&1 | tee ~/consrag_v12/audit_v76.log

# 5. G6 (merge into the manifests); DB100K needs --donors=1500
for KG in FrenchRoyalty YAGO3-10; do python3 ~/consrag_v12/build_g6_prompts.py ~/nsrag_new9/nsrag_v22 ~/consrag_v12/audit_g3_g5_config.local.json ~/consrag_v12/G3G5_OUT_v76 ~/consrag_v12/G6_OUT_v76 $KG ~/v24_run/build ORIG,EXT,RND --with-placebos --merge-manifest 2>&1 | tee ~/consrag_v12/g6_${KG}_v76.log; done
python3 ~/consrag_v12/build_g6_prompts.py ~/nsrag_new9/nsrag_v22 ~/consrag_v12/audit_g3_g5_config.local.json ~/consrag_v12/G3G5_OUT_v76 ~/consrag_v12/G6_OUT_v76 DB100K ~/v24_run/build ORIG,EXT,RND --with-placebos --donors=1500 --merge-manifest 2>&1 | tee ~/consrag_v12/g6_DB100K_v76.log

# 6. gates (no || exit 1: read every report)
for KG in FrenchRoyalty YAGO3-10 DB100K; do python3 ~/consrag_v12/check_gates.py --manifest ~/consrag_v12/G3G5_OUT_v76/$KG/manifest.json --decisions ~/consrag_v12/decisions_v76.json --out ~/consrag_v12/gate_report_${KG}_v76.json; done
```

Notes: the audit output root must contain `<KG>/manifest.json` (the G6 tool merges into it); if your audit config writes elsewhere, pass that folder as AUDIT_OUT_DIR. The audit uses the config key `natural_audit_candidates` (CSV from run_semantic_strata_ext_rnd.py) so that EXT/RND strata are counted; check it is not `null` in the `.local` config before step 4.

After the campaign (analysis, not before): `python3 -I classify_contrasts.py decisions_v76.json contrasts.json states.json` (contrasts.json = per-question paired differences of the frozen confirmatory family; format in the script header). Tested on synthetic cases only (SUPPORTED / EQUIVALENT / INCONCLUSIVE, refusal without a signed delta).
Arms: core required arms G1, N1, N1-PL, N1-PS, N1-SA, N1-SP (+ N1-RFACT unless withdrawn by signed decision); G1v and N1v are allowed secondary arms. The manifest `arms` list must contain exactly these.

## ONE-PASS procedure (supersedes the step-by-step commands above once the decisions are signed)
1. Unzip v1.5 next to your data; keep `audit_g3_g5_config.local.json` (per-KG `natural_audit_candidates` must be set under `kgs.<KG>`, not at the root).
2. `bash run_all_v76.sh --evidence-only` -> writes `~/consrag_v12/COLLISION_EVIDENCE_YAGO3-10.txt` (triples of the six IRIs): read it to decide the three collisions.
3. Copy the templates to `~/consrag_v12/decisions_v76.json`, `collision_decisions_v76.json`, `semantic_reviews_v76.json`; fill them (decision, by, date, rationale; shape reviews; δ with metric/interpretation/justification; RFACT; alias policy; DB100K_TEST_000101; descriptive status of YAGO3-10 and DB100K). Nothing is decided until `decided_by`/`by` and `date` are filled.
4. `bash run_all_v76.sh` (add `RUN_SEQUENTIAL=1` before `bash` if memory is tight). Preflight refuses to start if anything is unsigned or a path is missing; then audits (3 KGs in parallel, DB100K ~40 min), G6 (3 KGs in parallel), gates, summary.
5. Send back the logs and reports listed at the end of the script. Then freeze (event 2), pilot, authorisation (event 3). No LLM call before.
Note: the semantic reviews, collision decisions and exclusions enter the AUDIT (they are read at audit time), so the audit must be re-run after signing; that is why signing comes before step 4.
