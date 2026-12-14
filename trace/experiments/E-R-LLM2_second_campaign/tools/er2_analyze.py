#!/usr/bin/env python3
"""E-R-LLM2 : score et analyse d'une cellule (graphe, retriever, lecteur). AUCUN LLM.
Metriques par question avec le module gele nsrag/metrics.py (e2fc7112) : Hits@Hard (primaire), Hits@Any, precision, rappel, F1 ; HHR = rapport des moyennes.
Bras figes (ONEHOP) : G1, N1, SA, SP (ic_prompts G6) et G0 si --a2-prompts ; bras du retriever : meme nom + suffixe (R : RELFIRST, P : PPR).
Reponses : campaign_answers du lecteur (prompts identiques au prompt fige) puis ef_answers (prompts nouveaux). Porte (code 2) : reponse manquante.
Contrastes apparies par question (protocole PROTOCOL_ER_LLM2 §6) :
  R0  = G1x - G1   toutes les questions        effet du retriever sans candidat (graphe incomplet)
  R0c = G0x - G0   toutes les questions        effet du retriever sur graphe complet (si G0)
  I   = G0x - G1x  toutes les questions        cout de l'incompletude sous ce retriever (si G0)
  R1  = N1x - G1x  toutes les questions        apport des candidats
  R2  = SAx - N1x  questions exposees (SA != N1 dans le prompt fige)
  R3  = SAx - SPx  strate signalee (--flagged-qids) sinon questions SA != SP (descriptif)
Hits@Hard : moyenne, I90/I95 bootstrap percentile apparie (10 000, graine 42), p bilateral par changement de signe (10 000, graine 42) ; la correction de Holm
est appliquee par er2_family.py sur la famille declaree. Hits@Any, HHR et F1 : difference et I95 bootstrap (2 000, graine 42), descriptif ; HHR se lit avec Hits@Hard et Hits@Any (protocole 6.3).
Usage : python3 -I er2_analyze.py --kg K --retriever RELFIRST|PPR --prompts F [F ...] --answers F [F ...] --campaign-answers campaign_answers_K.jsonl
        --frozen-prompts ic_prompts_K.jsonl --prompt-index prompt_index_K.jsonl --metrics-py metrics.py --reader NAME --out OUT [--a2-prompts F] [--flagged-qids F]"""
import argparse, csv, hashlib, importlib.util, json, os, random, sys
SUF = {"RELFIRST": "R", "PPR": "P"}
def shaf(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
def stats(d, B=10000, seed=42, delta=0.03):
    n = len(d)
    if n == 0: return {"n": 0}
    m = sum(d) / n; rng = random.Random(seed)
    bs = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    q = lambda a: bs[min(B - 1, max(0, int(round(a * (B - 1)))))]
    nz = [x for x in d if x != 0]; obs = abs(sum(nz)); rng2 = random.Random(seed); ge = 0
    for _ in range(B):
        if abs(sum(x if rng2.random() < 0.5 else -x for x in nz)) >= obs - 1e-12: ge += 1
    p = (ge + 1) / (B + 1) if nz else 1.0
    return {"n": n, "mean": round(m, 4), "I90": [round(q(0.05), 4), round(q(0.95), 4)], "I95": [round(q(0.025), 4), round(q(0.975), 4)], "p_two_sided": round(p, 4),
            "discordant": len(nz), "gained": sum(x > 0 for x in nz), "lost": sum(x < 0 for x in nz)}
def boot_metric(VA, VB, key, B=2000, seed=42):
    n = len(VA)
    if n == 0: return {"n": 0}
    def st(V, ix):
        if key == "hhr":
            ha = sum(V[i]["hits_any"] for i in ix) / len(ix); return (sum(V[i]["hits_hard"] for i in ix) / len(ix)) / ha if ha else float("nan")
        return sum(V[i][key] for i in ix) / len(ix)
    full = list(range(n)); pt = st(VA, full) - st(VB, full); rng = random.Random(seed); bs = []
    for _ in range(B):
        ix = [rng.randrange(n) for _ in range(n)]; d = st(VA, ix) - st(VB, ix)
        if d == d: bs.append(d)
    bs.sort(); q = lambda a: bs[min(len(bs) - 1, max(0, int(round(a * (len(bs) - 1)))))]
    return {"n": n, "diff": round(pt, 4), "I95": [round(q(0.025), 4), round(q(0.975), 4)]}
def main():
    ap = argparse.ArgumentParser()
    for k in ("kg", "retriever", "campaign-answers", "frozen-prompts", "prompt-index", "metrics-py", "reader", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--prompts", nargs="+", required=True); ap.add_argument("--answers", nargs="+", required=True)
    ap.add_argument("--a2-prompts", default=None); ap.add_argument("--flagged-qids", default=None)
    a = ap.parse_args(); kg, x = a.kg, SUF[a.retriever]
    spec = importlib.util.spec_from_file_location("m", a.metrics_py); M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
    if not shaf(a.metrics_py).startswith("e2fc7112"): sys.exit("REFUSE : module de metriques different de e2fc7112")
    hard, gold = {}, {}
    for l in open(a.prompt_index, encoding="utf-8"):
        r = json.loads(l)
        if str(r["cond"])[-1:] == "m": hard.setdefault(r["qid"], r["hard"]); gold.setdefault(r["qid"], tuple(sorted(map(str, r.get("gold") or []))))
    resp = {}
    for p in [a.campaign_answers] + a.answers:
        if p and os.path.exists(p):
            for l in open(p, encoding="utf-8"):
                if l.strip(): r = json.loads(l); resp.setdefault(r["sha"], r["response"])
    cell = {}
    for path, arms in ((a.frozen_prompts, ("G1", "N1", "SA", "SP")), (a.a2_prompts, ("G0",))):
        if not path: continue
        for l in open(path, encoding="utf-8"):
            r = json.loads(l)
            if r.get("vis") == "m" and r["arm"] in arms: cell[(r["qid"], r["arm"])] = r["sha"]
    for pf in a.prompts:
        for l in open(pf, encoding="utf-8"):
            r = json.loads(l)
            if hashlib.sha256(r["prompt"].encode()).hexdigest()[:16] != r["sha"]: sys.exit("REFUSE : prompt altere")
            cell[(r["qid"], r["arm"])] = r["sha"]
    miss = [k for k, s in cell.items() if s not in resp]
    V = {}
    for (q, arm), s in cell.items():
        if s in resp:
            pr = M.process_prediction(resp[s]); gs = {M.normalize_answer(g) for g in gold[q] if M.normalize_answer(g)}
            V[(q, arm)] = M.example_metrics(pr, gs, hard[q])
    qs = sorted({q for q, _ in cell}); arms = sorted({b for _, b in cell})
    exposed = [q for q in qs if cell.get((q, "SA")) != cell.get((q, "N1"))]
    flagged = json.load(open(a.flagged_qids)) if a.flagged_qids else [q for q in qs if cell.get((q, "SA")) != cell.get((q, "SP"))]
    agg = {}
    for b in arms:
        rows = [V[(q, b)] for q in qs if (q, b) in V]
        if rows:
            n = len(rows); ha = sum(v["hits_any"] for v in rows) / n; hh = sum(v["hits_hard"] for v in rows) / n
            agg[b] = {"n": n, "hits_hard": round(hh, 4), "hits_any": round(ha, 4), "hhr": round(hh / ha, 4) if ha else None,
                      "precision": round(sum(v["precision"] for v in rows) / n, 4), "recall": round(sum(v["recall"] for v in rows) / n, 4), "f1": round(sum(v["f1"] for v in rows) / n, 4)}
    CON = [("R0", f"G1{x}", "G1", qs), ("R0c", f"G0{x}", "G0", qs), ("I", f"G0{x}", f"G1{x}", qs), ("R1", f"N1{x}", f"G1{x}", qs),
           ("R2", f"SA{x}", f"N1{x}", exposed), ("R3", f"SA{x}", f"SP{x}", flagged)]
    con = {}
    for name, A, B_, pop in CON:
        P = [q for q in pop if (q, A) in V and (q, B_) in V]
        if not P: continue
        VA = [V[(q, A)] for q in P]; VB = [V[(q, B_)] for q in P]
        con[name] = {"contrast": f"{A} - {B_}", "population": len(P), "hits_hard": stats([u["hits_hard"] - v["hits_hard"] for u, v in zip(VA, VB)]),
                     "hits_any": boot_metric(VA, VB, "hits_any"), "hhr": boot_metric(VA, VB, "hhr"), "f1": boot_metric(VA, VB, "f1")}
    res = {"kg": kg, "retriever": a.retriever, "reader": a.reader, "status": "campagne complementaire E-R-LLM2 ; hors gel v1.5", "missing_answers": len(miss), "missing_examples": miss[:5],
           "questions": len(qs), "populations": {"all": len(qs), "exposed": len(exposed), "flagged_or_SA_ne_SP": len(flagged), "flagged_source": "file" if a.flagged_qids else "SA != SP"},
           "arms": agg, "contrasts": con,
           "inputs_sha256": {**{f"prompts[{i}]": shaf(v) for i, v in enumerate(a.prompts)}, **{f"answers[{i}]": shaf(v) for i, v in enumerate(a.answers) if os.path.exists(v)}, **{k: shaf(v) for k, v in (("campaign_answers", a.campaign_answers), ("frozen_prompts", a.frozen_prompts),
                             ("prompt_index", a.prompt_index), ("metrics_py", a.metrics_py), ("a2_prompts", a.a2_prompts), ("flagged_qids", a.flagged_qids)) if v and os.path.exists(v)}},
           "script_sha256": shaf(os.path.abspath(__file__))}
    os.makedirs(a.out, exist_ok=True); tag = f"{kg}_{a.retriever}_{a.reader}".replace("/", "_")
    with open(os.path.join(a.out, f"ER2_SCORES_{tag}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["kg", "retriever", "reader", "qid", "arm", "hits_hard", "hits_any", "precision", "recall", "f1"])
        for (q, b), v in sorted(V.items()): w.writerow([kg, a.retriever, a.reader, q, b, int(v["hits_hard"]), int(v["hits_any"]), round(v["precision"], 4), round(v["recall"], 4), round(v["f1"], 4)])
    json.dump(res, open(os.path.join(a.out, f"ER2_ANALYSIS_{tag}.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: res[k] for k in ("kg", "retriever", "reader", "missing_answers", "questions", "arms")}, indent=1))
    sys.exit(2 if miss else 0)
if __name__ == "__main__": main()
