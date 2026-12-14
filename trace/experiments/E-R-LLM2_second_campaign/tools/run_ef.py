#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-F : lanceur LLM (SF et SFP seulement). Reponse unique par prompt, lot 1, decodage glouton, ajout seul, reprenable.
Usage : python3 -I run_ef.py --ef-root EF_AUDIT_v121 --campaign-dir CAMPAIGN_OUT_v78 --out EF_RUN --nsrag-pkg PKG --handle HANDLE --protocol PROTOCOLE_EF_filtrage_v1_2.md --protocol-sha SHA256 --go [--kg KG] [--max-seconds S] [--stub]
Refus (code 2) si : pas de --go ; protocole different du sha attendu ; sha d'un prompt altere ; (hors --stub) configuration effective differente de CAMPAIGN_RUN_CONFIG.json (identity) de la campagne figee ; reprise avec une autre configuration.
Les prompts dont le sha a deja une reponse dans campaign_answers ne sont pas relances (meme prompt, meme configuration). Aucun effet n'est calcule ici.
"""
import argparse, hashlib, json, os, sys, time

def main():
    ap = argparse.ArgumentParser()
    for k in ("ef-root", "campaign-dir", "out", "nsrag-pkg", "handle", "protocol", "protocol-sha"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--go", action="store_true"); ap.add_argument("--stub", action="store_true"); ap.add_argument("--kg", default=None)
    ap.add_argument("--max-seconds", type=float, default=0); ap.add_argument("--max-new-tokens", type=int, default=128)
    a = ap.parse_args()
    if not a.go: sys.exit("REFUSE : --go requis (decision explicite du decideur)")
    if hashlib.sha256(open(a.protocol, "rb").read()).hexdigest() != a.protocol_sha: sys.exit("REFUSE : le protocole ne correspond pas au sha attendu")
    sys.path.insert(0, a.nsrag_pkg)
    from nsrag import llm_local as L
    model = L.StubModel() if a.stub else L.HFModel(a.handle)
    cfg = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "handle": a.handle, "backend_kind": getattr(model, "kind", "stub"), "max_new_tokens": a.max_new_tokens, "batch_size": 1, "decoding": "greedy (do_sample=False)", "vis": "m"}
    try:
        import torch, transformers; cfg.update(torch=torch.__version__, transformers=transformers.__version__)
        import bitsandbytes; cfg["bitsandbytes"] = bitsandbytes.__version__
    except Exception: pass
    ID = {k: cfg.get(k) for k in ("handle", "backend_kind", "max_new_tokens", "batch_size", "decoding", "torch", "transformers", "bitsandbytes", "vis")}
    ID["nsrag_quant_env"] = os.environ.get("NSRAG_QUANT", "4bit")
    if not a.stub:
        old = json.load(open(os.path.join(a.campaign_dir, "CAMPAIGN_RUN_CONFIG.json")))["identity"]
        diff = {k: (old.get(k), ID.get(k)) for k in old if old.get(k) != ID.get(k)}
        if diff: sys.exit("REFUSE : configuration differente de la campagne figee : %s" % diff)
    cfg["identity"] = ID; cfg["protocol_sha256"] = a.protocol_sha; os.makedirs(a.out, exist_ok=True); cp = os.path.join(a.out, "EF_RUN_CONFIG.json")
    if os.path.exists(cp) and json.load(open(cp))["identity"] != ID: sys.exit("REFUSE : reprise avec une autre configuration ; utiliser un nouveau dossier")
    json.dump(cfg, open(cp, "w"), indent=1, ensure_ascii=False)
    t0 = time.time(); stopped = False
    for kg in [k for k in ("FrenchRoyalty", "YAGO3-10", "DB100K") if not a.kg or k == a.kg]:
        rows = [json.loads(l) for l in open(os.path.join(a.ef_root, kg, f"ef_prompts_{kg}.jsonl"), encoding="utf-8") if l.strip()]
        for r in rows:
            if hashlib.sha256(r["prompt"].encode()).hexdigest()[:16] != r["sha"]: sys.exit("REFUSE : prompt altere %s %s" % (r["qid"], r["arm"]))
        have = L.done_digests(os.path.join(a.campaign_dir, f"campaign_answers_{kg}.jsonl"))
        op = os.path.join(a.out, f"ef_answers_{kg}.jsonl"); done = L.done_digests(op)
        uniq, order = {}, []
        for r in sorted(rows, key=lambda r: (r["qid"], r["arm"])):
            if r["sha"] not in uniq: uniq[r["sha"]] = r["prompt"]; order.append(r["sha"])
        todo = [h for h in order if h not in have and h not in done]
        print(f"{kg}: {len(order)} sha distincts, {len(order) - len(todo) - len(done & set(order))} deja repondus par la campagne, {len(done & set(order))} deja faits, {len(todo)} a faire", flush=True)
        with open(op, "a", encoding="utf-8") as f:
            for h in todo:
                if a.max_seconds and time.time() - t0 > a.max_seconds: stopped = True; print("BUDGET DE TEMPS atteint : arret propre (reprendre avec la meme commande)"); break
                txt, nin, nout = model.generate([uniq[h]], max_new_tokens=a.max_new_tokens)[0]
                f.write(json.dumps({"sha": h, "response": txt, "in_tokens": nin, "out_tokens": nout}, ensure_ascii=False) + "\n"); f.flush()
        if stopped: break
    print("ARRET PARTIEL" if stopped else "TERMINE")

if __name__ == "__main__":
    main()
