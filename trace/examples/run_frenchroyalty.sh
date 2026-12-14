#!/usr/bin/env bash
# End-to-end on FrenchRoyalty, CPU only, no LLM (the RAG step uses the deterministic mock).  Run from the nsrag_v22 folder.
set -e
KG=data/KG/FrenchRoyalty/french_royalty.nt
SHAPES=data/Constraints/FrenchRoyalty/FrenchRoyalty.ttl
E8=E8_CSV/E8_PCA_valid_invalid_FrenchRoyalty.csv
Q=artifacts/FrenchRoyalty/test_questions.json
OUT=out_fr

# 1. Level S on the BRINK-style questions (comparability with BRINK; PCA is favoured by construction)
python -m nsrag.cli symbolic --kg $KG --e8 $E8 --questions $Q --shapes $SHAPES --kge --out $OUT/brink
# 2. Level S on RANDOM held-out facts (the primary set for ranking claims)
python -m nsrag.cli symbolic --kg $KG --e8 $E8 --random-heldout 300 --seed 42 --shapes $SHAPES --lambda-grid --out $OUT/random
# 3. Shape audit with negatives: is a violation a signal of error, of truth, or nothing?
python -m nsrag.cli audit-shapes --kg $KG --e8 $E8 --questions $Q --shapes $SHAPES --out $OUT/audit
# 4. RAG conditions (replace --mock by --llm-url/--llm-model for a real OpenAI-compatible server)
python -m nsrag.cli rag --kg $KG --e8 $E8 --questions $Q --shapes $SHAPES --mock --mask-ids --dataset FrenchRoyalty \
    --conditions Z0 V1 G1 N1 N2 N2s N2p N2g --out $OUT/rag
# 5. Provenance and DIGIMON export
python -m nsrag.cli manifest --kg $KG --e8 $E8 --questions $Q --shapes $SHAPES --out $OUT/rag
python -m nsrag.cli export-digimon --kg $KG --e8 $E8 --questions $Q --mask-ids --out $OUT/digimon
