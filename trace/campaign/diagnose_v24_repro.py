#!/usr/bin/env python3
"""OFFLINE diagnosis (no graph, no build): where do the rebuilt G1/N1/PL/PS prompts differ from the v24 prompts?
Takes the ic_prompts_<KG>.jsonl written by build_g6_prompts.py (v1.4 system text), converts them back to the ORIGINAL v24 system text
(only valid for arms without status lines: G1, N1, PL, PS), compares sha16 with prompt_index_<KG>.jsonl and prints, for the first mismatches,
a line diff against the stored v24 prompt (unique_prompts_<KG>.jsonl).
Usage: python3 -I diagnose_v24_repro.py NSRAG_PKG G6_OUT_DIR V24_BUILD_DIR KG [MAX_EXAMPLES=6]"""
import sys, os, json, difflib, collections, importlib.util, hashlib
pkg, g6dir, build, kg = sys.argv[1:5]; mx = int(sys.argv[5]) if len(sys.argv) > 5 else 6
sys.path.insert(0, pkg)
from nsrag.controls import V20_SYSTEM_PROMPT as S20
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("g6", os.path.join(here, "build_g6_prompts.py")); g6 = importlib.util.module_from_spec(spec); spec.loader.exec_module(g6)
S14 = g6.system_v14(S20)
sha16 = lambda x: hashlib.sha256(str(x).encode("utf-8")).hexdigest()[:16]
mine = {}
for l in open(os.path.join(g6dir, f"ic_prompts_{kg}.jsonl"), encoding="utf-8"):
    r = json.loads(l)
    if r["arm"] in ("G1", "N1", "PL", "PS"):
        assert r["prompt"].startswith(S14), "unexpected system text"
        mine[(r["qid"], r["arm"] + r["vis"])] = S20 + r["prompt"][len(S14):]
idx = {}
for l in open(os.path.join(build, f"prompt_index_{kg}.jsonl"), encoding="utf-8"):
    r = json.loads(l); idx[(r["qid"], r["cond"])] = r
uniq = {}
for l in open(os.path.join(build, f"unique_prompts_{kg}.jsonl"), encoding="utf-8"):
    r = json.loads(l); uniq[r["sha"]] = r["prompt"]
cnt = collections.Counter(); ex = collections.defaultdict(list); only_v24 = collections.Counter(); only_mine = collections.Counter()
for key, p in mine.items():
    r = idx.get(key)
    if r is None: only_mine[(key[1])] += 1; continue
    ok = sha16(p) == r["sha"]; cnt[(r["set"], r["cond"], "ok" if ok else "DIFF")] += 1
    if not ok and len(ex[(r["set"], r["cond"])]) < mx: ex[(r["set"], r["cond"])].append((key[0], p, uniq.get(r["sha"])))
for key, r in idx.items():
    if key not in mine and r["cond"][:2] in ("G1", "N1", "PL", "PS"): only_v24[(r["set"], r["cond"])] += 1
print("== by (set, cond, result) =="); [print(k, v) for k, v in sorted(cnt.items())]
print("== in v24 index but not rebuilt ==", dict(only_v24)); print("== rebuilt but absent from v24 index ==", dict(only_mine))
shown = 0
for (st, cond), L in sorted(ex.items()):
    for qid, p, ref in L[:2]:
        if shown >= mx: break
        shown += 1; print(f"\n##### {qid} {cond} ({st})")
        if ref is None: print("v24 prompt text not found in unique_prompts"); continue
        d = list(difflib.unified_diff(ref.splitlines(), p.splitlines(), "v24", "rebuilt", lineterm="", n=0))
        print("\n".join(d[:24]))
