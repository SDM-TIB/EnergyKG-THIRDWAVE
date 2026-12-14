import os, sys, json, hashlib, tempfile, subprocess
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
import build_ef_prompts as B
SYS = "SYSTEM TEXT"
def prompt(q, lines): return f"{SYS}\n\nQUESTION:\n{q}\n\nCONTEXT:\n" + ("\n".join(lines) if lines else "(none)")
D1, D2 = "DECLARED | e1 | r | e2", "DECLARED | e1 | r | e3"
I1, I2, I3, I4 = ("INFERRED(conf=0.90) | e1 | s | x%d" % i for i in (1, 2, 3, 4))
n1 = prompt("Q?", [D1, D2, I1, I2, I3, I4])
def lab(l, s):
    h, r = l.split(' | ', 1); return h + B.SEP + s + ' | ' + r
sa = prompt("Q?", [D1, D2, lab(I1, "COMPLIANT"), lab(I2, B.FLAG), lab(I3, "COMPLIANT"), lab(I4, B.FLAG)])
res, errs = B.build_question("q1", n1, sa, "FR")
assert not errs and res["in_stratum"] and res["sf_removed"] == [3, 5] and res["k_flagged"] == 2
assert res["SF"] == prompt("Q?", [D1, D2, I1, I3])
assert res["SFP"] is None or True
# 2 flagged, only 2 unflagged: placebo removes exactly I1 and I3 (the two unflagged)
assert res["SFP"] == prompt("Q?", [D1, D2, I2, I4]) and res["sfp_removed"] == [2, 4]
assert B.check_arm(n1, res["SF"], res["sf_removed"], [3, 5], [2, 4], "SF") == [] and B.check_arm(n1, res["SFP"], res["sfp_removed"], [3, 5], [2, 4], "SFP") == []
# check_arm detects a wrong removal
assert B.check_arm(n1, res["SF"], [2, 3], [3, 5], [2, 4], "SF")
# no flagged line: not in stratum
sa0 = prompt("Q?", [D1, D2, lab(I1, "COMPLIANT"), lab(I2, "COMPLIANT"), lab(I3, "COMPLIANT"), lab(I4, "COMPLIANT")])
r0, e0 = B.build_question("q2", n1, sa0, "FR"); assert not e0 and not r0["in_stratum"]
# placebo not constructible: 3 flagged, 1 unflagged
sa3 = prompt("Q?", [D1, D2, lab(I1, "COMPLIANT"), lab(I2, B.FLAG), lab(I3, B.FLAG), lab(I4, B.FLAG)])
r3, e3 = B.build_question("q3", n1, sa3, "FR"); assert not e3 and r3["SFP"] is None and r3["SF"] == prompt("Q?", [D1, D2, I1])
# all candidates flagged and no declared line: SF context is "(none)"
n1b = prompt("Q?", [I1]); sab = prompt("Q?", [lab(I1, B.FLAG)])
rb, eb = B.build_question("q4", n1b, sab, "FR"); assert rb["SF"] == prompt("Q?", [])  and rb["SFP"] is None
# misaligned SA is reported
bad, eb2 = B.build_question("q5", n1, prompt("Q?", [D1, lab(I1, B.FLAG)]), "FR"); assert bad is None and eb2
# determinism of the placebo: same seed, same result; different qid, may differ
unfl = prompt("Q?", [D1, "INFERRED(conf=0.80) | a | r | b0"] + ["INFERRED(conf=0.80) | a | r | b%d" % i for i in range(1, 6)])
sau = prompt("Q?", [D1, lab("INFERRED(conf=0.80) | a | r | b0", B.FLAG)] + [lab("INFERRED(conf=0.80) | a | r | b%d" % i, "COMPLIANT") for i in range(1, 6)])
x1 = B.build_question("qq", unfl, sau, "FR")[0]; x2 = B.build_question("qq", unfl, sau, "FR")[0]
assert x1["SFP"] == x2["SFP"] and len(x1["sfp_removed"]) == 1 and x1["sfp_removed"][0] in range(2, 7)
# end to end on a synthetic frozen file
with tempfile.TemporaryDirectory() as d:
    rows = []
    for qid, a_, b_ in (("FR_1", n1, sa), ("FR_2", n1, sa0), ("FR_3", n1, sa3)):
        for arm, p in (("N1", a_), ("SA", b_), ("G1", prompt("Q?", [D1, D2]))):
            rows.append({"qid": qid, "arm": arm, "vis": "m", "sha": B.sha16(p), "prompt": p})
    with open(os.path.join(d, "ic_prompts_FrenchRoyalty.jsonl"), "w") as f:
        for r in rows: f.write(json.dumps(r) + "\n")
    out = os.path.join(d, "out")
    pr = subprocess.run([sys.executable, os.path.join(here, "build_ef_prompts.py"), "--frozen-dir", d, "--kg", "FrenchRoyalty", "--out", out, "--expect-stratum", "2"], capture_output=True, text=True)
    assert pr.returncode == 0, pr.stdout + pr.stderr
    S = json.load(open(os.path.join(out, "EF_PROMPT_AUDIT_FrenchRoyalty.json")))
    assert S["stratum_questions"] == 2 and S["SF_prompts"] == 2 and S["SFP_prompts"] == 1 and S["questions_without_placebo"] == ["FR_3"] and S["construction_errors"] == 0, S
    pr2 = subprocess.run([sys.executable, os.path.join(here, "build_ef_prompts.py"), "--frozen-dir", d, "--kg", "FrenchRoyalty", "--out", out, "--expect-stratum", "165"], capture_output=True, text=True)
    assert pr2.returncode == 2
# format reel : annotate() puis render() de build_g6_prompts
def real_render(sys_text, q, ctx):
    return f"{sys_text}\n\nQUESTION:\n{q}\n\nCONTEXT:\n" + "\n".join(f"{l} | {f[0]} | {f[1]} | {f[2]}" for f, l in ctx)
SEPR = " | CONSTRAINT_STATUS="
ctxn = [(("a", "r", "b"), "DECLARED"), (("c", "r", "d"), "INFERRED(conf=0.90)"), (("e", "r", "f"), "INFERRED(conf=0.70)")]
ctxa = [(f, l + SEPR + ("VIOLATES_SHAPE_AS_WRITTEN" if f[0] == "e" else "COMPLIANT") if l.startswith("INFERRED") else l) for f, l in ctxn]
SYSX = "Use the CONTEXT: block.\n\nRules"
pn, pa = real_render(SYSX, "Q?", ctxn), real_render(SYSX, "Q?", ctxa)
rr, ee = B.build_question("qr", pn, pa, "FR")
assert not ee and rr["in_stratum"] and rr["sf_removed"] == [2] and rr["SF"] == real_render(SYSX, "Q?", ctxn[:2]), (ee, rr)
assert rr["SFP"] == real_render(SYSX, "Q?", [ctxn[0], ctxn[2]]) and "CONSTRAINT_STATUS" not in rr["SF"]
print("OK")
