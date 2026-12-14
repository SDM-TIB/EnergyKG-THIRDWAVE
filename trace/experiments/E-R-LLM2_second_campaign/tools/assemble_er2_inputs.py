#!/usr/bin/env python3
"""E-R-LLM2 : assemble le jeu de donnees Kaggle ER_LLM2_INPUTS. AUCUN LLM.
Prend le kit (ce dossier : protocole, outils, entrees gelees, prompts G1 a SP deja construits) et cherche par empreinte, sous les racines donnees,
les reponses de campagne des deux lecteurs (obligatoires) et les prompts A2 (facultatifs, pour G0). Construit G0 si possible dans un dossier separe (prompts_G0/, tache P6 du protocole v1.2), verifie les portes,
ecrit MANIFEST_SHA256.txt. Refuse d'ecrire (code 2) si une entree obligatoire manque ou si une porte echoue.
Usage : python3 -I tools/assemble_er2_inputs.py KIT_DIR OUT_DIR ROOT [ROOT ...]"""
import hashlib, json, os, shutil, subprocess, sys
kit, out, roots = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), sys.argv[3:]
KGS = ("FrenchRoyalty", "YAGO3-10", "DB100K")
NEED = {("answers", "Qwen2.5-3B-Instruct", "FrenchRoyalty"): "bfca572b", ("answers", "Qwen2.5-3B-Instruct", "YAGO3-10"): "1cb6158a", ("answers", "Qwen2.5-3B-Instruct", "DB100K"): "aca9f9ee",
        ("answers", "Llama-3.1-8B-Instruct", "FrenchRoyalty"): "b4f3e2d8", ("answers", "Llama-3.1-8B-Instruct", "YAGO3-10"): "92b6b910", ("answers", "Llama-3.1-8B-Instruct", "DB100K"): "f92eb66d"}
OPT = {("a2", "FrenchRoyalty"): "b1be4fe8", ("a2", "YAGO3-10"): "2983104f", ("a2", "DB100K"): "879917e6"}
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
if os.path.exists(out): sys.exit(f"REFUSE : {out} existe deja")
want = {v: k for k, v in {**NEED, **OPT}.items()}; found = {}
for root in roots:
    for dp, _, fs in os.walk(os.path.expanduser(root)):
        for f in fs:
            if f.endswith(".jsonl"):
                p = os.path.join(dp, f)
                try: h = sha(p)[:8]
                except OSError: continue
                if h in want and want[h] not in found: found[want[h]] = p
for k, v in {**NEED, **OPT}.items(): print(("OK      " if k in found else ("MISSING " if k in NEED else "absent  ")), v, k, found.get(k, ""))
if any(k not in found for k in NEED): sys.exit("REFUSE : reponses de campagne manquantes, rien n'est ecrit")
shutil.copytree(kit, out, ignore=shutil.ignore_patterns("__pycache__", "*.zip"))
for (kind, reader, kg), p in [(k, v) for k, v in found.items() if k[0] == "answers"]:
    d = os.path.join(out, "campaign", reader); os.makedirs(d, exist_ok=True); shutil.copy2(p, os.path.join(d, f"campaign_answers_{kg}.jsonl"))
g0 = []; frozen_sha = set()
for kg in KGS:
    for l in open(os.path.join(out, "frozen", f"ic_prompts_{kg}.jsonl"), encoding="utf-8"): frozen_sha.add(json.loads(l)["sha"])
for kg in KGS:
    if ("a2", kg) not in found: continue
    os.makedirs(os.path.join(out, "a2"), exist_ok=True); a2 = os.path.join(out, "a2", f"ic_prompts_A2_{kg}.jsonl"); shutil.copy2(found[("a2", kg)], a2)
    for l in open(a2, encoding="utf-8"): frozen_sha.add(json.loads(l)["sha"])
    for ret in ("RELFIRST", "PPR"):
        tmp = os.path.join(out, "_g0_tmp", ret)
        r = subprocess.run([sys.executable, "-I", os.path.join(out, "tools", "build_er_prompts_v2.py"), "--kg", kg, "--frozen-prompts", os.path.join(out, "frozen", f"ic_prompts_{kg}.jsonl"),
                            "--contexts", os.path.join(out, "contexts", f"ER_CONTEXTS_{kg}.jsonl"), "--retriever", ret, "--out", tmp, "--a2-prompts", a2], capture_output=True, text=True)
        if r.returncode != 0: print(r.stdout[-3000:], r.stderr[-3000:]); shutil.rmtree(out); sys.exit(f"REFUSE : porte de construction echouee ({kg} {ret}), rien n'est ecrit")
        rows = [json.loads(l) for l in open(os.path.join(tmp, kg, f"ef_prompts_{kg}.jsonl"), encoding="utf-8")]
        g0rows = [x for x in rows if x["frozen_arm"] == "G0"]
        dst = os.path.join(out, "prompts_G0", ret, kg); os.makedirs(dst, exist_ok=True)
        with open(os.path.join(dst, f"ef_prompts_{kg}.jsonl"), "w", encoding="utf-8") as f:
            for x in g0rows: f.write(json.dumps(x, ensure_ascii=False) + "\n")
        shutil.copy2(os.path.join(tmp, kg, f"ER_PROMPTS_REPORT_{kg}.json"), os.path.join(dst, f"ER_PROMPTS_REPORT_{kg}.json"))
        g0.append(f"{kg}/{ret}")
shutil.rmtree(os.path.join(out, "_g0_tmp"), ignore_errors=True)
todo = {}
for base in ("prompts", "prompts_G0"):
    for ret in ("RELFIRST", "PPR"):
        for kg in KGS:
            f = os.path.join(out, base, ret, kg, f"ef_prompts_{kg}.jsonl")
            if os.path.exists(f):
                shas = {json.loads(l)["sha"] for l in open(f, encoding="utf-8")}
                todo[f"{base}/{ret}/{kg}"] = {"distinct": len(shas), "to_generate": len(shas - frozen_sha)}

json.dump({"g0_built_for": g0, "prompts_to_generate_per_reader": todo, "answers": {f"{k[1]}/{k[2]}": sha(v) for k, v in found.items() if k[0] == "answers"}}, open(os.path.join(out, "ASSEMBLY_REPORT.json"), "w"), indent=1)
lines = [f"{sha(os.path.join(dp, f))}  {os.path.relpath(os.path.join(dp, f), out)}" for dp, _, fs in os.walk(out) for f in fs if f != "MANIFEST_SHA256.txt"]
open(os.path.join(out, "MANIFEST_SHA256.txt"), "w").write("\n".join(sorted(lines, key=lambda s: s[66:])) + "\n")
print("G0 construit pour :", g0 or "aucun (prompts A2 absents)"); print("MANIFEST", sha(os.path.join(out, "MANIFEST_SHA256.txt")))
