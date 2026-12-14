# Campagne v24 : protocole déclaré avant exécution
10 octobre 2026. **Aucune réponse de LLM n'existe encore pour cette campagne.** Ce document fige les choix faits en l'absence de l'utilisateur, pour que l'analyse soit **mécanique** et que rien ne soit décidé après avoir vu les résultats. Il complète `Protocole_RAG_controle_v24.md` (§9 et §10) et le remplace en cas de conflit. **[M]** mesuré ; **[E]** estimation non mesurée ; **[?]** inconnu.

## 1. Ce que ce lancement fait, et ne fait pas
**Inclus** : vérification de l'environnement ; construction déterministe des prompts finaux pour les trois KG ; pilote de 50 prompts ; campagne ; analyse préenregistrée ; archive.
**Exclus, et pourquoi** : **E-C** (conflits injectés) : le générateur de distracteurs et l'admission des contraintes par l'audit ne sont pas construits ; **M3** (AMIE 3) : ni Java ni jar sur la VM ; **Llama-3.1-8B** : poids absents du cache, disque à 89 % ; **questions rédigées par un LLM pour EXT et RND** : gabarits déterministes à la place ; **relecture humaine suffisante des prompts PS** : 4 questions lues seulement.

## 2. Modèle
**Qwen2.5-3B uniquement** (quantifié 4 bits NF4, calcul fp16, décodage glouton, 48 jetons, comme v20). **Écart avec le protocole v24 initial (deux modèles).** Conséquence : **aucune réplication entre modèles** ; toute conclusion vaut pour **un seul petit modèle** et ne se généralise pas aux modèles plus grands.

## 3. Jeux de questions (par KG)
| Jeu | Contenu | Évidence |
|---|---|---|
| **ORIG** | les 100 premières questions de v20 ; têtes retirées = **toutes** les têtes de test, comme v20 | table figée de v20 (30 groupements par règle) |
| **EXT** (« BRINK-like », **non officiel**) | même pool, même ordre, même graine ; faits non utilisés par v20 ; relations à valeurs exclues ; lots de 100 têtes retirées ensemble | table figée de v20 |
| **RND** | faits tirés au hasard (graine 42), relations à valeurs exclues, lots de 100 | table de groupements à plafond plus grand (FrenchRoyalty 300, YAGO3-10 300, DB100K 100) ; **budget de preuves** : 40 têtes par sujet, 200 preuves par but |
Effectifs visés : ORIG 100 par KG ; EXT : FrenchRoyalty **31**, YAGO3-10 **≤ 75** (pool de 175 moins les 100 d'origine, moins les relations à valeurs), DB100K **jusqu'à 1 000** (pool de 2 307) ; RND : FrenchRoyalty 1 000, YAGO3-10 400, DB100K 1 000. **[E] non vérifié** : les effectifs réels sont ceux de `BUILD_REPORT_<KG>.json`.
**Écarts à connaître.** Le budget de preuves de RND s'écarte du comportement de v20 (les têtes au-delà de 40 ne sont pas prouvées) ; le **nombre de preuves n'est jamais utilisé** comme critère ailleurs qu'en départage, car il dépend de l'ordre (G-a). Le texte des questions d'ORIG vient de v20 (en partie rédigé par un LLM) ; celui d'EXT et de RND est un **gabarit** : une différence de formulation entre jeux, à garder à l'esprit. Chaque lot a son propre graphe incomplet.

## 4. Conditions : six, et une correction
**G1m, N1m, PLm, PSm** (identifiants **masqués**) et **G1v, N1v** (noms visibles). **Correction** : le protocole v24 initial annonçait « 7 conditions » ; sa liste en contient **6** (4 masquées + 2 visibles) : le décompte de 7 était une incohérence arithmétique de ma part. Les prompts **identiques** ne sont répondus qu'une fois (une question sans candidat a G1 = N1 = PL = PS).
**PL** : faits d'autres entités, même relation cible, mêmes confiances, auto-références appariées. **PS** : même entité, même relation, même confiance, **objet substitué** (motif d'accord entre candidats préservé, partenaires symétriques et faits vrais connus exclus). **PS n'est pas un placebo indépendant du sujet.**

## 5. Famille primaire, règle de décision
Population : **questions à réponse-entité** (les réponses-valeurs sont rapportées à part).
- **C1** : N1m − G1m sur ORIG ∪ EXT ; **C2** : N1m − PSm sur ORIG ∪ EXT, questions dotées d'un PS ; **C3** : N1m − G1m sur RND.
- **Testable** seulement si **au moins 20 questions** ont une **exposition différentielle** (réponse dans le prompt N1, absente du prompt G1). Un contraste non testable est **rapporté, hors famille**. *(Seuil fixé par jugement : en dessous, la différence ne peut venir que du bruit.)*
- Test de signes de Fisher bilatéral sur les différences appariées par question ; intervalle bootstrap à 95 % ; **Holm** sur les contrastes testables de **tous les KG** ensemble.
- **Soutenu** ⟺ p de Holm < 0,05 **et** intervalle excluant 0. Sinon **non soutenu**, ce qui **ne démontre pas** un effet nul.
**Secondaires (hors famille)** : N1m − PLm ; PSm − PLm ; G1v, N1v ; N1m − N1v ; ORIG et EXT séparément ; strates « réponse dans le prompt N1 » ; réponses-valeurs. **Métrique** : Hits@Hard (réponse attendue parmi les réponses séparées par des virgules ; normalisation de v20) ; la variante tolérante (sans espaces) est une sensibilité.

## 6. Portes de sortie (le script s'arrête et le dit)
1. **Environnement** : GPU, `torch`, `transformers`, `bitsandbytes`, poids en cache, disque ≥ 6 Go, **empreintes des KG et règles identiques au manifeste de v20**.
2. **Construction** : **zéro nom d'entité** dans un prompt masqué ; sinon arrêt.
3. **Pilote** (50 prompts, dont la moitié dont le contexte contient la réponse attendue) : au moins **90 %** de réponses exploitables ; au moins **10** réponses qui ne sont pas UNKNOWN ; parmi elles, au moins **50 %** dont un élément est une entité du contexte du prompt (« porte de qualité » : un modèle qui invente échoue) ; le lot est utilisé **seulement si** les réponses en lot sont identiques à celles d'un prompt isolé dans **≥ 95 %** des cas, sinon taille 1. `PAUSE_AFTER_PILOT=1` arrête le script après le pilote pour relire `PILOT_ANSWERS.jsonl`.
4. **Repli de quantification, déclaré avant toute donnée** : si `bitsandbytes` (4 bits) ne fonctionne pas sur cette machine, le même modèle est chargé en **fp16** (`NSRAG_QUANT=fp16`) ; la quantification utilisée est enregistrée dans `backend_kind` de chaque réponse. Ce n'est **pas** le chargement de v20 : les réponses d'ORIG ne sont alors pas strictement comparables à celles de v20, mais tous les bras de v24 utilisent la même quantification.
5. **Poids du modèle** : `config.json`, fichiers du tokenizer et au moins 4 Go de poids dans le cache, sans fichier incomplet ; la preuve que le modèle charge est le pilote.
La construction vérifie aussi que le contexte déclaré reproduit celui enregistré par v20 pour les 100 questions d'ORIG (**100 sur 100** sur FrenchRoyalty [M]) ; c'est rapporté, non bloquant.

## 7. Budget de temps et règle de non-regard
**MAX_HOURS = 12** pour le LLM (modifiable). Les questions sont traitées **une par une** (ORIG, puis EXT, puis RND), toutes conditions consécutives : un arrêt laisse des **données appariées**. Seules les questions dotées des deux bras comptent, et la **couverture** est rapportée. **Une analyse partielle est descriptive** ; l'analyse confirmatoire est **celle de l'archive finale**. Aucun paramètre ne change après avoir vu un résultat.

## 8. Durées
**[M]** construction de FrenchRoyalty avec 300 questions aléatoires et 1 500 donneurs : **376 s** ; avec les paramètres réduits du test (120 questions, 300 donneurs) : 126 s. **[E]** DB100K et YAGO3-10 : **non mesurées** (construction en parallèle ; probablement de l'ordre d'une à deux heures pour DB100K). **[E]** campagne : le nombre de prompts uniques sort de la construction ; le **débit sort du pilote** ; le projet de durée est écrit dans `PILOT_REPORT.json` (`projected_hours_for_all_unique_prompts`). **Aucune durée de LLM n'est connue avant le pilote.**

## 9. Limites déclarées
Un seul modèle ; PS non construit pour 11 % (ORIG) à 19 % (RND) des questions à candidats sur FrenchRoyalty [M] ; PL : relation de fait identique pour 84 % des créneaux sur DB100K [M] ; les audits de prompts antérieurs portent sur 30 et 54 questions ; réponses-valeurs non masquables (FrenchRoyalty 23, YAGO3-10 26) ; l'exposition différentielle est nulle sur YAGO3-10 pour ORIG (0 sur 30) : le contraste C2 peut y être non testable **par construction** ; l'évidence de ce pipeline diffère de celle de v20 pour quelques candidats (9 sur FrenchRoyalty, 3 sur DB100K, expliqués en G-a) ; les questions d'EXT et de RND ont des gabarits, pas des textes de LLM ; **ni E-C ni aucune conclusion sur les contraintes SHACL ne découlent de cette campagne**.
