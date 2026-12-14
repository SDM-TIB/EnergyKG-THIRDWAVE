> Note. This folder holds the `nsrag` package as used by the frozen study (generator `nsrag/v24.py`, SHA-256 `709732c2`). The text below is the development README of the package, kept as written; test counts in it predate the final version. With `pip install -r requirements.txt` and no data, `python -m pytest tests -q` gives 139 passed and 11 skipped (Python 3.13).

# nsrag 0.23, constraint-conditioned symbolic inference for KG-RAG (protocol v23)

Reuses the CoPCA artifacts (KG, AMIE rules, `PCA_valid` / `PCA_invalid`, SHACL shapes, validation logs) and applies them to RAG with BRINK-style
questions, DIGIMON-style operator chains, and a SPaRKLE-style rule+KGE comparator.  CPU only; the LLM is any OpenAI-compatible server.

## Run from the folder (the package is not installed system-wide)
    tar -xzf nsrag_v22.tar.gz && cd nsrag_v22 && pip install -r requirements.txt
    python3 -m nsrag.cli --help                      # must be run FROM nsrag_v22/ (or: export PYTHONPATH=$PWD)
    export RS=<run_state>; bash examples/run_copca_check.sh DB100K      # builds the paths, checks they exist, fidelity test, then the leakage control

## Install and test
    pip install -r requirements.txt
    python -m pytest tests -q                         # 92 pass, 9 skipped without real data
    export NSRAG_FR_KG=... NSRAG_FR_SHAPES=... NSRAG_FR_E8=... NSRAG_FR_QUESTIONS=... NSRAG_FR_COPCA_LOG=...
    # NSRAG_FR_SHAPES must use `SELECT $this`: the OFFICIAL CoPCA / VANILLA file projects `SELECT ($this AS ?this)`, which pySHACL refuses (the SPARQL path accepts both)
    python -m pytest tests -q                         # 120 pass with the FrenchRoyalty files (about 70 s); NSRAG_FR_COPCA_LOG enables the calculator test

## Commands  (`python -m nsrag.cli <command> --help`)
| command | what it does |
|---|---|
| `symbolic` | Level S, no LLM: policies P0..P11 on BRINK-style questions (`--questions`) or random held-out facts (`--random-heldout N --seed S`); `--shapes` computes entity validity ON THE INCOMPLETE GRAPH; `--kge` adds TransE and the hybrid; `--lambda-grid` adds PCA + lambda (PCA_valid - PCA_invalid) |
| `compare-partitions` | per shape: entities violating under standard SHACL vs the CoPCA log (DB100K: 2,629 only-standard, 2,230 only-log: which shape?) |
| `verify-copca` | checks the re-implementation of the CoPCA calculator against an E8 file (four counts and PCA_valid / PCA_invalid, rule by rule); run it on every KG first |
| `leakage` | **the leakage control** with the exact CoPCA definition: regimes A (E8 file), X1 (re-implementation, G_C, CoPCA partition: must equal A), X2 (G_C, standard partition), **X3 (G_I, standard partition on G_I: leak-free)**, X4 (G_I, CoPCA partition); P9 / P9a / P9f against P1 and P8a against P0 at constant pool |
| `provenance` | fact sheet of a KG file (raw lines, canonical triples, type triples, entities, relations, SHA-256) next to the official CoPCA figures |
| `make-gi` | writes G_I as N-Triples (and the removed heads): the input to re-run the CoPCA validation and constraint-driven PCA calculators so that PCA_valid / PCA_invalid never see the test facts |
| `audit-shapes` | per shape: P(violation \| true), P(violation \| negative), likelihood ratio with CI, Fisher p, verdict `useful` / `inverted` / `non-discriminating` |
| `rag` | conditions Z0 (zero-shot), V1 (vanilla, TF-IDF), G1 (one-hop), N1 (PCA candidates), N2 (entity-conditional CoPCA candidates), N2s / N2x (status / explicit annotation), N2g (hard gate), N2p (placebo); `--mask-ids` for BRINK private IDs; `--mock` for a dry run |
| `export-digimon` | `Question.json`, `Corpus.json`, `graph.graphml` in the layout read in DIGIMON's code |
| `manifest` | SHA-256 of every input, seeds, library versions |

Records of `rag` follow the v20 checkpoint schema (plus `context_hash`), so the v20 analysis tools read them.

## Fidelity of the CoPCA re-implementation (measured on the VM)
`nsrag verify-copca` against the E8 files, rule by rule: **FrenchRoyalty 312 / 312, YAGO3-10 236 / 236 (four counts, PCA_valid, PCA_invalid, 0 log entity absent from the graph),
DB100K 4,146 / 4,146**.  Rule 3062 (`?a type ?f  ?b type ?f => ?a similar ?b`) used to exceed the join budget (reported as not computed, never as reproduced); the enumeration is now
seeded on the head subjects that have a fact of the head relation (identical result, far cheaper on hub joins).  `nsrag compare-partitions` locates, per shape, the entities that differ
between standard SHACL and the CoPCA log; `leakage` also writes `LEAKAGE_DESCRIPTORS.csv` (how many queries are exposed to a discriminating rule).
Two bugs found on the way: relations of different namespaces sharing a local name were merged (FrenchRoyalty `rdf:type`, DB100K the same; entities: 32 names on YAGO3-10), and the log
reader cut IRIs at the first `)` (YAGO3-10: 4,239 players).  `leakage` and `verify-copca` now keep colliding IRIs apart by default (`--merge-local-names` restores the v20 behaviour).
`verify-copca --strict` fails if a log entity is absent from the graph or a computable rule is not reproduced.

## Bug fixed after the DB100K partition comparison
`ShapeAuditor` took ONE set of targets for all shapes (the union of every `sh:targetClass`).  A shape that targets `dbo:SportsTeam` then reported the nodes that only belong to a class targeted by another
shape (DB100K `TeamLeagueShape`: 2,647 violations, 0 in the CoPCA log).  Targets are now per shape.  Every earlier DB100K `leakage` run used the polluted inference-time partition: re-run it.
`compare-partitions --free-this` CONFIRMED that Trav-SHACL read the `?this` typo of `LocationTimeZoneShape` as a free variable: 5,893 violators = the CoPCA log, and the six DB100K shapes then coincide exactly (`leakage --free-this` reproduces that partition for inference).  Re-run of DB100K (3 seeds) with per-shape targets: P9 and P8a results practically unchanged.

## Shape audit: negatives and verdict
`audit-shapes --corrupt object|subject|both`.  A shape that depends only on the SUBJECT gives a true fact and its object-corrupted negative the same status by construction (SGKG: 0.497 vs 0.497, verdict
"non-discriminating"); corrupting the SUBJECT reveals it is inverted (0.497 vs 0.003).  Report the verdict under both.  `examples/audit_synthetic.py` audits the synthetic benchmarks of VANILLA.

## Unattended audit batch
`export RS=...run_state; nohup bash examples/run_audit_batch.sh > ~/audit_batch.out 2>&1 &` runs, for each KG, provenance, real latency (`latency`), strict fidelity, `estimator-decomposition`, `shape-subsets`,
`audit-shapes` (4,000 facts, seeds 42/7/11, both corruptions) and `leakage` with the structural counters; resumable, a failing step does not stop the batch, everything under `~/audit_batch`, with
`SUMMARY.md` (replication rule declared in advance: seed 42 = discovery, seeds 7 and 11 = confirmation) and a tarball.  Tested on FrenchRoyalty.
Research-artefact guarantees: `MANIFEST.json` (code hash, library versions, SHA-256 of every input), `STATUS.tsv` (exact command, exit code, duration, expected output), statuses OK / FAIL / TIMEOUT / EMPTY_OUTPUT
(exit 0 with a missing or empty output is never a success) / SKIP_DONE / STALE_RERUN; resume skips a step only if it succeeded with the same code AND the same inputs.  `BATCH_SELFTEST=1` checks the step logic.
`shape-subsets` includes NONE (empty partition) and two PLACEBO partitions (random, same size as the real one).

## Candidate-level audit
`nsrag delta-rerank`: for every candidate of P1, does ADDING it create a violation of a shape (subset)?  Reports P(hard answer | flagged) vs P(hard answer | not flagged) (the label is available on the real RAG population),
and the effect of GATING (remove flagged) / DEMOTING (rank last).  `shape-subsets` now also reports exposure counters (queries whose topic is invalid under the partition, with >= 2 candidates; queries whose
P9 score / rank actually changed vs NONE): an effect of exactly 0.0000 is ambiguous without them.  The batch runs both.

## The v24 campaign in ONE launch
`examples/run_v24_all.sh` chains: preflight (GPU, packages, weights, disk, SHA-256 of the data against the v20 manifest), build of the final prompts (`v24-build`, CPU, one process per KG, HARD GATE: no entity name in a masked prompt),
pilot (`v24-pilot`: 50 prompts, batch 1 against batch B, throughput, parseable share), campaign (`v24-run`: Qwen2.5-3B, greedy, 48 tokens, resumable, time-budgeted, question-major order), pre-registered analysis (`v24-analyze`) and archive.
Re-running the same command resumes; `bash examples/run_v24_all.sh analyze` analyses whatever is answered; `touch $OUT/STOP` stops cleanly.  Protocol: `Protocole_v24_declare_avant_execution.md`.
A `stub` backend (`BACKEND=stub`) exercises the whole chain without a GPU.

## Follow a running batch
`python3 examples/audit_progress.py` (read-only; `watch -n 60 ...` to refresh): steps done / planned per KG, the step running now with its command and elapsed time, failed steps, an ETA and an expected end time
(default durations per step type, rescaled by what THIS machine actually does; the DB100K figures stay estimates until DB100K has started).  `--no-deltarerank` if the batch was launched before those steps existed.
**Following a RELAUNCH in a folder that already holds an older run** (ONLY=... KGS=...): pass the same regex and the batch's .out file, otherwise the old OK lines are counted as done:
`python3 examples/audit_progress.py --kgs "YAGO3-10 DB100K" --only '_02_latency|_05_subsets|_06_audit|_07_leakage|_08_leakage|_09_deltarerank' --log ~/audit_batch_fix.out`.

## Validity guards (after the batch of 9 October 2026)
That batch ran YAGO3-10 and DB100K with FrenchRoyalty's shape file (a launcher bug: `SHAPES` was not reset per KG) and every shape-dependent step still printed OK.  Now: the launcher resets and prints the shape file per KG;
the CLI REFUSES a shape file none of whose relations occurs in the graph; `SUMMARY.md` opens with validity warnings (same shapes file for two KGs; 0 violating entities against a log of thousands).  An OK status
only says that the command finished.

## Why scores change but ranks do not
`shape-subsets` classifies, among queries with >= 2 candidates whose P9 scores changed vs NONE: A = every candidate shifted by the same amount (no differential signal), B = shifts differ but the order is unchanged
(signal too weak to reorder), C = order (or ties) changed.

## Information test of a signal
`nsrag fusion-probe`: a learned fusion (logistic regression, 5-fold cross-validation grouped by question, statistics recomputed on G_I: no leak) with an ABLATION LADDER: F0 PCA alone (= P1, sanity),
F1 + CoPCA estimator (empty partition), F2 + rule size and type, F3 + number of rules, F4 F3 + validity (real partition) vs F4p (PLACEBO partition), F5 F3 + DeltaSHACL flag, F6 both; paired contrasts between rungs.
The batch runs it (`_10_fusion`, exploratory seeds) and a CONFIRMATORY run (`_11_fusion_confirm`: fresh seed 2027, N = 3000, 1500 for FrenchRoyalty; use a NEW output folder): `python3 examples/fusion_confirmatory.py ~/audit_batch` applies Holm over the
pre-declared family (5 primary contrasts x KGs); a contrast is SUPPORTED only if Holm p < 0.05 AND the 95% interval excludes 0.  `delta-rerank` also reports PROMOTE (flagged candidates ranked first).

## What changed in 0.23 (cross-audit of v21 / v22)
* `rules.load_rules` is strict: the three E8 files do not share one schema (YAGO3-10 uses `Pca_Confidence`, `Support`, `Body_Size`...), a missing or non-numeric PCA is an
  ERROR (it used to become a silent 0), AMIE log lines at the end of a rules file are dropped and counted (YAGO3-10: 3 rows, so **236 rules, not 239**).
* `Rule.fun_side`: 30-38 % of the rules of FrenchRoyalty / DB100K and 19 % of YAGO3-10 have their functional variable on the OBJECT side of the head.  This does NOT matter for
  CoPCA, whose statistics are conditioned on `?a` (the head subject in every rule of the three KGs); `P9f` is therefore not the CoPCA definition.
* `rules.copca_stats`: the exact re-implementation of the CoPCA calculator on any graph and partition (`conditional_stats` is obsolete).
* `stats`: paired bootstrap, sign-flip permutation test, Holm correction, zero-discordance bound.
* `metrics`: explicit modes (`split_on_spaces`, `strip_pad`); whether BRINK's evaluator drops `<pad>` is NOT verified.
* `to_graphml` writes a DIRECTED graph by default (DIGIMON's storage keeps directed graphs); the undirected merge of (A,B) and (B,A) is optional.
* ΔSHACL: measured scaling on synthetic graphs (`examples/bench_delta.py`).

## Design decisions that come from real findings
* **Three objects never conflated**: the CoPCA partition (entities that already violate a shape on the complete graph), static SHACL V(G), and the
  differential dV(c) = V(G+c) - V(G).  A candidate can have a CoPCA-invalid subject and still induce no violation.
* **No leakage by construction**: candidates come from G_I only; the complete graph is used only to know which other answers are true when scoring.
  Entity validity must be computed on G_I (`symbolic --shapes` does).  Scores recomputed on G_I: `rules.rescore`.
* **MRR already contains coverage** (a missing answer counts 0).  Never report coverage x MRR.
* **Persistent evidence store** (`context.EvidenceStore`): every condition of a question shows exactly the same declared facts, also after a restart.
  This fixes a defect seen on a real campaign (ToG: E1 and E2 differed for 79 / 100 questions after a relaunch).
* **Determinism**: indices are built from sorted facts and every iteration is ordered; nothing depends on PYTHONHASHSEED.
* **Exact and fast dV(c)**: for `sh:select` shapes the SELECT is evaluated directly in SPARQL (identical to pySHACL, tested) and the delta rule seeds only
  the triple patterns that can contain the new triple.  FrenchRoyalty: V(G_I) 0.09 s instead of 14.0 s (x159), 5 ms per candidate instead of ~400 ms.
  `delta_new_full` (pySHACL, all targets) and `delta_new_endpoints` (pySHACL restricted to {subject, object}, as the v20 pipeline does) are kept as references.
* **Metrics are set-based (BRINK)**, not DIGIMON's substring accuracy.

## Main finding of the leakage control (FrenchRoyalty)
`rules.copca_stats` re-implements the official CoPCA calculator (`constraint-driven-pca-calculator.py`): validity is attached to every entity (valid unless in the
validation report), counts are over DISTINCT entities bound to the anchor variable `?a` (the head subject in 100 % of the rules of the three KGs), the PCA body requires
the head subject to have some object.  `nsrag verify-copca` reproduces `PCA_valid` / `PCA_invalid` for 312 / 312 rules of FrenchRoyalty (the four raw counts for 94.9 %).
With that exact definition recomputed on the INCOMPLETE graph (statistics and partition), the entity-conditional policy P9 keeps its gain over P1: +0.058 (BRINK-style) and
+0.032 / +0.037 / +0.042 (random held-out, 3 seeds), all with a 95 % interval above 0; the leaky statistics of the E8 file give a smaller gain on random facts, because the leak
helps the P1 baseline.  Open: rule structures still come from the complete graph (no re-mining), a single KG, and DB100K must be re-run with `nsrag leakage`.
`rules.conditional_stats` (an earlier "CoPCA-style" estimator) is NOT the CoPCA definition and led to a wrong conclusion: do not use it for CoPCA statistics.

## Validation status
Tested: unit tests on a synthetic family (hand-computed AMIE metrics, ranking semantics, resume after a truncated line, restart consistency, ID masking,
DIGIMON file formats, metrics), the delta rule against the pySHACL reference (>= 15 invalid and 3rd-party cases), and on real FrenchRoyalty data: the rule engine
reproduces AMIE (>= 90 % identical statistics), Level S reproduces the established numbers, the shape audit reproduces the "inverted" verdict.
Scaling of dV(c) on synthetic graphs: about 4-6 ms per candidate from 8 k to 630 k triples (pySHACL restricted to {subject, object}: 0.2 s to 5 s at 8 k to 168 k triples, growing with the graph).
The 11 shapes of FrenchRoyalty, DB100K and YAGO3-10 are read without fallback.

NOT tested: DB100K and YAGO3-10 end to end (no data in the test environment), a real LLM, DIGIMON executed on the exported files, scalability of the
SPARQL evaluation on the 788k-triple DB100K graph.  `kge.py` is a TransE baseline with untuned hyper-parameters and is NOT the SPaRKLE implementation.
`V1` is a lexical variant of vanilla RAG (DIGIMON embeds text chunks).  The mock LLM exists only to exercise the pipeline: its scores are not LLM evidence.
