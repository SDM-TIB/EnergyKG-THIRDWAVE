# Data

Origin and licence of each file: [`LICENSES.md`](LICENSES.md).

This directory holds the inputs of both the preliminary study (campaigns A and B, `src/`) and the frozen study (campaign v1.5, `trace/`). The layout and file names below are those the code expects; do not rename them.

```text
data/
  KG/
    FrenchRoyalty/french_royalty.nt
    YAGO3-10/YAGO3-10.nt              not in Git (size); place it here
    DB100K/DB100K.nt                  not in Git (size); place it here
    DB100K/DB100K.tsv                 campaigns A and B only; not used by v1.5
  Rules/
    french_royalty.csv
    YAGO3-10.csv
    DB100K.csv
  Constraints/
    FrenchRoyalty/FrenchRoyalty.ttl
    FrenchRoyalty/FrenchRoyalty.ttl.backup_before_fix_shacl
    FrenchRoyalty/result_FrenchRoyalty/   validation outputs (not shapes)
    YAGO3-10/YAGO3-10.ttl
    YAGO3-10/YAGO3-10.ttl.backup_before_fix_shacl
    YAGO3-10/result_YAGO3-10/
    DB100K/db100k.ttl
    DB100K/db100k.ttl.backup_before_fix_shacl
    DB100K/result_DB100K/
```

## Files used by campaign v1.5

SHA-256 prefixes (first eight hexadecimal digits). A file with another hash is not the file of the study.

| File | SHA-256 prefix | In Git | Note |
|---|---|---|---|
| `KG/FrenchRoyalty/french_royalty.nt` | `12a3f2df` | yes | 8,420 semantic facts |
| `KG/YAGO3-10/YAGO3-10.nt` | `4f8aceec` | no | 1,088,920 semantic facts |
| `KG/DB100K/DB100K.nt` | `c1fae19c` | no | 683,902 semantic facts |
| `Rules/french_royalty.csv` | `552e3a3a` | yes | 312 rules, 208 with PCA of at least 0.4 |
| `Rules/YAGO3-10.csv` | `39baf560` | yes | 236 rules (plus two mining-log rows), 54 retained |
| `Rules/DB100K.csv` | `dd1f7a85` | yes | 4,146 rules, 1,708 retained |
| `Constraints/FrenchRoyalty/FrenchRoyalty.ttl` | `551ebcbb` | yes | 1 shape |
| `Constraints/YAGO3-10/YAGO3-10.ttl` | `8bd8dd42` | yes | 4 shapes |
| `Constraints/DB100K/db100k.ttl` | `b77f7e95` | yes | 6 shapes |

Semantic facts (G+) are the entity-valued relational facts. The RDF files are the validation graphs D_ref used by the SHACL checks; they contain more triples. Counts measured on the frozen files on 2026-12-10 (whitespace-normalised distinct lines; `len(g)` with rdflib 7.6.0 gives 12,265 for FrenchRoyalty):

| File | SHA-256 | lines | distinct triples (D_ref) | `rdf:type` | other triples | G+ | D_ref minus G+ |
|---|---|---:|---:|---:|---:|---:|---:|
| `french_royalty.nt` | `12a3f2df` | 12,265 | 12,265 | 2,222 | 10,043 | 8,420 | 3,845 |
| `YAGO3-10.nt` | `4f8aceec` | 1,202,027 | 1,202,021 | 112,981 | 1,089,040 | 1,088,920 | 113,101 |
| `DB100K.nt` | `c1fae19c` | 788,047 | 787,933 | 90,475 | 697,458 | 683,902 | 104,031 |

D_ref minus G+ is reproduced by `trace/scripts/diagnose_graph_counts.py` with the pipeline code: FrenchRoyalty 2,222 `rdf:type` + 1,623 triples of its own predicate `http://FrenchRoyalty.org/type`; DB100K 90,475 `rdf:type` + 13,556 of `http://db100k.org/type`; YAGO3-10 112,981 `rdf:type` + 120 entity-valued triples whose language-prefixed IRIs (for example `resource/de/X`) collapse onto the unprefixed fact when IRIs are reduced to local names. The provenance record's 1,201,880 « canonical » triples for YAGO3-10 is this local-name count.

**Rules.** The three rule files are the `Rules/` files of the CoPCA repository at commit `9626048e`. The v1.5 study reads them through derived files (`E8_PCA_valid_invalid_<KG>.csv`, prefixes `fb1a4544`, `51fbba76`, `cddfd978`) whose rule bodies, heads and PCA confidences are identical row by row; the derived files only add columns that the pipeline does not use. The mining parameters of these rules are not available, and the rules were mined on the complete graphs.

**Shapes.** The `.ttl` files differ from the CoPCA files only in line endings, a comment (DB100K) and the projection `SELECT $this` instead of `SELECT ($this AS ?this)`, which pySHACL requires. The `*.backup_before_fix_shacl` files are byte-identical to the CoPCA files (`7dfc3845`, `6155365b`, `86a880a9`) and are kept as provenance records. The `result_*` directories contain validation outputs; they are not shapes and are not read as such.

**DB100K.** `KG/DB100K/DB100K.tsv` (`63f9e688`) belongs to campaigns A and B; the v1.5 study uses `DB100K.nt`.

## Obtaining the files not in Git

The CoPCA repository points to the Leibniz Data Manager for the YAGO3-10 and DB100K benchmarks (https://doi.org/10.57702/y3f76e2h); each benchmark there has several variants. Only the files with the hashes above reproduce the study. Copy them to the paths above and check their SHA-256 before any run:

```bash
sha256sum data/KG/YAGO3-10/YAGO3-10.nt data/KG/DB100K/DB100K.nt
```

## Another location

```bash
export DATA_ROOT_OVERRIDE=/path/to/data
```

The directory must contain `KG/`, `Constraints/` and `Rules/` with the layout above. Runtime checkpoints and generated files stay under the configured runtime root.
