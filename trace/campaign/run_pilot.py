#!/usr/bin/env python3
"""Technical pilot (protocol v1.5 par.16.3). Estimates NO effect. Reuses the v24 local backend (nsrag.llm_local.HFModel: 4-bit NF4, greedy, max_new_tokens=48, chat template, user turn only).
Usage: python3 run_pilot.py PILOT_DIR OUT_DIR NSRAG_PKG_DIR HANDLE --note CONFIG_NOTE.md [--batch 8] [--max-new-tokens 48] [--summary-sha256 HEX] [--stub]
PILOT_DIR holds pilot_prompts_<KG>.jsonl (make_pilot_set.py). The prompt string sent is the 'prompt' field VERBATIM (sha re-checked). Without --stub a configuration note is required (no blank '______', no empty table value).
Outputs in OUT_DIR: pilot_answers_<KG>.jsonl (resumable), PILOT_RUN_CONFIG.json (environment, rendered chat template of the first prompt), PILOT_REPORT.json (technical acceptance only)."""
import json, sys, os, time, hashlib, collections, re, platform
a = sys.argv[1:]; flag = lambda f: f in a
pilot, out, pkg, handle = [os.path.expanduser(x) for x in a[:4]]
batch = int(a[a.index("--batch") + 1]) if flag("--batch") else 8
MNT = None
note = os.path.expanduser(a[a.index("--note") + 1]) if flag("--note") else None
NOTE_TEXT = ""
if not flag("--stub"):
    assert note and os.path.exists(note), "REFUSED: a configuration note is required (--note FILE)"
    NOTE_TEXT = open(note, encoding="utf-8").read()
    empty = [l for l in NOTE_TEXT.splitlines() if re.match(r"^\|[^|]+\|\s*\|?\s*$", l) and "---" not in l and "Item" not in l]
    assert "______" not in NOTE_TEXT and not empty, f"REFUSED: note not completed (blank or empty value: {empty[:2]})"
# pilot files must be exactly the frozen ones (hash recorded by make_pilot_set.py)
SUMMARY = json.load(open(f"{pilot}/PILOT_SET_SUMMARY.json"))
if flag("--summary-sha256"):
    assert hashlib.sha256(open(f"{pilot}/PILOT_SET_SUMMARY.json", "rb").read()).hexdigest() == a[a.index("--summary-sha256") + 1], "REFUSED: PILOT_SET_SUMMARY.json differs from the frozen digest"
for _kg in ("FrenchRoyalty", "YAGO3-10", "DB100K"):
    assert hashlib.sha256(open(f"{pilot}/pilot_prompts_{_kg}.jsonl", "rb").read()).hexdigest() == SUMMARY[_kg]["file_sha256"], f"REFUSED: pilot_prompts_{_kg}.jsonl differs from PILOT_SET_SUMMARY.json"
sys.path.insert(0, pkg)
from nsrag import llm_local as L
MNT = int(a[a.index("--max-new-tokens") + 1]) if flag("--max-new-tokens") else L.MAX_NEW_TOKENS
from nsrag.v24_analysis import norm
os.makedirs(out, exist_ok=True)
model = L.StubModel() if flag("--stub") else L.HFModel(handle)
kgs = ("FrenchRoyalty", "YAGO3-10", "DB100K"); rep = {"batch_size": batch, "per_kg": {}, "thresholds": {"parseable": L.PILOT_MIN_PARSEABLE, "identical_batch1_vs_batched": L.PILOT_MIN_IDENTICAL, "grounded_of_non_unknown": L.PILOT_MIN_GROUNDED, "min_non_unknown": L.PILOT_MIN_NON_UNKNOWN, "max_truncated_share": 0.05}}
cfg = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "handle": handle, "backend_kind": getattr(model, "kind", "stub"), "max_new_tokens": MNT, "decoding": "greedy (do_sample=False)", "python": platform.python_version()}
try:
    import torch, transformers; cfg.update(torch=torch.__version__, transformers=transformers.__version__)
    import bitsandbytes; cfg["bitsandbytes"] = bitsandbytes.__version__
except Exception: pass
IDENT = {"handle": handle, "backend_kind": cfg["backend_kind"], "max_new_tokens": cfg["max_new_tokens"], "decoding": cfg["decoding"], "batch_size": batch, "torch": cfg.get("torch"), "transformers": cfg.get("transformers"),
         "bitsandbytes": cfg.get("bitsandbytes"), "nsrag_quant_env": os.environ.get("NSRAG_QUANT", "4bit"), "pilot_files": {k: v["file_sha256"] for k, v in SUMMARY.items()}}
cfg["identity"] = IDENT; cfg["identity_sha256"] = hashlib.sha256(json.dumps(IDENT, sort_keys=True).encode()).hexdigest()
if not flag("--stub"):                                   # the note must describe the configuration that is ACTUALLY in use
    miss = [n for n, v in [("model handle", handle), ("backend kind", cfg["backend_kind"]), ("transformers version", cfg.get("transformers")), ("max_new_tokens", "max_new_tokens=" + str(cfg["max_new_tokens"])), ("temperature=0", "temperature=0")] if v and v not in NOTE_TEXT]
    assert not miss, f"REFUSED: the note does not state the effective configuration: {miss}"
cp = f"{out}/PILOT_RUN_CONFIG.json"
if os.path.exists(cp):
    old = json.load(open(cp)); assert old.get("identity_sha256") == cfg["identity_sha256"], "REFUSED: resume with a different model/quantisation/engine/parameters/pilot set; use a NEW output directory"
json.dump(cfg, open(cp, "w"), indent=1, ensure_ascii=False)          # written BEFORE the first call
first = True
for kg in kgs:
    rows = [json.loads(l) for l in open(f"{pilot}/pilot_prompts_{kg}.jsonl", encoding="utf-8")]
    for r in rows: assert hashlib.sha256(r["prompt"].encode()).hexdigest()[:16] == r["sha"], "prompt altered"
    if first and hasattr(model, "tok"):
        rt = model.tok.apply_chat_template([{"role": "user", "content": rows[0]["prompt"]}], tokenize=False, add_generation_prompt=True)
        cfg["rendered_template_head"] = rt[:rt.index(rows[0]["prompt"][:30])]; cfg["rendered_template_tail"] = rt[rt.index(rows[0]["prompt"]) + len(rows[0]["prompt"]):]
        cfg["rendered_sha256"] = hashlib.sha256(rt.encode()).hexdigest()
    first = False
    uniq = {}; [uniq.setdefault(r["sha"], r["prompt"]) for r in rows]
    op = f"{out}/pilot_answers_{kg}.jsonl"; done = L.done_digests(op); todo = [h for h in uniq if h not in done]
    t0 = time.time(); new = {}
    with open(op, "a", encoding="utf-8") as f:
        for i in range(0, len(todo), batch):
            ch = todo[i:i + batch]; res = model.generate([uniq[h] for h in ch], max_new_tokens=MNT)
            for h, (txt, nin, nout) in zip(ch, res):
                f.write(json.dumps({"sha": h, "batched": txt, "in_tokens": nin, "out_tokens": nout, "batch": len(ch)}, ensure_ascii=False) + "\n")
    t_b = time.time() - t0
    ans = {}
    for l in open(op, encoding="utf-8"): d = json.loads(l); ans[d["sha"]] = d
    # batch-invariance check on a deterministic subset (first 40 prompts): answer each ALONE and compare
    sub = list(uniq)[:40]; t1 = time.time(); single = {h: model.generate([uniq[h]], max_new_tokens=MNT)[0] for h in sub}; t_s = time.time() - t1
    same = sum(single[h][0] == ans[h]["batched"] for h in sub)
    with open(f"{out}/pilot_check_{kg}.jsonl", "w", encoding="utf-8") as cf:   # both answers kept for inspection of divergences
        for h in sub: cf.write(json.dumps({"sha": h, "first_pass": ans[h]["batched"], "second_pass_batch1": single[h][0], "same": single[h][0] == ans[h]["batched"]}, ensure_ascii=False) + "\n")
    texts = [ans[h]["batched"] for h in uniq]; nu = [(h, ans[h]["batched"]) for h in uniq if ans[h]["batched"].strip() and not ans[h]["batched"].strip().upper().startswith("UNKNOWN")]
    def ents(p): return {norm(x.strip()) for line in p.split("CONTEXT:\n", 1)[-1].split("\n") for x in (line.split("|")[1], line.split("|")[3]) } if False else {norm(x) for line in p.split("CONTEXT:\n", 1)[-1].split("\n") if len(line.split("|")) == 4 for x in (line.split("|")[1].strip(), line.split("|")[3].strip())}
    grounded = sum(any(norm(x) in ents(uniq[h]) for x in re.split(r"[,\n\r]+", t) if x.strip()) for h, t in nu)
    k = {"unique_prompts": len(uniq), "arms": dict(collections.Counter(r["arm"] for r in rows)), "parseable_share": round(sum(L.parse_ok(t) for t in texts) / max(len(texts), 1), 3),
         "non_unknown": len(nu), "grounded_share": round(grounded / max(len(nu), 1), 3), "truncated_share": round(sum(ans[h]["out_tokens"] >= MNT for h in uniq) / max(len(uniq), 1), 3),
         "identical_batch1_vs_batched": round(same / max(len(sub), 1), 3), "invariance_mode": ("repeat_batch1_vs_batch1" if batch == 1 else "batch1_vs_batched"), "invariance_n": len(sub), "prompts_per_s_batched": round(len(todo) / max(t_b, 1e-9), 3) if todo else None, "prompts_per_s_batch1": round(len(sub) / max(t_s, 1e-9), 3),
         "mean_in_tokens": round(sum(ans[h]["in_tokens"] for h in uniq) / max(len(uniq), 1), 1)}
    th = rep["thresholds"]; k["fails"] = [m for m, bad in [("parseable", k["parseable_share"] < th["parseable"]), ("batch_invariance", k["identical_batch1_vs_batched"] < th["identical_batch1_vs_batched"]),
         ("non_unknown_too_few", k["non_unknown"] < th["min_non_unknown"]), ("grounded", k["non_unknown"] >= th["min_non_unknown"] and k["grounded_share"] < th["grounded_of_non_unknown"]), ("truncated", k["truncated_share"] > th["max_truncated_share"])] if bad]
    rep["per_kg"][kg] = k; print(kg, json.dumps(k), flush=True)
rep["technical_acceptance"] = all(not v["fails"] for v in rep["per_kg"].values()); rep["note"] = "Technical operation only; no effect is estimated, outputs are discarded before the campaign (par.16.3)."
json.dump(cfg, open(f"{out}/PILOT_RUN_CONFIG.json", "w"), indent=1, ensure_ascii=False); json.dump(rep, open(f"{out}/PILOT_REPORT.json", "w"), indent=1, ensure_ascii=False)
print("technical_acceptance:", rep["technical_acceptance"])
