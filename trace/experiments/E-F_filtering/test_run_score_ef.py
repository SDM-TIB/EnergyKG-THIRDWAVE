import os, sys, json, csv, hashlib, subprocess, tempfile
here = os.path.dirname(os.path.abspath(__file__)); PKG = os.environ.get("NSRAG_PKG", "/mnt/attach/outputs/nsrag_v22")
sys.path.insert(0, PKG); from nsrag.v24_analysis import norm, parse
sh = lambda p: hashlib.sha256(p.encode()).hexdigest()[:16]
SEP = " | CONSTRAINT_STATUS="
def render(q, ctx): return f"SYS\n\nQUESTION:\n{q}\n\nCONTEXT:\n" + ("\n".join(ctx) if ctx else "(none)")
def ann(l, s): h, r = l.split(" | ", 1); return h + SEP + s + " | " + r
D = "DECLARED | a | r | b"; I = ["INFERRED(conf=0.90) | a | r | x%d" % i for i in range(1, 5)]
with tempfile.TemporaryDirectory() as t:
    fr, ca, bd, efd, run = (os.path.join(t, x) for x in ("fr", "ca", "bd", "ef", "run")); [os.makedirs(x) for x in (fr, ca, bd)]
    rows, ans, pidx, scores = [], [], [], [["qid", "arm", "vis", "sha", "hit", "unknown", "empty", "truncated", "out_tokens", "n_answers"]]
    for n, q in enumerate(("K_EXT_1", "K_EXT_2")):
        n1 = render("Q%d?" % n, [D] + I); sa = render("Q%d?" % n, [D, ann(I[0], "COMPLIANT"), ann(I[1], "VIOLATES_SHAPE_AS_WRITTEN"), ann(I[2], "COMPLIANT"), ann(I[3], "COMPLIANT")])
        for arm, p in (("N1", n1), ("SA", sa)): rows.append({"qid": q, "arm": arm, "vis": "m", "sha": sh(p), "prompt": p})
        pidx.append({"qid": q, "cond": "N1m", "hard": "x1" if n == 0 else "zzz"})
        r = "x1,x2"; ans.append({"sha": sh(n1), "response": r, "in_tokens": 1, "out_tokens": 5}); ans.append({"sha": sh(sa), "response": r, "in_tokens": 1, "out_tokens": 5})
        scores.append([q, "N1", "m", sh(n1), int(norm("x1" if n == 0 else "zzz") in parse(r)), 0, 0, 0, 5, 2])
    open(f"{fr}/ic_prompts_K.jsonl", "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
    open(f"{ca}/campaign_answers_K.jsonl", "w").write("\n".join(json.dumps(r) for r in ans) + "\n")
    open(f"{bd}/prompt_index_K.jsonl", "w").write("\n".join(json.dumps(r) for r in pidx) + "\n")
    csv.writer(open(f"{t}/S.csv", "w", newline="")).writerows(scores)
    json.dump({"identity": {"x": 1}}, open(f"{ca}/CAMPAIGN_RUN_CONFIG.json", "w"))
    sys.path.insert(0, here); import build_ef_prompts as B
    B.EXPECTED_STRATUM["K"] = 2
    pr = subprocess.run([sys.executable, os.path.join(here, "build_ef_prompts.py"), "--frozen-dir", fr, "--kg", "FrenchRoyalty", "--out", efd, "--expect-stratum", "0"], capture_output=True, text=True)
    # le constructeur n'accepte que les graphes connus : on renomme K en FrenchRoyalty pour le test de bout en bout
    for d in (fr, ca, bd): 
        for f in os.listdir(d):
            if "_K." in f or f.endswith("_K.jsonl"): os.rename(os.path.join(d, f), os.path.join(d, f.replace("_K.", "_FrenchRoyalty.")))
    os.rename(f"{t}/S.csv", f"{t}/SCORES_FrenchRoyalty.csv")
    pr = subprocess.run([sys.executable, os.path.join(here, "build_ef_prompts.py"), "--frozen-dir", fr, "--kg", "FrenchRoyalty", "--out", efd + "/FrenchRoyalty", "--expect-stratum", "2"], capture_output=True, text=True); assert pr.returncode == 0, pr.stdout + pr.stderr
    protocol = os.path.join(t, "P.md"); open(protocol, "w").write("protocole"); psha = hashlib.sha256(b"protocole").hexdigest()
    base = [sys.executable, os.path.join(here, "run_ef.py"), "--ef-root", efd, "--campaign-dir", ca, "--out", run, "--nsrag-pkg", PKG, "--handle", "H", "--protocol", protocol, "--protocol-sha", psha, "--stub", "--kg", "FrenchRoyalty"]
    assert subprocess.run(base, capture_output=True, text=True).returncode != 0                       # sans --go : refus
    assert subprocess.run([x if x != psha else "0" * 64 for x in base] + ["--go"], capture_output=True, text=True).returncode != 0   # mauvais sha de protocole
    r = subprocess.run(base + ["--go"], capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr
    n_first = sum(1 for _ in open(f"{run}/ef_answers_FrenchRoyalty.jsonl")); assert n_first == 4, n_first        # 2 SF + 2 SFP distincts
    r = subprocess.run(base + ["--go"], capture_output=True, text=True); assert n_first == sum(1 for _ in open(f"{run}/ef_answers_FrenchRoyalty.jsonl"))  # reprise : rien de refait
    sc = [sys.executable, os.path.join(here, "score_ef.py"), "--kg", "FrenchRoyalty", "--frozen-dir", fr, "--ef-dir", efd + "/FrenchRoyalty", "--campaign-dir", ca, "--ef-answers", run, "--build", bd,
          "--scores", f"{t}/SCORES_FrenchRoyalty.csv", "--nsrag-pkg", PKG, "--backbone", "Qwen2.5-3B-Instruct", "--out", f"{t}/o"]
    r = subprocess.run(sc, capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr
    out = list(csv.DictReader(open(f"{t}/o/EF_SCORES_FrenchRoyalty.csv"))); assert len(out) == 6 and {x["arm"] for x in out} == {"N1", "SF", "SFP"}
    # N1 hit de SCORES falsifie : le scorer s'arrete
    rr = list(csv.reader(open(f"{t}/SCORES_FrenchRoyalty.csv"))); rr[1][4] = "0" if rr[1][4] == "1" else "1"; csv.writer(open(f"{t}/SCORES_FrenchRoyalty.csv", "w", newline="")).writerows(rr)
    assert subprocess.run(sc, capture_output=True, text=True).returncode == 2
    # matrice v1.1 : n_answers != 1 n'est plus bloquant
    rr[1][4] = "0" if rr[1][4] == "1" else "1"; rr[1][9] = "3"; csv.writer(open(f"{t}/SCORES_FrenchRoyalty.csv", "w", newline="")).writerows(rr)
    r = subprocess.run([sys.executable, os.path.join(here, "ef_reuse_matrix_v1_1.py"), "--kg", "FrenchRoyalty", "--frozen-dir", fr, "--ef-dir", efd + "/FrenchRoyalty", "--campaign-dir", ca, "--scores", f"{t}/SCORES_FrenchRoyalty.csv", "--out", f"{t}/m"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
print("OK")
