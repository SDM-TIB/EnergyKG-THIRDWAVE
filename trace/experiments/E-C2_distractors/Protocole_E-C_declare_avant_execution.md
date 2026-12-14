# Protocole E-C et Llama-3.1-8B : déclaré avant exécution

Ce document est figé **avant** toute réponse de modèle sur les prompts d'E-C. Les seuils qu'il contient sont reliés au code par `tests/test_protocol_matches_code.py` : un seuil ne peut pas changer sans que la suite échoue. Il complète `Protocole_v24_declare_avant_execution.md`, qui reste en vigueur pour la partie Llama.

## 1. Question
À partir de quel taux de distracteurs **détectables** par une contrainte admise un filtre par contrainte devient-il rentable, par rapport à un retrait aléatoire de même taille ? La réponse est un **seuil estimé** ρ\* dans des conditions définies (un graphe, une contrainte, un modèle, un type de questions), pas une constante.

## 2. Périmètre, volontairement étroit
- **Graphe** : DB100K. **Contrainte** : `MusicianBandShape` (`?x associatedBand ?b` sans `?b associatedMusicalArtist ?x`), la seule admise par l'audit des shapes (discriminante par le sujet, deux échantillons indépendants, Holm).
- **Modèle** : Qwen2.5-3B (4 bits, décodage glouton, 48 jetons, un prompt à la fois, comme v24). Identifiants masqués comme dans v24.
- **Questions** : « associatedBand de X », faits retenus au hasard, **un par sujet**, dont le sujet **ne viole pas déjà** la shape dans le graphe incomplet (sinon un mauvais candidat ne crée aucune *nouvelle* entité en violation). **400 questions** (`N_Q`), toutes les têtes du bassin (3 fois plus) retirées ensemble. Le bassin est tiré avec la graine 42.
- Les questions sont des **gabarits**, pas des questions rédigées par un LLM.

## 3. Preuves et distracteurs
- **Candidats réels** : tous les candidats des règles (PCA ≥ 0,4) pour le sujet, la relation visée d'abord puis la confiance, comme le générateur de v24 sur l'ensemble aléatoire (plafond de 100 groundings par règle, 40 têtes prouvées au plus). Ce sont les lignes que le pipeline montrerait ; une ligne sur une autre relation n'est jamais signalée par cette shape et sert de **candidat valide** au filtre. Les candidats **auto-référents** (sujet = objet) sont écartés et comptés.
- **Distracteurs injectés** : `m` faits faux par question, `m` ∈ {2, 4, 8}, **emboîtés** (les 2 du niveau 2 sont les 2 premiers du niveau 4). Jamais une réponse, jamais un fait vrai du graphe, jamais un doublon d'un candidat réel, jamais avec réciproque dans le graphe. Confiance tirée dans la distribution des PCA des règles de la relation.
- **Type D, détectable** : l'ajout du fait crée une **nouvelle** violation de la shape (vérification différentielle, tirage par rejet).
- **Type U, indétectable par construction** : la réciproque est ajoutée à la copie de **validation** seulement (jamais dans le prompt). Cas limite **artificiel**, déclaré comme tel : il sert de contrôle (le filtre ne doit rien gagner) et non de mesure d'un cas naturel.
- Les candidats (réels et injectés) sont **ordonnés comme le générateur de v24** (relation visée d'abord, puis confiance : ordre P1) ; **4 lignes d'évidence au plus** sont affichées (contexte de 12 lignes : 8 déclarés + 4).

## 4. Bras
`NF` aucun filtre ; `SF` vérification différentielle SHACL (retrait de tous les candidats signalés, réels ou injectés) ; `RF` retrait aléatoire du **même nombre** de candidats ; `OF` oracle (retrait des injectés). Niveau 0 (`M0-NF`, `M0-SF`, `M0-RF`) : candidats réels seuls ; `G1` : faits déclarés seuls.

## 5. Contrastes et règle de décision
**Famille primaire** (type D, un test par niveau, **six tests**) : `EC1 = SF − RF` et `EC2 = SF − NF` aux niveaux 2, 4 et 8. Test de permutation par changement de signe (bilatéral) sur les différences appariées par question ; intervalle bootstrap à 95 % ; correction de **Holm** sur la famille ; alpha 0,05.
- **Testable** seulement s'il y a **au moins 20 questions** dont le prompt diffère entre les deux bras (le filtre modifie ce que voit le modèle). La notion « réponse présente ou absente du prompt » de v24 ne s'applique pas ici : la bonne réponse arrive au modèle par le fait réciproque déclaré, dans tous les bras. Un contraste non testable est rapporté **hors famille**.
- **Soutenu** si p de Holm < 0,05 **et** si l'intervalle à 95 % exclut 0 (bilatéral : un effet négatif significatif est aussi « soutenu »). Un contraste non soutenu **ne démontre pas** un effet nul.
- **ρ\*** : le plus petit niveau testé dont `EC1` est soutenu et positif ; on rapporte le taux observé ρ = injectés / (réels + injectés) à ce niveau. Sinon : « non atteint dans l'intervalle testé ».
- **Secondaires** (jamais dans la famille, non corrigés) : type U, oracle (plafond), écart à l'oracle, courbe de dommage `NF(m) − NF(0)`, niveau naturel M0, strates (la bonne réponse passe ou non la shape ; questions avec candidats réels).

## 6. Mesures de qualité et de coût
(A) Hits@Hard. (B) part des candidats réels signalés, part des questions dont la bonne réponse serait elle-même signalée (perte collatérale), nombre de distracteurs encore affichés par bras. (C) latence médiane et p95 de la vérification différentielle, mesurée pendant la construction.

## 7. Portes (arrêt automatique)
Aucun nom d'entité dans un prompt masqué ; au moins **100 questions** éligibles ; au moins **90 %** des objets faux tirés au hasard sont signalés par la shape (sinon elle n'agit pas sur ce graphe : classe cible vide, mauvais espace de noms), vérifié **avant** la construction lourde ; au plus 20 % des questions sans leurs distracteurs.

## 8. Llama-3.1-8B
Les **mêmes prompts finaux** de v24 sur DB100K, jeux **ORIG et EXT** (RND est écarté : avec Qwen, 6 questions seulement y avaient une exposition différentielle ; le contraste y est non testable). Poids `danbth/llama-3-1-8b-instruct/Transformers/default/1`, 4 bits, mêmes paramètres de décodage. Le pilote de qualité de v24 s'applique tel quel (analysables ≥ 90 %, au moins 10 réponses non UNKNOWN, ≥ 50 % ancrées, lot identique ≥ 95 %, sinon lot de 1). Règles de décision de v24 **inchangées** (C1, C2, C3 ; C3 sera non testable).
**Comparaison entre modèles** : descriptive. On rapporte C1 et son intervalle pour chaque modèle ; on dit que le résultat **dépend du modèle** si C1 est soutenu pour l'un et non pour l'autre, **sans** tester l'interaction (aucun test de différence entre modèles n'est préenregistré).

## 9. Ce que cette exécution ne permettra pas de conclure
Un seuil ρ\* valable ailleurs que pour ce graphe, cette contrainte, ce modèle et ces questions ; un bénéfice sur des erreurs **naturelles** (les distracteurs sont injectés ; le niveau naturel M0 est rapporté à part) ; un résultat sur FrenchRoyalty ou YAGO3-10 (aucune shape utile sur YAGO3-10 ; la shape de FrenchRoyalty est inversée) ; une preuve d'absence d'effet.

## 10. Écarts par rapport à ce qui avait été annoncé
- **Pas de condition « seuil de confiance plus strict »** : les pertes observées sur FrenchRoyalty viennent de candidats faux de **confiance élevée** (par exemple 0,98), qu'un seuil plus strict ne retirerait pas. L'hypothèse de distraction se teste mieux avec un nombre de candidats réduit ou le filtre d'E-C ; elle n'est pas ajoutée ici.
- Les candidats auto-référents sont écartés **dans E-C seulement** ; les prompts de v24 envoyés à Llama restent **inchangés** pour que les deux modèles voient les mêmes prompts.

## 11. Durées (estimations non mesurées)
Construction : de quelques dizaines de minutes à plus d'une heure (chargement du graphe et du moteur de contraintes, groundings). Réponses E-C : le nombre de prompts uniques (quelques milliers) fois environ 1,1 s avec Qwen. Llama : à mesurer au pilote ; 5 à 10 heures sont plausibles pour ORIG et EXT. Le budget est de `MAX_HOURS_EC = 5` et `MAX_HOURS_LLAMA = 12`.
