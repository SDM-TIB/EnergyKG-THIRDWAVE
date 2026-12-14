# Paquet d'execution E-F v1.2.2 (protocole inchange : PROTOCOLE_EF_filtrage_v1_2.md)
Contenu : run_ef.py (lanceur LLM, SF et SFP), score_ef.py (scorer, meme Hits@Hard que score_campaign.py), ef_reuse_matrix_v1_1.py (n_answers descriptif),
ef_analyze.py (test d'intersection), build_ef_prompts.py (inchange depuis v1.2.1), tests.
Tests : NSRAG_PKG=<nsrag_v22> python3 -I test_run_score_ef.py ; python3 -I test_ef_analyze.py ; python3 -I test_build_ef_prompts.py
n_answers (SCORES) = len(parse(reponse)) : nombre d'items extraits, pas un nombre de repetitions.
