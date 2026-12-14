# §20 — Réplication inter-lecteurs : Llama-3.1-8B-Instruct et comparaison avec Qwen2.5-3B-Instruct

Statut : extension séparée (protocole R1). La famille confirmatoire de §19 n'est pas modifiée. Les résultats ci-dessous sont rapportés avec le statut indiqué pour chacun.

## 20.1 Configuration et comparabilité
- Lecteur 2 : Llama-3.1-8B-Instruct (`danbth/llama-3-1-8b-instruct/Transformers/default/1`), 4 bits NF4 (`gpu-4bit`), transformers 5.16.1, torch 2.14.0+cu130, bitsandbytes 0.50.2. Décodage glouton, lot 1, 128 jetons maximum, tour utilisateur seul.
- Modèle de conversation : ligne constante « Cutting Knowledge Date: December 2023 / Today Date: 26 Jul 2024 », identique dans tous les bras.
- Inchangés par rapport à Qwen v79 : récupérateur (un saut, 8 faits), prompts G6_OUT_v79, 8 bras (G1, N1, PL, PS, SA, SP, G0, O), questions (1 131 / 560 / 2 100), vis masquée. Pas de bras pont (v24) pour Llama.
- Exécution : 17 040 prompts uniques, 150/150 répétitions identiques, aucun qid manquant.

## 20.2 Résultats de Llama
Statut descriptif, sauf 20.2.3.
1. Niveaux : voir `RESULTATS_R1_Llama3.1-8B_et_comparaison_Qwen.md`, §1.
2. Contrastes descriptifs (Hits@Hard, IC bootstrap 95 % apparié, sans correction de multiplicité) : G0 − G1 +0,449 / +0,400 / +0,436 ; N1 − G1 +0,034 / +0,007 / +0,032 ; O − N1 +0,645 / +0,768 / +0,706 ; SA − N1 +0,010 / −0,004 / −0,003 (FR / YAGO / DB100K).
3. Contrastes confirmatoires (§19, `classify_contrasts.py`, δ = 0,03, Holm sur 4 ; δ = candidat de §16.1, non modifié après observation de Llama ; aucun fichier de décisions renseigné n'existe sur la VM, δ est donc consigné dans `DELTA_NOTE_R1.json`, voir 20.5) : FR SA − N1 EQUIVALENT ; YAGO SA − N1 INCONCLUSIVE ; DB100K SA − N1 EQUIVALENT ; FR SA − SP (strate de 165) INCONCLUSIVE (moyenne +0,036, p Holm 0,44). Aucun SUPPORTED. Mêmes états que Qwen.
4. FR, N1 − G1 : Hits@Hard +0,034 mais F1 −0,014 [−0,029 ; −0,000].

## 20.3 Comparaison inter-lecteurs
Statut : exploratoire (non prévue en §19, sous-populations, aucune correction de multiplicité). Différence de différences (Llama − Qwen) de N1 − G1 par question appariée, bootstrap 4 000.
- FR tous : Qwen −0,015, Llama +0,034, interaction +0,049 [+0,020 ; +0,078].
- FR RND (n = 1 000) : Qwen −0,031, Llama +0,019 [−0,005 ; +0,043], interaction +0,050 [+0,019 ; +0,081].
- FR ORIG (100) et EXT (31) : interaction +0,040 et +0,032, intervalles contenant 0.
- YAGO : interaction −0,004 [−0,014 ; +0,007]. DB100K : +0,002 [−0,007 ; +0,011] ; DB100K EXT : −0,001.
- Contrôle : les valeurs Qwen recalculées coïncident avec le rapport v79.

## 20.4 Discussion et limites
- Reproduit : coût de l'incomplétude, écart à l'oracle, absence d'effet détectable des statuts, gain de reconstruction sur ORIG/EXT, nullité sur RND (YAGO, DB100K), niveau du gain sur DB100K.
- Hétérogène : le signe du gain sur FR, localisé sur RND ; hypothèse (non démontrée) d'un effet de distracteurs propre au lecteur de 3B.
- Limites : deux lecteurs (taille, famille, entraînement, quantification varient ensemble) ; un seul récupérateur ; G0 analogue de E0 ; SA n'effectue pas de filtrage ; les IC portent sur les questions, pas sur le lecteur ; SA = SP pour 2 087/2 100 prompts DB100K ; date constante du modèle de conversation Llama.
- Aucune généralisation à d'autres LLM ; aucun résultat de cette section ne modifie une décision de §19.

## 20.5 Traçabilité de δ
Les fichiers `decisions.template.json` du paquet et de `FREEZE_v79` ont `equivalence_margin_hits_at_hard = null` (vérifié sur la VM). La valeur 0,03 est le candidat de §16.1 ; elle reproduit exactement les états publiés pour Qwen v79. Elle est consignée par l'auteur dans `DELTA_NOTE_R1.json` (valeur, interprétation, justification, date) avant toute reclassification ; ceci est une note de traçabilité, non une signature. Les états EQUIVALENT dépendent de δ ; la justification d'une marge de 3 points de Hits@Hard reste faible.
