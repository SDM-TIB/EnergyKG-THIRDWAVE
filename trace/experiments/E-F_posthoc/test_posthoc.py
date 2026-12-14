#!/usr/bin/env python3
# Test synthetique des deux scripts (aucun LLM). NSRAG_PKG=<nsrag_v22> python3 -I test_posthoc.py
import os, sys, json, csv, hashlib, subprocess, tempfile
here = os.path.dirname(os.path.abspath(__file__)); PKG = os.environ["NSRAG_PKG"]
sh = lambda p: hashlib.sha256(p.encode()).hexdigest()[:16]
def render(q, ctx): return f"SYS\n\nQUESTION:\n{q}\n\nCONTEXT:\n" + ("\n".join(ctx) if ctx else "(none)")
KG = "FrenchRoyalty"
with tempfile.TemporaryDirectory() as t:
    fr, ef, bd, ca, run, sd, out = (os.path.join(t, x) for x in ("fr", "ef/" + KG, "bd", "ca", "run", "sd", "out")); [os.makedirs(x) for x in (fr, ef, bd, ca, run, sd)]
    D = ["DECLARED | a | r | b"]
    Q = {"K_1": (["INFERRED(conf=0.9) | a | child | ANS1", "INFERRED(conf=0.8) | a | r | x"], [0], "ANS1", 1, 0),      # la ligne retiree porte la reponse : perte
         "K_2": (["INFERRED(conf=0.9) | a | child | y", "INFERRED(conf=0.8) | a | r | ANS2"], [0], "ANS2", 0, 1),      # retiree sans la reponse : gain
         "K_3": (["INFERRED(conf=0.9) | a | child | y", "INFERRED(conf=0.8) | a | r | z"], [0], "ANS3", 0, 0)}
    ic, efp, pidx, ans, efa, scores, allsc = [], [], [], [], [], [["qid", "arm", "vis", "sha", "hit"]], [["kg", "backbone", "qid", "arm", "score"]]
    for q, (inf, rm, hard, h1, hsf) in Q.items():
        p1 = render(q, D + inf); p2 = render(q, D + [l for i, l in enumerate(inf) if i not in rm])
        ic.append({"qid": q, "arm": "N1", "vis": "m", "sha": sh(p1), "prompt": p1}); efp.append({"qid": q, "arm": "SF", "vis": "m", "sha": sh(p2), "prompt": p2, "k_removed": len(rm)})
        pidx.append({"qid": q, "cond": "N1m", "hard": hard}); ans.append({"sha": sh(p1), "response": hard if h1 else "UNKNOWN"}); efa.append({"sha": sh(p2), "response": hard if hsf else "UNKNOWN"})
        scores.append([q, "N1", "m", sh(p1), str(h1)]); allsc += [[KG, "B", q, "N1", h1], [KG, "B", q, "SF", hsf], [KG, "B", q, "SFP", 0]]
    w = lambda p, rows: open(p, "w", encoding="utf-8").write("".join(json.dumps(r) + "\n" for r in rows))
    w(f"{fr}/ic_prompts_{KG}.jsonl", ic); w(f"{ef}/ef_prompts_{KG}.jsonl", efp); w(f"{bd}/prompt_index_{KG}.jsonl", pidx); w(f"{ca}/campaign_answers_{KG}.jsonl", ans); w(f"{run}/ef_answers_{KG}.jsonl", efa)
    json.dump(list(Q), open(f"{ef}/ef_stratum_qids_{KG}.json", "w")); json.dump({"questions_without_placebo": []}, open(f"{ef}/EF_PROMPT_AUDIT_{KG}.json", "w"))
    csv.writer(open(f"{t}/ALL.csv", "w", newline="")).writerows(allsc); csv.writer(open(f"{sd}/SCORES_{KG}.csv", "w", newline="")).writerows(scores)
    r = subprocess.run([sys.executable, "-I", f"{here}/ef_discordant_table.py", "--kg", KG, "--frozen-dir", fr, "--ef-dir", ef, "--build", bd, "--scores-all", f"{t}/ALL.csv", "--campaign-dir", ca,
                        "--ef-answers", run, "--nsrag-pkg", PKG, "--out", out], capture_output=True, text=True); assert r.returncode == 0, r.stderr
    s = json.load(open(f"{out}/EF_DISCORDANT_A_{KG}.json")); rows = list(csv.DictReader(open(f"{out}/EF_DISCORDANT_A_{KG}.csv")))
    assert (s["discordantes_A"], s["gains"], s["pertes"], s["S_star_avec_reponse_dans_un_candidat_retire"]) == (2, 1, 1, 1), s
    assert {(x["qid"], x["variation"], x["reponse_dans_ce_candidat"]) for x in rows} == {("K_1", "perte", "True"), ("K_2", "gain", "False")}, rows
    assert s["par_question_discordante"]["K_2"]["reponse_dans_autre_infere_SF"] is True
    # verification N1 d'un second lecteur : memes fichiers, un seul graphe present => on duplique pour les trois
    for kg in ("YAGO3-10", "DB100K"):
        os.makedirs(f"{t}/ef/{kg}")
        for src, dst in ((f"{fr}/ic_prompts_{KG}.jsonl", f"{fr}/ic_prompts_{kg}.jsonl"), (f"{ef}/ef_prompts_{KG}.jsonl", f"{t}/ef/{kg}/ef_prompts_{kg}.jsonl"), (f"{ef}/ef_stratum_qids_{KG}.json", f"{t}/ef/{kg}/ef_stratum_qids_{kg}.json"),
                         (f"{bd}/prompt_index_{KG}.jsonl", f"{bd}/prompt_index_{kg}.jsonl"), (f"{ca}/campaign_answers_{KG}.jsonl", f"{ca}/campaign_answers_{kg}.jsonl"), (f"{sd}/SCORES_{KG}.csv", f"{sd}/SCORES_{kg}.csv")):
            open(dst, "wb").write(open(src, "rb").read())
    FULL = {"handle": "H", "backend_kind": "gpu-4bit", "max_new_tokens": 128, "batch_size": 1, "decoding": "greedy (do_sample=False)", "torch": "t", "transformers": "tr", "bitsandbytes": "b", "vis": "m", "nsrag_quant_env": "4bit"}
    json.dump({"identity": FULL}, open(f"{ca}/CAMPAIGN_RUN_CONFIG.json", "w"))
    base = [sys.executable, "-I", f"{here}/r1_n1_check.py", "--frozen-dir", fr, "--ef-root", f"{t}/ef", "--r1-campaign-dir", ca, "--r1-scores-dir", sd, "--build", bd, "--nsrag-pkg", PKG, "--out", f"{t}/chk.json", "--expected-handle", "H"]
    r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr
    c = json.load(open(f"{t}/chk.json")); assert c["N1_R1_utilisable"] and c["per_kg"][KG]["a_generer"] == 3, c
    for bad in ({"handle": "H"}, dict(FULL, bitsandbytes=""), dict(FULL, vis="m+v"), dict(FULL, extra=1)):          # identite incomplete, vide, non conforme au lanceur, champ non prevu => code 2
        json.dump({"identity": bad}, open(f"{ca}/CAMPAIGN_RUN_CONFIG.json", "w"))
        r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 2, bad
        assert json.load(open(f"{t}/chk.json"))["controle_identite"]["identite_complete_et_conforme"] is False
    json.dump({"identity": FULL}, open(f"{ca}/CAMPAIGN_RUN_CONFIG.json", "w"))
    r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 0
    chk = lambda: json.load(open(f"{t}/chk.json"))
    keep = {p: open(p, "rb").read() for p in (f"{ca}/campaign_answers_{KG}.jsonl", f"{sd}/SCORES_{KG}.csv", f"{bd}/prompt_index_YAGO3-10.jsonl")}
    def restore():
        for p, b in keep.items(): open(p, "wb").write(b)
    json.dump({"identity": dict(FULL, torch="   ")}, open(f"{ca}/CAMPAIGN_RUN_CONFIG.json", "w"))                 # chaine d'espaces = champ vide
    r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 2 and "torch" in chk()["controle_identite"]["champs_absents_ou_vides"]
    json.dump({"identity": FULL}, open(f"{ca}/CAMPAIGN_RUN_CONFIG.json", "w"))
    rows = [json.loads(l) for l in keep[f"{ca}/campaign_answers_{KG}.jsonl"].decode().splitlines()]
    w(f"{ca}/campaign_answers_{KG}.jsonl", [dict(rows[2], response="  ")] + rows[:2])                             # reponse N1 vide (K_3, hit 0) => code 2
    r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 2 and chk()["per_kg"][KG]["N1_reponses_vides"] == 1, chk()["per_kg"][KG]
    w(f"{ca}/campaign_answers_{KG}.jsonl", rows + [dict(rows[0], response="AUTRE")])                              # doublon contradictoire => code 2
    r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 2 and chk()["per_kg"][KG]["N1_doublons_contradictoires"] == 1
    restore()
    sc_rows = list(csv.reader(keep[f"{sd}/SCORES_{KG}.csv"].decode().splitlines()))                                # colonne backbone avec deux lecteurs
    csv.writer(open(f"{sd}/SCORES_{KG}.csv", "w", newline="")).writerows([sc_rows[0] + ["backbone"]] + [x + ["L"] for x in sc_rows[1:]] + [x[:4] + ["9", "Q"] for x in sc_rows[1:]])
    r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 2                             # sans --expected-backbone : ambigu
    r = subprocess.run(base + ["--expected-backbone", "L"], capture_output=True, text=True); assert r.returncode == 2 and chk()["per_kg"][KG]["N1_hit_recalcule_different"] == 0   # lecteur etranger signale
    csv.writer(open(f"{sd}/SCORES_{KG}.csv", "w", newline="")).writerows([sc_rows[0] + ["backbone"]] + [x + ["L"] for x in sc_rows[1:]])
    r = subprocess.run(base + ["--expected-backbone", "L"], capture_output=True, text=True); assert r.returncode == 0, r.stdout
    r = subprocess.run(base + ["--expected-backbone", "Q"], capture_output=True, text=True); assert r.returncode == 2
    restore()
    open(f"{bd}/prompt_index_YAGO3-10.jsonl", "w").write(json.dumps({"qid": "K_1", "cond": "N1m", "hard": "ANS1"}) + "\n")      # qid sans reponse attendue : rapport, pas d'exception
    r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 2 and "Traceback" not in r.stderr and chk()["per_kg"]["YAGO3-10"]["qid_sans_reponse_attendue_dans_l_index"] == 2
    os.remove(f"{bd}/prompt_index_YAGO3-10.jsonl")
    r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 2 and "Traceback" not in r.stderr and any("absent" in e for e in chk()["per_kg"]["YAGO3-10"]["erreurs"])
    restore(); r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 0
    open(f"{ca}/campaign_answers_DB100K.jsonl", "w").write("")                                  # reponses N1 absentes => code 2
    r = subprocess.run(base, capture_output=True, text=True); assert r.returncode == 2; assert json.load(open(f"{t}/chk.json"))["per_kg"]["DB100K"]["N1_reponses_absentes"] == 3
print("OK")
