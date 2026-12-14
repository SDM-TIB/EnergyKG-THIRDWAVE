# Paquet E-U-lite v1.1 et collecte E-K (aucun LLM, aucun GPU)
eu_lite.py : analyse descriptive G1 et N1 sur les questions a entite reponse reintroduite (definition A3 v7.1, section 5), pour un ou plusieurs lecteurs.
test_eu_lite.py : test synthetique (NSRAG_PKG=<nsrag_v22> python3 -I test_eu_lite.py doit afficher OK).
collect_costs.sh : extraction en lecture seule des lignes de temps des journaux (E-D, E-G, constructions, audits) pour la partie production de E-K.
Changements v1.1 : complement N1 moins G1 calcule sur les paires valides (nombre publie) ; scores manquants comptes a part ; test avec scores manquants ; collect_costs.sh robuste aux espaces dans les chemins.
