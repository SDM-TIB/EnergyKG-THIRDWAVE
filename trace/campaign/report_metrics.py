#!/usr/bin/env python3
"""SECONDARY metrics table of the campaign (BRINK-compatible Hits@Hard, Hits@Any, HHR, Precision, Recall, F1, abstention), in the layout of the slides (KG x metric rows, one column per condition).
NO LLM. Outside the confirmatory family (it never feeds classify_contrasts.py). Definitions = nsrag.metrics.aggregate (unchanged): F1 = mean over questions of 2|pred AND gold| / (|pred| + |gold|); HHR = Hits@Hard / Hits@Any computed on the means (ratio of means); abstention = empty or UNKNOWN.
Usage: python3 -E report_metrics.py G6_OUT_DIR CAMPAIGN_OUT_DIR BUILD_DIR NSRAG_PKG OUT_DIR
Populations: common6 = questions that have all six arms (same questions in every column; main table); all = every question having the arm (n differs for PL/PS: placebo coverage, section 17); exposed = questions whose SA prompt differs from the N1 prompt (arms G1, N1, SA, SP only).
Gold sets and `hard` come from the m (masked) rows of prompt_index; a qid whose m rows disagree on hard or on the gold SET stops the script (exit 2)."""
import sys, os, json, csv, hashlib, collections
g6, camp, build, pkg, out = [os.path.expanduser(x) for x in sys.argv[1:6]]
sys.path.insert(0, pkg); from nsrag.metrics import aggregate
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
os.makedirs(out, exist_ok=True)
KGS = ("FrenchRoyalty", "YAGO3-10", "DB100K"); ARMS = ("G1", "N1", "PL", "PS", "SA", "SP")
A2 = "--a2" in sys.argv
if A2: ARMS = ARMS + ("G0", "O")      # Amendment A2 (descriptive); bridge arms G1v24/N1v24 are handled separately below
res = {}; inputs = {}; bad = False
for kg in KGS:
    pr = [json.loads(l) for l in open(f"{g6}/ic_prompts_{kg}.jsonl", encoding="utf-8") if l.strip()]
    if "--arms" in sys.argv: pr = [r for r in pr if r["arm"] in set(sys.argv[sys.argv.index("--arms") + 1].split(","))]      # R1: only the arms that were run
    resp = {}
    for l in open(f"{camp}/campaign_answers_{kg}.jsonl", encoding="utf-8"):
        if l.strip(): r = json.loads(l); resp[r["sha"]] = r["response"]
    hard, gold = {}, {}
    for l in open(f"{build}/prompt_index_{kg}.jsonl", encoding="utf-8"):
        r = json.loads(l)
        if str(r["cond"])[-1:] != "m": continue
        g = tuple(sorted(map(str, r.get("gold") or [])))
        if r["qid"] in hard and (hard[r["qid"]] != r["hard"] or gold[r["qid"]] != g): print(f"CONFLICT {kg} {r['qid']}"); bad = True
        hard.setdefault(r["qid"], r["hard"]); gold.setdefault(r["qid"], g)
    empty_gold = sum(1 for g in gold.values() if not g)
    miss = [r["sha"] for r in pr if r["vis"] == "m" and r["sha"] not in resp]
    if miss or empty_gold or {r["qid"] for r in pr} - set(hard): print(f"{kg}: missing answers {len(miss)}, qids without gold {empty_gold}, qids without hard {len({r['qid'] for r in pr} - set(hard))}"); bad = True
    if bad: continue
    cell = {(r["qid"], r["arm"]): r["sha"] for r in pr if r["vis"] == "m"}
    qids = sorted({q for q, _ in cell})
    pops = {"common6": [q for q in qids if all((q, a) in cell for a in ARMS)],
            "all": qids,
            "exposed": [q for q in qids if cell[q, "SA"] != cell[q, "N1"]]}
    res[kg] = {}
    for pn, qs in pops.items():
        res[kg][pn] = {}
        for a in ARMS:
            if pn == "exposed" and a in ("PL", "PS", "G0", "O"): continue
            rows = [(resp[cell[q, a]], gold[q], hard[q]) for q in qs if (q, a) in cell]
            res[kg][pn][a] = aggregate(rows)
    if A2:
        import numpy as np
        from nsrag.metrics import process_prediction, normalize_answer, example_metrics
        def vals(arm, q):
            pr_ = process_prediction(resp[cell[q, arm]]); gs = {normalize_answer(x) for x in gold[q] if normalize_answer(x)}
            return example_metrics(pr_, gs, hard[q]), (not (pr_ - {"unknown"}))
        def stat(V_, key):
            if key == "hhr":
                ha = np.mean([v["hits_any"] for v in V_]); return np.mean([v["hits_hard"] for v in V_]) / ha if ha > 0 else float("nan")
            return np.mean([v[key] for v in V_])
        CON = (("G0", "G1", "incompleteness cost M(G0)-M(G1)"), ("N1", "G1", "reconstruction gain M(N1)-M(G1)"), ("O", "N1", "oracle gap M(O)-M(N1)"), ("O", "G1", "M(O)-M(G1)"), ("G0", "N1", "M(G0)-M(N1)"),
               ("SA", "N1", "SHACL annotation M(SA)-M(N1)"), ("SA", "SP", "status assignment M(SA)-M(SP) [all qids; confirmatory estimand = stratum, see section 19]"))
        rng = np.random.default_rng(42); a2res = {}
        qs_c = [q for q in qids if all((q, a) in cell for a in ("G0", "G1", "N1", "O", "SA", "SP"))]
        for A_, B_, lab in CON:
            VA = [vals(A_, q)[0] for q in qs_c]; VB = [vals(B_, q)[0] for q in qs_c]; n_ = len(qs_c); a2res[f"{A_}-{B_}"] = {"label": lab, "n": n_}
            for key in ("hits_hard", "hhr", "f1"):
                pt = stat(VA, key) - stat(VB, key); bs = []
                for _ in range(2000):
                    ix = rng.integers(0, n_, n_); bs.append(stat([VA[i] for i in ix], key) - stat([VB[i] for i in ix], key))
                a2res[f"{A_}-{B_}"][key] = {"diff": round(float(pt), 4), "ci95": [round(float(np.nanpercentile(bs, 2.5)), 4), round(float(np.nanpercentile(bs, 97.5)), 4)]}
        a2res["status"] = "DESCRIPTIVE (Amendment A2): no verdict; paired bootstrap over qids, 2000 resamples, seed 42, population = qids having all of G0,G1,N1,O,SA,SP (masked)"
        if all((q, "G1v24") in cell for q in qids[:1]) or any((q, "G1v24") in cell for q in qids):
            qb = [q for q in qids if all((q, a) in cell for a in ("G1", "N1", "G1v24", "N1v24"))]; br = {"n": len(qb)}
            for arm in ("G1", "G1v24", "N1", "N1v24"): br[arm] = aggregate([(resp[cell[q, arm]], gold[q], hard[q]) for q in qb])
            a2res["bridge_v24_system_text"] = br
        res[kg]["a2_descriptive"] = a2res
    inputs[kg] = {"ic_prompts": sha(f"{g6}/ic_prompts_{kg}.jsonl"), "answers": sha(f"{camp}/campaign_answers_{kg}.jsonl"), "prompt_index": sha(f"{build}/prompt_index_{kg}.jsonl")}
if bad: print("STOPPED: nothing written"); sys.exit(2)
json.dump({"inputs_sha256": inputs, "metrics_module_sha256": sha(os.path.join(pkg, "nsrag", "metrics.py")), "script_sha256": sha(os.path.abspath(__file__)), "results": res}, open(f"{out}/METRICS_REPORT.json", "w"), indent=1)
M = (("hits_hard", "H"), ("hhr", "HHR"), ("f1", "F1"), ("abstention", "Abst."))
with open(f"{out}/METRICS_TABLE.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["population", "KG", "arm", "n", "hits_hard", "hits_any", "hhr", "precision", "recall", "f1", "abstention"])
    for kg in KGS:
        for pn, d in res[kg].items():
            if pn == "a2_descriptive": continue
            for a, m in d.items(): w.writerow([pn, kg, a, m["n"]] + [round(m[k], 4) if m[k] == m[k] else "" for k in ("hits_hard", "hits_any", "hhr", "precision", "recall", "f1", "abstention")])
fmt = lambda x: "—" if x != x else f"{x:.3f}".lstrip("0") if x < 1 else f"{x:.3f}"
md = []
for pn in ("common6", "all", "exposed"):
    arms = [a for a in ARMS if not (pn == "exposed" and a in ("PL", "PS", "G0", "O"))]
    md += [f"### Population: {pn}", "", "| KG / metric | " + " | ".join(arms) + " |", "|---|" + "---:|" * len(arms)]
    for kg in KGS:
        md.append(f"| {kg} n | " + " | ".join(str(res[kg][pn][a]["n"]) for a in arms) + " |")
        for k, lab in M: md.append(f"| {kg} {lab} | " + " | ".join(fmt(res[kg][pn][a][k]) for a in arms) + " |")
    md.append("")
open(f"{out}/METRICS_TABLE.md", "w").write("\n".join(md))
tex = ["% Secondary metrics, population common6 (same questions in every column). Reader: Qwen2.5-3B-Instruct, one run.", "\\begin{tabular}{@{}l" + "r" * len(ARMS) + "@{}}", "\\toprule", "KG / metric & " + " & ".join(ARMS) + " \\\\", "\\midrule"]
for kg in KGS:
    for k, lab in M[:3]: tex.append(f"{kg} {lab} & " + " & ".join(fmt(res[kg]['common6'][a][k]) for a in ARMS) + " \\\\")
tex += ["\\bottomrule", "\\end{tabular}"]
open(f"{out}/METRICS_TABLE.tex", "w").write("\n".join(tex) + "\n")
print("\n".join(md[:14]))
if A2:
    L = ["### Amendment A2 — descriptive contrasts (paired bootstrap 95%, no verdict)", ""]
    for kg in KGS:
        a = res[kg]["a2_descriptive"]; L += [f"**{kg}** (n={a['G0-G1']['n']} questions with all of G0,G1,N1,O,SA,SP)", "", "| Contrast | Hits@Hard | HHR | F1 |", "|---|---|---|---|"]
        for kk, v in a.items():
            if isinstance(v, dict) and "hits_hard" in v: L.append(f"| {v['label']} | " + " | ".join(f"{v[m]['diff']:+.3f} [{v[m]['ci95'][0]:+.3f}, {v[m]['ci95'][1]:+.3f}]" for m in ("hits_hard", "hhr", "f1")) + " |")
        if "bridge_v24_system_text" in a:
            b = a["bridge_v24_system_text"]; L += ["", f"Bridge (same questions, n={b['n']}): " + "; ".join(f"{x} H={b[x]['hits_hard']:.3f} abst={b[x]['abstention']:.3f}" for x in ("G1", "G1v24", "N1", "N1v24"))]
        L.append("")
    open(f"{out}/A2_CONTRASTS.md", "w").write("\n".join(L)); print("\n".join(L))
