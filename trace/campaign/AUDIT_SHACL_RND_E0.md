# Audit SHACL des statuts et de l'interaction FR/RND (sans LLM, descriptif)

## FrenchRoyalty (n=1131 questions)

- Questions avec ≥1 candidat dans SA : 1052 (93.0%) ; candidats au total : 3858
- Répartition des statuts, SA : {'COMPLIANT': '3680 (95.4%)', 'VIOLATES_SHAPE_AS_WRITTEN': '178 (4.6%)'}
- Répartition des statuts, SP : {'COMPLIANT': '3680 (95.4%)', 'VIOLATES_SHAPE_AS_WRITTEN': '178 (4.6%)'}
- Questions où le prompt SA diffère du prompt SP : 295 (26.1%)
- Questions à candidats avec statut unique : 888/1052 ; statuts mixtes : 164/1052
- Candidats dont l'objet = entité réponse (autre relation que la cible) : 266 ; statuts {'COMPLIANT': '261 (98.1%)', 'VIOLATES_SHAPE_AS_WRITTEN': '5 (1.9%)'}
- Autres candidats : 3592 ; statuts {'COMPLIANT': '3419 (95.2%)', 'VIOLATES_SHAPE_AS_WRITTEN': '173 (4.8%)'}
- Questions avec ≥1 candidat portant l'entité réponse : 222
- Qwen, questions avec ≥1 statut non COMPLIANT (n=165) : SA−N1 -0.036, SA−SP +0.006
- Llama, questions avec ≥1 statut non COMPLIANT (n=165) : SA−N1 +0.036, SA−SP +0.036

## YAGO3-10 (n=560 questions)

- Questions avec ≥1 candidat dans SA : 59 (10.5%) ; candidats au total : 114
- Répartition des statuts, SA : {'COMPLIANT': '98 (86.0%)', 'VIOLATES_SHAPE_AS_WRITTEN': '16 (14.0%)'}
- Répartition des statuts, SP : {'COMPLIANT': '98 (86.0%)', 'VIOLATES_SHAPE_AS_WRITTEN': '16 (14.0%)'}
- Questions où le prompt SA diffère du prompt SP : 21 (3.8%)
- Questions à candidats avec statut unique : 52/59 ; statuts mixtes : 7/59
- Candidats dont l'objet = entité réponse (autre relation que la cible) : 9 ; statuts {'COMPLIANT': '2 (22.2%)', 'VIOLATES_SHAPE_AS_WRITTEN': '7 (77.8%)'}
- Autres candidats : 105 ; statuts {'COMPLIANT': '96 (91.4%)', 'VIOLATES_SHAPE_AS_WRITTEN': '9 (8.6%)'}
- Questions avec ≥1 candidat portant l'entité réponse : 9
- Qwen, questions avec ≥1 statut non COMPLIANT (n=13) : SA−N1 +0.077, SA−SP +0.077
- Llama, questions avec ≥1 statut non COMPLIANT (n=13) : SA−N1 -0.077, SA−SP -0.077

## DB100K (n=2100 questions)

- Questions avec ≥1 candidat dans SA : 789 (37.6%) ; candidats au total : 1982
- Répartition des statuts, SA : {'COMPLIANT': '1974 (99.6%)', 'VIOLATES_SHAPE_AS_WRITTEN': '8 (0.4%)'}
- Répartition des statuts, SP : {'COMPLIANT': '1974 (99.6%)', 'VIOLATES_SHAPE_AS_WRITTEN': '8 (0.4%)'}
- Questions où le prompt SA diffère du prompt SP : 13 (0.6%)
- Questions à candidats avec statut unique : 784/789 ; statuts mixtes : 5/789
- Candidats dont l'objet = entité réponse (autre relation que la cible) : 240 ; statuts {'COMPLIANT': '240 (100.0%)'}
- Autres candidats : 1742 ; statuts {'COMPLIANT': '1734 (99.5%)', 'VIOLATES_SHAPE_AS_WRITTEN': '8 (0.5%)'}
- Questions avec ≥1 candidat portant l'entité réponse : 199
- Qwen, questions avec ≥1 statut non COMPLIANT (n=5) : SA−N1 +0.000, SA−SP +0.000
- Llama, questions avec ≥1 statut non COMPLIANT (n=5) : SA−N1 +0.000, SA−SP +0.000

# Audit FrenchRoyalty / RND, Qwen v79 vs Llama R1 (descriptif, exploratoire)

## FrenchRoyalty RND (n=1000)

- Qwen: G1 correct→N1 perdu 86, G1 faux→N1 gagné 55, stables corrects 86; abstention G1 0.333 → N1 0.175; Hits@Hard sachant réponse donnée 0.258 → 0.171
- Llama: G1 correct→N1 perdu 66, G1 faux→N1 gagné 85, stables corrects 175; abstention G1 0.146 → N1 0.089; Hits@Hard sachant réponse donnée 0.282 → 0.285
- sans candidat (n=53): Qwen N1−G1 +0.000 ; Llama +0.000 ; interaction +0.000
- avec ≥1 candidat (n=947): Qwen N1−G1 -0.033 [-0.057, -0.008] ; Llama +0.020 [-0.005, +0.046] ; interaction +0.053 [+0.021, +0.084]
- candidat portant l'entité réponse (n=169): Qwen N1−G1 +0.089 [+0.000, +0.178] ; Llama +0.320 [+0.237, +0.402] ; interaction +0.231 [+0.112, +0.349]
- pertes N1<G1: Qwen 86, Llama 66, communes 19; gains: Qwen 55, Llama 85, communs 21
- nombre moyen de candidats: perdants Qwen 3.80, perdants Llama 3.79, tous RND 3.59
- Qwen abstention en G1 puis réponse en N1: fausse 147, correcte 25
- Llama abstention en G1 puis réponse en N1: fausse 51, correcte 28

## DB100K RND (n=1000)

- Qwen: G1 correct→N1 perdu 2, G1 faux→N1 gagné 4, stables corrects 60; abstention G1 0.491 → N1 0.473; Hits@Hard sachant réponse donnée 0.122 → 0.121
- Llama: G1 correct→N1 perdu 2, G1 faux→N1 gagné 5, stables corrects 64; abstention G1 0.386 → N1 0.373; Hits@Hard sachant réponse donnée 0.107 → 0.110
- sans candidat (n=889): Qwen N1−G1 +0.000 ; Llama +0.000 ; interaction +0.000
- avec ≥1 candidat (n=111): Qwen N1−G1 +0.018 [-0.027, +0.063] ; Llama +0.027 [-0.018, +0.072] ; interaction +0.009 [-0.036, +0.054]
- candidat portant l'entité réponse (n=10): Qwen N1−G1 +0.300 [+0.000, +0.600] ; Llama +0.400 [+0.100, +0.700] ; interaction +0.100 [-0.202, +0.400]
- pertes N1<G1: Qwen 2, Llama 2, communes 1; gains: Qwen 4, Llama 5, communs 2
- nombre moyen de candidats: perdants Qwen 1.50, perdants Llama 3.00, tous RND 0.26
- Qwen abstention en G1 puis réponse en N1: fausse 19, correcte 4
- Llama abstention en G1 puis réponse en N1: fausse 11, correcte 4

# Récupérateur historique de E0 et statut de G0

- Les journaux de l'ancienne campagne indiquent `RETRIEVER_TO_RUN='onehop'` (FrenchRoyalty, DB100K) et une condition `E0_complete_baseline`. Le récupérateur historique était donc configuré sur `onehop`.
- Non vérifié : que `retrieve_declared('onehop')` historique et `nsrag.v24.onehop` + `fixed_context` appliquent exactement le même tri, la même déduplication et la même coupure à 8 faits. Le code historique n'a pas été comparé ligne à ligne ici.
- Contrôle empirique grossier (questions ORIG, n = 100, Hits@Hard de G0 de cette campagne) : FR Qwen 0,36 / Llama 0,50 ; DB100K 0,41 / 0,39 ; YAGO 0,51 / 0,38. Les journaux historiques FR (onehop) donnent 0,42 (Qwen) et 0,47 (Llama) sur une ligne que je suppose être E0 ; la correspondance ligne ↔ condition n'est pas établie. Ordres de grandeur compatibles, non identiques (textes système et ordre des faits différents).
- Décision : G0 reste « analogue de E0 », non « équivalent ».

# Notes de méthode
- Statuts lus dans les prompts SA/SP masqués de `G6_OUT_v79`; candidat = ligne INFERRED ; entité réponse = objet de la ligne ORACLE du bras O.
- Aucune ligne UNKNOWN dans aucun bras ; la correspondance candidat ↔ cible exacte est nulle par construction (le générateur exclut les faits retirés).
- Descriptif et exploratoire ; la famille §19 n'est pas modifiée.
