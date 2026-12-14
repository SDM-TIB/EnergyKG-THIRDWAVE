"""Local LLM runner of the v24 campaign.  Same model loading and decoding as the v20 campaign (src/Generation/llm_runtime.py):
4-bit NF4 with double quantisation and fp16 compute, `device_map="auto"`, the tokenizer's chat template with add_generation_prompt, GREEDY decoding, max_new_tokens = 48.

  * answers each UNIQUE prompt once (identical prompts are not repeated);   * RESUMES: the output file is append-only, one JSON line per prompt, keyed by the prompt digest;
  * PRIORITY ORDER, question by question: all the conditions of a question are answered consecutively, ORIG first, then EXT, then RND, so that a time budget leaves PAIRED data;
  * a TIME BUDGET (--max-seconds) stops cleanly between batches;
  * a PILOT measures the throughput, the share of parseable answers, and whether batching changes the answers (batch 1 against batch B).
A `stub` backend (no GPU, no model) makes the whole pipeline testable anywhere.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

MAX_NEW_TOKENS = 48
PILOT_MIN_PARSEABLE, PILOT_MIN_IDENTICAL, PILOT_MIN_GROUNDED, PILOT_MIN_NON_UNKNOWN = 0.9, 0.95, 0.5, 10      # declared in Protocole_v24_declare_avant_execution.md, section 6


class StubModel:
    """Deterministic fake LLM for tests: answers with the first entity of the CONTEXT that is not the question's, or UNKNOWN.  Never used for results."""
    name = "stub"

    def generate(self, prompts, **_):
        out = []
        for p in prompts:
            ctx = p.split("CONTEXT:\n", 1)[1].split("\n") if "CONTEXT:\n" in p else []
            ans = "UNKNOWN"
            for line in ctx:
                parts = [x.strip() for x in line.split("|")]
                if len(parts) == 4 and parts[0].startswith("INFERRED"):
                    ans = parts[3]; break
            out.append((ans, 10, 3))
        return out


def resolve_model_path(handle):
    """Directory holding the model, WITHOUT any network call when the files are already in the Kaggle cache.  kagglehub 1.0.2 does not reuse its cache offline: it starts an HTTP download
    (KaggleApiHTTPError) even when the weights are on disk, so the local directory is used first; NSRAG_MODEL_PATH overrides; kagglehub is only the last resort."""
    import os
    forced = os.environ.get("NSRAG_MODEL_PATH")
    if forced:
        return forced
    local = os.path.join(os.path.expanduser("~/.cache/kagglehub/models"), handle)
    if os.path.isfile(os.path.join(local, "config.json")):
        return local
    import kagglehub
    return kagglehub.model_download(handle)


class HFModel:
    """Port of llm_runtime._load_model_local / _generate_local, with optional batching (left padding)."""

    def __init__(self, handle, force_cpu=False):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
        self.torch = torch; self.name = handle
        path = resolve_model_path(handle); print(f"model directory: {path}", flush=True)
        self.tok = AutoTokenizer.from_pretrained(path)
        if self.tok.pad_token_id is None:
            self.tok.pad_token = self.tok.eos_token
        import os
        quant = os.environ.get("NSRAG_QUANT", "4bit")                                    # "4bit" (v20) or "fp16" (declared fallback when bitsandbytes does not work: Qwen2.5-3B in fp16 is about 6 GB)
        if torch.cuda.is_available() and not force_cpu and quant == "fp16":
            self.model = AutoModelForCausalLM.from_pretrained(path, torch_dtype=torch.float16, device_map="auto", low_cpu_mem_usage=True); self.kind = "gpu-fp16 (declared fallback)"
        elif torch.cuda.is_available() and not force_cpu:
            try:
                bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True)
                self.model = AutoModelForCausalLM.from_pretrained(path, quantization_config=bnb, device_map="auto", low_cpu_mem_usage=True); self.kind = "gpu-4bit"
            except Exception as e:                                    # same fallback as v20
                print(f"4-bit loading failed ({e}); falling back to fp16 GPU.", flush=True)
                self.model = AutoModelForCausalLM.from_pretrained(path, torch_dtype=torch.float16, device_map="auto", low_cpu_mem_usage=True); self.kind = "gpu-fp16"
        else:
            self.model = AutoModelForCausalLM.from_pretrained(path, torch_dtype=torch.float32, low_cpu_mem_usage=True); self.kind = "cpu-fp32"
        self.model.eval()

    def generate(self, prompts, max_new_tokens=MAX_NEW_TOKENS):
        tok, torch = self.tok, self.torch
        texts = [tok.apply_chat_template([{"role": "user", "content": p}], tokenize=False, add_generation_prompt=True) for p in prompts]
        if len(texts) == 1:
            tok.padding_side = "right"
        else:
            tok.padding_side = "left"
        inputs = tok(texts, return_tensors="pt", padding=True).to(self.model.device)
        in_len = int(inputs["input_ids"].shape[1])
        with torch.no_grad():
            out = self.model.generate(**inputs, max_new_tokens=int(max_new_tokens), pad_token_id=tok.pad_token_id, do_sample=False)
        res = []
        for i in range(len(texts)):
            ids = out[i][in_len:]
            n_out = int((ids != tok.pad_token_id).sum())
            res.append((tok.decode(ids, skip_special_tokens=True).strip(), int(inputs["attention_mask"][i].sum()), n_out))
        return res


def load_backend(kind, handle=None):
    if kind == "stub":
        return StubModel()
    return HFModel(handle)


def read_prompts(build_dir, kgs):
    """Unique prompts and the question-major priority order of their digests."""
    uniq, order, seen = {}, [], set()
    rows = []
    for kg in kgs:
        for line in open(Path(build_dir) / f"unique_prompts_{kg}.jsonl", encoding="utf-8"):
            r = json.loads(line); uniq[r["sha"]] = r["prompt"]
        for line in open(Path(build_dir) / f"prompt_index_{kg}.jsonl", encoding="utf-8"):
            rows.append(json.loads(line))
    pri = {"ORIG": 0, "EXT": 1, "RND": 2, "EC": 3}
    import os
    only = {x for x in os.environ.get("NSRAG_SETS", "").replace(",", " ").split() if x}                # optional: answer only these question sets (declared in the protocol of the run)
    if only:
        rows = [r for r in rows if r["set"] in only]
    rows.sort(key=lambda r: (pri[r["set"]], r["kg"], r["batch"], r["qid"]))        # every condition of a question is consecutive
    for r in rows:
        if r["sha"] not in seen:
            seen.add(r["sha"]); order.append(r["sha"])
    return uniq, order


def done_digests(out_path):
    p = Path(out_path)
    if not p.exists():
        return set()
    d = set()
    for line in open(p, encoding="utf-8"):
        try:
            d.add(json.loads(line)["sha"])
        except Exception:
            pass
    return d


def run(build_dir, kgs, out_path, backend, handle=None, batch_size=8, max_seconds=None, limit=None, log=print):
    uniq, order = read_prompts(build_dir, kgs)
    model = load_backend(backend, handle)
    done = done_digests(out_path); todo = [h for h in order if h not in done]
    if limit:
        todo = todo[:limit]
    log(f"{len(uniq)} unique prompts, {len(done)} already answered, {len(todo)} to do, batch {batch_size}")
    t0 = time.time(); n = 0
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "a", encoding="utf-8") as f:
        for i in range(0, len(todo), batch_size):
            if max_seconds and time.time() - t0 > max_seconds:
                log(f"TIME BUDGET reached after {n} prompts ({time.time() - t0:.0f} s): stopping cleanly"); break
            chunk = todo[i:i + batch_size]; t1 = time.time()
            res = model.generate([uniq[h] for h in chunk])
            dt = time.time() - t1
            for h, (text, nin, nout) in zip(chunk, res):
                f.write(json.dumps({"sha": h, "response": text, "in_tokens": nin, "out_tokens": nout, "batch_seconds": round(dt, 3), "batch_size": len(chunk), "model": getattr(model, "name", backend), "backend_kind": getattr(model, "kind", backend)}, ensure_ascii=False) + "\n")
            f.flush(); n += len(chunk)
            if (i // batch_size) % 20 == 0:
                el = time.time() - t0
                log(f"  {n}/{len(todo)} prompts, {el:.0f} s, {n / max(el, 1e-9):.2f} prompts/s, ETA {((len(todo) - n) / max(n / max(el, 1e-9), 1e-9)) / 3600:.2f} h")
    el = time.time() - t0
    return {"answered_now": n, "seconds": round(el, 1), "prompts_per_second": round(n / max(el, 1e-9), 3), "remaining": len(todo) - n, "total_unique": len(uniq)}


def parse_ok(text):
    t = (text or "").strip()
    return bool(t) and not t.lower().startswith(("i cannot", "i can't", "sorry"))


def _norm_items(text):
    from .v24_analysis import norm
    return [norm(x) for x in re.split(r"[,\n\r]+", str(text or "")) if x.strip()]


def _context_entities(prompt):
    from .v24_analysis import norm
    ents = set()
    for line in prompt.split("CONTEXT:\n", 1)[-1].split("\n"):
        parts = [x.strip() for x in line.split("|")]
        if len(parts) == 4:
            ents |= {norm(parts[1]), norm(parts[3])}
    return ents


def pilot(build_dir, kgs, handle, backend="hf", n=50, batch_size=8, seed=42, out_path=None, log=print):
    """50 unique prompts (half of them chosen among those whose context CONTAINS the expected answer): throughput, parseable share, whether batching changes the answers, and an objective QUALITY gate:
    among the answers that are not UNKNOWN, the share whose items are entities of the prompt's own context (a model that copies from the context is working; one that invents is not)."""
    import random
    from .v24_analysis import norm, parse
    uniq, order = read_prompts(build_dir, kgs)
    rows = {}
    for kg in kgs:
        for line in open(Path(build_dir) / f"prompt_index_{kg}.jsonl", encoding="utf-8"):
            r = json.loads(line); rows.setdefault(r["sha"], r)
    rng = random.Random(seed)
    with_answer = [h for h in order if rows.get(h, {}).get("answer_in_ctx")]
    pick = rng.sample(with_answer, min(n // 2, len(with_answer)))
    rest = [h for h in order if h not in set(pick)]
    pick += rng.sample(rest, min(n - len(pick), len(rest)))
    model = load_backend(backend, handle)
    t0 = time.time(); single = []
    for h in pick:
        single += model.generate([uniq[h]])
    t_single = time.time() - t0
    t0 = time.time(); batched = []
    for i in range(0, len(pick), batch_size):
        batched += model.generate([uniq[h] for h in pick[i:i + batch_size]])
    t_batch = time.time() - t0
    same = sum(a[0] == b[0] for a, b in zip(single, batched))
    non_unknown = [(h, a[0]) for h, a in zip(pick, single) if str(a[0]).strip() and not str(a[0]).strip().upper().startswith("UNKNOWN")]
    grounded = sum(any(it in _context_entities(uniq[h]) for it in _norm_items(t)) for h, t in non_unknown)
    inctx = [(h, a[0]) for h, a in zip(pick, single) if rows.get(h, {}).get("answer_in_ctx")]
    hits_in_ctx = sum(norm(rows[h]["hard"]) in parse(t) for h, t in inctx)
    rep = {"prompts": len(pick), "batch_size": batch_size, "seconds_batch1": round(t_single, 1), "seconds_batched": round(t_batch, 1), "prompts_per_second_batch1": round(len(pick) / max(t_single, 1e-9), 3),
           "prompts_per_second_batched": round(len(pick) / max(t_batch, 1e-9), 3), "identical_answers_batch1_vs_batched": same, "share_identical": round(same / max(len(pick), 1), 3),
           "parseable_share": round(sum(parse_ok(x[0]) for x in single) / max(len(pick), 1), 3), "non_unknown_answers": len(non_unknown), "grounded_share_of_non_unknown": round(grounded / max(len(non_unknown), 1), 3),
           "prompts_whose_context_contains_the_answer": len(inctx), "hit_rate_when_the_context_contains_the_answer": round(hits_in_ctx / max(len(inctx), 1), 3),
           "mean_in_tokens": round(sum(x[1] for x in single) / max(len(pick), 1), 1), "mean_out_tokens": round(sum(x[2] for x in single) / max(len(pick), 1), 1), "backend_kind": getattr(model, "kind", backend)}
    n_total = len(order)
    rep["batching_is_safe"] = rep["share_identical"] >= PILOT_MIN_IDENTICAL; rep["recommended_batch_size"] = batch_size if rep["batching_is_safe"] else 1
    rate = max(rep["prompts_per_second_batched"], 1e-9) if rep["batching_is_safe"] else max(rep["prompts_per_second_batch1"], 1e-9)
    rep["projected_hours_for_all_unique_prompts"] = round(n_total / rate / 3600, 2); rep["total_unique_prompts"] = n_total
    reasons = []
    if rep["parseable_share"] < PILOT_MIN_PARSEABLE: reasons.append(f"parseable share {rep['parseable_share']} < {PILOT_MIN_PARSEABLE}")
    if len(non_unknown) < PILOT_MIN_NON_UNKNOWN: reasons.append(f"only {len(non_unknown)} answers that are not UNKNOWN (< {PILOT_MIN_NON_UNKNOWN}): the model refuses almost everything")
    elif rep["grounded_share_of_non_unknown"] < PILOT_MIN_GROUNDED: reasons.append(f"grounded share {rep['grounded_share_of_non_unknown']} < {PILOT_MIN_GROUNDED}: the answers are not entities of the context")
    rep["quality_gate_ok"] = not reasons; rep["quality_gate_failures"] = reasons
    answers = [{"sha": h, "set": rows.get(h, {}).get("set"), "cond": rows.get(h, {}).get("cond"), "expected": rows.get(h, {}).get("hard"), "answer_in_context": rows.get(h, {}).get("answer_in_ctx"), "answer_batch1": a[0], "answer_batched": b[0],
                "context_tail": uniq[h].split("CONTEXT:\n", 1)[-1].split("\n")[-3:]} for h, a, b in zip(pick, single, batched)]
    if out_path:
        Path(out_path).write_text(json.dumps(rep, indent=1, ensure_ascii=False))
        (Path(out_path).parent / "PILOT_ANSWERS.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in answers))
    rep["examples"] = answers[:5]
    return rep
