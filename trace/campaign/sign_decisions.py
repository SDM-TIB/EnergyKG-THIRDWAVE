#!/usr/bin/env python3
"""HUMAN signature of decisions. Usage: python3 sign_decisions.py DECISIONS_JSON WHO
1. asks you to ENTER the analysis parameters (nothing is pre-filled except the metric suggestion you may accept);
2. prints every decision that will be signed;
3. signs ONLY if you type exactly SIGN. A backup is written first. Sections already signed are left untouched."""
import json, sys, os, shutil, datetime
p, who = os.path.expanduser(sys.argv[1]), sys.argv[2]
shutil.copy(p, p + ".before_signature." + datetime.datetime.now().strftime("%H%M%S"))
D = json.load(open(p, encoding="utf-8")); ap = D["analysis_parameters"]
keep = False
if not ap.get("decided_by") and all(ap.get(k) not in (None, "") for k in ("metric","equivalence_margin_hits_at_hard","practical_interpretation","justification")):
    print("saved parameters found: delta =", ap["equivalence_margin_hits_at_hard"]); keep = input("keep them? [Y/n] ").strip().lower() != "n"
if not ap.get("decided_by") and not keep:
    print("== analysis_parameters (you decide; the 0.03 in the file is only a candidate) ==")
    m = input("metric [Enter = Hits@Hard, paired difference per question]: ").strip() or "Hits@Hard, paired difference per question (arm A minus arm B)"
    while True:
        try: d = float(input("equivalence margin delta (absolute Hits@Hard difference, 0<delta<0.5): ")); 
        except ValueError: continue
        if 0 < d < 0.5: break
    pi = ""
    while len(pi.strip()) < 30: pi = input("practical interpretation (>=30 chars): ")
    j = ""
    while len(j.strip()) < 80: j = input("justification of delta, written before seeing confirmatory results (>=80 chars): ")
    ap.update(metric=m, equivalence_margin_hits_at_hard=d, practical_interpretation=pi.strip(), justification=j.strip())
def sections():
    for k, v in D.items():
        if k.startswith("_"): continue
        for e in (v if isinstance(v, list) else [v]):
            if isinstance(e, dict) and "decided_by" in e and not e.get("decided_by"): yield k, e
todo = list(sections())
print("\n== WILL BE SIGNED by", who, "==")
for k, e in todo: print(f"\n[{k}]\n" + json.dumps({a: b for a, b in e.items() if a not in ("decided_by", "date")}, ensure_ascii=False, indent=1))
if input("\nType exactly SIGN to sign all of the above (anything else = nothing signed, parameters kept unsigned): ").strip() != "SIGN":
    json.dump(D, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1); print("not signed (parameters saved)"); sys.exit(0)
for k, e in todo: e["decided_by"], e["date"] = who, datetime.date.today().isoformat()
json.dump(D, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1); print(f"signed {len(todo)} sections")
