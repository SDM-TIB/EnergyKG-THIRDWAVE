# Results freeze of campaign v1.5 (23 November 2026)

Freeze time: `2026-11-23T14:00:00Z` (15:00, Douala). The freeze takes effect only after the author's signed `SIGNOFF.md` is included. Files produced after the freeze time are outside the frozen results, except the freeze manifest and report.

| File | Content |
|---|---|
| `FREEZE_SCOPE_final.md` | Scope, result categories, reference executions and SHA-256 values, input and code audits, parameters, accepted limits and retained diagnostic traces |
| `claim_evidence_matrix_v7.csv` | 34 claims from the manuscript, with evidence references and verification state |
| `FREEZE_DATE.txt` | Freeze date and time |
| `SIGNOFF.md` | Author's signed declaration |
| `MANIFEST_SHA256.txt` | SHA-256 checksums of the 67 assembled freeze files |
| `FREEZE_REPORT.md` | Assembly and verification report (in French) |
| `checks/` | Script and output of the CL11 check on the per-question v79 scores |

The source archives (prompts, answers, per-question scores, analyses, audits and recalculations) are kept outside Git because of their size. Their names and SHA-256 values are listed in `FREEZE_SCOPE_final.md`. A local copy can be checked with `sha256sum`.

The matrix contains 34 claims marked as verified. The qualifications recorded in the scope remain in force. The CL11 check on the per-question v79 scores was done during assembly (see `FREEZE_REPORT.md`): no hit when the answer is absent from the G0 or G1 context. The historical result of 80 rejections among 89 belongs to campaign A and is cited only as motivation.
