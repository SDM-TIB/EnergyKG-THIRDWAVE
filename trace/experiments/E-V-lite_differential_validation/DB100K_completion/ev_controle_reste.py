"""Controles de la reprise des candidats DB100K restes NON_VERIFIE (motif budget). Aucun LLM, aucun graphe.
Usage :
  python3 -I ev_controle_reste.py avant  INITIAL.csv FUSION1.csv
  python3 -I ev_controle_reste.py apres  INITIAL.csv FUSION1.csv FUSION_FINALE.csv
Code retour : 0 controles satisfaits, 2 sinon."""
import csv, sys, collections
K = ("strate", "sujet", "relation", "objet"); FAIT = ("ACCORD", "ECART")
lire = lambda p: list(csv.DictReader(open(p, encoding="utf-8")))
cle = lambda r: tuple(r[x] for x in K)
def stop(m): print("CONTROLE ECHOUE :", m); sys.exit(2)
mode, a0, a1 = sys.argv[1], lire(sys.argv[2]), lire(sys.argv[3])
if not (len(a0) == len(a1) == 111 and [cle(r) for r in a0] == [cle(r) for r in a1] and len({cle(r) for r in a1}) == 111): stop("echantillon")
ini = [i for i, r in enumerate(a0) if r["sparql"] in FAIT]
if len(ini) != 28 or any(a0[i] != a1[i] for i in ini): stop("28 lignes initiales")
reste = [i for i, r in enumerate(a1) if r["sparql"] not in FAIT]
if any(a1[i]["sparql"] != "NON_VERIFIE" or a1[i]["motif_sparql"] != "budget" for i in reste): stop("motif autre que budget : " + str([(i, a1[i]["sparql"], a1[i]["motif_sparql"]) for i in reste]))
print("RESTE", len(reste), "indices", reste, "strates", dict(collections.Counter(a1[i]["strate"] for i in reste)))
if mode == "avant":
    if len(reste) != 10: stop("10 candidats attendus, %d trouves" % len(reste))
    print("CONTROLE_AVANT OK"); sys.exit(0)
a2 = lire(sys.argv[4])
if [cle(r) for r in a2] != [cle(r) for r in a1]: stop("echantillon final")
if any(a1[i] != a2[i] for i in range(111) if i not in reste): stop("ligne deja verifiee modifiee")
nv = [i for i in reste if a2[i]["sparql"] not in FAIT]
if nv: stop("encore non verifies : " + str([(i, a2[i]["sparql"], a2[i]["motif_sparql"]) for i in nv]))
c = collections.Counter((r["strate"], r["sparql"]) for r in a2)
print("PAR_STRATE", {f"{s}|{v}": n for (s, v), n in sorted(c.items())})
print("CONTROLE_APRES OK : 28 initiales inchangees, 73 de la premiere completion inchangees, %d completees, 0 NON_VERIFIE" % len(reste)); sys.exit(0)
