# Protocole E-F : filtrage des candidats signalés (v1.2)

Statut : v1.2 du 8 novembre 2026. Retire la validation de Llama-3.1-8B comme second lecteur confirmatoire : la campagne figée v1.5 (section 18.1) ne pré-enregistre qu'un lecteur et traite tout second lecteur comme un protocole séparé. Les versions v1 et v1.1 sont conservées sans modification. Aucune exécution LLM avant la vérification documentaire de la section 7. Indépendant de E-G et de E-D2 : leurs résultats ne modifient aucune entrée de E-F.

## 1. Question
Retirer du contexte les candidats inférés signalés VIOLATES_SHAPE_AS_WRITTEN améliore-t-il Hits@Hard, par rapport (A) au contexte non filtré N1 et (B) au retrait du même nombre de candidats non signalés tirés au hasard ?

## 2. Bras (construits sans LLM, sans accès au graphe, à partir des prompts figés ic_prompts_<KG>.jsonl, visibilité masquée)
- N1 : prompt figé de la campagne.
- SF : N1 privé de toutes les lignes INFERRED de statut VIOLATES_SHAPE_AS_WRITTEN (statut lu sur le prompt SA figé). Sans remplacement, sans suffixe de statut, ordre des autres lignes inchangé.
- SFP : N1 privé d'autant de lignes INFERRED non signalées que SF en retire, tirées au hasard dans la même question (graine "42|SFP|<KG>|<qid>"). Sans suffixe de statut.
- Si une question compte moins de candidats non signalés que de signalés, SFP n'est pas constructible : question exclue de l'ensemble S* (voir 4), comptée et rapportée.
- Strate : questions dont le prompt SA contient au moins une ligne INFERRED signalée. Effectifs attendus : FrenchRoyalty 165, YAGO3-10 13, DB100K 5. Un écart arrête la construction (code 2).
- Outils : build_ef_prompts.py (construction et contrôles), test_build_ef_prompts.py.

## 3. Conditions de validité de la construction (bloquantes)
Hash du fichier figé consigné ; chaque prompt figé conforme à son sha ; lignes de SA privées du suffixe identiques à N1 ; SF retire exactement les lignes signalées ; SFP retire autant de lignes, toutes non signalées ; aucun suffixe de statut dans SF ni SFP ; effectif de strate conforme. Rapport : EF_PROMPT_AUDIT_<KG>.json.

## 4. Famille confirmatoire
- Population : FrenchRoyalty, ensemble S* = strate privée des questions sans placebo constructible.
- Lecteur confirmatoire unique : Qwen2.5-3B-Instruct (protocole figé v1.5, section 18.1 : handle `pengzhengcurtis/qwen2.5-3b-instruct/PyTorch/default/1`, 4-bit NF4, décodage glouton, batch 1, 128 jetons maximum, prompts envoyés tels quels). Handle, révision et paramètres de génération sont repris mot pour mot de la campagne figée ; aucune autre révision n'est substituée. Toute réplication sur un autre lecteur (R1, Llama-3.1-8B) est exploratoire, sous protocole séparé, et n'entre pas dans la famille confirmatoire.
- Unité d'analyse : la question. Score par question et par bras = valeur du scorer figé (Hits@Hard) pour la réponse unique obtenue en décodage glouton : aucune répétition n'entre dans les scores, l'audit de répétabilité de la campagne n'est pas une observation. Les scores N1 sont repris de la campagne figée uniquement si l'identité de configuration est la même (handle, type de backend, jetons maximum, versions de bibliothèques, décodage) et si le sha du prompt N1 est identique ; sinon N1 est relancé dans les mêmes conditions que SF et SFP. Observations appariées par question ; tous les bras d'une question sont exécutés avec les mêmes paramètres de génération.
- Contrastes : A = SF moins N1 ; B = SF moins SFP, sur les mêmes questions de S*.
- Test d'intersection (IUT) : H0 : A <= 0 ou B <= 0. Rejet si p_A <= 0,05 et p_B <= 0,05, chacun sans correction à l'intérieur de la paire. p-valeur de la famille : p = max(p_A, p_B). La famille confirmatoire compte un seul test ; aucune correction de Holm n'est nécessaire (le risque est 0,05).
- p_A, p_B : test de permutation des signes unilatéral (amélioration) sur les différences appariées ; exact si le nombre de différences non nulles est <= 16, sinon Monte Carlo 100000 tirages, graine 42, p = (1 + #{stat_perm >= stat_obs}) / (1 + 100000).
- Bornes inférieures : bootstrap percentile apparié sur les questions, 10000 rééchantillons, graine 42, percentile 5 (borne unilatérale à 95 %) ; rapportées pour A et B, non utilisées pour décider.
- Seuil de pertinence : delta = 0,03 (celui de la campagne figée). États : SUPPORTED (rejet de l'IUT à 0,05 et min(A, B) >= 0,03), SUPPORTED_BUT_NEGLIGIBLE (rejet, min < 0,03), NOT_SUPPORTED.
- Questions sans placebo constructible : exclues de l'ensemble confirmatoire commun S*, pour les deux contrastes. Leur effectif et le motif (moins de candidats non signalés que de signalés) sont rapportés séparément.
- Sensibilité rapportée (non confirmatoire) : A sur les 165 questions, y compris celles sans placebo.
- YAGO3-10 (13) et DB100K (5) : descriptifs, moyennes de différences, aucun test.
- Outil : ef_analyze.py (entrée CSV kg,backbone,qid,arm,score ; option --confirmatory-backbones, par défaut Qwen2.5-3B-Instruct ; tout autre socle présent est descriptif) ; test_ef_analyze.py.

## 5. Règle d'autorisation de T1 (révisée le 8 novembre 2026)
- SUPPORTED sur le lecteur pré-enregistré : T1 soutenue pour ce lecteur, et pour lui seul. Aucune généralisation à d'autres lecteurs n'est écrite ; elle exigerait un protocole confirmatoire séparé sur un second lecteur.
- SUPPORTED_BUT_NEGLIGIBLE : T1 non soutenue au seuil de pertinence retenu (delta = 0,03, trois points absolus sur Hits@Hard).
- NOT_SUPPORTED : T1 non soutenue.
Les trois états restent distincts dans les rapports. Un résultat significatif sous le seuil n'est pas présenté comme un effet substantiel.

## 6. Limites déclarées
Résultat conditionnel au pool de candidats P0 de la campagne (E-G mesure la sensibilité au pool, indépendamment). Une seule famille de règles, une seule forme de statut. Le filtrage retire des candidats sans les remplacer : l'effet mesuré combine la suppression du bruit et la réduction du contexte, ce que le contraste B isole en partie.

## 7. Vérifications documentaires obligatoires avant tout lancement
1. Dénominateurs : le constructeur rapporte les effectifs exacts de la strate (attendus : FrenchRoyalty 165, YAGO3-10 13, DB100K 5) et le traitement des questions à réponse valeur, qui suit la règle de population de la campagne figée. Un écart arrête la construction.
2. Handle, révision, quantification, jetons maximum et versions de bibliothèques de Qwen2.5-3B-Instruct, relevés dans la configuration de la campagne figée (`cfg` de run_campaign).
3. Disponibilité des scores N1 sous la même configuration, avec correspondance exacte du sha du prompt (sinon N1 est relancé).
4. Empreintes des prompts figés ic_prompts_<KG>.jsonl consignées dans le rapport de construction.
Le traitement d'une éventuelle réplication R1 n'est pas défini ici. Le lanceur et le scorer ne sont écrits qu'après ces vérifications.
