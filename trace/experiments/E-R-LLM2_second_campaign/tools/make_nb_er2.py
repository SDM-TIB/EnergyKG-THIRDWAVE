#!/usr/bin/env python3
"""Genere le notebook Kaggle ER_LLM2_v1.ipynb. Usage : python3 -I make_nb_er2.py PROTOCOL.md OUT.ipynb"""
import json, sys, hashlib
PSHA = hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest(); PNAME = __import__("os").path.basename(sys.argv[1])
cells = []
md = lambda s: cells.append({"cell_type": "markdown", "metadata": {}, "source": s})
code = lambda s: cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s})
md(f"""# E-R-LLM2 : campagne complementaire a trois retrievers
Protocole `{PNAME}` (SHA-256 `{PSHA}`). Jeu de donnees : `ER_LLM2_INPUTS` (assemble par `assemble_er2_inputs.py`).
Une tache par session : un lecteur, une liste de cellules dans l'ordre de priorite du protocole (5.3). Session interactive, GPU T4, Internet active.
Inputs : le jeu `ER_LLM2_INPUTS`, le modele Kaggle du lecteur et, pour reprendre une session interrompue, l'archive de la session precedente.
Aucune inference sans `RUN = True`, qui vaut autorisation explicite de l'auteur pour ce protocole.""")
code(f"""# 1. Tache
READER = "Qwen2.5-3B-Instruct"   # ou "Llama-3.1-8B-Instruct"
CELLS = ["FrenchRoyalty/PPR", "DB100K/RELFIRST", "DB100K/PPR", "YAGO3-10/RELFIRST", "YAGO3-10/PPR",        # P1 a P5 : G1, N1, SA, SP
         "G0:FrenchRoyalty/PPR", "G0:DB100K/RELFIRST", "G0:DB100K/PPR", "G0:YAGO3-10/RELFIRST", "G0:YAGO3-10/PPR", "G0:FrenchRoyalty/RELFIRST"]   # P6 : G0 (protocole 5.3)
RUN = False                      # True seulement apres le go de l'auteur
MAX_SECONDS = 11 * 3600          # arret propre avant la limite de session ; reprendre avec l'archive
PREV = None                      # chemin d'une archive precedente attachee (dossier ER2_RUN), ou None
import os, sys, json, hashlib, subprocess, shutil, platform, zipfile, datetime
import importlib.metadata as md
from pathlib import Path
PROTOCOL_SHA = "{PSHA}"
HANDLES = {{"Qwen2.5-3B-Instruct": ("pengzhengcurtis/qwen2.5-3b-instruct/PyTorch/default/1", "qwen2"), "Llama-3.1-8B-Instruct": ("danbth/llama-3-1-8b-instruct/Transformers/default/1", "llama")}}
HANDLE, MTYPE = HANDLES[READER]
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
print(READER, CELLS, "RUN =", RUN)""")
code(f"""# 2. Jeu de donnees, manifeste, protocole
PNAME = "{PNAME}"
""" + """c = [p.parent for p in Path("/kaggle/input").rglob("MANIFEST_SHA256.txt") if (p.parent / PNAME).exists()]
assert len(c) == 1, f"ER_LLM2_INPUTS absent ou ambigu : {c}"
D = c[0]; MANIFEST_SHA = sha(D / "MANIFEST_SHA256.txt"); print("Dataset :", D, "manifeste", MANIFEST_SHA)
r = subprocess.run(["sha256sum", "-c", "--quiet", "MANIFEST_SHA256.txt"], cwd=D, capture_output=True, text=True)
assert r.returncode == 0, "fichier altere : " + r.stdout[-2000:]
PROTO = D / PNAME; assert sha(PROTO) == PROTOCOL_SHA, "protocole different du protocole gele"
CAMP = D / "campaign" / READER; IDENT = json.loads((CAMP / "CAMPAIGN_RUN_CONFIG.json").read_text())["identity"]; assert IDENT["handle"] == HANDLE
def task_dir(cell):
    g0 = cell.startswith("G0:"); kg, ret = cell.replace("G0:", "").split("/")
    return ("prompts_G0" if g0 else "prompts"), ("ER2_RUN_G0" if g0 else "ER2_RUN"), kg, ret
for cell in CELLS:
    base, _, kg, ret = task_dir(cell); assert (D / base / ret / kg / f"ef_prompts_{kg}.jsonl").exists(), cell
    assert (CAMP / f"campaign_answers_{kg}.jsonl").exists(), f"reponses de campagne absentes : {kg}"
print("identite :", IDENT)""")
code("""# 3. Espace de travail
W = Path("/kaggle/working/ER2_WORK"); W.mkdir(parents=True, exist_ok=True)
NS = W / "nsrag"; shutil.rmtree(NS, ignore_errors=True); NS.mkdir()
subprocess.run(["tar", "xzf", str(D / "packages" / "nsrag_v22.tar.gz.bin"), "-C", str(NS)], check=True); NSRAG = NS / "nsrag_v22"
T = W / "tools"; shutil.rmtree(T, ignore_errors=True); shutil.copytree(D / "tools", T)""")
code("""# 4. Environnement : versions de la campagne (avant tout import de torch)
EXP = {"torch": IDENT["torch"], "transformers": IDENT["transformers"], "bitsandbytes": IDENT["bitsandbytes"]}
def v(n):
    try: return md.version(n)
    except md.PackageNotFoundError: return None
if "torch" in sys.modules: raise RuntimeError("torch deja importe : redemarrer le kernel")
if v("torch") != EXP["torch"]:
    base, cuda = EXP["torch"].split("+", 1)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "--no-cache-dir", "--only-binary=:all:", f"torch=={base}", "--index-url", f"https://download.pytorch.org/whl/{cuda}"], check=True)
need = [f"{k}=={EXP[k]}" for k in ("transformers", "bitsandbytes") if v(k) != EXP[k]]
if need: subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "--no-cache-dir", *need], check=True)
if v("torchvision") is not None: subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "torchvision"], check=True)
ACT = {k: v(k) for k in EXP}; assert ACT == EXP, (ACT, EXP); print("versions :", ACT)""")
code("""# 5. GPU et modele
import torch
assert torch.cuda.is_available(); gpus = [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]; assert any("T4" in g for g in gpus), gpus
mc = sorted({p.parent for p in Path("/kaggle/input").rglob("config.json") if json.loads(p.read_text()).get("model_type") == MTYPE and any(p.parent.glob("*.safetensors"))})
assert len(mc) == 1, f"modele absent ou ambigu : {mc}"; MODEL = mc[0]
ENVRUN = dict(os.environ, NSRAG_PKG=str(NSRAG), NSRAG_MODEL_PATH=str(MODEL), NSRAG_QUANT="4bit", CUDA_VISIBLE_DEVICES="0", PYTHONPATH=str(NSRAG))
TRACE = {"reader": READER, "cells": CELLS, "python": sys.version, "platform": platform.platform(), "gpus": gpus, "versions": ACT, "model_path": str(MODEL),
         "model_config_sha256": sha(MODEL / "config.json"), "manifest_sha256": MANIFEST_SHA, "protocol_sha256": PROTOCOL_SHA}
print(gpus, MODEL)""")
code("""# 6. Inference (dossier horodate ; reprise depuis PREV ; refus en mode Batch)
assert RUN, "RUN=False : controles faits, aucune inference"
if os.environ.get("KAGGLE_KERNEL_RUN_TYPE", "") == "Batch": raise RuntimeError("mode Batch : inference refusee")
stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"); tag = "QWEN" if READER.startswith("Qwen") else "LLAMA"
OUT = Path("/kaggle/working") / f"ER2_{tag}_{stamp}"; OUT.mkdir()
if PREV:
    for sub in ("ER2_RUN", "ER2_RUN_G0"):
        if (Path(PREV) / sub).exists(): shutil.copytree(Path(PREV) / sub, OUT / sub)
    print("reprise depuis", PREV)     # PREV = dossier de l'archive precedente qui contient ER2_RUN et ER2_RUN_G0
LOG = OUT / "ER2.log"; t0 = datetime.datetime.now(datetime.timezone.utc); status = {}
with open(LOG, "a") as lf:
    for cell in CELLS:
        base, run, kg, ret = task_dir(cell)
        left = MAX_SECONDS - (datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds()
        if left <= 60: status[cell] = "non commence (budget)"; continue
        cmd = [sys.executable, "-I", str(T / "run_ef.py"), "--ef-root", str(D / base / ret), "--campaign-dir", str(CAMP), "--out", str(OUT / run / ret),
               "--nsrag-pkg", str(NSRAG), "--handle", HANDLE, "--protocol", str(PROTO), "--protocol-sha", PROTOCOL_SHA, "--go", "--kg", kg, "--max-seconds", str(int(left))]
        lf.write(f"START {cell} {datetime.datetime.now(datetime.timezone.utc).isoformat()}\\nCMD {' '.join(cmd)}\\n"); lf.flush()
        p = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, text=True, env=ENVRUN)
        lf.write(f"END {cell} {datetime.datetime.now(datetime.timezone.utc).isoformat()} RC {p.returncode}\\n"); lf.flush()
        assert p.returncode == 0, f"echec {cell} : voir {LOG}"
        status[cell] = "partiel" if "ARRET PARTIEL" in LOG.read_text().split(f"START {cell}")[-1] else "termine"
print(status); TRACE["status"] = status; (OUT / "RUNTIME_TRACE.json").write_text(json.dumps(TRACE, indent=1))""")
code("""# 7. Analyse des cellules dont G1 a SP sont complets (aucun LLM) ; G0 ajoute s'il est complet
def shas(f): return {json.loads(l)["sha"] for l in open(f, encoding="utf-8")}
def answered(files): 
    d = set()
    for f in files:
        if Path(f).exists(): d |= {json.loads(l)["sha"] for l in open(f, encoding="utf-8") if l.strip()}
    return d
for cell in [c for c in CELLS if not c.startswith("G0:")] + (["FrenchRoyalty/RELFIRST"] if "G0:FrenchRoyalty/RELFIRST" in CELLS else []):
    kg, ret = cell.split("/")
    camp = str(CAMP / f"campaign_answers_{kg}.jsonl")
    if cell == "FrenchRoyalty/RELFIRST":
        pr = [str(D / "erllm_v15" / "prompts" / "RELFIRST" / kg / f"ef_prompts_{kg}.jsonl")]; an = [str(D / "erllm_v15" / "answers" / READER / f"ef_answers_{kg}.jsonl")]
    else:
        pr = [str(D / "prompts" / ret / kg / f"ef_prompts_{kg}.jsonl")]; an = [str(OUT / "ER2_RUN" / ret / f"ef_answers_{kg}.jsonl")]
    have = answered([camp] + an)
    if not all(Path(p).exists() for p in pr) or not shas(pr[0]) <= have: print(cell, ": G1 a SP incomplets, cellule non analysee (regle 5.4)"); continue
    g0p = D / "prompts_G0" / ret / kg / f"ef_prompts_{kg}.jsonl"; g0a = OUT / "ER2_RUN_G0" / ret / f"ef_answers_{kg}.jsonl"
    if g0p.exists() and shas(g0p) <= answered([camp, str(g0a)]): pr.append(str(g0p)); an.append(str(g0a))
    cmd = [sys.executable, "-I", str(T / "er2_analyze.py"), "--kg", kg, "--retriever", ret, "--prompts", *pr, "--answers", *an, "--campaign-answers", camp,
           "--frozen-prompts", str(D / "frozen" / f"ic_prompts_{kg}.jsonl"), "--prompt-index", str(D / "build" / f"prompt_index_{kg}.jsonl"),
           "--metrics-py", str(T / "metrics_e2fc7112.py"), "--reader", READER, "--out", str(OUT / "ER2_ANALYSIS")]
    if (D / "a2" / f"ic_prompts_A2_{kg}.jsonl").exists(): cmd += ["--a2-prompts", str(D / "a2" / f"ic_prompts_A2_{kg}.jsonl")]
    if kg == "FrenchRoyalty": cmd += ["--flagged-qids", str(D / "flagged" / "ef_stratum_qids_FrenchRoyalty.json")]
    a = subprocess.run(cmd, capture_output=True, text=True); print(a.stdout[-2000:], a.stderr[-2000:]); assert a.returncode == 0, f"porte d'analyse : {cell}"
fam = sorted(str(p) for p in (OUT / "ER2_ANALYSIS").glob("ER2_ANALYSIS_*.json")) if (OUT / "ER2_ANALYSIS").exists() else []
if fam:
    a = subprocess.run([sys.executable, "-I", str(T / "er2_family.py"), str(OUT / "ER2_ANALYSIS" / "FAMILY.json"), *fam], capture_output=True, text=True); print(a.stdout[-4000:]); assert a.returncode == 0""")
code("""# 8. Archive telechargeable
man = "".join(f"{sha(f)}  {f.relative_to(OUT).as_posix()}\\n" for f in sorted(OUT.rglob("*")) if f.is_file() and f.name != "SHA256SUMS")
(OUT / "SHA256SUMS").write_text(man); ZP = Path("/kaggle/working") / f"{OUT.name}.zip"
with zipfile.ZipFile(ZP, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(OUT.rglob("*")):
        if f.is_file(): z.write(f, f"{OUT.name}/{f.relative_to(OUT).as_posix()}")
print(ZP.name, ZP.stat().st_size, sha(ZP))
from IPython.display import FileLink
os.chdir("/kaggle/working"); FileLink(ZP.name)""")
nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
json.dump(nb, open(sys.argv[2], "w"), indent=1, ensure_ascii=False); print("notebook", sys.argv[2], "protocole", PSHA)
