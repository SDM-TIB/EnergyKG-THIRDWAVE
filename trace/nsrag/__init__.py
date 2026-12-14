"""nsrag: constraint-conditioned symbolic inference for KG-RAG under incomplete knowledge (protocol v22).

Modules
    kg           graphs, BRINK-style removal, random held-out facts, entity-ID masking, DIGIMON export
    rules        AMIE / CoPCA rules, a deterministic rule engine validated against AMIE metrics, re-scoring on any graph
    symbolic     candidate generation, rule-selection / scoring policies, filtered ranking metrics, bootstrap
    kge          a small TransE baseline and a rule+KGE hybrid (SPaRKLE-style comparator, NOT the original implementation)
    constraints  SHACL: static violations, differential (induced) violations, local validation, shape audit with negatives
    context      retrieval operators (one-hop, TF-IDF 'vanilla'), context building, persistent evidence store
    llm          OpenAI-compatible client with a content-addressed cache, and a deterministic mock
    rag          conditions as operator chains, resumable runner, BRINK metrics, matched-baseline check
    manifest     provenance: hashes of every input, seeds, versions
"""
__version__ = "0.23.0"
