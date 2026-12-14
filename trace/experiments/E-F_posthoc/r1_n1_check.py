#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Verification prealable a une replication exploratoire de E-F sur un second lecteur (AUCUN LLM). Version 1.2.
Pour chaque graphe : les reponses N1 du second lecteur existent-elles, NON VIDES et sans doublon contradictoire, pour les questions de la strate E-F,
sous le MEME sha de prompt que le prompt N1 fige (G6_OUT_v77) ? Le hit N1 recalcule egale-t-il celui de SCORES_<KG>.csv du second lecteur ?
Combien de prompts E-F resteraient a generer ?
Controle d'identite : CAMPAIGN_RUN_CONFIG.json du second lecteur doit porter une cle identity avec TOUS les champs que run_ef.py compare
(handle, backend_kind, max_new_tokens, batch_size, decoding, torch, transformers, bitsandbytes, vis, nsrag_quant_env), non vides (une chaine d'espaces est vide),
et les champs fixes par le lanceur doivent avoir la valeur que run_ef.py produira : handle attendu, gpu-4bit, 128, 1, greedy (do_sample=False), m, 4bit.
Controle du lecteur : si SCORES_<KG>.csv a une colonne backbone ou model, seules les lignes du lecteur attendu (--expected-backbone) sont retenues et toute autre valeur est signalee ;
le champ model des reponses N1 de la strate doit avoir une seule valeur.
Usage : python3 -I r1_n1_check.py --frozen-dir G6_OUT_v77 --ef-root EF_AUDIT_v121 --r1-campaign-dir CAMPAIGN_OUT_R1_llama --r1-scores-dir SCORING_R1
        --build BUILD_DIR --nsrag-pkg PKG --out R1_N1_CHECK.json [--r1-frozen-dir G6_OUT_v79] [--expected-handle H] [--expected-backbone NOM]
Code retour 0 si l'identite est complete et conforme ET si tout est disponible et coherent sur les trois graphes ; 2 sinon (le rapport JSON est toujours ecrit, avec les erreurs).
Rien n'est reconstruit ni modifie.
"""
import argparse, collections, csv, hashlib, json, os, sys

KGS = ("FrenchRoyalty", "YAGO3-10", "DB100K")
REQUIRED = ("handle", "backend_kind", "max_new_tokens", "batch_size", "decoding", "torch", "transformers", "bitsandbytes", "vis", "nsrag_quant_env")
empty = lambda v: v is None or (isinstance(v, str) and not v.strip())
sha_file = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()

def read_jsonl(p, errs, what):
    rows = []
    if not os.path.exists(p): errs.append(f"fichier absent : {what} ({p})"); return rows
    for n, l in enumerate(open(p, encoding="utf-8"), 1):
        if l.strip():
            try: rows.append(json.loads(l))
            except Exception: errs.append(f"ligne JSON illisible : {what} ligne {n}")
    return rows

def check_kg(kg, a, norm, parse):
    errs = []; d = {"erreurs": errs}
    n1 = {r["qid"]: r["sha"] for r in read_jsonl(os.path.join(a.frozen_dir, f"ic_prompts_{kg}.jsonl"), errs, "prompts figes") if r.get("vis") == "m" and r.get("arm") == "N1"}
    n1b = {r["qid"]: r["sha"] for r in read_jsonl(os.path.join(a.r1_frozen_dir, f"ic_prompts_{kg}.jsonl"), errs, "prompts figes R1") if r.get("vis") == "m" and r.get("arm") == "N1"} if a.r1_frozen_dir else {}
    sp_ = os.path.join(a.ef_root, kg, f"ef_stratum_qids_{kg}.json")
    strat = json.load(open(sp_)) if os.path.exists(sp_) else (errs.append(f"fichier absent : strate ({sp_})") or [])
    efp = read_jsonl(os.path.join(a.ef_root, kg, f"ef_prompts_{kg}.jsonl"), errs, "prompts E-F")
    ap_ = os.path.join(a.r1_campaign_dir, f"campaign_answers_{kg}.jsonl"); by = collections.defaultdict(list)
    for r in read_jsonl(ap_, errs, "reponses du second lecteur"):
        if "sha" in r: by[r["sha"]].append(r)
    contradict = sorted(h for h, rs in by.items() if len({str(x.get("response")) for x in rs}) > 1)
    resp = {h: rs[0] for h, rs in by.items()}
    hard = {}
    for r in read_jsonl(os.path.join(a.build, f"prompt_index_{kg}.jsonl"), errs, "index des prompts"):
        if str(r.get("cond"))[-1:] == "m": hard.setdefault(r["qid"], r.get("hard"))
    scp = os.path.join(a.r1_scores_dir, f"SCORES_{kg}.csv"); sc = {}; cols = []; bb_col = None; bb_vals = []; dup_sc = []
    if not os.path.exists(scp): errs.append(f"fichier absent : scores du second lecteur ({scp})")
    else:
        rd = csv.DictReader(open(scp, encoding="utf-8")); cols = rd.fieldnames or []
        for need in ("qid", "arm", "vis", "hit"):
            if need not in cols: errs.append(f"colonne absente de SCORES_{kg}.csv : {need}")
        bb_col = next((c for c in ("backbone", "model") if c in cols), None)
        if not errs or all("colonne absente" not in e for e in errs):
            for r in rd:
                if bb_col: bb_vals.append(r[bb_col])
                if r.get("arm") == "N1" and r.get("vis") == "m" and (not bb_col or not a.expected_backbone or r[bb_col] == a.expected_backbone):
                    if r["qid"] in sc: dup_sc.append(r["qid"])
                    sc[r["qid"]] = r
    bb_set = sorted(set(bb_vals))
    if bb_col and a.expected_backbone and bb_set != [a.expected_backbone]: errs.append(f"SCORES_{kg}.csv, colonne {bb_col} : valeurs {bb_set}, attendu seulement {a.expected_backbone}")
    if bb_col and not a.expected_backbone and len(bb_set) > 1: errs.append(f"SCORES_{kg}.csv contient plusieurs lecteurs {bb_set} : fournir --expected-backbone")
    no_frozen = [q for q in strat if q not in n1]; no_hard = [q for q in strat if q in n1 and empty(hard.get(q))]
    S = [q for q in strat if q in n1 and not empty(hard.get(q))]
    miss_ans = [q for q in S if n1[q] not in resp]
    empty_ans = [q for q in S if n1[q] in resp and empty(resp[n1[q]].get("response"))]
    contra_strat = [q for q in S if n1[q] in contradict]
    miss_sc = [q for q in S if q not in sc]
    sha_diff_scores = [q for q in S if q in sc and "sha" in cols and sc[q].get("sha") != n1[q]]
    hit_diff = [q for q in S if q in sc and n1[q] in resp and str(int(norm(hard[q]) in parse(str(resp[n1[q]].get("response") or "")))) != str(sc[q].get("hit"))]
    sha_diff_r1 = [q for q in S if a.r1_frozen_dir and n1b.get(q) != n1[q]]
    models = sorted({str(resp[n1[q]].get("model")) for q in S if n1[q] in resp})
    if len(models) > 1: errs.append(f"plusieurs valeurs du champ model dans les reponses N1 de la strate : {models}")
    uniq = sorted({r["sha"] for r in efp if "sha" in r}); already = [h for h in uniq if h in resp and not empty(resp[h].get("response")) and h not in contradict]
    d.update({"strate": len(strat), "qid_absents_des_prompts_figes": len(no_frozen), "qid_sans_reponse_attendue_dans_l_index": len(no_hard),
              "N1_reponses_absentes": len(miss_ans), "N1_reponses_vides": len(empty_ans), "N1_doublons_contradictoires": len(contra_strat), "doublons_contradictoires_dans_tout_le_fichier": len(contradict),
              "N1_scores_absents": len(miss_sc), "N1_scores_en_double": len(set(dup_sc) & set(S)), "N1_sha_different_dans_SCORES": len(sha_diff_scores), "colonne_sha_presente_dans_SCORES": "sha" in cols,
              "N1_hit_recalcule_different": len(hit_diff), "N1_sha_v77_different_du_dossier_fige_R1": (len(sha_diff_r1) if a.r1_frozen_dir else None),
              "colonnes_SCORES": cols, "colonne_lecteur_dans_SCORES": bb_col, "valeurs_lecteur_dans_SCORES": bb_set, "champ_model_des_reponses_N1": models,
              "prompts_EF_distincts": len(uniq), "deja_repondus_par_R1": len(already), "a_generer": len(uniq) - len(already),
              "exemples": {"absents_des_prompts_figes": no_frozen[:5], "reponses_absentes": miss_ans[:5], "reponses_vides": empty_ans[:5], "doublons_contradictoires": contra_strat[:5],
                           "scores_absents": miss_sc[:5], "hit_different": hit_diff[:5], "sha_different": (sha_diff_scores + sha_diff_r1)[:5]},
              "answers_sha256": sha_file(ap_) if os.path.exists(ap_) else None, "scores_sha256": sha_file(scp) if os.path.exists(scp) else None})
    if "sha" not in cols and cols: errs.append(f"SCORES_{kg}.csv sans colonne sha : identite du prompt N1 non verifiable dans les scores")
    d["disponible_et_coherent"] = not (errs or no_frozen or no_hard or miss_ans or empty_ans or contra_strat or miss_sc or (set(dup_sc) & set(S)) or sha_diff_scores or hit_diff or sha_diff_r1) and len(strat) > 0
    return d

def main():
    ap = argparse.ArgumentParser()
    for k in ("frozen-dir", "ef-root", "r1-campaign-dir", "r1-scores-dir", "build", "nsrag-pkg", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--r1-frozen-dir", default=None); ap.add_argument("--expected-handle", default="danbth/llama-3-1-8b-instruct/Transformers/default/1"); ap.add_argument("--expected-backbone", default=None)
    a = ap.parse_args(); sys.path.insert(0, a.nsrag_pkg); from nsrag.v24_analysis import norm, parse
    cfgp = os.path.join(a.r1_campaign_dir, "CAMPAIGN_RUN_CONFIG.json"); cfg = None
    if os.path.exists(cfgp):
        try: cfg = json.load(open(cfgp))
        except Exception: cfg = None
    rep = {"version_outil": "1.2", "r1_config": cfg, "r1_config_sha256": sha_file(cfgp) if os.path.exists(cfgp) else None, "per_kg": {}}
    LAUNCHER = {"handle": a.expected_handle, "backend_kind": "gpu-4bit", "max_new_tokens": 128, "batch_size": 1, "decoding": "greedy (do_sample=False)", "vis": "m", "nsrag_quant_env": "4bit"}
    ident = cfg.get("identity") if isinstance(cfg, dict) else None
    idc = {"config_presente_et_lisible": isinstance(cfg, dict), "cle_identity_presente": isinstance(ident, dict)}
    ident = ident if isinstance(ident, dict) else {}
    idc["champs_absents_ou_vides"] = [k for k in REQUIRED if empty(ident.get(k))]
    idc["ecarts_avec_le_lanceur"] = {k: {"config": ident.get(k), "lanceur": v} for k, v in LAUNCHER.items() if k in ident and ident.get(k) != v}
    idc["champs_non_prevus"] = sorted(set(ident) - set(REQUIRED)); idc["versions"] = {k: ident.get(k) for k in ("torch", "transformers", "bitsandbytes")}
    idc["identite_complete_et_conforme"] = bool(idc["config_presente_et_lisible"] and idc["cle_identity_presente"] and not idc["champs_absents_ou_vides"] and not idc["ecarts_avec_le_lanceur"] and not idc["champs_non_prevus"])
    rep["controle_identite"] = idc; ok = idc["identite_complete_et_conforme"]
    for kg in KGS:
        try: d = check_kg(kg, a, norm, parse)
        except Exception as e: d = {"erreurs": ["erreur inattendue : %s: %s" % (type(e).__name__, e)], "disponible_et_coherent": False}
        ok = ok and d["disponible_et_coherent"]; rep["per_kg"][kg] = d
    rep["total_a_generer"] = sum(d.get("a_generer", 0) for d in rep["per_kg"].values()); rep["N1_R1_utilisable"] = bool(ok)
    json.dump(rep, open(a.out, "w"), indent=1, ensure_ascii=False); print(json.dumps(rep, indent=1, ensure_ascii=False)); sys.exit(0 if ok else 2)

if __name__ == "__main__":
    main()
