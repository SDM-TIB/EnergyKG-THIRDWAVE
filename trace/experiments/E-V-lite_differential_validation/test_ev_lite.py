#!/usr/bin/env python3
# Tests (aucun LLM) : NSRAG_PKG=<nsrag_v22> python3 -I test_ev_lite.py
import csv, json, os, subprocess, sys, tempfile, time
here = os.path.dirname(os.path.abspath(__file__)); PKG = os.environ["NSRAG_PKG"]
sys.path.insert(0, here); import ev_lite as E
NS = "http://t.org/"
SH = f"""@prefix ex: <{NS}> . @prefix sh: <http://www.w3.org/ns/shacl#> .
ex:FatherWithChild a sh:NodeShape ; sh:targetClass ex:Person ; sh:sparql [ sh:select \"\"\"
 SELECT $this WHERE {{ $this <{NS}child> ?c . ?c <{NS}mother> ?m . FILTER EXISTS {{ $this <{NS}spouse> ?m . }} }} \"\"\" ] ."""
facts = [("a", "spouse", "m"), ("a", "child", "k"), ("b", "child", "k2"), ("b", "spouse", "m2"), ("x", "knows", "y"), ("k3", "mother", "m3")]
people = "a b m k k2 m2 k3 m3 x y z".split()
COLS = ["set", "qid", "rank", "cand_subject", "cand_relation", "cand_object", "status", "covered_relation", "in_complete_graph"]
def run(t, rows, extra=()):
    with open(f"{t}/g.nt", "w") as g:
        for p in people: g.write(f"<{NS}{p}> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <{NS}Person> .\n")
        for s, p, o in facts: g.write(f"<{NS}{s}> <{NS}{p}> <{NS}{o}> .\n")
    open(f"{t}/s.ttl", "w").write(SH); csv.writer(open(f"{t}/c.csv", "w", newline="")).writerows([COLS] + rows)
    r = subprocess.run([sys.executable, "-I", f"{here}/ev_lite.py", "--name", "T", "--kg", f"{t}/g.nt", "--shapes", f"{t}/s.ttl", "--candidates", f"{t}/c.csv",
                        "--nsrag-pkg", PKG, "--out", f"{t}/o", *extra], capture_output=True, text=True)
    return r, (json.load(open(f"{t}/o/EV_T.json")) if os.path.exists(f"{t}/o/EV_T.json") else None), (list(csv.DictReader(open(f"{t}/o/EV_T.csv"))) if os.path.exists(f"{t}/o/EV_T.csv") else None)
# 1. bout en bout : signale reel, couvert, deja dans le graphe, non couvert, non resolu, doublon a statuts differents, divergence CSV/graphe
with tempfile.TemporaryDirectory() as t:
    rows = [["EXT", "q1", "0", "k", "mother", "m", "invalid", "True", "False"],
            ["RND", "q1b", "0", "k", "mother", "m", "valid", "True", "False"],     # meme fait, autre lot, autre statut : priorite signale
            ["EXT", "q2", "0", "k2", "mother", "z", "valid", "True", "False"],
            ["EXT", "q3", "0", "a", "spouse", "m", "valid", "True", "True"],       # dans le graphe : exclu
            ["EXT", "q3b", "0", "b", "spouse", "m2", "valid", "True", "False"],    # dans le graphe mais le CSV dit False : exclu, divergence journalisee
            ["EXT", "q4", "0", "x", "knows", "z", "valid", "False", "False"],
            ["EXT", "q6", "0", "zz9", "mother", "m", "unresolved", "True", "False"],  # terme absent du graphe : NON_VERIFIE non_resolu
            ["EXT", "q5", "-1", "", "", "", "none", "False", "False"]]
    r, s, out = run(t, rows, ("--pyshacl",))
    assert r.returncode == 0, r.stdout[-2500:] + r.stderr[-2500:]
    assert s["exclus_deja_dans_le_graphe_charge"] == 2 and s["divergences_csv_graphe"]["csv_absent_mais_dans_le_graphe"] == 1, s["divergences_csv_graphe"]
    assert s["candidats_a_statuts_de_campagne_multiples"] == 1 and s["exclus_non_resolus"] == 1 and s["exclus_non_resolus_par_strate"]["covered"] == 1
    sp, py = s["comparaisons"]["sparql"], s["comparaisons"]["pyshacl"]
    assert sp["total"]["ACCORD"] == 3 and sp["total"]["ECART"] == 0 and sp["total"]["NON_VERIFIE"] == 0, sp["total"]
    assert py["total"]["ACCORD"] == 3 and py["total"]["NON_VERIFIE"] == 0 and sp["total"]["taux_accord_sur_verifies"] == 1.0 and sp["total"]["couverture"] == 1.0, py["total"]
    fl = [x for x in out if x["strate"] == "flagged"]; assert len(fl) == 1 and fl[0]["statut_fast"] == "invalid" and json.loads(fl[0]["nouveaux_fast"]) == [["FatherWithChild", "a"]]
    assert s["couts_E_K"]["V_G_pyshacl_egal_V_G_sparql"] is True and s["pyshacl_bloque"] is None and s["VG_desaccord_nombres"] is None
    d = json.load(open(f"{t}/o/EV_T_DIAGNOSTICS.json")); import hashlib
    assert hashlib.sha256(open(f"{t}/o/EV_T_DIAGNOSTICS.json", "rb").read()).hexdigest() == s["diagnostics_sha256"]
    assert d["divergences_csv_graphe"]["csv_absent_mais_dans_le_graphe"] == [["b", "spouse", "m2"]] and d["exclus_non_resolus"] == [["zz9", "mother", "m"]]
    assert sorted(map(tuple, d["exclus_deja_dans_le_graphe_charge"])) == [("a", "spouse", "m"), ("b", "spouse", "m2")] and d["candidats_a_statuts_de_campagne_multiples"] == [[["k", "mother", "m"], ["invalid", "valid"]]]
    # sans --pyshacl : comparaison pySHACL rapportee NON_VERIFIE, jamais comme accord
    r, s, out = run(t, rows)
    assert r.returncode == 0 and s["comparaisons"]["pyshacl"]["total"]["ACCORD"] == 0 and s["comparaisons"]["pyshacl"]["total"]["motifs_non_verifie"].get("pyshacl_non_execute") == 3
    # budget nul : tout NON_VERIFIE (budget), code 0 mais couverture nulle
    r, s, out = run(t, rows, ("--pyshacl", "--budget", "0"))
    assert r.returncode == 0 and s["comparaisons"]["sparql"]["total"]["motifs_non_verifie"] == {"budget": 3} and s["comparaisons"]["sparql"]["total"]["couverture"] == 0.0, s["comparaisons"]
# 2. auditeurs factices : V(G) en desaccord, delai sur fast, ECART detecte
class Fake:
    def __init__(self, vg=None, vgp=None, fast_sleep=0, fast_new=(), full_new=()):
        self.rdf = set(); self.queries = {"S": ""}; self._vg = set(vg or {("S", "a")}); self._vgp = set(vgp if vgp is not None else self._vg)
        self.fast_sleep = fast_sleep; self.fast_new = list(fast_new); self.full_new = list(full_new)
    def _triple(self, f): return f
    def violations(self): return self._vg
    def violations_pyshacl(self): return self._vgp
    def _select(self, s): return {x for _, x in self._vg | set(self.full_new)} if any(t in self.rdf for t in [("k", "mother", "m")]) else {x for _, x in self._vg}
    def _is_target(self, s, x): return True
    def delta_new(self, f):
        time.sleep(self.fast_sleep); return {"status": "invalid" if self.fast_new else "valid", "new": self.fast_new}
    def delta_new_full(self, f): return {"status": "invalid" if self.full_new else "valid", "new": self.full_new}
cands = {("k", "mother", "m"): {"statuts": {"invalid"}, "strate": "flagged"}}
smp = [("flagged", ("k", "mother", "m"))]
big = {("S", "a")} | {("S", f"x{i:03d}") for i in range(50)}       # 50 couples propres a pySHACL : aucune troncature
out, info = E.run_checks(Fake(vgp=big), smp, cands, True, 30, 1000, time.time(), log=lambda m: None)
assert info["pyshacl_bloque"] == "VG_desaccord" and out[0]["pyshacl"] == "NON_VERIFIE" and out[0]["motif_pyshacl"] == "VG_desaccord" and out[0]["sparql"] == "ACCORD"
assert len(info["VG_diagnostic"]["seulement_pyshacl"]) == 50 and info["VG_diagnostic"]["seulement_sparql"] == []
out, info = E.run_checks(Fake(fast_sleep=3), smp, cands, True, 1, 1000, time.time(), log=lambda m: None)
assert out[0]["sparql"] == "NON_VERIFIE" and out[0]["motif_sparql"] == "timeout_fast"
out, info = E.run_checks(Fake(fast_new=[("S", "c")], full_new=[("S", "d")]), smp, cands, True, 30, 1000, time.time(), log=lambda m: None)
assert out[0]["pyshacl"] == "ECART" and out[0]["sparql"] == "ECART" and E.summarize(out, 1)["pyshacl"]["total"]["taux_accord_sur_verifies"] == 0.0
class FakeU(Fake):
    def delta_new(self, f): return {"status": "unresolved", "new": []}
out, info = E.run_checks(FakeU(), smp, cands, True, 30, 1000, time.time(), log=lambda m: None)
assert out[0]["sparql"] == "NON_VERIFIE" and out[0]["motif_sparql"] == "non_resolu" and out[0]["motif_pyshacl"] == "non_resolu" and E.summarize(out, 1)["sparql"]["total"]["taux_accord_sur_verifies"] is None
# 3. conventions de latence
assert E.latency_stats([1, 2, 3, 4]) == {"n": 4, "moyenne_ms": 2.5, "mediane_ms": 2.5, "p95_ms": 4, "max_ms": 4}
assert E.latency_stats(list(range(1, 21)))["p95_ms"] == 19 and E.latency_stats([])["mediane_ms"] is None
# 4. tirage deterministe
c2 = {(str(i), "r", "o"): {"strate": "covered", "statuts": {"valid"}} for i in range(30)}
assert E.draw_sample(c2, 100, 10, 20, 42) == E.draw_sample(dict(reversed(list(c2.items()))), 100, 10, 20, 42)
print("OK")
