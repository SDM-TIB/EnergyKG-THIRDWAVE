# Paquet a posteriori E-F v1.2 (aucun LLM)
Changement par rapport a v1.1 (r1_n1_check.py seulement) : reponses N1 vides et doublons contradictoires detectes ; controle du lecteur dans SCORES (colonne backbone ou model, option --expected-backbone) ; chaine d'espaces traitee comme champ vide ; fichier ou QID manquant rapporte dans le JSON au lieu d'une exception.
Changement par rapport a v1 : r1_n1_check.py verifie que l'identite du second lecteur est complete (10 champs) et conforme aux valeurs que run_ef.py produira ; ef_discordant_table.py est inchange.
Le test exige le paquet nsrag_v22 (non inclus) : extraire nsrag_v22.tar.gz (SHA-256 f58e04f004ed6892e1f16571c58ac47633fcda19b4f4a100000fe570755de64f) et pointer NSRAG_PKG sur le dossier qui contient nsrag/.
Contenu : ef_discordant_table.py (table descriptive des questions discordantes du contraste A), r1_n1_check.py (disponibilite et coherence des N1 d'un second lecteur), test_posthoc.py.
Test : NSRAG_PKG=<nsrag_v22> python3 -I test_posthoc.py   (doit afficher OK)
Ces analyses sont descriptives, non preenregistrees ; elles ne modifient aucun resultat de E-F ni aucun fichier d'entree.

Variables (a adapter) :
ROOT=/media/hamza/multimedia/Hanovre/RAPATRIEMENT_VM_v2/extract ; S=$HOME/KAGGLE_EF_STAGE1 ; D=<dossier ou EF_FINAL_DELIVERY.zip est extrait> ; N=<dossier nsrag_v22 extrait>

1. Table des discordantes (FrenchRoyalty) :
python3 -I ef_discordant_table.py --kg FrenchRoyalty --frozen-dir $S/G6_OUT_v77 --ef-dir $S/EF_AUDIT_v121/FrenchRoyalty --build $S/build \
  --scores-all $D/EF_SCORES_20261116T210300Z/EF_SCORES_ALL.csv --campaign-dir $S/CAMPAIGN_OUT_v78 --ef-answers $D/EF_RUN --nsrag-pkg $N --out $HOME/EF_POSTHOC
Attendu : n_S_star 163, discordantes_A 12, gains 4, pertes 8. Tout autre effectif : arreter et transmettre la sortie.

2. Verification des N1 de Llama (R1) :
python3 -I r1_n1_check.py --frozen-dir $S/G6_OUT_v77 --ef-root $S/EF_AUDIT_v121 --r1-campaign-dir $ROOT/consrag_v12/CAMPAIGN_OUT_R1_llama \
  --r1-scores-dir $ROOT/consrag_v12/SCORING_R1 --build $S/build --nsrag-pkg $N --out $HOME/EF_POSTHOC/R1_N1_CHECK.json \
  --r1-frozen-dir $ROOT/consrag_v12/G6_OUT_v79 ; echo "code=$?"
Code 0 : identite complete et conforme, N1 disponibles et coherents sur les trois graphes. Lire aussi le bloc controle_identite du JSON. Code 2 : documenter, ne rien reconstruire.
