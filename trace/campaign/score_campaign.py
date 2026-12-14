#!/usr/bin/env python3
"""Scoring of the CoNSRAG-IC campaign. NO LLM, NO graph. Strictly separate from generation (run_campaign.py).
Usage: python3 -I score_campaign.py G6_OUT_DIR CAMPAIGN_OUT_DIR BUILD_DIR NSRAG_PKG OUT_DIR --family FAMILY_CONFIRMATORY_v1.5.json --g5-dir G3G5_OUT_DIR [--max-new-tokens 128] [--arms G1,N1,...]
 BUILD_DIR holds prompt_index_<KG>.jsonl (v24 build; field 'hard' = masked expected answer, same for all conditions of a qid).
Steps: (1) completeness: every sha of every ic_prompts row has a recorded response (else exit 2, nothing else is computed);
(2) Hits@Hard = norm(hard) in parse(response) (nsrag.v24_analysis.norm/parse, unchanged);
(3) per-arm descriptives (UNKNOWN, empty, truncated = out_tokens >= max_new_tokens), never filtered;
(4) paired differences per question for the frozen family -> CONTRASTS_CONFIRMATORY.json (input of classify_contrasts.py) and for secondary contrasts -> CONTRASTS_SECONDARY.json.
Writes SCORES_<KG>.csv, SCORING_REPORT.json (with sha256 of the family file and of every input)."""
import sys, os, json, csv, hashlib, collections, glob
a = [x for x in sys.argv[1:] if not x.startswith("--")]; opts = sys.argv[1:]
opt = lambda f, d=None: opts[opts.index(f) + 1] if f in opts else d
g6, camp, build, pkg, out = [os.path.expanduser(x) for x in a[:5]]
fam_p = os.path.expanduser(opt("--family")); MNT = int(opt("--max-new-tokens", 128))
sys.path.insert(0, pkg); from nsrag.v24_analysis import norm, parse
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
fam = json.load(open(fam_p)); os.makedirs(out, exist_ok=True)
def find_strata(root, kg):   # semantic_stratum_qids as frozen by the G5 audit (protocol 13.2); searched recursively in the G3G5 outputs of this KG
    found = []
    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "semantic_stratum_qids" and isinstance(v, list): found.append(v)
                else: walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    for dp, _, fs in os.walk(root):
        if kg in dp:
            for fn in fs:
                if fn.endswith(".json"):
                    try: walk(json.load(open(os.path.join(dp, fn), encoding="utf-8")))
                    except Exception: pass
    u = {tuple(sorted(map(str, x))) for x in found}; assert len(u) == 1, f"{kg}: {len(u)} distinct semantic_stratum_qids lists found (expected exactly 1)"
    return set(u.pop())
G5 = os.path.expanduser(opt("--g5-dir"))
KGS = ("FrenchRoyalty", "YAGO3-10", "DB100K"); rep = {"family_file_sha256": sha(fam_p), "per_kg": {}}
C, S = {}, {}   # confirmatory / secondary contrasts
def paired(rows, A, B, want):   # rows: {(qid,arm): (sha, hit)} for vis m
    qids = sorted({q for q, _ in rows}); ex, al = [], []
    for q in qids:
        if (q, A) in rows and (q, B) in rows:
            d = rows[q, A][1] - rows[q, B][1]; al.append(d)
            if rows[q, A][0] != rows[q, B][0]: ex.append(d)
    return ex, al
bad = False; bad_late = []
for kg in KGS:
    pr = [json.loads(l) for l in open(f"{g6}/ic_prompts_{kg}.jsonl", encoding="utf-8")]
    if opt("--arms"): pr = [r for r in pr if r["arm"] in set(opt("--arms").split(","))]      # R1 (second reader): only the arms that were run
    resp = {}; ap = f"{camp}/campaign_answers_{kg}.jsonl"
    ndup = ncontra = nlines = 0
    for l in open(ap, encoding="utf-8"):
        if not l.strip(): continue
        r = json.loads(l); nlines += 1
        if r["sha"] in resp:
            ndup += 1; ncontra += int(resp[r["sha"]]["response"] != r["response"])
        resp[r["sha"]] = r
    rep["per_kg"].setdefault(kg, {}).update(answer_lines=nlines, duplicate_shas=ndup, contradictory_duplicates=ncontra)
    if ncontra: bad = True; rep["per_kg"][kg]["fatal"] = "contradictory duplicate answers"; continue
    need = {r["sha"] for r in pr if r["vis"] == "m"} | ({r["sha"] for r in pr if r["vis"] == "v"} if any(r["sha"] in resp for r in pr if r["vis"] == "v") else set())
    miss = need - set(resp); rep["per_kg"][kg].update({"rows": len(pr), "unique_needed": len(need), "answered": len(need & set(resp)), "missing": len(miss), "answers_file_sha256": sha(ap), "ic_prompts_sha256": sha(f"{g6}/ic_prompts_{kg}.jsonl"), "prompt_index_sha256": sha(f"{build}/prompt_index_{kg}.jsonl")})
    if miss: bad = True; continue
    hard = {}
    # prompt_index has one row per v24 condition: cond ending in 'm' = MASKED prompt (hard = masked id, the one scored here), 'v' = VISIBLE-names prompt (hard = real name; identical to the masked one only for value answers).
    pi_qids, hard_conflict, vis_differs, no_m, hv = set(), [], 0, set(), {}
    for l in open(f"{build}/prompt_index_{kg}.jsonl", encoding="utf-8"):
        r = json.loads(l); pi_qids.add(r["qid"]); kind = str(r["cond"])[-1:]
        if kind == "m":
            if r["qid"] in hard and hard[r["qid"]] != r["hard"]: hard_conflict.append(r["qid"])
            hard.setdefault(r["qid"], r["hard"])
        elif kind == "v": hv.setdefault(r["qid"], set()).add(r["hard"])
        else: hard_conflict.append(r["qid"])   # unknown condition kind
    vis_differs = sum(1 for q, h in hv.items() if q in hard and h != {hard[q]})
    rep["per_kg"][kg].update(hard_from="rows with cond ending 'm' (masked)", vis_rows_hard_differs_from_masked_qids=vis_differs, vis_multi_valued_qids=sum(1 for h in hv.values() if len(h) > 1))
    if vis_differs == 0 and hv: rep["per_kg"][kg]["warning_vis_hard_never_differs"] = "unexpected (masking should change names)"
    ic_qids = {r["qid"] for r in pr}; armsq = collections.defaultdict(set)
    for r in pr: armsq[r["qid"]].add((r["arm"], r["vis"]))
    arm_sets = collections.Counter(frozenset(a_ for a_, v_ in x if v_ == "m") for x in armsq.values())
    rep["per_kg"][kg].update(hard_conflicts=len(hard_conflict), empty_hard=sum(1 for v in hard.values() if not str(v).strip()), qids_ic_prompts=len(ic_qids), qids_prompt_index=len(pi_qids), qids_ic_not_in_index=len(ic_qids - pi_qids), qids_index_not_in_ic=len(pi_qids - ic_qids),
                              qids_missing_G1_or_N1_or_SA_or_SP_m=sum(1 for x in armsq.values() if not {"G1", "N1", "SA", "SP"} <= {a_ for a_, v_ in x if v_ == "m"}), arm_set_patterns_m={"+".join(sorted(k)): v for k, v in arm_sets.items()})
    if hard_conflict or rep["per_kg"][kg]["empty_hard"] or ic_qids - pi_qids or rep["per_kg"][kg]["qids_missing_G1_or_N1_or_SA_or_SP_m"]: bad = True; rep["per_kg"][kg]["fatal"] = "hard/qid coherence"; continue
    nohard = sorted({r["qid"] for r in pr} - set(hard))  # qids without a masked (m) row; rep["per_kg"][kg]["qids_without_hard"] = len(nohard)
    if nohard: bad = True; continue
    rows, desc = {}, collections.defaultdict(lambda: collections.Counter())
    with open(f"{out}/SCORES_{kg}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["qid", "arm", "vis", "sha", "hit", "unknown", "empty", "truncated", "out_tokens", "n_answers"])
        for r in pr:
            if r["sha"] not in resp: continue
            x = resp[r["sha"]]; t = str(x["response"] or ""); hit = int(norm(hard[r["qid"]]) in parse(t))
            unk, emp, trunc = int(t.strip().upper().startswith("UNKNOWN")), int(not t.strip()), int(x.get("out_tokens", 0) >= MNT)
            w.writerow([r["qid"], r["arm"], r["vis"], r["sha"], hit, unk, emp, trunc, x.get("out_tokens", 0), len(parse(t))])
            k = (r["arm"], r["vis"]); desc[k].update(n=1, hit=hit, unknown=unk, empty=emp, truncated=trunc)
            if r["vis"] == "m": rows[r["qid"], r["arm"]] = (r["sha"], hit)
    rep["per_kg"][kg]["by_arm_vis"] = {f"{a_}/{v_}": {**dict(c), "hit_rate": round(c["hit"] / c["n"], 4), "truncated_rate": round(c["truncated"] / c["n"], 4)} for (a_, v_), c in sorted(desc.items())}
    strata = find_strata(G5, kg); rep["per_kg"][kg]["semantic_stratum_qids"] = len(strata)
    _gr = glob.glob(os.path.join(os.path.dirname(os.path.abspath(g6)), f"gate_report_{kg}_*.json")) ; _pa = json.load(open(f"{g6}/G6_PROMPT_AUDIT_{kg}.json"))
    sha_sa_sp = {q for q in ic_qids if (q, "SA") in rows and (q, "SP") in rows and rows[q, "SA"][0] != rows[q, "SP"][0]}
    # Protocol 13.2/17.2: the confirmatory estimand of SA-SP is the mean over the SEMANTIC STRATUM (>=1 candidate with status invalid), NOT over the qids whose SA and SP prompts differ.
    # A stratum qid can have SA == SP if the global status permutation maps its invalid status onto another invalid one: its paired difference is exactly 0 and it stays in the estimand. Reported, never removed.
    ptxt = {(r["qid"], r["arm"]): r["prompt"] for r in pr if r["vis"] == "m" and r["arm"] in ("SA", "SP")}
    ident = sorted(strata - sha_sa_sp)
    rep["per_kg"][kg].update(stratum_declared_by_g6_audit=_pa.get("qids_in_semantic_stratum"), stratum_subset_of_ic_qids=strata <= ic_qids, stratum_n=len(strata), stratum_with_SA_prompt_differs_from_SP=len(strata & sha_sa_sp), stratum_with_SA_equal_SP=len(ident),
        stratum_SA_equal_SP_qids=[{"qid": q, "sha_SA": rows[q, "SA"][0], "sha_SP": rows[q, "SP"][0], "status_labels_SA": [ln.strip()[:200] for ln in ptxt[q, "SA"].splitlines() if "CONSTRAINT_STATUS=" in ln][:12], "status_labels_SP": [ln.strip()[:200] for ln in ptxt[q, "SP"].splitlines() if "CONSTRAINT_STATUS=" in ln][:12]} for q in ident[:20]])
    if not (strata <= ic_qids and len(strata) == _pa.get("qids_in_semantic_stratum")): bad_late.append(kg)
    PAIRS = [("SA", "N1"), ("SA", "SP"), ("N1", "G1"), ("N1", "PL"), ("N1", "PS"), ("SA", "PL"), ("SA", "PS")]
    if any(a_ == "G0" for (_, a_) in rows): PAIRS += [("G0", "G1"), ("O", "N1"), ("O", "G1"), ("G0", "N1")]                       # Amendment A2: descriptive, never in the confirmatory family
    if any(a_ == "G1v24" for (_, a_) in rows): PAIRS += [("G1v24", "G1"), ("N1v24", "N1"), ("N1v24", "G1v24")]                    # bridge: v24 system text vs v1.4 text, same questions
    for A, B in PAIRS:
        ex, al = paired(rows, A, B, None)
        if (A, B) == ("SA", "SP"):   # confirmatory estimand = mean over the semantic stratum (17.2); the sha-differing set is reported as exposure only
            st = [rows[q, "SA"][1] - rows[q, "SP"][1] for q in sorted(strata) if (q, "SA") in rows and (q, "SP") in rows]; rep["per_kg"][kg]["SA-SP_stratum_n"] = len(st); ex_sha = ex; ex = st
            S[key + ":stratum_only_sha_differs"] = {"d": [rows[q, "SA"][1] - rows[q, "SP"][1] for q in sorted(strata & sha_sa_sp)]}
        key = f"{kg}:{A}-{B}"
        rep["per_kg"][kg].setdefault("contrasts", {})[f"{A}-{B}"] = {"n_exposed": len(ex), "n_all": len(al), "mean_exposed": (sum(ex) / len(ex)) if ex else None, "mean_all": (sum(al) / len(al)) if al else None}
        if key in fam["family"]: C[key] = {"d": ex, "population": "exposed", "n_all": len(al)}
        S[key + ":exposed"] = {"d": ex}; ((A, B) == ("SA", "SP")) and S.__setitem__(key + ":sha_differs", {"d": ex_sha}); S[key + ":all"] = {"d": al}
if bad:
    json.dump(rep, open(f"{out}/SCORING_REPORT.json", "w"), indent=1); print("INCOMPLETE: see SCORING_REPORT.json (nothing scored)"); sys.exit(2)
rep["input_sha256"] = {"score_campaign.py": sha(os.path.abspath(__file__)), "nsrag/v24_analysis.py": sha(os.path.join(pkg, "nsrag", "v24_analysis.py")), "family": sha(fam_p), "g5_json_files": {os.path.relpath(os.path.join(dp, fn), G5): sha(os.path.join(dp, fn)) for dp, _, fs in os.walk(G5) for fn in sorted(fs) if fn.endswith(".json")}}
rep["stratum_check_failed"] = bad_late
if bad_late:
    json.dump(rep, open(f"{out}/SCORING_REPORT.json", "w"), indent=1, ensure_ascii=False); print("STRATUM CHECK FAILED:", bad_late, "(see SCORING_REPORT.json)"); sys.exit(3)
miss_f = [k for k in fam["family"] if k not in C]; assert not miss_f, f"family contrasts not computable: {miss_f}"
small = {k: len(v["d"]) for k, v in C.items() if len(v["d"]) < fam["min_n_for_classification"]}
rep["family_small_n"] = small
json.dump({"family": fam["family"], "contrasts": {k: {"d": v["d"]} for k, v in C.items()}}, open(f"{out}/CONTRASTS_CONFIRMATORY.json", "w"))
json.dump({"family": [], "contrasts": S}, open(f"{out}/CONTRASTS_SECONDARY.json", "w"))
json.dump(rep, open(f"{out}/SCORING_REPORT.json", "w"), indent=1, ensure_ascii=False)
print("SCORED. family n:", {k: len(v["d"]) for k, v in C.items()}, "| small:", small)
