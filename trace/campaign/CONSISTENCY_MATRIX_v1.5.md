# Consistency matrix v1.5 — prior results on the same KGs vs. the integrated campaign

Status: planning document, written BEFORE any LLM call of the campaign. "Prior result" = measured earlier on these KGs (source file named). "Expectation" = what the prior results lead us to expect; it is NOT a hypothesis test and NOT a result. Nothing here is asserted about CoPCA's own published numbers, which the authors have not verified beyond the abstract and the calculator code.

| # | Prior result (same KGs) | Source | What the campaign does about it | A-priori expectation (not a claim) |
|---|---|---|---|---|
| 1 | Re-implementation reproduces CoPCA rules: 312/312 (FrenchRoyalty), 236/236 (YAGO3-10), 4146/4146 (DB100K) | Evaluation_relecteur §3, EVIDENCE_REGISTER | Same E8 rule files, hashed in G0 | Same rules, same groundings; no discrepancy introduced |
| 2 | Shapes: WHERE and targets identical to the official commit; projection syntax differs | SHAPES_VS_COPCA_REPORT.json | G0 `shape_files_compared_to_official`; label says "as written" | Same shapes, same statuses |
| 3 | Shapes are weakly discriminative: FrenchRoyalty candidate flag rate 4.8 % vs 4.9 % for true hidden answers; DB100K MusicianBandShape flags ~59 % of true facts, LR ~1.7 | protocol §13.1, EC_run1 | Status named `VIOLATES_SHAPE_AS_WRITTEN` (not "invalid"); SA − SP isolates the semantic content from the label | Semantic effect small or absent; the campaign is built so that this is measurable, not assumed |
| 4 | Several shapes are inverted or contradictory depending on the corruption mode (FrenchRoyalty, SGKG, 2 of 6 on DB100K) | Evaluation_relecteur §10 | No fact is removed (v1.3); human shape review is a G5 condition; sensitivity by shape type E/N | A flagged candidate is not evidence of falsity; no hard filter is applied |
| 5 | In an earlier setting, injected false INFERRED lines destroyed Hits@Hard (0.34 → 0.005); a filter that saw the errors only restored the baseline | EC_run1 | PL/PS controls (placebo of candidate lines) are reproduced from v24; SA/SP use real candidates only | The reader copies INFERRED lines; sensitivity of the reader is part of what is reported |
| 6 | P9 gain came from the anchor (reliability), not from validity; empty partition and placebos | Evaluation_relecteur §3 | Same logic here: SP is the placebo of the status; N1 − G1 reported separately from SA − N1 | A difference SA − N1 without SA − SP is a label/format effect |
| 7 | Candidate-generation coverage is the bottleneck: 58–81 % of questions have no candidate containing the gold answer | README_KNOWN_LIMITATIONS | Sensitivity (c): restriction to questions whose gold answer appears in a candidate; only 6 flagged candidates contain the answer in FrenchRoyalty | Little room for a status to change an outcome |
| 8 | Symbolic retrieval effect E2 − E1: +0.101 FrenchRoyalty, +0.062 DB100K, +0.005 YAGO3-10 (v20) | Evaluation_relecteur §1 | N1 − G1 with masked ids, placebo of context, ORIG/EXT/RND | Same ordering across KGs; magnitude unknown (masking and placebo may shrink it) |
| 9 | Redundant relations carry a large share of rule support (YAGO3-10: 12 % of rules, 50.1 % of support) | Evaluation_relecteur M2 | Sensitivity 15.3(a): stratify by rule type | A part of N1 − G1 on YAGO3-10 may come from duplicates |
| 10 | Rules mined on the complete graph: effects are upper bounds | Evaluation_relecteur M3 | §15.4 caveat in every table; RND (random held-out facts) as partial check; re-mining on G_I not done | Reported effects are upper bounds |
| 11 | Only 23 of 231 DB100K questions have a target relation in a useful shape; YAGO3-10 near-zero symbolic coverage | Evaluation_relecteur §10, README | Stratum sizes 165 / 13 / 5; option A (§14) | Confirmatory semantic contrast on FrenchRoyalty only; other KGs descriptive |
| 12 | The analysis path forked in earlier work (bugs found, two conclusions reversed) | Evaluation_relecteur M4 | Protocol frozen before any LLM call; gates G0–G6; independent confirmation; all analyses reported | No post hoc subgroup in the confirmatory family |

## What this campaign can and cannot show to a neuro-symbolic committee
- **Can show:** whether statuses from official shapes, as written, change an LLM reader's answers beyond what a label with the same distribution does (SA − SP), on the KG where this is testable; how sensitive the reader is to rule-derived candidate lines under masking and placebo; reproducible controls.
- **Cannot show:** that SHACL improves KG-RAG; that shape violations identify errors; anything about CoPCA's symbolic-level claims; generality beyond three KGs and the models/prompt format used.
- **Where the novelty can honestly sit:** (i) a placebo-controlled design that separates label effect from semantic effect of constraint annotations; (ii) a documented account of what shapes as written mean under the open-world assumption (flag rate ≈ true-answer flag rate); (iii) a reproducibility audit of upstream artifacts; (iv) ΔSHACL as hypothetical validation of a candidate on SPARQL constraints — whose novelty versus incremental SHACL validation (ShaclSail, Re-SHACL) is NOT yet established and needs a baseline comparison. The work is an empirical study of the symbolic signal in RAG; the term "neuro-symbolic" should be used with modesty (the LLM is a passive reader).

## Open items that decide conformity (not done yet)
1. Human semantic review of each shape (intended meaning, provenance, expert validation) — G5.
2. RFACT definition — G6.
3. Baseline comparison for ΔSHACL (incremental validation) — only needed if ΔSHACL is claimed as a contribution.
4. Re-mining of rules on G_I (AMIE 3) — otherwise results stay upper bounds.
5. Confirm with the CoPCA authors the points about non-reproducing partitions before publication.
