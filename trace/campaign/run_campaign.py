#!/usr/bin/env python3
"""CoNSRAG-IC v1.5 CAMPAIGN runner (LLM calls). Answers every unique prompt of ic_prompts_<KG>.jsonl once, batch 1, greedy, append-only and resumable.
Usage: python3 run_campaign.py G6_OUT_DIR OUT_DIR NSRAG_PKG HANDLE --note CAMPAIGN_NOTE.md --freeze ARC_DIR --pilot-out PILOT_OUT_DIR [--max-new-tokens 128] [--with-v] [--repeat-audit 50] [--arms G1,N1,...] [--max-seconds S] [--kg KG] [--stub]
Refuses unless: (1) the note exists and states the effective configuration; (2) every ic_prompts file equals its entry in ARC_DIR/SHA256SUMS; (3) the pilot report says technical_acceptance=true and its recorded configuration equals the one now loaded
(same model, backend kind, library versions, batch size 1, max_new_tokens); (4) a resume uses the identical configuration. No effect is computed here."""
import json, sys, os, time, hashlib, re, platform
a = sys.argv[1:]; flag = lambda f: f in a; opt = lambda f, d=None: a[a.index(f) + 1] if f in a else d
g6, out, pkg, handle = [os.path.expanduser(x) for x in a[:4]]
note, arc, pout = [os.path.expanduser(opt(f)) if opt(f) else None for f in ("--note", "--freeze", "--pilot-out")]
stub = flag("--stub"); withv = flag("--with-v"); maxsec = float(opt("--max-seconds", 0) or 0); only = opt("--kg")
KGS = [k for k in ("FrenchRoyalty", "YAGO3-10", "DB100K") if not only or k == only]
NOTE = ""
if not stub:
    assert note and os.path.exists(note), "REFUSED: campaign configuration note required (--note)"
    NOTE = open(note, encoding="utf-8").read()
    empty = [l for l in NOTE.splitlines() if re.match(r"^\|[^|]+\|\s*\|?\s*$", l) and "---" not in l and "Item" not in l]
    assert "______" not in NOTE and not empty, f"REFUSED: note not completed ({empty[:2]})"
    assert "CAMPAIGN" in NOTE.splitlines()[0], "REFUSED: this is not a campaign note (generate it with prepare_note.py --campaign)"
    assert arc and pout, "REFUSED: --freeze and --pilot-out are required"
    sums = {l.split(None, 1)[1].strip().lstrip("./"): l.split()[0] for l in open(f"{arc}/SHA256SUMS") if l.strip()}
    for kg in KGS:
        key = f"{os.path.basename(os.path.normpath(g6))}/ic_prompts_{kg}.jsonl"; h = hashlib.sha256(open(f"{g6}/ic_prompts_{kg}.jsonl", "rb").read()).hexdigest()
        assert sums.get(key) == h, f"REFUSED: ic_prompts_{kg}.jsonl differs from the frozen archive"
    pr = json.load(open(f"{pout}/PILOT_REPORT.json")); assert pr.get("technical_acceptance") is True, "REFUSED: pilot not accepted"
    assert hashlib.sha256(open(f"{pout}/PILOT_REPORT.json", "rb").read()).hexdigest() in NOTE, "REFUSED: the note does not cite the sha256 of PILOT_REPORT.json"
sys.path.insert(0, pkg)
from nsrag import llm_local as L
MNT = int(opt("--max-new-tokens", L.MAX_NEW_TOKENS)); os.makedirs(out, exist_ok=True)
model = L.StubModel() if stub else L.HFModel(handle)
cfg = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "handle": handle, "backend_kind": getattr(model, "kind", "stub"), "max_new_tokens": MNT, "batch_size": 1, "decoding": "greedy (do_sample=False)", "vis": "m+v" if withv else "m"}
try:
    import torch, transformers; cfg.update(torch=torch.__version__, transformers=transformers.__version__)
    import bitsandbytes; cfg["bitsandbytes"] = bitsandbytes.__version__
except Exception: pass
ID = {k: cfg.get(k) for k in ("handle", "backend_kind", "max_new_tokens", "batch_size", "decoding", "torch", "transformers", "bitsandbytes", "vis")}
ID["nsrag_quant_env"] = os.environ.get("NSRAG_QUANT", "4bit")
if not stub:
    old = json.load(open(f"{pout}/PILOT_RUN_CONFIG.json"))["identity"]
    diff = {k: (old.get(k), ID.get(k)) for k in ("handle", "backend_kind", "max_new_tokens", "torch", "transformers", "bitsandbytes", "nsrag_quant_env") if old.get(k) != ID.get(k)}
    assert not diff and old.get("batch_size") == 1, f"REFUSED: the campaign configuration differs from the accepted pilot: {diff}"
    miss = [n for n, v in [("handle", handle), ("backend kind", cfg["backend_kind"]), ("transformers", cfg.get("transformers")), ("max_new_tokens", f"max_new_tokens={MNT}"), ("temperature=0", "temperature=0"), ("batch=1", "batch=1")] if v and v not in NOTE]
    assert not miss, f"REFUSED: the note does not state the effective configuration: {miss}"
cfg["identity"] = ID; cp = f"{out}/CAMPAIGN_RUN_CONFIG.json"
if os.path.exists(cp): assert json.load(open(cp))["identity"] == ID, "REFUSED: resume with a different configuration; use a NEW output directory"
json.dump(cfg, open(cp, "w"), indent=1, ensure_ascii=False)
pri = lambda qid: 0 if "_TEST_" in qid else (1 if "_EXT_" in qid else 2)
t_start = time.time(); stopped = False
for kg in KGS:
    rows = [json.loads(l) for l in open(f"{g6}/ic_prompts_{kg}.jsonl", encoding="utf-8")]
    for r in rows: assert hashlib.sha256(r["prompt"].encode()).hexdigest()[:16] == r["sha"], "prompt altered"
    ARMS = set(opt("--arms").split(",")) if opt("--arms") else None      # R1: restrict to the 8 arms (excludes the Qwen-only bridge arms); the frozen file is unchanged
    rows = [r for r in rows if (withv or r["vis"] == "m") and (ARMS is None or r["arm"] in ARMS)]; rows.sort(key=lambda r: (pri(r["qid"]), r["qid"]))     # every arm of a question consecutive: a time budget leaves PAIRED data
    order, seen, uniq = [], set(), {}
    for r in rows:
        if r["sha"] not in seen: seen.add(r["sha"]); order.append(r["sha"]); uniq[r["sha"]] = r["prompt"]
    op = f"{out}/campaign_answers_{kg}.jsonl"; done = L.done_digests(op); todo = [h for h in order if h not in done]
    print(f"{kg}: {len(order)} unique prompts, {len(done)} done, {len(todo)} to do", flush=True); t0 = time.time(); n = 0
    with open(op, "a", encoding="utf-8") as f:
        for h in todo:
            if maxsec and time.time() - t_start > maxsec: stopped = True; print("TIME BUDGET reached: stopping cleanly (resume with the same command)"); break
            txt, nin, nout = model.generate([uniq[h]], max_new_tokens=MNT)[0]
            f.write(json.dumps({"sha": h, "response": txt, "in_tokens": nin, "out_tokens": nout}, ensure_ascii=False) + "\n"); f.flush(); n += 1
            if n % 200 == 0: el = time.time() - t0; print(f"  {kg} {n}/{len(todo)} {n/el:.2f} prompts/s ETA {((len(todo)-n)/(n/el))/3600:.2f} h", flush=True)
    if stopped: break
    # repeatability audit at the end of the KG (not a gate): a deterministic sample of already answered prompts is answered AGAIN, with the same configuration
    N = int(opt("--repeat-audit", 50)); ap = f"{out}/repeat_audit_{kg}.jsonl"
    if N and not os.path.exists(ap):
        first = {json.loads(l)["sha"]: json.loads(l)["response"] for l in open(op, encoding="utf-8")}
        pick = sorted(first, key=lambda h: hashlib.sha256(("repeat|" + h).encode()).hexdigest())[:N]
        with open(ap, "w", encoding="utf-8") as f:
            for h in pick: r2 = model.generate([uniq[h]], max_new_tokens=MNT)[0][0]; f.write(json.dumps({"sha": h, "first": first[h], "second": r2, "same": r2 == first[h]}, ensure_ascii=False) + "\n")
    if os.path.exists(ap):
        rr = [json.loads(l) for l in open(ap, encoding="utf-8")]; print(f"  {kg} repeat audit: {sum(x['same'] for x in rr)}/{len(rr)} identical", flush=True)
print("DONE" if not stopped else "PARTIAL")
