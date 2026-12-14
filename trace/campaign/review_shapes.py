#!/usr/bin/env python3
"""Interactive HUMAN review of shapes. Usage: python3 review_shapes.py SHEETS_DIR REVIEWS_JSON WHO
SHEETS_DIR contains <KG>/shape_review_sheet.json (e.g. ~/consrag_v12/G3G5_OUT_v76).
Each shape is shown (SPARQL, relations, coverage, false-flag rate, draft reading). You type:
  y = I read it and agree with the draft reading (or my verdict below), n = skip (stays unreviewed), q = save and quit.
After y you type a short verdict; an empty verdict is refused. Nothing is marked reviewed without your explicit 'y'."""
import json, sys, os, datetime
sheets, rev, who = os.path.expanduser(sys.argv[1]), os.path.expanduser(sys.argv[2]), sys.argv[3]
R = json.load(open(rev, encoding="utf-8")); day = datetime.date.today().isoformat()
for kg, shapes in R.items():
    if kg.startswith("_"): continue
    S = {s["name"]: s for s in json.load(open(f"{sheets}/{kg}/shape_review_sheet.json", encoding="utf-8"))["shapes"]}
    for name, e in shapes.items():
        if e.get("reviewed"): continue
        s = S.get(name, {})
        print("\n" + "=" * 78 + f"\n{kg} / {name}  (type {e.get('shape_type')})")
        print("SPARQL:", " ".join((s.get("sparql") or "?").split()))
        print("relations:", s.get("relations"), "| candidates covered/flagged:", s.get("candidates_covered"), s.get("candidates_flagged"),
              "| true heads covered/flagged:", s.get("true_hidden_heads_covered"), s.get("true_hidden_heads_flagged"), "| false-flag rate:", s.get("false_flag_rate_on_true_hidden_heads"))
        print("DRAFT READING (Claude, not verified):", e.get("draft_reading"))
        a = input("Reviewed and agree? [y/n/q] ").strip().lower()
        if a == "q": json.dump(R, open(rev, "w", encoding="utf-8"), ensure_ascii=False, indent=1); sys.exit(0)
        if a != "y": continue
        v = ""
        while len(v.strip()) < 15: v = input("Your verdict (>=15 chars; what a flag means, limits): ")
        e.update(reviewed=True, by=who, date=day, verdict=v.strip(), notes=input("Notes (optional): ").strip() or None)
        json.dump(R, open(rev, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(R, open(rev, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
n = sum(1 for k, v in R.items() if not k.startswith("_") for e in v.values() if not e.get("reviewed"))
print("\nunreviewed shapes left:", n)
