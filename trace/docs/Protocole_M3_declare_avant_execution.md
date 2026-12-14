# Protocole M3 : déclaré avant exécution

Ce document est figé **avant** toute fouille de règles. Il décrit une expérience symbolique, sans LLM. Ses paramètres sont reliés au code par `tests/test_protocol_matches_code.py`.

## 1. Question
Les règles du fichier E8 de CoPCA ont été apprises sur le graphe **complet**, qui contient les faits de test. Les règles apprises **sans** ces faits sont-elles différentes, et cela change-t-il l'évidence que le pipeline fournit ? C'est la réserve « règles non re-fouillées sur le graphe amputé » de l'audit croisé.

## 2. Trois jeux de règles par graphe
- **H** : le fichier E8 historique de CoPCA (paramètres de fouille **inconnus**, non récupérables). Référence seulement.
- **F** : AMIE 3.5.1 sur le graphe sémantique **complet**.
- **A** : AMIE 3.5.1 sur le même graphe **sans les têtes de test ORIG**.
F et A utilisent les mêmes paramètres : **`-minhc 0.1 -minc 0.3 -minpca 0.4 -maxad 3`**. Le contraste **primaire est F contre A** : même outil, mêmes paramètres, seule la présence des faits retirés diffère. H contre F mesure le changement d'outil et de paramètres, **pas** l'effet du retrait ; il ne doit pas être présenté comme tel.

## 3. Choix des paramètres (décision méthodologique, pas une reproduction)
Les seuils `-minhc 0.1 -minc 0.3 -minpca 0.4` sont ceux des exemples du dépôt BRINK (AMIE 3.5.1, Java 9 ou plus). La profondeur `-maxad 3` est celle de l'exemple Family de BRINK ; BRINK utilise 4 pour FB15k-237 et Wikidata5m. Aucune source ne justifie 3 ou 4 pour DB100K, FrenchRoyalty et YAGO3-10 : le choix **3** est le nôtre, déclaré ici. Les autres options d'AMIE (support minimal, nombre de fils) restent à leur valeur par défaut ; l'aide du jar est enregistrée dans `amie_help.txt` et la version Java dans `java_version.txt`. Ce protocole **ne reproduit pas** la fouille historique de CoPCA.

## 4. Faits retirés
Les têtes des questions **ORIG** (`test_questions.json` de chaque graphe : celles de v20 et du jeu ORIG de v24). Le graphe est le graphe sémantique de v20 (sans triplets de type ni littéraux). Le script s'arrête si une tête de test est absente du graphe. Les têtes des jeux EXT et RND **ne sont pas** retirées : M3 ne concerne que le jeu ORIG.

## 5. Comparaison des règles
Règles identifiées par une forme canonique (variables renommées, atomes du corps triés). Rapportés, sur toutes les règles et sur les règles de PCA ≥ 0,4 (celles que le pipeline utilise) : effectifs, règles communes, seulement dans l'un, seulement dans l'autre, indice de Jaccard, différence absolue moyenne de PCA sur les règles communes, relations de tête couvertes de chaque côté.

## 6. Rejeu du générateur d'évidence
Pour les questions ORIG, sur le **même graphe incomplet**, le générateur de v24 (`ns_retrieve_like`, ordre P1, 4 candidats au plus) est appliqué avec chacun des jeux H, F et A, plafond de 100 groundings par règle (recalculés par jeu de règles : les listes ne sont **pas** celles de v24). **Graphe de grounding (déclaré avant exécution)** : résultat principal = groundings calculés sur le **graphe incomplet** (aucune information issue des têtes retirées n'atteint l'étape de proposition) ; analyse de sensibilité = groundings sur le **graphe complet**, comme le faisaient v20/v24. Dans les deux cas, une tête présente dans le graphe incomplet ou retirée n'est jamais candidate et toutes les preuves sont construites sur le graphe incomplet uniquement (test de non-fuite dans `tests/test_m3.py`). Rapportés : questions avec au moins un candidat, questions dont l'entité réponse figure dans un candidat, nombre de listes identiques entre jeux de règles.

## 7. Lecture des résultats (déclarée avant)
- Règles très proches et listes identiques entre F et A : l'apprentissage sur le graphe complet n'a pas d'effet mesurable sur l'évidence ORIG.
- Règles différentes mais listes proches : dépendance réelle mais d'effet limité.
- Listes sensiblement différentes (en particulier moins de questions avec l'entité réponse dans un candidat pour A) : réserve importante pour les résultats symboliques antérieurs.
Aucun seuil de significativité n'est préenregistré : M3 est descriptif. Il ne remplace pas une campagne LLM et n'en déclenche pas.

## 8. Durée et arrêt
Budget de **6 heures** par fouille AMIE (`AMIE_MAX_HOURS = 6`). Si AMIE ne termine pas (temps, mémoire, erreur), aucun résultat partiel n'est utilisé et le script s'arrête. Je n'ai aucune mesure de la durée d'AMIE sur ces graphes.
