# FREEZE_REPORT : assemblage et vérification du gel, campagne v1.5

Rédigé le 23 novembre 2026, avant l'heure du gel (2026-11-23T14:00:00Z). Aucun résultat n'est modifié par ce rapport ; aucun LLM n'a été exécuté pour l'établir.

## 1. Documents signés

| Fichier | SHA-256 (préfixe) |
|---|---|
| `FREEZE_SCOPE_final.md` (version de l'auteur) | 149646fe |
| `SIGNOFF.md` (signé le 2026-11-23T08:38:23Z, cinq déclarations cochées) | 2905c782 |
| `claim_evidence_matrix_v7.csv` | 11bfd29f |
| `FREEZE_DATE.txt` | 383759db |

## 2. Assemblage

Script : `assemble_freeze_checked.sh` (recherche de chaque entrée par nom et par préfixe SHA-256, copie, contrôle de la copie, refus d'écraser une destination existante, code d'erreur en cas d'absence). Destination sur le poste de l'auteur : `~/RESULTS_FREEZE_20261123`.

- Premier lancement : 56 entrées sur 57 retrouvées et contrôlées, plus le dossier `SCORING_v79` (6 fichiers) ; code retour 4.
- Entrée absente : `scientific_archive_20260918_083916_tar.gz` (audit C historique). L'archive existait sur le poste sous le nom `scientific_archive_20260918_083916.tar.gz` ; le script cherche le nom exact.
- Correction : archive retrouvée par son empreinte (bf2f1ab1276b24271b049fdd11e287f40ac330971d72bc7f0de915736c16846e), copiée sous le nom attendu dans `06_historique/`, manifeste régénéré.

Aucune autre entrée n'a été ajoutée, retirée ou modifiée après le lancement du script.

## 3. Manifeste

`MANIFEST_SHA256.txt` (SHA-256 116886546b9c2bea3a9bd6a2bb5888afefe8540081d7dff44deba51b08e1c73a) : 67 fichiers, soit les 57 entrées du périmètre, les 4 documents signés et les 6 fichiers de `SCORING_v79`. Le manifeste ne se liste pas lui-même. Contrôle `sha256sum -c` après régénération : conforme pour les 67 fichiers.

Contrôle indépendant du manifeste reçu : les empreintes du protocole, de la famille confirmatoire, de `v24.py`, de `er_lite.py`, des trois graphes, des trois fichiers de shapes, de l'archive de la porte G-c, de l'archive historique, des quatre documents signés et des fichiers `SCORING_REPORT.json` et `CONTRASTS_CONFIRMATORY.json` de `SCORING_v79` sont celles du périmètre.

## 4. Contrôle CL11 sur les scores par question de `SCORING_v79` (Qwen)

Réserve inscrite au périmètre : le G0 de Qwen n'avait été contrôlé que sur le rapport agrégé. Contrôle fait sur les scores par question, joints aux fichiers de disponibilité `ED_DISPO_QUESTIONS_<KG>.csv` (646a1ac3 / 9e445789 / 094fd0dc), par identifiant de question. Script `cl11_v79.py` (0b053007), sortie `CL11_v79.json` (8e897c81).

| Graphe | Questions | G0 : hits | G0 : réponse absente du contexte | hits si absente | G1 : réponse absente | hits si absente |
|---|---:|---:|---:|---:|---:|---:|
| FrenchRoyalty | 1 131 | 628 (0,555) | 224 | 0 | 613 | 0 |
| YAGO3-10 | 560 | 292 (0,521) | 154 | 0 | 356 | 0 |
| DB100K | 2 100 | 921 (0,439) | 686 | 0 | 1 492 | 0 |

Fichiers de scores : `SCORES_FrenchRoyalty.csv` 11a4a954, `SCORES_YAGO3-10.csv` c2a40d05, `SCORES_DB100K.csv` 6a91d995, identiques au manifeste. Les taux G0 retrouvent ceux du tableau Hits@Hard (0,555 / 0,521 / 0,439).

**CL11 est vérifiée sans réserve** : sous masquage, Qwen ne produit la réponse ni en G0 ni en G1 quand l'entité réponse est absente du contexte, comme Llama.

## 5. État

| Élément | État |
|---|---|
| Documents signés | conformes |
| 57 entrées du périmètre | présentes et conformes |
| Manifeste (67 fichiers) | conforme |
| Matrice des preuves | 34 affirmations sur 34 vérifiées ; réserve CL11 levée par ce rapport |
| Nuances maintenues | CL25 (résultat historique, campagne A) ; CL32 (libellé du lecteur) ; borne I90 de C3 Qwen (0,0165 contre 0,016) |

Le gel prend effet à 2026-11-23T14:00:00Z. Toute analyse ultérieure sera étiquetée post-gel et datée dans ce dossier.
