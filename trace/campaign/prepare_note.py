#!/usr/bin/env python3
"""Fills the TECHNICAL facts of the pilot authorisation note automatically (no LLM call, no model weights loaded; the tokenizer is only used to render the chat template).
Usage: python3 prepare_note.py ARC_DIR HANDLE OUT_NOTE.md [--batch 8] [--max-new-tokens 48] [--amendment "text"] [--pilot-set DIR] [--reader NAME] [--pilot-arms LIST] [--campaign-arms LIST] [--campaign PILOT_REPORT.json]
Left for the humans: confirming the acceptance criteria (pre-filled with the thresholds already declared for the v24 pilot, +5% truncation) (no signature line, Amendment A2)."""
import sys, os, hashlib, json, subprocess, re, time
arc, handle, out = [os.path.expanduser(x) for x in sys.argv[1:4]]
_o = sys.argv[4:]; opt = lambda f, d: _o[_o.index(f) + 1] if f in _o else d
CAMP = opt("--campaign", None)
READER = opt("--reader", handle); PARMS = opt("--pilot-arms", "G1,N1,PL,PS,SA,SP"); CARMS = opt("--campaign-arms", "G1,N1,PL,PS,SA,SP,G0,O + bridge G1v24,N1v24 (Amendment A2)")
BATCH, MNT, AMEND = opt("--batch", "8"), opt("--max-new-tokens", "48"), opt("--amendment", "none (first pilot configuration)")
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
mdir = os.environ.get("NSRAG_MODEL_PATH") or os.path.join(os.path.expanduser("~/.cache/kagglehub/models"), handle)
def ver(m):
    try: return __import__(m).__version__
    except Exception: return "NOT INSTALLED"
torch_v, tf_v, bnb_v = ver("torch"), ver("transformers"), ver("bitsandbytes")
try:
    import torch; cuda = torch.cuda.is_available(); gpu = torch.cuda.get_device_name(0) if cuda else "none"
except Exception: cuda, gpu = False, "unknown"
kind = "gpu-4bit" if (cuda and bnb_v != "NOT INSTALLED" and os.environ.get("NSRAG_QUANT", "4bit") == "4bit") else ("gpu-fp16" if cuda else "cpu-fp32")
files = {f: sha(os.path.join(mdir, f)) for f in ("model.safetensors.index.json", "config.json", "tokenizer_config.json") if os.path.exists(os.path.join(mdir, f))}
weights = sorted(f for f in os.listdir(mdir) if f.endswith(".safetensors")) if os.path.isdir(mdir) else []
wsha = {f: sha(os.path.join(mdir, f)) for f in weights}
tmpl = "NOT RENDERED (tokenizer unavailable): fill by hand from PILOT_RUN_CONFIG.json after the first load"
try:
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(mdir); probe = "<<PROMPT>>"
    r = tok.apply_chat_template([{"role": "user", "content": probe}], tokenize=False, add_generation_prompt=True)
    h, t = r.split(probe); tmpl = f"user turn only; rendered template head={h!r} tail={t!r} (sha256 {hashlib.sha256(r.encode()).hexdigest()[:16]}); any default system message is part of the head"
except Exception as e: tmpl += f" [{type(e).__name__}]"
dig = sha(os.path.join(arc, "SHA256SUMS")) if os.path.exists(os.path.join(arc, "SHA256SUMS")) else "SHA256SUMS ABSENT: make the freeze archive first"
summ = os.path.join(os.path.expanduser(opt("--pilot-set", os.path.join(arc, "PILOT_v77"))), "PILOT_SET_SUMMARY.json")
rows = [
 ("Protocol version", "CoNSRAG-IC-v1.5"),
 ("Freeze archive and SHA256SUMS digest", f"{arc} ; sha256(SHA256SUMS)={dig}"),
 ("PILOT_SET_SUMMARY.json sha256", sha(summ) if os.path.exists(summ) else "absent"),
 ("Reader model (name, exact revision/commit hash)", f"{READER} ; handle={handle} ; local version dir {os.path.basename(mdir)} ; index/config/tokenizer sha256={json.dumps(files)} ; weight shards sha256={json.dumps(wsha)}"),
 ("Weight format / quantisation", f"{kind} (4-bit NF4, double quantisation, fp16 compute) ; effective type is re-checked by run_pilot.py at load time"),
 ("Inference engine and version", f"transformers {tf_v} ; torch {torch_v} ; bitsandbytes {bnb_v} ; GPU {gpu} ; backend nsrag.llm_local.HFModel"),
 ("Decoding", f"temperature=0 (greedy, do_sample=False) ; top_p not used ; max_new_tokens={MNT} ; stop=eos ; batch={BATCH}"),
 ("Seed / determinism settings", "greedy decoding, no sampling; " + ("repeatability of batch-1 decoding checked by the pilot (40 prompts answered twice)" if BATCH == "1" else "batch-invariance checked by the pilot (batch 1 vs batched)")),
 ("Amendment to the frozen configuration", AMEND),
 ("System prompt / chat template", tmpl),
 ("Prompt source", "pilot_prompts_<KG>.jsonl, sent verbatim; hashes in PILOT_SET_SUMMARY.json"),
 ("Pilot set", "50 qids/KG, rule par.16.3 (random.Random(f'42|pilot|{KG}')), pilot arms " + PARMS + " (vis m)"),
 ("Answer parsing rule", "nsrag.llm_local.parse_ok and nsrag.v24_analysis.norm / parse"),
 ("Pilot acceptance criteria (set BEFORE the pilot)", "parseable >= 0.9 ; identical batch1 vs batched >= 0.95 ; grounded share of non-UNKNOWN >= 0.5 ; at least 10 non-UNKNOWN per KG ; truncated at " + str(MNT) + " tokens <= 5% ; no prompt altered (sha). PROPOSED values: you adopt them by signing"),
 ("After the pilot", "pilot outputs discarded; only fixes that do not change a prompt; any prompt change = new version + G6"),
 ("Second reader model", "NOT part of this protocol (par.16.4: separate protocol)"),
]
if CAMP:
    pr = json.load(open(os.path.expanduser(CAMP))); rows.insert(1, ("Pilot accepted (technical)", f"PILOT_REPORT.json sha256={sha(os.path.expanduser(CAMP))} ; technical_acceptance={pr.get('technical_acceptance')} ; per-KG fails={ {k: v['fails'] for k, v in pr['per_kg'].items()} }"))
    rows.append(("Campaign scope", "campaign arms " + CARMS + ", vis m (primary), all qids of ORIG+EXT+RND, batch 1; vis v only if declared; confirmatory family and delta as fixed in decisions_v76.json and section 19; G0, O and bridge are descriptive (A2)"))
txt = [("# Configuration note — CoNSRAG-IC v1.5 CAMPAIGN" if CAMP else "# Configuration note — CoNSRAG-IC v1.5 pilot"), "", f"Generated {time.strftime('%Y-%m-%d %H:%M')} by prepare_note.py from the machine itself (no LLM call). Technical facts are measured, not typed. Read them and correct anything wrong; no signature is required (A2: traceability by recorded facts and hashes).", "", "| Item | Value |", "|---|---|"]
txt += [f"| {a} | {b.replace('|', '/')} |" for a, b in rows]
txt += ["", "No signature required (Amendment A2): this note records the effective configuration for traceability.", "",
        "The note states: handle, backend kind, transformers version, max_new_tokens and temperature=0 (run_pilot.py checks these against the configuration actually loaded)."]
open(out, "w", encoding="utf-8").write("\n".join(txt) + "\n"); print("written", out); print("\n".join(txt[5:12]))
