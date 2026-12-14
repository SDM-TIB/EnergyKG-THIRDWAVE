#!/usr/bin/env python3
"""NO LLM CALL. Reads a finished pilot and prints what failed: truncated answers (by arm, with text) and, if pilot_check_<KG>.jsonl exists, the divergent answers.
Usage: python3 diagnose_pilot.py PILOT_DIR PILOT_OUT_DIR [MAX_NEW_TOKENS=48]"""
import json, sys, os, collections
pd_, po = os.path.expanduser(sys.argv[1]), os.path.expanduser(sys.argv[2]); mnt = int(sys.argv[3]) if len(sys.argv) > 3 else 48
for kg in ("FrenchRoyalty", "YAGO3-10", "DB100K"):
    arms = collections.defaultdict(set); q = {}
    for l in open(f"{pd_}/pilot_prompts_{kg}.jsonl", encoding="utf-8"):
        r = json.loads(l); arms[r["sha"]].add(r["arm"]); q[r["sha"]] = r["prompt"].split("QUESTION:\n", 1)[-1].split("\n")[0]
    ans = {json.loads(l)["sha"]: json.loads(l) for l in open(f"{po}/pilot_answers_{kg}.jsonl", encoding="utf-8")}
    tr = [h for h, d in ans.items() if d["out_tokens"] >= mnt]
    print(f"\n===== {kg}: {len(tr)}/{len(ans)} truncated at {mnt} tokens; by arm: {dict(collections.Counter(a for h in tr for a in arms[h]))}")
    ntok = sorted(d["out_tokens"] for d in ans.values()); print("   out_tokens: median", ntok[len(ntok)//2], "p90", ntok[int(len(ntok)*0.9)], "max", ntok[-1])
    for h in tr[:8]:
        t = ans[h]["response"] if "response" in ans[h] else ans[h]["batched"]; items = [x.strip() for x in t.split(",")]
        print(f"   - {sorted(arms[h])} | {q[h][:70]} | {len(items)} items, distinct {len(set(items))}: {t[:160]!r}")
    cp = f"{po}/pilot_check_{kg}.jsonl"
    if os.path.exists(cp):
        div = [json.loads(l) for l in open(cp, encoding="utf-8") if not json.loads(l)["same"]]
        print(f"   divergent answers: {len(div)}")
        for d in div[:6]: print("   *", sorted(arms[d["sha"]]), "|", d["first_pass"][:90].replace("\n", " "), "|| vs ||", d["second_pass_batch1"][:90].replace("\n", " "))
