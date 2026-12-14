# Protocole E-C2 : déclaré avant exécution

Expérience **séparée** d'E-C (premier essai), pas une correction de ses résultats : E-C est conservé tel quel, avec son contraste préenregistré non testable. Ce document est figé **avant** toute réponse de modèle sur les prompts d'E-C2. Ses seuils sont reliés au code par `tests/test_protocol_matches_code.py`.

## 1. Pourquoi E-C2
Dans E-C, la shape signale surtout des distracteurs et presque jamais de candidats réels (4 questions sur 400 avaient un candidat réel sur DB100K) : SF et RF donnaient presque le même prompt, donc le contraste SF − RF n'était pas testable. Le modèle recopie les lignes INFERRED (≈ 97–98 %) ; du remplissage valide sans intérêt ne serait pas informatif.
E-C2 injecte donc **la vraie réponse comme candidat INFERRED** (T) à côté de `m` distracteurs. Le filtre a alors quelque chose à gagner (retirer des distracteurs) et à perdre (retirer T quand la shape le signale à tort).

## 2. Scénario artificiel, déclaré comme tel
« Rappel parfait de l'évidence + distracteurs » : T est un fait vrai que le pipeline réel n'aurait pas forcément produit. E-C2 mesure l'effet **conditionnel** du filtre dans ce scénario ; il ne mesure ni le rappel des règles ni un cas naturel. Il ne peut pas établir que SHACL améliore un pipeline réel.

## 3. Périmètre
DB100K, `MusicianBandShape`, Qwen2.5-3B (4 bits, glouton, 48 jetons, un prompt à la fois, graine 42), identifiants masqués comme dans v24. Mêmes questions-gabarits que E-C : un fait retenu par sujet, sujet ne violant pas déjà la shape, **300 questions** (`N_Q`), plafond de 100 groundings par règle. Candidats réels, distracteurs de type D (détectables ; le type U est abandonné), ordre P1, 4 lignes d'évidence au plus : comme E-C.

## 4. Candidat vrai T et niveaux
T = le fait réponse, avec une confiance tirée dans la distribution des PCA des règles de la relation (graine par question). Son statut est le résultat réel de la vérification différentielle (`ΔSHACL`). Niveaux de distracteurs `m` ∈ {1, 2, 4, 8}, emboîtés ; ρ = injectés / (réels + injectés) vaut environ 0,5 à 0,89. Niveau 0 (`M0-*`) : candidats réels et T seulement.

## 5. Bras
`NF` aucun filtre ; `SF` retire tous les candidats signalés (T compris s'il l'est) ; `RF` retire au hasard le **même nombre** de candidats ; `OF` oracle (retire les injectés, garde T). `G1` : faits déclarés seuls.

## 6. Contrastes et décision
**Famille primaire** (huit tests) : `EC1 = SF − RF` et `EC2 = SF − NF` aux niveaux 1, 2, 4 et 8. Permutation par changement de signe bilatérale, bootstrap apparié à 95 %, correction de **Holm**, alpha 0,05.
- **Testable** seulement s'il y a **au moins 20 questions** dont le prompt diffère entre les deux bras ; sinon rapporté hors famille.
- **Soutenu** si p de Holm < 0,05 **et** si l'intervalle à 95 % exclut 0 (un effet négatif significatif est aussi « soutenu »). Non soutenu ne démontre pas un effet nul.
- **ρ\*** : le plus petit niveau dont `EC1` est soutenu et positif ; sinon « non atteint dans l'intervalle testé ».
- **Secondaires** (hors famille, non corrigés) : `SF − OF` (coût des faux positifs : SF retire T quand la shape le signale, environ 59 % des vraies réponses d'après l'audit), `OF − NF` (plafond), dommage `NF(m) − NF(0)`, `M0-NF − G1` (apport de T seul), niveau naturel M0, strates (réponse signalée ou non).

## 7. Portes
Mêmes qu'E-C : aucun nom d'entité dans un prompt masqué ; au moins **100 questions** éligibles ; au moins **90 %** des objets faux tirés signalés par la shape ; au plus 20 % des questions sans leurs distracteurs.

## 8. Exécution
`VARIANT=ec2 bash examples/run_next_all.sh` (Llama non exécuté : `DO_LLAMA` = 0). Durée maximale `MAX_HOURS_EC = 5`.
