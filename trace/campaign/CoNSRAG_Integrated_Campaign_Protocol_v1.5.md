# CoNSRAG Integrated Campaign — Protocol v1.5 (v1.5: testability decision, see §14; v1.3 committee decision: SHACL ANNOTATES, never removes, see §12; v1.4: status renamed and testability population fixed, see §13; amended draft, to freeze after the decisions in §10 are confirmed)

**Status:** protocol specification; NOT executed. v1.2 corrects v1.0 where it disagreed with the implemented v24 code and with the earlier E-C design (see §11). No outcome numbers are asserted here.  
**Scope:** existing FrenchRoyalty, YAGO3-10 and DB100K artifacts; no new experiment is implied by this document.  
**Freeze rule (superseded by §16.6):** once ALL gates G0–G6 pass on the real reports, archive the manifest, hashes, protocol version, code commit, environment lock, shape files, rule files, split IDs, question IDs, and control configuration. Freezing is not authorising: the authorisation needs the pilot and a signed note (§16.6). Any change creates a new protocol version and must be documented before model calls.

## 1. Research objective

Evaluate whether candidate-level differential SHACL admission adds value to neuro-symbolically reconstructed evidence for KG-RAG under deliberate incompleteness, while separating:
1. candidate-generation/reconstruction coverage;
2. structural admission behavior;
3. downstream answer quality and traceability.

The campaign must not treat a filter's activity as evidence of utility. Utility requires a valid paired comparison against controls, sufficient eligible questions, and an effect estimate with uncertainty.

## 2. Frozen conditions

All conditions use the **same eligible question IDs**, topic entities, target relations, answer sets, incomplete graph, retriever/backbone settings, context budget, decoding settings and question ordering. Entity identifiers are masked consistently in prompts (primary setting). Candidate pools are produced once and reused across the paired conditions; only the intended evidence/control transformation changes.

**Naming follows the implemented code (`nsrag/v24.py`, `nsrag/ec.py`).** In the code, G1 is the declared-only baseline and N1 adds the symbolic candidates. The historical condition E1 (incomplete graph, no inference) is the same arm as G1.

| ID | Condition | Definition (as implemented) | Primary role |
|---|---|---|---|
| G1 (= historical E1) | Declared evidence only | Facts of the incomplete graph relevant to the question; no reconstructed candidates. | Floor; paired baseline for reconstruction |
| N1 | Declared + symbolic candidates | G1 plus the rule-grounded candidates that pass the frozen policy (PCA threshold, proof on the incomplete graph, at most 4 inferred facts, P1 order). | Reconstruction arm; also the no-filter reference (NF) for the filtering contrasts |
| N1-PL | Placebo (other entities) | Candidates replaced by facts of OTHER entities, same slots. | Controls for added-context / format effects |
| N1-PS | Placebo (substituted object) | Candidates keep subject, relation and confidence; the object is substituted. | Controls for plausible-looking but wrong content |
| N1-RFACT | Random facts | Randomly selected facts under a frozen sampling rule and matched context budget (historical definition; NOT implemented in v24 or in the G6 tool). **WITHDRAWN from the v1.5 campaign if the signed decision `RFACT_WITHDRAWN` exists (§16.2); the ACTIVE arms are then G1, N1, N1-PL, N1-PS, N1-SA, N1-SP (+ G1v, N1v).** Withdrawal is not evidence that PL and PS are equivalent to a random-fact control. | Would control generic extra evidence; unavailable if withdrawn |
| N1-SA (replaces N1-SF) | SHACL-annotated | Exactly the N1 candidate pool, same candidates, same order, same budget; each candidate carries `CONSTRAINT_STATUS=COMPLIANT / VIOLATES_SHAPE_AS_WRITTEN / UNKNOWN` from candidate-level differential ΔSHACL (code: `build_context(style='status')`, ranking unchanged). NOTHING is removed from the context. | Tests the value of the constraint signal as information |
| N1-SP (replaces N1-RFILT) | Status placebo | Exactly the N1-SA prompt, but the statuses are a frozen-seed permutation of the same multiset of statuses assigned to other candidates (code: `permute_statuses`). Same labels, same format, wrong assignment. | Separates the semantics of the constraint status from the mere presence of a status label |

Secondary: G1v and N1v (visible names) as in the controlled design.

**What changed from v1.0:** (i) G1/N1 were swapped; (ii) N1-PS was described as a permutation across questions, whereas the code substitutes the object; (iii) "RF" meant random facts in v1.0 but matched random removal in the E-C studies, so the two are now N1-RFACT and N1-RFILT; (iv) the matched random-filter arm was missing and is the control that makes the SHACL contrast interpretable.

**Naming note:** these are the integrated-campaign conditions. They do not retroactively rename E0–E7 from campaigns A/B, which remain contextual (appendix).

## 3. Unit of analysis and estimands

- **Primary unit:** one eligible question (paired across conditions).
- **Reconstruction contrast (RQ2):** N1 minus G1, with N1 versus N1-PL, N1-PS and N1-RFACT as controls, interpreted only according to their matching guarantees.
- **SHACL contrasts (RQ3):** N1-SA minus N1 (effect of the annotated evidence) and N1-SA minus N1-SP (effect of the TRUE statuses against permuted ones; this isolates the semantics of the shapes). The semantic contrast is confirmatory only if G5 passes (§12.3).
- **Secondary outcomes:** answer exact-match / Hits@Hard, HHR and F1 if definitions and parsing are frozen; candidate availability; target-answer candidate coverage; candidate counts; rejection rates; proof rates; evidence traceability (GRR); latency and token/context budget.
- **Do not infer answer correctness from candidate exposure or GRR.** Report these separately.
- **Paired uncertainty:** compute per-question paired differences and a 95% confidence interval using a frozen bootstrap procedure (resample question IDs within KG; fixed seed and number of replicates). Report effect size and interval, not only p-values. If multiple confirmatory contrasts are tested, specify the family and Holm correction before running.

## 4. Question and split construction

Use a BRINK-inspired deliberate-incompleteness design, not the claim that this is the official BRINK benchmark.

1. Freeze the complete graph snapshot and canonical triple representation.
2. Freeze the rule set and its provenance (see §4b). Record source/version/hash and filtering threshold. A change of rule set is never silent: it is a declared sensitivity analysis.
3. Select eligible target facts only if the removed target head is supported by at least one frozen rule grounding whose body remains in the incomplete graph after removal.
4. Construct the train/validation/test split before candidate generation and before any LLM evaluation. Remove only the selected test heads from the shared incomplete graph; retain required body facts. Verify that no selected removal destroys a body fact needed by another selected proof.
5. Build the answer set from the complete graph before removal, for the same topic entity and target relation. Keep all valid answers, not only the removed object.
6. Generate questions deterministically from frozen relation/topic templates where feasible. If a generative model is used to phrase questions, freeze the model/version/prompt/output, manually or programmatically validate semantic fidelity without access to system outputs, and keep question generation separate from answer generation.
7. Mask entity identifiers consistently across all paired conditions. Verify target-answer strings/aliases are not leaked into the question or declared context.
8. Freeze a question manifest with stable `qid`, KG, topic, relation, removed triple, gold answer set, required proof IDs, split, prompt hash, eligibility and exclusion reason.

### Number of questions per KG

**Equal question counts are not required for an overall estimate across heterogeneous KGs.** Forcing equal counts by discarding eligible questions wastes data and may induce selection bias. However, unequal counts change precision and the weighting of a pooled result.

Use this defensible default:
- **Per-KG primary reporting:** report each KG separately with its own `n`, coverage, effect and interval.
- **Pooled estimate:** use a prespecified macro-average of the three KG-specific effects (each KG receives equal weight), alongside the question-weighted pooled estimate as a sensitivity analysis. This prevents the largest KG from silently dominating the headline.
- **Sampling cap:** set a maximum per KG only if computationally necessary; sample using a frozen seed, stratified by target relation and eligible rule/proof class. Do not top up one KG after seeing outcome results.
- **Minimum information:** a KG-condition cell must meet a prespecified effective sample-size / event-count criterion. If it does not, label the contrast underpowered or non-testable; do not silently combine it with another KG.
- The 100 FrenchRoyalty/YAGO3-10 and 231 DB100K removed-head counts from prior replay work are **historical replay counts, not automatically the future campaign's final sample sizes**. Final `n` comes from the frozen eligibility manifest after G0–G4 and exclusions, before any LLM outputs are observed.

BRINK's design motivates removal of inferable heads, preservation of body facts, and complete answer sets; CoPCA supplies the provenance of the rule source. The exact numbers and sampling scheme above are the new campaign's own preregistered choices, not attributed to those papers unless verified against their source text.

## 4b. Rule set and grounding graph (declared before execution)

- **Primary rule set H:** the authoritative CoPCA rules already used by the controlled design (PCA $\geq$ 0.4), with source, version and hash recorded. They were mined on the complete graph with parameters that are not available, so absolute recovery figures carry an unquantified leakage risk; contrasts paired within the same candidate pool (SF vs N1, SF vs N1-RFILT, N1 vs placebos) are not affected by it.
- **Sensitivity rule set A:** AMIE 3.5.1 (`-minhc 0.1 -minc 0.3 -minpca 0.4 -maxad 3`) mined without the test heads. The M3 replay measured F (full graph) vs A: Jaccard .919 / 1.000 / .895 and answer exposure 19→14 / 0→0 / 2→2 (FrenchRoyalty / YAGO3-10 / DB100K), descriptively. H vs F confounds tool and unknown parameters and is not used to attribute an effect.
- **Grounding graph:** primary = incomplete graph $G_I$ (nothing derived from removed heads reaches the proposal step); sensitivity = complete graph (what the controlled design did). All proofs use $G_I$ only in both cases.
- **Audit result (VM, `PROVENANCE_AUDIT_2.json`, see `EVIDENCE_REGISTER_v1.2.md`):** the E8 files reproduce 100 % of the rule ids/texts of the historical groundings; the historical grounding table equals the table recomputed on $G_I$ (and also on the complete graph: the 30-per-rule cap does not separate them), and no body uses a removed head. The table is therefore leak-free by content; the graph used at the time is *not identifiable* and the CoPCA origin of H is *not established*. The new campaign recomputes groundings on $G_I$ and logs inputs, code revision and counts.
- **Reproduction check (no LLM):** the controlled-design configuration (H rules, groundings on the complete graph) must regenerate the archived prompt hashes before any claim of continuity with the earlier results. A mismatch is reported, not repaired.

## 5. ΔSHACL estimand and non-testability

For each candidate `c`, compute a content-based violation signature before and after adding `c`:
`DeltaS(c) = Sig(GI ∪ {c}) \\ Sig(GI)`.
A candidate is admitted iff `DeltaS(c)` is empty. Freeze the signature fields (focus node, shape, path, constraint component, value, severity) and canonicalization. Baseline violations are not attributed to `c`.

A low SHACL trigger rate cannot be repaired by inventing candidates, changing shapes after seeing results, duplicating questions, or relaxing the rule after observing the pilot. Scientifically valid ways to make the test informative are:
1. **Improve measurement before the campaign:** verify shape coverage of the target relations; ensure shapes are applicable to the candidate predicates; test the signature implementation with unit tests and known positive/negative fixtures.
2. **Define an eligible population ex ante:** only questions whose real candidate pool contains at least one candidate on a relation covered by a frozen, validated shape may enter the confirmatory SHACL analysis. Report excluded counts and the target population this defines. Keep a separate all-eligible-KG-RAG analysis for general performance.
3. **Increase sample size by sampling more independently eligible questions from the same frozen graph/protocol**, if available, before observing outcomes. Do not repeat the same qid as independent data.
4. **If natural candidates still yield too few distinct questions whose prompts change under the gate, report the SHACL effect as non-testable.** Report trigger/coverage estimates and confidence intervals descriptively. Do not claim benefit or no effect.
5. A separately labeled **mechanism stress test** may use controlled, explicitly synthetic violations to validate implementation sensitivity. It cannot substitute for the natural-candidate confirmatory result.

### 5b. Constraint-covered subpopulation (formulation to use in the paper)

> The differential gate is evaluated on the *constraint-covered subpopulation*: questions whose candidates fall on relations governed by the shapes available for each knowledge graph (the constraint set used with CoPCA, whose provenance is recorded). Claims about admission therefore concern this subpopulation and not KG-RAG in general. A shape being published or implemented faithfully does not establish that it is semantically valid for the relation it governs; each shape used in the filtering arm is reviewed and its false-flag rate on true facts is reported.

*French:* « La porte différentielle est évaluée sur la sous-population couverte par les contraintes : les questions dont les candidats portent sur des relations régies par les formes disponibles pour chaque graphe (l'ensemble de contraintes utilisé avec CoPCA, dont la provenance est consignée). Les conclusions sur l'admission concernent cette sous-population et non le KG-RAG en général. Une forme publiée ou fidèlement implémentée n'est pas pour autant sémantiquement valide pour la relation qu'elle gouverne ; chaque forme utilisée dans le bras filtré est examinée et son taux de faux signalements sur des faits vrais est rapporté. »

**Provenance check performed (official repository `SDM-TIB/CoPCA`, commit `9626048e`, `Constraints/` directory; report: `SHAPES_VS_COPCA_REPORT.json`, script: `compare_shapes_to_official.py`).**
1. *Official files vs. local backups:* the three `*.backup_before_fix_shacl` files recovered from the EnergyKG archives are **byte-identical** to the official files at that commit (SHA-256 `7dfc3845...`, `6155365b...`, `86a880a9...` for FrenchRoyalty, YAGO3-10, DB100K).
2. *Official files vs. the files used by the audits ("current", fixed):* not byte-identical and not RDF-isomorphic, but for all 11 shapes (FrenchRoyalty 1, YAGO3-10 4, DB100K 6) the `WHERE` bodies and the target/other properties are identical. The differences are line endings, the projection (`SELECT ($this AS ?this)` officially, `SELECT $this` locally, a pySHACL-compatibility fix) and, for DB100K, an explanatory comment. The local constraints are therefore semantically the published ones, up to that projection syntax.
3. *Which file each study loaded:* the natural audits of FrenchRoyalty and YAGO3-10 recorded the input hashes of the files they loaded (`551ebcbbf00d...` and `8bd8dd424b39...`, equal to the "current" files). The DB100K natural audit did not record the hash of its shape file, and the controlled design (v24) has no SHACL arm and did not record shape hashes: the version loaded by those runs is **not established** from the archives and must not be asserted.
4. *Open points:* the official README announces two FrenchRoyalty constraints whereas the file contains one shape (unexplained). In the official DB100K file, `LocationTimeZoneShape` uses `?this` inside its `FILTER EXISTS` where the other shapes use `$this`; this was flagged and left unchanged locally, its effect depends on how the SHACL engine pre-binds the focus node, and that shape is outside the arms unless it passes the G5 qualification.
5. *Behavioural test of the projection (executed, no LLM).* `shacl_engine_equivalence.py` ran 28 controlled cases (positive and negative, every shape of the three files; pySHACL 0.40.1, rdflib 7.6.0) on the official and the local file. (a) **rdflib SPARQL evaluation of the `sh:select` and `ShapeAuditor.violations` (the engines used by the pipeline's ΔSHACL): official and local files gave identical focus sets in 28/28 cases**, all equal to the intended reading. (b) **pySHACL rejects the official files** ("Cannot use AS to re-bind potentially pre-bound variables such as this") in 28/28 cases, so the local projection is a necessary compatibility fix for that engine; with the local files pySHACL matched the intended reading in every case. (c) In SPARQL `?this` and `$this` are the same variable, so the `?this` inside `LocationTimeZoneShape` is a spelling variant, not a free variable: it behaved as `$this` in all three engines; only the diagnostic option `free_this=True` of `ShapeAuditor`, which deliberately renames it, changes the result. The test covers the constructed cases, not every graph; qualification on real data (G5) is unchanged.

**Wording for the paper.** The `backup_before_fix_shacl` files recovered from the EnergyKG archives have the same SHA-256 as the files of CoPCA commit `9626048ed92c8b01df272b6c7c8c04c3209889e1`. The versions used by the audits differ from the published files only in line endings, the projection (`SELECT $this` instead of `SELECT ($this AS ?this)`, required by pySHACL) and a comment; the `WHERE` bodies and targets of the 11 shapes are identical, and on 28 controlled cases the two projections gave identical violations under the SPARQL engine used by the pipeline. The shape file loaded by the DB100K natural audit was not recorded, so its exact version is undetermined; the controlled design used no shapes.

Identity of provenance is not semantic validation: the qualification of every shape (G5) remains required.

**Pre-assessment from the archived natural audits (no LLM; descriptive, to be recomputed by G5 on the frozen manifest).**

| KG | Questions audited | Questions with a covered candidate | Questions whose candidate list would change |
|---|---:|---:|---:|
| FrenchRoyalty | 100 ORIG + 31 EXT | 26 + 7 | 4 + 2 |
| YAGO3-10 | 100 ORIG + 60 EXT | 21 + 10 | 7 + 2 |
| DB100K | 1000 EXT (one shape) | not reported | 2 |

With the current rules, shapes and candidate generation, each KG is far below the floor of 20 prompt-changing questions, including when restricted to the covered subpopulation, and DB100K has 2 in 1000. **Expected G5 outcome under the present configuration: fail, so the natural-candidate SHACL contrast is non-testable.** Pooling KGs to reach 20 is not allowed (per-KG reporting). The legitimate paths are those listed above: validated shapes for more relations (a new contribution requiring its own validation), more independently eligible questions drawn before outcomes are observed, or reporting non-testability together with the synthetic stress test. The campaign then proceeds without a confirmatory SHACL claim (§9).

### 5c. Choosing the minimum number of prompt-changing questions

Among the $k$ questions whose prompt changes, the paired difference lies in $[-1,1]$, so the half-width of a 95% interval on its mean is at most about $1.96/\sqrt{k}$:

| $k$ | 20 | 50 | 100 | 200 | 400 |
|---|---:|---:|---:|---:|---:|
| worst-case half-width | .44 | .28 | .20 | .14 | .10 |

The effect over all $n$ questions is that mean scaled by $k/n$. Choose $k_{\min}$ before freezing, from the smallest effect of interest and an acceptable half-width. The floor of 20 only decides the label *testable*; it does not guarantee useful precision, and the interval is reported in every case. Do not change $k_{\min}$ after seeing pilot or campaign output.

The prior “at least 20 questions with different prompts” threshold is a design floor, not a universal statistical-power guarantee. Freeze it only if justified by a power/precision analysis for the minimum effect of interest. Otherwise choose the minimum before the campaign using a simulation based on the paired outcome variance and a target confidence-interval width / minimum detectable effect. Report both the chosen threshold and its rationale.

## 6. Gates G0–G6 (no LLM calls)

These gates are deterministic preflight checks. They do not require LLM calls because they test data, logic, artifacts and experimental eligibility—not model-generated answers.

| Gate | Checks | Pass condition | Fail action |
|---|---|---|---|
| G0 — Artifact freeze | Inputs, code, dependencies, shapes, rules, protocol and config hashed | All required files exist; hashes and versions recorded; no mutable source references | Stop; repair manifest and refreeze |
| G1 — Graph/split integrity | Canonicalization, duplicate triples, split disjointness, removed-head leakage, retained proof-body facts | All invariants pass; every excluded item has reason | Stop; fix split builder |
| G2 — Rules/groundings | Rule provenance, threshold, grounding IDs, body/head matching, proof-body availability | All retained candidates trace to frozen rule + grounding; zero forbidden leakage | Stop or mark unsupported candidates ineligible |
| G3 — Question integrity | Unique qids, gold answer set from complete KG, question-relation fidelity, aliases/answer leakage, masked prompts | No duplicate qids; answer sets reproducible; no detected leakage; exclusions logged | Stop; revise generator before freeze |
| G4 — Backward chaining / candidate coverage | Deterministic proof on incomplete KG; counts at each stage; target relation and answer exposure | All counts reconcile; candidate/proof provenance saved; no answer exposure used as correctness | Stop on count/provenance mismatch |
| G5 — SHACL measurement & prompt-change eligibility | Shape coverage, **shape qualification (semantic review and false-flag rate on true facts for every shape used)**, baseline signature, candidate delta signature, fixture tests, number of distinct qids whose candidate evidence/prompt changes | Implementation fixtures pass; exact eligible qids and `n_changed` frozen. Confirmatory test proceeds only if predeclared minimum is met | If below threshold: no LLM campaign for SHACL contrast; report non-testability or run separately labeled synthetic mechanism test |
| G6 — Paired prompt/control audit | Same qids and settings across conditions; all seven arms present; candidate-slot/context-budget matching; placebo integrity; SP statuses are a permutation of SA's (same multiset); SA and N1 contain the same candidates in the same order; **v24 reproduction hashes**; prompt hashes | Paired condition matrix complete; only intended factor differs; random seeds and hashes frozen | Stop; fix builder, refreeze, rerun gates |

**Why no LLM calls at G0–G6?** They are pre-execution validity gates. Spending LLM calls before verifying the benchmark, leakage, candidate availability, SHACL trigger and prompt differences wastes resources and can contaminate the design. LLM calls start only after all required gates pass and the final manifest is frozen. The campaign's LLM outputs are then evaluated in a separate stage, never used to alter the gates or sample.

## 7. Statistical analysis plan

- Freeze the primary metric and minimum effect of interest before any campaign output is inspected.
- For each KG, calculate paired condition differences on shared `qid`s.
- Report `n_total`, `n_eligible`, `n_with_candidate`, `n_target_answer_exposed`, `n_changed_by_SHACL`, `n_prompt_changed`, `n_answerable`, and exclusions.
- Primary SHACL comparisons: N1-SA vs N1 and N1-SA vs N1-SP. The annotation changes only the labels of the candidates; no candidate is removed; document this explicitly.
- Use paired bootstrap CIs by question within KG; do not treat multiple retrievers/backbones over the same question as independent question samples. Either aggregate within qid by a prespecified rule or use a hierarchical/repeated-measures model.
- Report per-KG results and equal-weight macro-average; provide question-weighted pooled result only as secondary.
- Correct confirmatory p-values for multiplicity using the frozen family. Do not interpret a nonsignificant test as evidence of equivalence or no effect.
- Distinguish `supported`, `not supported`, `non-testable`, and `descriptive only`.

## 8. Frozen outputs

Before LLM calls, archive:
- `protocol.md` and version;
- `manifest.json` and `SHA256SUMS`;
- code commit and dirty-tree diff;
- Python/package/container versions and hardware details;
- hashes of graph, rules, shapes, groundings, question manifest, split IDs and all prompt builders;
- G0–G6 JSON report, per-question eligibility table, candidate/proof traces, ΔSHACL signatures and prompt hashes;
- pilot design and stopping criteria.

After the campaign, add raw outputs, parsing logs, metrics tables, paired analysis script, confidence intervals, exclusions, and a deviation log. Never overwrite the pre-campaign freeze.

## 9. Decision policy

- **Proceed to LLM campaign:** G0–G6 pass and the confirmatory SHACL population meets the frozen eligibility threshold.
- **Proceed with non-SHACL campaign only:** G0–G4 and G6 pass, but G5 is below threshold. This can test reconstruction and controls, but not a confirmatory SHACL effect.
- **Non-testable:** insufficient distinct eligible questions or too few prompt-changing cases under the frozen protocol.
- **Protocol revision:** only before LLM calls and before examining outcomes; bump version, document rationale, regenerate hashes, rerun gates.
- **No artificial rescue:** no post-hoc shape edits, question duplication, threshold changes, or condition relabeling to obtain significance.

## 10. Decisions taken (to be frozen with the manifest)

1. Rule set: **H primary, A sensitivity** (§4b).
2. Grounding graph: **$G_I$ primary, complete graph sensitivity** (§4b).
3. $k_{\min}=20$ prompt-changing questions **per KG**, as a *feasibility floor* (label testable / non-testable), not a power guarantee: worst-case 95% half-width .44 (§5c). A larger $k_{\min}$, if the smallest effect of interest requires it, must be fixed before any LLM output is observed (version bump).
4. Provenance wording: the "Wording for the paper" paragraph of §5b, without presuming behavioural equivalence beyond what the engine test shows.
5. Final question counts per KG: **from the frozen eligibility manifest after G0–G4**, before any LLM call; 100/100/231 are planning landmarks only; no top-up, no duplication, no pooling across KGs to reach $k_{\min}$.

## 11. Changes from v1.0 (and v1.1 → v1.2)

v1.1 → v1.2: §10 decisions recorded; engine-level test of the shape projection executed (§5b item 5, `SHACL_ENGINE_EQUIVALENCE_REPORT.json`).

v1.0 → v1.1:

G1/N1 aligned with the code; N1-PS definition aligned with the code; RF split into N1-RFACT and N1-RFILT, adding the matched random-filter arm; SHACL contrasts redefined as SF vs N1 and SF vs RFILT; rule-set statement corrected (H primary, A sensitivity, no silent replacement); grounding-graph declaration and reproduction check added; constraint-covered subpopulation formulation, pre-assessment and threshold justification added; G5 and G6 extended.

### 4c. Audit v4 corrections (G3/G4)
- Proof validation tests derivability of intermediate atoms with the retrieval proof cap (2000), not 1: with cap 1 the search keeps one binding per body atom and misses joins. v3 reported 8 (YAGO3-10) and 161 (DB100K) invalid alternative proofs from this; all affected candidates already had a valid proof. Result to be confirmed by re-running v4 (invalid proofs that remain are reported, never suppressed).
- Answer leakage: word-boundary matching. A gold answer equal to the topic entity (self-loop gold, e.g. DB100K_TEST_000101) is reported separately and handled in the eligibility manifest by explicit exclusion, not by hiding the count.

### 4d. G0/G1/G3 computed by the auditor (v5)
Shape provenance (`shape_files`), cross-split overlap of removed heads (`split_overlap_count`, null until EXT/RND question files are configured) and answer/alias leakage are produced by independent functions of `audit_g3_g5.py`; none excludes a question automatically. An alias count of 0 is reported only when alias sources cover >= 90% of the gold entities; otherwise it stays null (not 0). Questions with answer=topic (self-loop gold) or detected leakage are excluded only by an explicit, logged decision in the eligibility manifest.

### 4e. G5 implementation checks (v6)
Fixtures, delta accounting (sampled against the pySHACL full reference) and signature canonicalization are computed by the auditor and reported with their scope. Semantic review of shapes is human and recorded in a separate file; the auditor never sets it. False-flag rate on true hidden heads is reported per shape: a flag is evidence of a constraint violation in the graph, not of falsity of the candidate, and a high false-flag rate must be read as a limit on any claim that SHACL filtering removes wrong evidence.

### 4f. Audit v7 notes
pySHACL full-graph reference is infeasible within 600 s per call on YAGO3-10 and DB100K; delta accounting there is checked against a whole-graph SPARQL re-evaluation (engine equivalence on the local shape files: SHACL_ENGINE_EQUIVALENCE_REPORT.json) and pySHACL is used on FrenchRoyalty. Both are SAMPLES, reported with their size. Canonicalization collisions are errors until a human decision is logged in the eligibility manifest.


## 12. Amendment v1.3 (historical text: the status label CONFLICTING used here was renamed VIOLATES_SHAPE_AS_WRITTEN in §13.1; the operational label is the v1.4 one) — committee decision: SHACL annotates, it no longer removes evidence

**Decision.** Facts that violate (or would induce a violation of) a SHACL shape are NOT removed from the LLM context. The ΔSHACL signal is shown as an annotation on the candidate. Rationale supported by the audits: the shapes flag true facts (false-flag rate on true hidden heads: FrenchRoyalty 10/31 = 32%; YAGO3-10 BirthplaceCitizenshipShape 2/3; DB100K BirthPlaceCountryShape 3/8, small denominators), so a flag is evidence of a violation in the graph, not of falsity of the candidate; the prompt keeps the existing statement that a CONSTRAINT_STATUS label is an evidence annotation, not a truth claim.

**12.1 Arms.** N1-SF and N1-RFILT are withdrawn from the LLM campaign and replaced by N1-SA and N1-SP (table in §2). All other arms are unchanged. The removal rule of v1.2 (remove flagged candidates, no refill) survives only as an OFFLINE count (how many candidates a filter would remove), never as a prompt. Results of the historical filter arms (campaigns before v1.3) are historical and are not pooled with v1.3 arms.

**12.2 Hypotheses.** (a) Annotation effect: N1-SA vs N1. (b) Semantic effect: N1-SA vs N1-SP. A difference (a) without (b) is a label/format effect, not evidence about the shapes.

**12.3 Testability (G5).** The semantic contrast requires at least k_min = 20 distinct qids per KG that carry at least one VIOLATES_SHAPE_AS_WRITTEN candidate (the SEMANTIC stratum; equals `distinct_qids_prompt_changed` in the audit). Below k_min the arms are still run for the annotation effect, the SHACL semantic claim is non-testable and the SA/SP contrast is reported as descriptive only, stratified (flagged qids vs the rest). Questions with no flagged candidate still show labels (all COMPLIANT or UNKNOWN): they enter the annotation effect, not the semantic stratum. No duplication, top-up or pooling across KGs. Current audit counts on ORIG: 4 / 7 / 0 (FrenchRoyalty / YAGO3-10 / DB100K).

**12.4 Gate changes.** G6 now checks: SA and N1 contain identical candidates in identical order; SP statuses are a permutation of SA statuses (same multiset per KG, frozen seed); label strings identical across SA and SP; no candidate removed in any arm other than the placebo-candidate arms (PL, PS, RFACT) by their own definition. The G6 field `rfilt_removal_count_mismatch` is renamed `status_placebo_multiset_mismatch_count`.

**12.5 Unchanged.** Rule set, grounding graph, k_min, per-KG analysis, Holm correction, paired bootstrap, stop rules and the prohibition on LLM calls before G0–G6.

## 13. Amendment v1.4 — status meaning, testability population (before any LLM call)

**13.1 Status name.** The annotation for a candidate whose ΔSHACL status is `invalid` is renamed `CONSTRAINT_STATUS=VIOLATES_SHAPE_AS_WRITTEN` (v1.3: `CONFLICTING`). Definition: *the candidate matches the violation pattern returned by the official SHACL shape as written. This status does not by itself establish that the candidate fact is false, semantically inconsistent, or invalid under the open-world assumption.* `COMPLIANT` and `UNKNOWN` are unchanged. The system text and every place where the label appears (N1-SA, N1-SP, G6 checks) use the new string; the three label strings stay identical across SA and SP.
Reason (audits): 5 of 11 shapes are type E (`FILTER EXISTS`: they flag a configuration that can be consistent) and 6 are type N (`FILTER NOT EXISTS`: absence of a companion fact, open world); on FrenchRoyalty RND the flag rate of candidates (172/3594 = 4.8%) is about the rate at which true hidden answers are flagged (49/1000 = 4.9%; different question populations, order of magnitude only). The study therefore measures the effect of the statuses produced by the official shapes as written, not the ability of SHACL to identify false facts.

**13.2 Testability population.** The SEMANTIC stratum of a KG = distinct qids, over ORIG ∪ EXT ∪ RND of that KG, with at least one candidate with status `invalid` under the v24 generator (MAX_INFERRED 8). Never pooled across KGs. k_min = 20 per KG is an operational floor, not a power guarantee. Counts available before the ORIG recount (ORIG at 4 candidates): FrenchRoyalty 4+2+159, YAGO3-10 7+2+4, DB100K 0+3+2. These are provisional until ORIG is recounted at 8 candidates.

**13.3 Confirmatory eligibility.** The semantic contrast (SA − SP) is confirmatory only for KGs with stratum ≥ k_min after the recount (provisionally FrenchRoyalty only). For the others it is declared descriptive a priori; the annotation contrast (SA − N1) is run on all three KGs. Non-significance is reported as "not supported", never as absence of effect.

**13.4 Sensitivity (pre-specified).** Results are also reported per question set (ORIG, EXT, RND), per `question_source` (llm / template_fallback / template), per shape type (E / N) and separately for qids where the true hidden answer would itself be flagged.

**13.5 Parameters.** The ORIG recount uses the v24 generation parameters (max_candidates 8, max_proofs 2000, prove_budget none). Remaining known differences between the audit and v24: `load_rules` nan_policy (audit "pca", v24 default "error"; equivalent only if the E8 files contain no NaN: to verify), RND groundings from the complete graph with larger caps (the EXT/RND counts above use the exact v24 generator).

**13.6 Unchanged.** §12.1, 12.2, 12.4 (with the new label), 12.5; no LLM calls before G0–G6 pass and the pilot.


## 14. Amendment v1.5 — testability decision for the semantic contrast (before any LLM call)

**14.1 Decision (option A).** k_min = 20 distinct qids per KG is kept. It is neither lowered after seeing the counts nor reached by pooling KGs. With a semantic stratum of 165 (FrenchRoyalty), 13 (YAGO3-10) and 5 (DB100K), FrenchRoyalty is the only KG eligible for the CONFIRMATORY semantic contrast (SA − SP), subject to every other gate. For YAGO3-10 and DB100K the semantic contrast is declared *non-testable confirmatory* and is reported separately and descriptively, with its counts and limits. This is neither a null result nor evidence of absence of effect. The annotation contrast (SA − N1) is run on all three KGs.

**14.2 Sets unchanged.** ORIG, EXT and RND, their construction rules and the v24 reproduction controls (G6: FrenchRoyalty, YAGO3-10, DB100K reproduce with 0 mismatches; DB100K PL/PS require the v24 donor parameter 1500, FrenchRoyalty/YAGO3-10 3000 or fewer than 1500 topics) are not modified. No enrichment set (SEM) is introduced in this campaign. Any later study that wants another KG to become confirmatory must define and freeze a separate enrichment protocol (selection rule, seed, scan cap, stopping rule, sample-size justification, exploration/confirmation separation) before selecting questions and before any LLM call.

**14.3 Not a power guarantee.** k_min = 20 is an operational testability floor. Interpretation also considers the number of flagged candidates that actually contain the answer (FrenchRoyalty: 6) and the distribution of the relevant observations.

**14.4 Gate implementation.** `check_gates.py` passes G5 `minimum_semantic_stratum_qids` below k_min only for a KG with a SIGNED `semantic_contrast_eligibility` entry (`DESCRIPTIVE_ONLY_BELOW_K_MIN`); the report states `semantic_contrast_status` (CONFIRMATORY_ELIGIBLE / DESCRIPTIVE_ONLY_SIGNED / NON_TESTABLE_UNDECIDED). This does not validate the other G5 checks (human shape review) nor G6 (RFACT still undefined).


## 15. Amendment v1.5 (continued) — claims, consistency with prior results, pre-specified sensitivities (before any LLM call)

**15.1 What the campaign measures.** The effect, on an LLM reader, of the statuses produced by the official CoPCA shapes *as written* (`VIOLATES_SHAPE_AS_WRITTEN` / `COMPLIANT` / `UNKNOWN`) attached to rule-derived candidates, relative to (i) no annotation (SA − N1) and (ii) the same labels reassigned by a frozen permutation (SA − SP). It does not measure whether SHACL identifies false facts.

**15.2 Allowed claims** (each only if its pre-registered contrast is supported, Holm, per KG): an annotation effect; a semantic effect beyond the label (confirmatory on KGs with stratum ≥ k_min, descriptive otherwise); the sensitivity of the LLM reader to candidate lines (G1 vs N1, PL, PS); a null or heterogeneous result stated as "not supported" with its interval. **Forbidden claims** (whatever the result): "SHACL improves the RAG" or "a filter improves answers" (no arm removes facts); any claim about the validity of a candidate fact from its status (open world); pooling of KGs; a CoPCA-level claim (rule confidence / PCA_valid) from an LLM-level result; any statement of generality beyond the three KGs, the models and the prompt format used.

**15.3 Additional pre-specified sensitivities** (reported, never in the confirmatory family): (a) stratification of N1 − G1 and SA − N1 by rule type of the supporting rule (duplicate-relation, inverse, symmetric, multi-hop) and, where available, a de-duplicated variant, because redundant relations carry a large share of rule support (YAGO3-10: 12 % of rules, 50.1 % of support in the earlier audit); (b) ORIG/EXT versus RND, since RND consists of random held-out facts with lower symbolic coverage than instantiations of rules; (c) restriction to questions whose gold answer appears in a candidate; (d) per shape type E/N (§13.4).

**15.4 Known upper-bound caveat.** The rules were mined on the complete graph (not on G_I); all N1-vs-G1 effects are therefore upper bounds on what rules mined without the held-out facts would give, until a re-mining on G_I is done. This is stated in every result table.

**15.5 Upstream points not established** (limitations): only the abstract of CoPCA and its calculator code were read by the authors; non-reproducibility of the published partitions is stated as "does not reproduce with the published artifacts". Shape files differ from the official ones only in the projection syntax (`$this` vs `($this AS ?this)`), WHERE and targets being identical (official commit 9626048…).

## 16. Amendment v1.5 (continued) — hypothesis wording, equivalence, RFACT, pilot, extensions (PROPOSED: each item takes effect only through a signed decision, before any LLM call)

**16.1 Working hypothesis and outcome vocabulary.** H_SHACL: in a context built from an incomplete graph, adding SHACL statuses to rule-derived candidate lines may change the LLM's answers; the experiment tests whether the change exceeds what the mere presentation of the same labels produces (SA − SP). It does not presuppose an improvement. Each confirmatory contrast is reported in exactly one of four mutually exclusive states (family test: two-sided paired sign-flip p, Holm-adjusted over the frozen confirmatory family, α = 0.05; I95 and I90 = paired percentile-bootstrap intervals of the mean difference; margin δ; implemented in `classify_contrasts.py`): **SUPPORTED** (Holm p < α and I90 is not inside [−δ, +δ]); **SUPPORTED_BUT_NEGLIGIBLE** (Holm p < α and I90 ⊂ [−δ, +δ]); **EQUIVALENT** (not supported and I90 ⊂ [−δ, +δ]: practical equivalence at margin δ); **INCONCLUSIVE** (all other cases: estimate and interval are reported, nothing is said about absence of effect; an interval that contains 0 never licenses "no effect"). δ is stated on the primary metric (Hits@Hard, paired difference per question) and is recorded in the signed decision with: metric, value, practical interpretation, justification, decider, date (`analysis_parameters` in the decisions file; `check_gates.py` G0 `equivalence_margin_signed_before_freeze` requires all of them). The candidate 0.03 is not justified by E7 alone (different setting); the authors must argue that three points of Hits@Hard is negligible. `classify_contrasts.py` reads δ only from the signed decision file (it refuses to run otherwise), checks that the contrasts equal the frozen family, and prints the state; the final report never uses "equivalent" unless the I90 condition holds. The pilot (16.3) provides the discordance rate used to report the expected half-width; it never changes δ.

**16.2 RFACT.** N1-RFACT has no implementation and no audit in v24 or in the G6 tool. Proposal: withdraw it. The added-context and plausible-but-wrong controls remain N1-PL and N1-PS; the "random facts" control is not run, and the paper states that N1 − G1 is not compared with a random-fact context. Withdrawal takes effect only through a signed `rfact_decision: RFACT_WITHDRAWN`; without it G6 still requires a defined and audited RFACT. If the authors prefer to keep it, a definition (sampling rule, seed, budget match, audit) is a new amendment before the freeze.

**16.3 Pilot.** The pilot uses 50 qids per KG, drawn with the frozen rule `random.Random(f"42|pilot|{KG}").sample(sorted(qids of ORIG∪EXT∪RND), 50)`, and all ACTIVE arms declared in the final manifest (RFACT is not reintroduced if withdrawn). Its outputs serve only to check technical operation, answer format and parsing, throughput, and the absence of unintended prompt differences; they are not used to estimate any effect, are discarded, and the same questions are answered again in the campaign. After the pilot only fixes that do not change a prompt are allowed; any prompt change creates a new protocol version, re-runs G6, and the earlier freeze is not kept as the reference of the new campaign.

**16.4 Extensions are separate protocols**, not silent additions to the frozen one: a second reader model (external replication), re-mining of the rules on G_I (turns the N1 − G1 upper bounds into estimates), a de-duplicated YAGO3-10 variant, any enrichment set. Rule-type stratification uses the categories of §15.3 (duplicate-relation, inverse, symmetric, multi-hop), fixed now; no post hoc subgroup enters the confirmatory family.

**16.5 Causal reading of SA − SP.** The contrast supports a "semantic placement" interpretation only if SA and SP share the same candidates, order, number of lines, context budget, inference parameters and multiset of statuses; G6 checks these (qid sets, settings, budgets, status-multiset). The placebo controls one explanation (presence of labels); it does not make the identification perfect, and the text says so.

**16.6 Three distinct events.** (1) *Freeze preparation*: all decisions and evidence gathered, gates read on the real reports. (2) *Freeze*: protocol, manifests, hashes, code revision, environment lock, prompts and parameters fixed. (3) *Authorisation*: pilot validated and authorisation note signed (date, signer). Freezing is not authorising: no LLM call before (3).

## 17. Amendment v1.5 (continued) — placebo coverage and exposure (before any LLM call)

**17.1 Three different placebos.** N1-PL (facts of other entities) and N1-PS (substituted object) replace the candidate lines of N1 and exist only for questions that have at least one candidate and an eligible donor / substitute; N1-SP (status placebo) permutes the statuses over the candidates of N1-SA and does not depend on PL/PS coverage. Questions without a PL or PS placebo are not imputed and not dropped from the campaign: contrasts involving PL or PS (N1 − PL, N1 − PS, PS − PL) are computed on the questions where the placebo exists (v24 status `ok`), reported with their n, with the count of missing placebos per arm, set and reason (`placebo_coverage_<KG>.json`), and as secondary analyses; N1 − G1, SA − N1 and SA − SP use all their questions.
**17.2 Unexposed questions.** A question with no candidate has identical G1, N1, SA and SP prompts; its paired difference is exactly 0. Contrasts are reported over all questions of their set and over the exposed questions (at least one candidate; for SA − SP at least one candidate whose status differs between SA and SP), with the exposure share. The confirmatory estimand of SA − SP is the mean over the questions of the KG's semantic stratum (§13.2); the exposure-scaled effect over all questions is secondary.

## 18. Amendment A1 (after pilot 1, before any campaign call) — reader decoding configuration

**18.1 Reader.** One reader model is pre-registered: Qwen2.5-3B-Instruct (handle `pengzhengcurtis/qwen2.5-3b-instruct/PyTorch/default/1`, nsrag.llm_local.HFModel, 4-bit NF4, greedy decoding, chat template with a user turn only, the prompt strings of `ic_prompts_<KG>.jsonl` sent verbatim). A second reader model is an extension and a separate protocol (§16.4).

**18.2 Pilot 1 (batch 8, max_new_tokens 48), technically not accepted.** Thresholds declared before the call: parseable ≥ 0.90; identical answers (single vs batched, 40 prompts) ≥ 0.95; grounded share of non-UNKNOWN ≥ 0.50; at least 10 non-UNKNOWN; truncated at the generation limit ≤ 5 %. FrenchRoyalty: invariance 0.925 (fail); YAGO3-10: truncated 0.078 (fail); DB100K: all criteria met (invariance exactly 0.95). Diagnosis (no LLM): the truncated answers are mostly valid long lists of masked entity identifiers (about 6 tokens each, so 48 tokens hold 7–9 entities) for multi-valued relations; in YAGO3-10 the six truncated questions are the same in every arm (prompts identical because those questions have no candidate); some truncated answers are degenerate repetitions of one identifier, which occurred only in perturbed arms (PL, PS, SA, SP), never in G1 or N1.

**18.3 Amendment A1** (decoding only; no prompt, threshold, question set or arm changes): batch size 1 for all KGs (the fallback already provided for in the v24 pilot design when batching is not shown to be safe) and max_new_tokens 128 for all KGs. In greedy decoding the first 48 generated tokens are unchanged by the larger limit; only answers that were cut get longer. The invariance criterion becomes a repeatability criterion at batch 1 (the same 40 prompts answered twice, identical share ≥ 0.95); all other thresholds are unchanged. Pilot 1 outputs are kept as the trace of the first configuration and are not used for any estimate.

**18.4 Pilot 2 (batch 1, max_new_tokens 128), technically accepted** (same 50 qids per KG and same prompts): parseable 1.0 on the three KGs; repeatability 1.0 (40/40) on the three KGs; grounded share 0.955 / 0.960 / 0.972; truncated 0.012 / 0.0 / 0.0 (FrenchRoyalty / YAGO3-10 / DB100K); non-UNKNOWN 176 / 50 / 72. The change of the number of non-UNKNOWN answers of DB100K between pilots (74 → 72) shows that batching can change greedy answers in this setting, which is the reason for batch size 1.

**18.5 Reporting commitments.** (i) Share of degenerate outputs (a response whose items are mostly one repeated identifier) and of responses reaching the generation limit, per KG and arm, as a secondary descriptive table; such responses are kept in the analysis (set semantics of the parser), never filtered. (ii) The pilot never estimates an effect and its answers are discarded before the campaign; every pilot question is answered again in the campaign. (iii) The campaign configuration is the one recorded in `PILOT_RUN_CONFIG.json` of the accepted pilot; `run_campaign.py` refuses any difference.

## 19. Scoring and confirmatory analysis of the campaign (after generation; scoring code and family frozen before any Hits@Hard was computed)

**19.1 Order of events (traceability).** (i) The campaign (11 107 unique prompts, vis m, Qwen2.5-3B-Instruct, batch 1, 128 tokens, greedy) was generated and archived (`CAMPAIGN_OUT_v78`; repeatability audit 50/50 identical per KG). (ii) `FAMILY_CONFIRMATORY_v1.5.json` was written from §3, §13.3 and §17.2 (text that predates the campaign) before any answer was scored; it contains four contrasts: SA−N1 on the three KGs (exposed questions, SA prompt ≠ N1 prompt) and SA−SP on FrenchRoyalty (semantic stratum). (iii) `score_campaign.py` (separate from generation, no LLM) scored the answers: Hits@Hard = norm(hard) ∈ parse(response) with the v24 functions, `hard` taken from the masked (`m`) conditions of `prompt_index`. (iv) `classify_contrasts.py` was run with the signed decisions (δ = 0.03). Two defects of the scoring script were corrected after its first runs and before any classification: the `hard` check compared masked and visible-name conditions, and a check required SA ≠ SP for the whole stratum, a requirement that §13.2/§17.2 does not contain. Both were corrected from the protocol text, not from a result; the earlier reports are kept as traces (`SCORING_v78_hard_ok_stratum_blocked`).

**19.2 Semantic stratum.** The stratum is the §13.2 definition, kept whole: 165 / 13 / 5 qids (FrenchRoyalty / YAGO3-10 / DB100K). Of these, 161 / 11 / 5 have an SA prompt different from the SP prompt; 4 (FrenchRoyalty) and 2 (YAGO3-10) have identical SA and SP prompts (the global status permutation maps their invalid status onto an invalid status, or onto itself for a single candidate); their paired difference is exactly 0 and they remain in the estimand (§17.2). This decision was fixed from the protocol text before the classification.

**19.3 Result of the frozen family** (Hits@Hard, paired per question, Holm over 4 contrasts, δ = 0.03; I90/I95 paired bootstrap):

| Contrast | n | mean | I90 | state | pairs +1 / −1 / 0 |
|---|---:|---:|---|---|---|
| FrenchRoyalty SA−N1 | 1052 | 0.0000 | [−0.0124, 0.0124] | EQUIVALENT | 32 / 32 / 988 |
| YAGO3-10 SA−N1 | 59 | +0.0169 | [−0.0339, 0.0678] | INCONCLUSIVE | 2 / 1 / 56 |
| DB100K SA−N1 | 789 | +0.0051 | [−0.0063, 0.0165] | EQUIVALENT | 17 / 13 / 759 |
| FrenchRoyalty SA−SP (stratum) | 165 | +0.0061 | [−0.0182, 0.0303] | INCONCLUSIVE | 3 / 2 / 160 |

All Holm-adjusted p = 1.0. No contrast is SUPPORTED. EQUIVALENT means "I90 inside [−0.03, +0.03] on Hits@Hard for this reader", not identity; INCONCLUSIVE does not say that there is no effect.

**19.4 Limits to state with the result.** (a) Very few pairs change: 3 to 6 % of the exposed questions in SA−N1 and 5 of 165 in SA−SP. The FrenchRoyalty SA−SP upper bound (0.0303) is 5/165: one more favourable pair would not change the state, but the bound is set by counts of single pairs and is not smooth. (b) δ = 0.03 is a signed convention whose justification is weak (compare with an exposed hit rate of about 0.15); EQUIVALENT results depend on it. (c) One reader (Qwen2.5-3B, 4-bit); no claim about other readers (Llama-3.1-8B is a separate protocol, §16.4). (d) The SHACL statuses are those "as written" (§16). (e) YAGO3-10 and DB100K SA−SP are descriptive (strata 13 and 5; not in the family).

**19.5 Secondary and exploratory, not in the family.** Per-arm UNKNOWN, empty and truncated shares are in `SCORING_REPORT.json`. Among FrenchRoyalty questions with SA ≠ N1 prompt, the share of UNKNOWN answers is 0.166 (N1) and 0.125 (SA) while the hit rate is 0.154 in both arms; the same direction is seen in DB100K (0.259 → 0.228; hit 0.142 → 0.147). These are descriptive observations made after the classification; they are reported as exploratory and carry no test.

**19.6 Reproducibility record.** Archive with the frozen package: `CAMPAIGN_OUT_v78`, `SCORING_v78` (including `CLASSIFICATION_CONFIRMATORY.json`), the signed decisions file, the family file; `score_campaign.py` and `classify_contrasts.py` were run in the same shell with `python3 -E`: Python 3.10.12, numpy 2.2.6, pandas 2.3.3 (also in `SCORING_v78/ENV_VERSIONS.txt`). The final freeze `FREEZE_v78_2026-10-17` carries a `SHA256SUMS` of all archived files (the checksum file is regenerated after the last edit of this section).
