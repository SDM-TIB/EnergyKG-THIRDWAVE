# NSRAG_PKG=<nsrag_v22> python3 -I test_eu_lite.py
import os, sys, json, csv, hashlib, subprocess, tempfile
here = os.path.dirname(os.path.abspath(__file__)); PKG = os.environ["NSRAG_PKG"]
sh = lambda p: hashlib.sha256(p.encode()).hexdigest()[:16]
render = lambda q, c: f"SYS\n\nQUESTION:\n{q}\n\nCONTEXT:\n" + ("\n".join(c) if c else "(none)")
with tempfile.TemporaryDirectory() as t:
    fr, bd = f"{t}/fr", f"{t}/bd"; os.makedirs(fr); os.makedirs(bd); sd = {r: f"{t}/{r}" for r in ("A", "B")}; [os.makedirs(v) for v in sd.values()]
    for kg in ("FrenchRoyalty", "YAGO3-10", "DB100K"):
        Q = {"q1": ("ANS", ["DECLARED | s | r | x"], ["DECLARED | s | r | x", "INFERRED(conf=0.5) | s | child | ANS"]),   # reintroduite
             "q2": ("ANS", ["DECLARED | s | r | ANS"], ["DECLARED | s | r | ANS", "INFERRED(conf=0.5) | s | child | ANS"]),  # deja dans G1
             "q3": ("ANS", ["DECLARED | s | r | x"], ["DECLARED | s | r | x"])}                                           # non montree
        ic, pidx, rows = [], [], {r: [["qid", "arm", "vis", "sha", "hit"]] for r in sd}
        for q, (h, g1, n1) in Q.items():
            for arm, c in (("G1", g1), ("N1", n1), ("SA", n1), ("SP", n1)):
                p = render(q, c); ic.append({"qid": q, "arm": arm, "vis": "m", "sha": sh(p), "prompt": p})
                for r in sd: rows[r].append([q, arm, "m", sh(p), "1" if (arm != "G1" and q == "q1" and r == "A") else "0"])
            pidx.append({"qid": q, "cond": "G1m", "hard": h})
        open(f"{fr}/ic_prompts_{kg}.jsonl", "w").write("".join(json.dumps(x) + "\n" for x in ic)); open(f"{bd}/prompt_index_{kg}.jsonl", "w").write("".join(json.dumps(x) + "\n" for x in pidx))
        rows["B"] = [x for x in rows["B"] if not (x[0] == "q1" and x[1] == "N1") and not (x[0] == "q3" and x[1] == "G1")]   # scores manquants chez B
        for r in sd: csv.writer(open(f"{sd[r]}/SCORES_{kg}.csv", "w", newline="")).writerows(rows[r])
    r = subprocess.run([sys.executable, "-I", f"{here}/eu_lite.py", "--frozen-dir", fr, "--build", bd, "--nsrag-pkg", PKG, "--out", f"{t}/o", "--reader", f"A={sd['A']}", "--reader", f"B={sd['B']}"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    d = json.load(open(f"{t}/o/EU_LITE_RESULTS.json"))["par_kg"]["FrenchRoyalty"]
    assert d["R"] == 1 and d["R_egal_A3"] is False and d["montree_N1"] == 2 and d["reponse_dans_G1"] == 1, d
    A, Bb = d["lecteurs"]["A"], d["lecteurs"]["B"]
    assert A["R_G1xN1"]["G1_0_N1_1"] == 1 and A["sha_score_different_du_prompt"] == 0 and A["R_hits_par_bras"]["N1"] == {"hits": 1, "n": 1, "manquants": 0, "Hits@Hard": 1.0}
    assert Bb["R_G1xN1"]["manquants"] == 1 and Bb["R_hits_par_bras"]["N1"] == {"hits": 0, "n": 0, "manquants": 1, "Hits@Hard": None}, Bb
    assert A["complement_paires_valides"] == 2 and Bb["complement_paires_valides"] == 1 and Bb["complement_n"] == 2 and Bb["complement_hits_N1_moins_G1"] == 0.0, Bb
print("OK")
