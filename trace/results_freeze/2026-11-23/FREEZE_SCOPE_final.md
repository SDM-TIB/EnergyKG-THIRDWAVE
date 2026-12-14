# FREEZE_SCOPE (version finale, 23 novembre 2026)

Périmètre du gel des résultats de la campagne v1.5. Date et heure du gel (D4, décidée le 22 novembre 2026) : **lundi 23 novembre 2026, 15 h 00 heure de Douala (UTC+1), soit 2026-11-23T14:00:00Z** (`FREEZE_DATE.txt`). Ce document ne vaut gel qu'après signature de `SIGNOFF.md`. Tout fichier produit après cette heure est hors gel, sauf les manifestes et le rapport du gel.

Auteur de la version de travail : Adamou Hamza (University of Yaoundé I). Manuscrit soumis en « Anonymous Author(s) ». Décision D1 de l'auteur, 23 novembre 2026 : aucune confirmation des co-auteurs n'est requise pour ce gel.

## 1. Catégories

| Catégorie | Contenu | Lecteur |
|---|---|---|
| Confirmatoire | campagne v1.5, contrastes C1 à C4 ; E-F (FrenchRoyalty, 163 questions) | Qwen2.5-3B-Instruct |
| Descriptif | parcours de l'évidence (E-AV), atteignabilité à deux sauts (E-AV2), E-P, E-GP par strate, E-R-lite (ONEHOP, RELFIRST, PPR), ΔSHACL (E-V-lite), couverture et signalements des prompts | aucun LLM |
| Exploratoire | second lecteur sur la campagne (R1), E-F-R1, E-C2, E-C2-R1, E-R-LLM, E-U-lite | Llama-3.1-8B-Instruct ; Qwen pour E-C2 et E-R-LLM |
| Historique (motivation) | audit C de la campagne A (FrenchRoyalty, onehop, Qwen) : 80 rejets sur 89 pour violations préexistantes | pipeline antérieur |
| Hors périmètre | campagnes A et B de la branche `constraint-gated-kg-rag` (E0 à E7, ToG, PoG, StructGPT), sauf la ligne historique ci-dessus | trace antérieure |

## 2. Exécutions de référence

| Élément | Référence | SHA-256 |
|---|---|---|
| Protocole | `CoNSRAG_Integrated_Campaign_Protocol_v1.5.md` | cb1fc3c4… |
| Famille confirmatoire | `FAMILY_CONFIRMATORY_v1.5.json` | 055a7308… |
| Générateur | `nsrag/v24.py` | 709732c2… |
| Prompts G6 lus par les deux lecteurs | `G6_OUT_v77/ic_prompts_<KG>.jsonl` | c0e3b9d6… / 50029342… / 84fdb598… |
| Index des prompts | `build/prompt_index_<KG>.jsonl` | 742a835a… / c1665962… / 16a2741d… |
| Scores Qwen, G0 et O compris | `SCORING_v79/SCORING_REPORT.json` | a077554d… |
| Contrastes Qwen | `CONTRASTS_CONFIRMATORY.json` (v78 et v79 identiques) | d7cfdf6b… |
| Scores et contrastes Llama | `SCORING_R1/CONTRASTS_CONFIRMATORY.json` | 36caf29a… |
| E-AV | `ED_DISPO_QUESTIONS_<KG>.csv` | 646a1ac3… / 9e445789… / 094fd0dc… |
| RQ2v2 | `RQ2v2_per_question_<KG>.csv` | bbe2e73a… / 38f0467f… / 0b472ddc… |
| E-AV2 | `EGP_EAV2_OUT_20261119T110613Z.tar.gz` | 5b62cd0c… |
| E-P | `EP_RESULTS_20261119.zip` | 08185cb8… |
| E-GP ORIG et EXT | `EGP11_OUT_20261119T120003Z.tar.gz` | 747d2c4f… |
| E-GP RND, FrenchRoyalty et DB100K | `EGP11_OUT_20261119T123045Z.tar.gz` | c6d7101e… |
| E-GP RND, YAGO3-10 | `EGP11_YAGO_RND_n400_20261122T134808Z.tar.gz` | 0284309a… |
| E-R-lite, YAGO3-10 et DB100K | `ER_LITE_OUT_20261118T223135Z.tar.gz` | d9d4dcbe… |
| E-R-lite, FrenchRoyalty | `ER_LITE_OUT_20261122T155335Z.tar.gz` (`--test-questions` de `v20_natural`, 108c6d1c…) | ccf49b4a… |
| E-R-LLM Qwen | `ER_QWEN_20261118T224350Z.zip` (1 381 prompts générés, 2 086 repris de la campagne) | 1598df56… |
| E-R-LLM Llama | `ER_LLAMA_20261119T055813Z.zip` | 17e6b159… |
| E-F Qwen | `EF_FINAL_DELIVERY1.zip` | 035d618e… |
| E-F Llama | `EF_R1_LLAMA_DELIVERY.zip` | 250648e4… |
| E-C2 Qwen | `ec2_run.tar.gz` | f0050c95… |
| E-C2 Llama | `EC2_LLAMA_20261119T091913Z.zip` | 0714cb0e… |
| E-V-lite | `EV_FrenchRoyalty_20261117T180833Z.zip`, `EV_YAGO3-10_20261118T151625Z.zip`, `EV_DB100K_20261118T094715Z.zip` | df65f04d… / 33533d1d… / d608a029… |
| E-U-lite | `EU_LITE_QUESTIONS.csv` | 9c5b449e… |
| Audit C historique | `scientific_archive_20260918_083916_tar.gz`, fichier `AUDIT_C_SCOPE_onehop_Qwen2.5-3B.csv` (8dd19685…) | bf2f1ab1… |

**Traces conservées, non retenues comme référence :**

| Trace | SHA-256 | Motif |
|---|---|---|
| E-GP RND YAGO3-10 à 1 000 questions (dans `EGP11_OUT_20261119T123045Z`) | c6d7101e… | porte échouée ; 400 premières lignes identiques à la référence |
| `ER_LITE_OUT_20261122T154339Z.tar.gz` | 691082db… | échec de chemin (`prompt_index` absent), code retour 1 ; diagnostic seulement |
| E-R-lite FrenchRoyalty de la session de travail (sans `--test-questions`) | contextes d3e98710… | remplacée par ccf49b4a… ; 1 131 lignes par question identiques |

**Exécution non retenue :** le nom `ER_QWEN_20261118T232844Z.zip` et l'empreinte 120c21bb… figuraient dans les brouillons de ce périmètre sans origine retrouvée ; aucune archive correspondante n'a été trouvée ni vérifiée. Elle ne fait pas partie du gel.

## 3. Entrées et code (audits L1 à L5)

| Élément | Référence | SHA-256 | Audit |
|---|---|---|---|
| Graphe FrenchRoyalty | `french_royalty.nt` | 12a3f2df… | L1, toutes copies identiques |
| Graphe YAGO3-10 | `YAGO3-10.nt` | 4f8aceec… | L1 |
| Graphe DB100K | `DB100K.nt` (et non le `DB100K.tsv` de la branche GitHub) | c1fae19c… | L1 |
| Shapes FrenchRoyalty / YAGO3-10 / DB100K | `FrenchRoyalty.ttl`, `YAGO3-10.ttl`, `db100k.ttl` (projection pySHACL) | 551ebcbb… / 8bd8dd42… / b77f7e95… | L5 ; sauvegardes officielles CoPCA 7dfc3845… / 6155365b… / 86a880a9… conservées comme traces |
| `v24.py` de la construction du 10 octobre | `nsrag_new6`, `nsrag_new8` | 5e285146… | L2 |
| `v24.py` des rejeux et audits | `nsrag_new9` | 709732c2… | L2 : diff limité à `only` et `on_batch` ; comportement par défaut identique |
| Porte G-c (questions ORIG) | `L3_G-c_20261122T142518Z.tar.gz` | c3eb44c0… | L3 : découpage et têtes ORIG reproduits dans le même ordre, trois graphes ; manifeste régénéré, 9 fichiers conformes |
| Questions de test ORIG | `v20_natural/run_state/artifacts/<KG>/test_questions.json` | 108c6d1c… / cc6f9886… / fd086551… | `PROVENANCE_AUDIT_2.json` |
| E-R-lite | `er_lite.py` | 8b915b2d… | relu ; paramètres enregistrés dans les sorties |
| E-R-LLM | archives Qwen et Llama | 1598df56… / 17e6b159… | L4 : manifestes internes conformes ; CL31 recalculée (`cl31.py`) |

## 4. Paramètres

| Paramètre | Valeur |
|---|---|
| Règles | fichiers E8, PCA d'au moins 0,4 (seuil de l'étude) ; 208 / 54 / 1 708 règles ; confiances calculées sur G+ |
| Table de groundings ORIG et EXT | au plus 30 groundings par règle, calculée sur G+, identique sur G_I |
| `cap_rnd` (groundings par règle pour RND) | 300 (FrenchRoyalty, YAGO3-10), 100 (DB100K), tels qu'enregistrés par E-GP |
| `prove_budget` (têtes prouvées par sujet, RND) | 40 |
| Candidats par question | au plus 8 ; contexte final au plus 12 lignes |
| Faits déclarés | 8, opérateur à un saut |
| Étiquettes ΔSHACL dans les prompts | COMPLIANT et VIOLATES_SHAPE_AS_WRITTEN ; NOT_COVERED est une catégorie d'analyse, affichée COMPLIANT |
| PPR (E-R-lite) | graphe non orienté, graine = entité sujet, amortissement 0,5, 50 itérations |
| Lecteurs | 4 bits NF4, décodage glouton, batch 1, au plus 128 nouveaux tokens, entités masquées |
| Hits@Hard | réponse normalisée égale à un élément de la liste séparée par des virgules |
| Statistiques | appariées ; Holm sur C1 à C4 ; bootstrap 10 000, graine 42 ; marge d'équivalence 0,03 fixée après les résultats Qwen |

## 5. Vérification des affirmations

`claim_evidence_matrix_v7.csv` (11bfd29f…) : 34 affirmations du manuscrit, 34 vérifiées depuis les archives ci-dessus. Recalculs indépendants : `R2_RECALCUL_20261122.zip` (0870f866…), `R3_R6_RECALCUL_20261122.zip` (ba91e5a8…), `R9_MATRICE_20261122.zip` (179ed2af…), `CL21_CL28_RECALCUL_20261122.zip` (c6e3348d…), `cl31.py` (968a50e9…).

Nuances conservées :

- **CL11** : G0 Qwen contrôlé sur le rapport agrégé de `SCORING_v79` ; les scores par question v79 seront recontrôlés lors de l'assemblage.
- **CL25** : résultat historique (campagne A), présenté comme tel dans le manuscrit v4.
- **CL32** : la version reçue et la sortie `EU_OUT` sont identiques hors libellé du lecteur.
- **C3 Qwen** : borne haute de l'I90 0,0165 recalculée contre 0,016 publiée (générateur du bootstrap), sans effet sur l'état.

## 6. Limites acceptées (déclarées, non comblées)

- ΔSHACL : 292 candidats vérifiés ; DB100K 28 sur 111 ; pySHACL non vérifié sur YAGO3-10.
- Couverture des shapes : 68,3 / 55,3 / 93,0 % des lignes candidates NOT_COVERED.
- Un seul budget de faits déclarés ; un seul lecteur confirmatoire.
- Règles et PCA issues de G+, sans nouveau minage sur G.
- Tête retirée exclue avant preuve (propriété du protocole ; motivation à rédiger par l'auteur dans le manuscrit).
- Marge d'équivalence post hoc ; contrôle « random facts » retiré avant la campagne.

## 7. Corrections reportées avant le gel

- Borne haute SF moins NF, Qwen, 8 distracteurs : 0,137 (et non 0,138) : `V21_EC2_v2.csv`, présentation v21.7, manuscrit v3.
- Effectifs des graphes en faits sémantiques (8 420 / 1 088 920 / 683 902) : présentation v21.7.
- NOT_COVERED présenté comme catégorie d'analyse, et 80 sur 89 rattaché au pipeline antérieur : manuscrit v4 (`eswc2027_draft_v4.tex` b5bdb459…, `.pdf` ba28d4c8…).

## 8. Hors gel (travail rédactionnel restant)

Vérification de chaque référence bibliographique ; section « Use of Generative AI »; motivation de l'exclusion de la tête retirée ; URL anonyme de l'artefact. Ces points modifient le texte, pas les résultats gelés.
