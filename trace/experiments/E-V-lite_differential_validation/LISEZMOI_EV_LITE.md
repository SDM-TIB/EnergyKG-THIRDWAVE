# Paquet E-V-lite v1.1.1 (aucun LLM)
Changement par rapport a v1.1 (conservation des preuves seulement, aucune regle modifiee) : fichier EV_<KG>_DIAGNOSTICS.json avec les listes completes ; resume compact avec les nombres et l'empreinte du fichier de diagnostics.
Changements par rapport a v1 : issues ACCORD, ECART, NON_VERIFIE avec motifs ; non resolus exclus avant tirage et comptes ; V(G) SPARQL et pySHACL en desaccord bloque les comparaisons pySHACL ; delai applique a fast ; budget defini depuis le debut du graphe ; exclusion selon le graphe charge, divergences avec le CSV journalisees ; strate par priorite ; conventions de latence explicites. Tests de non-regression ajoutes.
Contenu : ev_lite.py, test_ev_lite.py, ce fichier, SHA256SUMS. Protocole : PROTOCOLE_EV_lite_v1_1_1.md (a figer avant lancement).
Test : NSRAG_PKG=<dossier nsrag_v22 contenant nsrag/> python3 -I test_ev_lite.py   (doit afficher OK)
Lancement par graphe (CPU) :
  python3 -I ev_lite.py --name FrenchRoyalty --kg french_royalty.nt --shapes FrenchRoyalty.ttl --candidates NATURAL_AUDIT_candidates_FrenchRoyalty.csv --nsrag-pkg $N --out EV_OUT --pyshacl
  python3 -I ev_lite.py --name YAGO3-10 --kg YAGO3-10.nt --shapes YAGO3-10.ttl --candidates NATURAL_AUDIT_candidates_YAGO3-10.csv --nsrag-pkg $N --out EV_OUT --pyshacl
  python3 -I ev_lite.py --name DB100K --kg DB100K.nt --shapes db100k.ttl --candidates NATURAL_AUDIT_candidates_DB100K.csv --nsrag-pkg $N --out EV_OUT
Code retour : 0 aucun ECART (lire la couverture dans le resume), 3 au moins un ECART (a rapporter tel quel), 2 entree invalide.
