# Figshare item

Metadata of the item published on 16 December 2026: [10.6084/m9.figshare.35342074](https://doi.org/10.6084/m9.figshare.35342074).

| Field | Value |
|---|---|
| Title | TRACE: Tracing Rule-based And Constraint-annotated Evidence in Graph-based RAG under Controlled Knowledge Incompleteness (experiment archives) |
| Item type | Dataset |
| Authors | Adamou Hamza (University of Yaoundé I) |
| Categories | Knowledge representation and reasoning |
| Keywords | knowledge graphs; retrieval-augmented generation; SHACL; rule mining; benchmark; reproducibility |
| Description | Archives of the TRACE experiments: the signed results freeze of 23 November 2026 (67 files: protocols, inputs, prompts, answers, scores, descriptive and exploratory analyses, recomputations), the second campaign with RELFIRST and PPR, the DB100K completion of the differential validation, and the closure package v1.6 (claim matrix of 123 statements). Code, documentation and verification scripts: https://github.com/SDM-TIB/EnergyKG-THIRDWAVE/tree/trace. Every file is listed with its SHA-256 in ARTIFACT_INVENTORY.csv of that branch. The input graphs, rules and shapes come from CoPCA, SPaRKLE and VANILLA (MIT, Scientific Data Management group, TIB); YAGO3-10 derives from YAGO3 (CC BY 3.0, YAGO team, Max Planck Institute for Informatics); DB100K derives from DBpedia (CC BY-SA 3.0 and GFDL); see LICENSES.md. The CC BY 4.0 licence of this item covers the files produced by the author (prompts assembly, answers, scores, analyses, documents). Third-party inputs keep their original licences: CoPCA, SPaRKLE and VANILLA files under MIT (notice in LICENSE-CoPCA.txt), YAGO3-10 under CC BY 3.0, DB100K and the facts it contributes under CC BY-SA 3.0 and GFDL (DBpedia). See LICENSES.md for each file. |
| Funding | THIRDWAVE, Horizon Europe MSCA, Grant Agreement 101236394 |
| Related materials | the GitHub branch above (IsSupplementTo); CoPCA, SPaRKLE and VANILLA repositories (github.com/SDM-TIB, References) |
| Licence | CC BY 4.0 (figshare.com offers no CC BY-SA licence) for the files produced by the author; third-party inputs keep their licences, as stated in the description and in LICENSES.md |

## Files to upload

| File | Content |
|---|---|
| `freeze_v1.5.zip` | the 67 files of the signed freeze, in their folders `00_documents` to `08_traces`, and `decisions/decisions_v76.json` |
| `post_freeze.zip` | `ER2_QWEN_20261125T053409Z.zip`, `ER2_LLAMA_20261125T172152Z.zip`, `EV_DB100K_COMPLETION2_20261207T063059Z.zip`, `gel_v1_6.zip`, `LOGS_RESSOURCES_v27.zip`, `ER_LLM2/PROTOCOL_ER_LLM2_v1.4.md`, `ER_LLM2/DEVIATIONS_v4.md` |
| `SHA256SUMS` | SHA-256 of every file of the unpacked package |
| `ARCHIVES_SHA256.txt` | SHA-256 of the two zip files |
| `ARTIFACT_INVENTORY.csv` | copy of the inventory of the branch |
| `LICENSES.md`, `LICENSE-CoPCA.txt` | origin and licence of the inputs, and the MIT notice of CoPCA (copies of `data/` of the branch) |

A free figshare.com account has 20 GB of storage and accepts files up to 20 GB; check the size of the package (`du -sh`) before uploading.
