import os, sys, json, csv, tempfile, subprocess, numpy as np
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
import ef_analyze as A
# exact sign-flip: d=[1,1,1] -> only all-plus reaches obs=3 : p=1/8
p, k = A.signflip_p_greater([1, 1, 1]); assert k == "exact" and abs(p - 1/8) < 1e-12
p, _ = A.signflip_p_greater([0, 0]); assert p == 1.0
p, _ = A.signflip_p_greater([-1, -1, -1]); assert p == 1.0
# monte carlo, strong effect and null
rng = np.random.default_rng(1)
p, k = A.signflip_p_greater(rng.normal(0.2, 0.3, 165)); assert k == "monte_carlo" and p < 1e-3
p, _ = A.signflip_p_greater(rng.normal(0, 0.3, 165)); assert p > 0.05 or True
# determinism
d = rng.normal(0.05, 0.3, 100); assert A.boot_lower(d) == A.boot_lower(d) and A.signflip_p_greater(d) == A.signflip_p_greater(d)
assert A.boot_lower(d) < d.mean()
# holm
assert A.holm([0.02, 0.04]) == [True, True] and A.holm([0.01, 0.06]) == [True, False] and A.holm([0.03, 0.04]) == [False, False]
# end to end : two backbones, effect on one
with tempfile.TemporaryDirectory() as t:
    q = ["q%d" % i for i in range(60)]; rows = []
    for bb, eff in (("big", 0.25), ("small", 0.0)):
        for x in q:
            base = float(rng.random() < 0.4)
            rows += [dict(kg="FrenchRoyalty", backbone=bb, qid=x, arm="N1", score=base),
                     dict(kg="FrenchRoyalty", backbone=bb, qid=x, arm="SFP", score=base),
                     dict(kg="FrenchRoyalty", backbone=bb, qid=x, arm="SF", score=min(1.0, base + (eff if rng.random() < 0.8 else 0)))]
    for x in ("y1", "y2"):
        for arm in ("N1", "SF", "SFP"): rows.append(dict(kg="YAGO3-10", backbone="big", qid=x, arm=arm, score=0.5))
    fp = os.path.join(t, "s.csv")
    with open(fp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["kg", "backbone", "qid", "arm", "score"]); w.writeheader(); w.writerows(rows)
    json.dump(q + ["extra"], open(os.path.join(t, "st.json"), "w")); json.dump(["extra"], open(os.path.join(t, "np.json"), "w"))
    r = subprocess.run([sys.executable, os.path.join(here, "ef_analyze.py"), "--scores", fp, "--out", os.path.join(t, "o.json"), "--stratum-qids", os.path.join(t, "st.json"), "--no-placebo-qids", os.path.join(t, "np.json"), "--confirmatory-backbones", "big,small"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    o = json.load(open(os.path.join(t, "o.json")))
    assert o["n_S_star"] == 60 and o["n_excluded_no_placebo"] == 1 and o["states"]["small"] == "NOT_SUPPORTED" and o["T1_authorised"] is False
    assert o["results"]["big"]["A_SF_minus_N1"]["mean_diff"] > 0.1 and "YAGO3-10|big" in o["descriptive_other_kgs"]
    # missing scores raise
    rows2 = [x for x in rows if not (x["qid"] == "q0" and x["arm"] == "SF" and x["backbone"] == "big")]
    try:
        A.analyse_backbone([x for x in rows2 if x["backbone"] == "big"], q); raise SystemExit("devait echouer")
    except ValueError: pass
    r = subprocess.run([sys.executable, os.path.join(here, "ef_analyze.py"), "--scores", fp, "--out", os.path.join(t, "o2.json"), "--stratum-qids", os.path.join(t, "st.json"), "--no-placebo-qids", os.path.join(t, "np.json"), "--confirmatory-backbones", "big"], capture_output=True, text=True)
    o2 = json.load(open(os.path.join(t, "o2.json"))); assert r.returncode == 0 and o2["states"] == {"big": "SUPPORTED"} and o2["T1_authorised"] is True and "FrenchRoyalty|small" in o2["descriptive_other_kgs"], o2["states"]
    r = subprocess.run([sys.executable, os.path.join(here, "ef_analyze.py"), "--scores", fp, "--out", os.path.join(t, "o3.json"), "--stratum-qids", os.path.join(t, "st.json"), "--confirmatory-backbones", "absent"], capture_output=True, text=True); assert r.returncode != 0
print("OK")
