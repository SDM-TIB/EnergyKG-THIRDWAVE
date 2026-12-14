#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-V-lite (v1.1.1) : verification de l'implementation DeltaSHACL contre des recalculs complets, et mesure des couts (E-K). AUCUN LLM, lecture seule.
Compare, pour un echantillon deterministe des candidats REELS de la campagne (NATURAL_AUDIT_candidates_<KG>.csv) :
  fast    = ShapeAuditor.delta_new (code de campagne nsrag_v22, inchange)
  sparql  = reevaluation de TOUS les SELECT des shapes sur le graphe entier apres ajout du candidat, difference avec V(G)
  pyshacl = ShapeAuditor.delta_new_full (pySHACL sur toutes les cibles avant et apres ajout) ; seulement avec --pyshacl
Chaque comparaison (sparql, pyshacl) recoit l'une de trois issues : ACCORD (memes couples (shape, noeud focal) nouveaux), ECART, NON_VERIFIE (avec motif).
Motifs NON_VERIFIE : non_resolu (candidat dont un terme est absent du graphe : aucune methode ne l'evalue), timeout_fast, timeout_sparql, timeout_pyshacl,
  VG_desaccord (V(G) par SPARQL different de V(G) par pySHACL : comparaisons pySHACL bloquees), VG_pyshacl_timeout, pyshacl_non_execute (option absente), budget.
Taux d'accord = ACCORD / (ACCORD + ECART) ; couverture = (ACCORD + ECART) / echantillon prevu ; les deux sont rapportes.
Budget (--budget, secondes) : horloge murale depuis le debut du traitement du graphe, chargement et calculs initiaux compris. Il est verifie avant le calcul
  de V(G) par pySHACL et avant chaque candidat ; un appel en cours n'est interrompu que par le delai par appel (--call-timeout), applique a fast, sparql et pyshacl
  et au calcul de V(G) par pySHACL. Les candidats non traites par manque de budget sont rapportes NON_VERIFIE (budget).
Exclusion avant tirage des candidats non resolus (un terme absent du graphe charge : aucune methode ne peut les evaluer) ; ils sont comptes par strate.
  Si un candidat de l'echantillon s'avere non resolu a l'execution, il est NON_VERIFIE (non_resolu), jamais compte comme accord.
Exclusion des candidats deja dans le graphe : decidee par l'appartenance au graphe CHARGE (et non par la colonne in_complete_graph du CSV) ; les divergences
  entre le CSV et le graphe charge sont comptees et listees.
Strate d'un candidat apparaissant plusieurs fois : signale si au moins une ligne a le statut invalid ; sinon couvert si au moins une ligne a covered_relation=True ;
  sinon non couvert. Les candidats a statuts de campagne differents selon les lignes sont comptes (le graphe G_I differe d'un lot a l'autre).
Echantillon : par strate, tri lexical puis random.Random(seed).shuffle ; strate 1 = signales (au plus --n-flagged), strate 2 = couverts non signales (complement
  jusqu'a --n-total), strate 3 = non couverts (au plus --n-uncovered).
Latences : mediane = statistics.median (interpolee pour un effectif pair) ; 95e centile = rang le plus proche, element de rang ceil(0,95 n) dans l'ordre croissant.
Usage : python3 -I ev_lite.py --name KG --kg G.nt --shapes S.ttl --candidates NATURAL_AUDIT_candidates_KG.csv --nsrag-pkg PKG --out DIR
        [--pyshacl] [--n-flagged 100] [--n-total 200] [--n-uncovered 20] [--seed 42] [--call-timeout 1200] [--budget 14400]
Sorties : EV_<KG>.csv (une ligne par candidat de l'echantillon, ensembles complets en cas d'ECART), EV_<KG>.json (resume compact : nombres, couts, environnement),
  EV_<KG>_DIAGNOSTICS.json (listes completes, sans troncature : couples propres a V(G) SPARQL et a V(G) pySHACL, divergences CSV et graphe charge,
  candidats exclus deja dans le graphe, candidats non resolus, candidats a statuts de campagne multiples).
Code retour : 0 aucun ECART, 3 au moins un ECART, 2 entree invalide. Un code 0 ne dit rien de la couverture : lire le resume.
"""
import argparse, csv, hashlib, json, math, os, platform, random, signal, statistics, sys, time
import importlib.metadata as md

VERSION = "1.1.1"
class CallTimeout(Exception): pass
def _alarm(sig, frm): raise CallTimeout()

def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def ver(n):
    try: return md.version(n)
    except md.PackageNotFoundError: return None

def latency_stats(xs):
    if not xs: return {"n": 0, "moyenne_ms": None, "mediane_ms": None, "p95_ms": None, "max_ms": None}
    s = sorted(xs); k = max(1, math.ceil(0.95 * len(s)))
    return {"n": len(s), "moyenne_ms": round(sum(s) / len(s), 3), "mediane_ms": round(statistics.median(s), 3), "p95_ms": round(s[k - 1], 3), "max_ms": round(s[-1], 3)}

def with_timeout(fn, arg, seconds):
    """(resultat, ms) ou ("TIMEOUT", None)."""
    signal.signal(signal.SIGALRM, _alarm); signal.alarm(int(seconds)); t0 = time.perf_counter()
    try: r = fn(arg) if arg is not None else fn(); return r, (time.perf_counter() - t0) * 1000
    except CallTimeout: return "TIMEOUT", None
    finally: signal.alarm(0)

def classify_candidates(rows):
    """{fait: {"strate", "statuts"}} ; strate par priorite signale > couvert > non couvert."""
    acc = {}
    for r in rows:
        if int(r["rank"]) < 0 or not r["cand_subject"]: continue
        f = (r["cand_subject"], r["cand_relation"], r["cand_object"])
        d = acc.setdefault(f, {"statuts": set(), "covered": False, "csv_in_complete_graph": set()})
        d["statuts"].add(r["status"]); d["covered"] |= (r["covered_relation"] == "True"); d["csv_in_complete_graph"].add(r["in_complete_graph"] == "True")
    for f, d in acc.items():
        d["strate"] = "flagged" if "invalid" in d["statuts"] else ("covered" if d["covered"] else "uncovered")
    return acc

def draw_sample(cands, n_flagged, n_total, n_uncovered, seed):
    rng = random.Random(seed); strata = {}
    for s in ("flagged", "covered", "uncovered"):
        xs = sorted(f for f, d in cands.items() if d["strate"] == s); rng.shuffle(xs); strata[s] = xs
    sample = [("flagged", f) for f in strata["flagged"][:n_flagged]]
    sample += [("covered", f) for f in strata["covered"][:max(0, n_total - len(sample))]]
    sample += [("uncovered", f) for f in strata["uncovered"][:n_uncovered]]
    return sample, {k: len(v) for k, v in strata.items()}

def sparql_full(au, f):
    t = au._triple(f)
    if t is None: return {"status": "unresolved", "new": []}
    if t in au.rdf: return {"status": "valid", "new": []}
    b = au.violations(); au.rdf.add(t)
    try: after = {(s_, x) for s_ in au.queries for x in au._select(s_) if au._is_target(s_, x)}
    finally: au.rdf.remove(t)
    new = sorted(after - b); return {"status": "invalid" if new else "valid", "new": new}

def norm(r): return sorted(tuple(x) for x in r["new"])

def run_checks(au, sample, cands, use_pyshacl, call_timeout, budget, t_start, log=print):
    """Coeur de la comparaison (testable avec un auditeur factice). Renvoie (lignes, info)."""
    info = {"pyshacl_bloque": None, "V_G_pyshacl_s": None, "V_G_pyshacl_egal_V_G_sparql": None}
    base = au.violations()
    py_block = None if use_pyshacl else "pyshacl_non_execute"
    if use_pyshacl:
        if time.time() - t_start > budget: py_block = "budget"
        else:
            bp, ms = with_timeout(au.violations_pyshacl, None, call_timeout)
            if bp == "TIMEOUT": py_block = "VG_pyshacl_timeout"
            else:
                info["V_G_pyshacl_s"] = round(ms / 1000, 2); info["V_G_pyshacl_egal_V_G_sparql"] = (bp == base)
                if bp != base:
                    py_block = "VG_desaccord"; info["VG_diagnostic"] = {"seulement_sparql": sorted(map(list, base - bp)), "seulement_pyshacl": sorted(map(list, bp - base)), "n_sparql": len(base), "n_pyshacl": len(bp)}
    info["pyshacl_bloque"] = py_block
    out, lat = [], {"fast": [], "sparql": [], "pyshacl": []}
    for i, (stratum, f) in enumerate(sample):
        row = {"strate": stratum, "sujet": f[0], "relation": f[1], "objet": f[2], "statut_campagne": "|".join(sorted(cands[f]["statuts"])), "statut_fast": None,
               "sparql": None, "motif_sparql": "", "pyshacl": None, "motif_pyshacl": "", "ms_fast": None, "ms_sparql": None, "ms_pyshacl": None, "nouveaux_fast": "", "nouveaux_sparql": "", "nouveaux_pyshacl": "", "accord_statut_campagne": ""}
        def nv(m_s, m_p=None):
            row["sparql"] = "NON_VERIFIE"; row["motif_sparql"] = m_s; row["pyshacl"] = "NON_VERIFIE"; row["motif_pyshacl"] = m_p or (py_block or m_s)
        if time.time() - t_start > budget:
            nv("budget", "budget"); out.append(row); continue
        fast, ms_f = with_timeout(au.delta_new, f, call_timeout)
        if fast == "TIMEOUT":
            nv("timeout_fast", py_block or "timeout_fast"); out.append(row); continue
        row["statut_fast"] = fast["status"]; row["ms_fast"] = round(ms_f, 3); lat["fast"].append(ms_f); row["nouveaux_fast"] = json.dumps(norm(fast))
        if fast["status"] == "unresolved":
            nv("non_resolu", py_block or "non_resolu"); out.append(row); continue
        camp = "invalid" if "invalid" in cands[f]["statuts"] else "valid"; row["accord_statut_campagne"] = (fast["status"] == camp)
        sp, ms_s = with_timeout(lambda x: sparql_full(au, x), f, call_timeout)
        if sp == "TIMEOUT": row["sparql"] = "NON_VERIFIE"; row["motif_sparql"] = "timeout_sparql"
        else:
            row["ms_sparql"] = round(ms_s, 3); lat["sparql"].append(ms_s)
            row["sparql"] = "ACCORD" if norm(sp) == norm(fast) else "ECART"
            if row["sparql"] == "ECART": row["nouveaux_sparql"] = json.dumps(norm(sp))
        if py_block: row["pyshacl"] = "NON_VERIFIE"; row["motif_pyshacl"] = py_block
        elif time.time() - t_start > budget: row["pyshacl"] = "NON_VERIFIE"; row["motif_pyshacl"] = "budget"
        else:
            py, ms_p = with_timeout(au.delta_new_full, f, call_timeout)
            if py == "TIMEOUT": row["pyshacl"] = "NON_VERIFIE"; row["motif_pyshacl"] = "timeout_pyshacl"
            else:
                row["ms_pyshacl"] = round(ms_p, 3); lat["pyshacl"].append(ms_p)
                row["pyshacl"] = "ACCORD" if norm(py) == norm(fast) else "ECART"
                if row["pyshacl"] == "ECART": row["nouveaux_pyshacl"] = json.dumps(norm(py))
        out.append(row); log(f"{i + 1}/{len(sample)} {stratum} fast={fast['status']} sparql={row['sparql']} pyshacl={row['pyshacl']} {row['motif_pyshacl']} ({time.time() - t_start:.0f} s)")
    info["latences"] = {k: latency_stats(v) for k, v in lat.items()}
    return out, info

def summarize(out, n_planned):
    res = {}
    for ref in ("sparql", "pyshacl"):
        d = {}
        for s in ("flagged", "covered", "uncovered", "total"):
            rs = [r for r in out if s == "total" or r["strate"] == s]
            a = sum(1 for r in rs if r[ref] == "ACCORD"); e = sum(1 for r in rs if r[ref] == "ECART")
            mot = {}
            for r in rs:
                if r[ref] == "NON_VERIFIE": mot[r["motif_" + ref]] = mot.get(r["motif_" + ref], 0) + 1
            d[s] = {"echantillon": len(rs), "ACCORD": a, "ECART": e, "NON_VERIFIE": sum(mot.values()), "motifs_non_verifie": mot,
                    "taux_accord_sur_verifies": (round(a / (a + e), 4) if a + e else None), "couverture": (round((a + e) / len(rs), 4) if rs else None)}
        res[ref] = d
    res["echantillon_prevu"] = n_planned
    return res

def main():
    ap = argparse.ArgumentParser()
    for k in ("name", "kg", "shapes", "candidates", "nsrag-pkg", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--pyshacl", action="store_true"); ap.add_argument("--n-flagged", type=int, default=100); ap.add_argument("--n-total", type=int, default=200)
    ap.add_argument("--n-uncovered", type=int, default=20); ap.add_argument("--seed", type=int, default=42); ap.add_argument("--call-timeout", type=int, default=1200); ap.add_argument("--budget", type=int, default=14400)
    a = ap.parse_args(); t_start = time.time()
    for p in (a.kg, a.shapes, a.candidates):
        if not os.path.isfile(p): print("ENTREE ABSENTE", p); sys.exit(2)
    rows = list(csv.DictReader(open(a.candidates, encoding="utf-8")))
    need = {"rank", "cand_subject", "cand_relation", "cand_object", "status", "covered_relation", "in_complete_graph"}
    if not rows or not need <= set(rows[0].keys()): print("COLONNES ABSENTES", sorted(need - set(rows[0].keys() if rows else ()))); sys.exit(2)
    sys.path.insert(0, a.nsrag_pkg)
    import rdflib
    from nsrag.constraints import ShapeAuditor
    os.makedirs(a.out, exist_ok=True)
    cost = {}
    t = time.perf_counter(); data = rdflib.Graph(); data.parse(a.kg, format="nt"); cost["chargement_graphe_s"] = round(time.perf_counter() - t, 2)
    shapes = rdflib.Graph(); shapes.parse(a.shapes, format="turtle")
    t = time.perf_counter(); au = ShapeAuditor(data, shapes); cost["construction_auditeur_s"] = round(time.perf_counter() - t, 2)
    del data
    t = time.perf_counter(); base = au.violations(); cost["V_G_sparql_s"] = round(time.perf_counter() - t, 2)
    cost["triplets"] = len(au.rdf); cost["V_G_couples"] = len(base); cost["shapes"] = sorted(au.queries)
    # candidats : exclusion selon le graphe CHARGE, divergences avec le CSV
    cands = classify_candidates(rows); unresolved = set(); in_graph, div = set(), {"csv_absent_mais_dans_le_graphe": [], "csv_present_mais_absent_du_graphe": [], "csv_contradictoire": []}
    for f, d in cands.items():
        t3 = au._triple(f); present = t3 is not None and t3 in au.rdf
        if t3 is None: unresolved.add(f)
        if present: in_graph.add(f)
        if len(d["csv_in_complete_graph"]) > 1: div["csv_contradictoire"].append(list(f))
        elif present and d["csv_in_complete_graph"] == {False}: div["csv_absent_mais_dans_le_graphe"].append(list(f))
        elif not present and d["csv_in_complete_graph"] == {True}: div["csv_present_mais_absent_du_graphe"].append(list(f))
    pool = {f: d for f, d in cands.items() if f not in in_graph and f not in unresolved}
    sample, avail = draw_sample(pool, a.n_flagged, a.n_total, a.n_uncovered, a.seed)
    out, info = run_checks(au, sample, cands, a.pyshacl, a.call_timeout, a.budget, t_start, log=lambda m: print(f"[{a.name}] {m}", flush=True))
    cols = ["strate", "sujet", "relation", "objet", "statut_campagne", "statut_fast", "accord_statut_campagne", "sparql", "motif_sparql", "pyshacl", "motif_pyshacl",
            "ms_fast", "ms_sparql", "ms_pyshacl", "nouveaux_fast", "nouveaux_sparql", "nouveaux_pyshacl"]
    with open(os.path.join(a.out, f"EV_{a.name}.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); [w.writerow(r) for r in out]
    comp = summarize(out, len(sample))
    acc_c = [r["accord_statut_campagne"] for r in out if r["accord_statut_campagne"] != ""]
    summ = {"kg": a.name, "version_outil": VERSION, "statut": "verification d'implementation, descriptive ; graphe complet, pas G_I ; aucune nouveaute algorithmique revendiquee",
            "candidats_uniques": len(cands), "exclus_deja_dans_le_graphe_charge": len(in_graph), "exclus_non_resolus": len(unresolved), "exclus_non_resolus_par_strate": {k: sum(1 for f in unresolved if cands[f]["strate"] == k) for k in ("flagged", "covered", "uncovered")}, "divergences_csv_graphe": {k: len(v) for k, v in div.items()}, "diagnostics_complets": f"EV_{a.name}_DIAGNOSTICS.json",
            "candidats_a_statuts_de_campagne_multiples": sum(1 for d in cands.values() if len(d["statuts"]) > 1),
            "disponibles_par_strate": avail, "comparaisons": comp, "pyshacl_bloque": info["pyshacl_bloque"], "VG_desaccord_nombres": ({k: (len(v) if isinstance(v, list) else v) for k, v in info["VG_diagnostic"].items()} if info.get("VG_diagnostic") else None),
            "accord_statut_campagne_descriptif": {"evalues": len(acc_c), "accords": sum(1 for x in acc_c if x)},
            "couts_E_K": dict(cost, V_G_pyshacl_s=info["V_G_pyshacl_s"], V_G_pyshacl_egal_V_G_sparql=info["V_G_pyshacl_egal_V_G_sparql"], latences=info["latences"], duree_totale_s=round(time.time() - t_start, 1)),
            "parametres": {k: getattr(a, k) for k in ("seed", "n_flagged", "n_total", "n_uncovered", "call_timeout", "budget", "pyshacl")},
            "entrees_sha256": {"kg": sha(a.kg), "shapes": sha(a.shapes), "candidats": sha(a.candidates), "constraints.py": sha(os.path.join(a.nsrag_pkg, "nsrag", "constraints.py")), "ev_lite.py": sha(os.path.abspath(__file__))},
            "environnement": {"python": platform.python_version(), "plateforme": platform.platform(), "cpu": os.cpu_count(), "rdflib": ver("rdflib"), "pyshacl": ver("pyshacl")}}
    diag = {"kg": a.name, "version_outil": VERSION, "VG_desaccord": info.get("VG_diagnostic"), "divergences_csv_graphe": {k: sorted(v) for k, v in div.items()},
            "exclus_deja_dans_le_graphe_charge": sorted(map(list, in_graph)), "exclus_non_resolus": sorted(map(list, unresolved)),
            "candidats_a_statuts_de_campagne_multiples": sorted([list(f), sorted(d["statuts"])] for f, d in cands.items() if len(d["statuts"]) > 1)}
    dp = os.path.join(a.out, f"EV_{a.name}_DIAGNOSTICS.json"); json.dump(diag, open(dp, "w"), indent=1, ensure_ascii=False)
    summ["diagnostics_sha256"] = sha(dp)
    json.dump(summ, open(os.path.join(a.out, f"EV_{a.name}.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in summ.items() if k != "entrees_sha256"}, indent=1, ensure_ascii=False))
    ecarts = comp["sparql"]["total"]["ECART"] + comp["pyshacl"]["total"]["ECART"]
    sys.exit(3 if ecarts else 0)

if __name__ == "__main__":
    main()
