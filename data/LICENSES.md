# Origin and licences of the input data

Checked on 14 December 2026 against the public repositories of the Scientific Data Management group (TIB). The MIT Licence of this repository ([`../LICENSE`](../LICENSE)) covers its code and documentation, not these files.

## Files in Git

| File | Origin | Licence |
|---|---|---|
| `KG/FrenchRoyalty/french_royalty.nt` (SHA-256 `12a3f2df`) | byte-identical to `KG/FrenchRoyalty/french_royalty.nt` of [SDM-TIB/CoPCA](https://github.com/SDM-TIB/CoPCA) (commit `9626048e`) and to `KG_Normalization/KG/FrenchRoyalty/french_royalty.nt` of [SDM-TIB/VANILLA](https://github.com/SDM-TIB/VANILLA) (commit `fd148eed`); [SDM-TIB/SPARKLE](https://github.com/SDM-TIB/SPARKLE) distributes the same graph in TSV form | MIT, Copyright (c) 2025 Scientific Data Management Group (CoPCA) |
| `Rules/french_royalty.csv`, `Rules/YAGO3-10.csv`, `Rules/DB100K.csv` | byte-identical to `Rules/` of CoPCA (commit `9626048e`) | MIT (CoPCA) |
| `Constraints/*/*.backup_before_fix_shacl` | byte-identical to `Constraints/` of CoPCA | MIT (CoPCA) |
| `Constraints/*/*.ttl` | CoPCA shapes, modified only in line endings, one comment (DB100K) and the projection `SELECT $this` (see [`README.md`](README.md)) | MIT (CoPCA); the modification is stated here as the licence requires the notice to be kept |
| `Constraints/*/result_*/` | validation outputs, as in CoPCA | MIT (CoPCA) |
| `KG/DB100K/DB100K.tsv` | preliminary study input | see DB100K below |

The CoPCA licence text, with its copyright notice, is in [`LICENSE-CoPCA.txt`](LICENSE-CoPCA.txt). SPaRKLE (Copyright (c) 2023 Scientific Data Management Group) and VANILLA (Copyright (c) 2025 Yashrajsinh Chudasama, Disha Purohit) are also under the MIT Licence.

## Files not in Git

| File | Origin | Licence |
|---|---|---|
| `KG/YAGO3-10/YAGO3-10.nt` (`4f8aceec`) | benchmark variant pointed to by CoPCA in the Leibniz Data Manager (https://doi.org/10.57702/y3f76e2h); YAGO3-10 is a subset of YAGO3 (Mahdisoltani, Biega, Suchanek, CIDR 2015) | YAGO3 is distributed under Creative Commons Attribution 3.0 by the YAGO team of the Max Planck Institute for Informatics; the licence field of the Leibniz Data Manager record was not checked |
| `KG/DB100K/DB100K.nt` (`c1fae19c`) | same Leibniz Data Manager record; DB100K was built by Ding et al. (ACL 2018) from the mapping-based objects of DBpedia | DBpedia data (release 3.4 and later) are distributed under Creative Commons Attribution-ShareAlike 3.0 and the GNU Free Documentation License; the licence of the DB100K release of Ding et al. and of the Leibniz Data Manager record were not checked |

## Consequences for redistribution

- Files from CoPCA, SPaRKLE and VANILLA: redistribution allowed under MIT, with the copyright notice and licence text (`LICENSE-CoPCA.txt`).
- YAGO3-10: attribution to the YAGO team (CC BY 3.0).
- DB100K and files derived from it: attribution and share-alike (CC BY-SA 3.0, which allows a later version of the same licence).
- Prompts, answers and scores built from the three graphs contain facts of these graphs, so the DB100K part stays subject to CC BY-SA 3.0 and GFDL.
- The Figshare item ([10.6084/m9.figshare.35342074](https://doi.org/10.6084/m9.figshare.35342074)) is published under CC BY 4.0, the closest licence offered by figshare.com, for the files produced by the author; its description states that third-party inputs and the facts they contribute keep the licences above.
