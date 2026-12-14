# CL11 sur SCORING_v79 (Qwen) : aucun hit quand la reponse est absente du contexte, G0 et G1. Sans LLM.
import csv,json,sys,collections
sc_dir,ed_dir=sys.argv[1],sys.argv[2]; out={}
for k in ["FrenchRoyalty","YAGO3-10","DB100K"]:
    S=collections.defaultdict(dict)
    for r in csv.DictReader(open(f"{sc_dir}/SCORES_{k}.csv")): S[r["qid"]][r["arm"]]=int(r["hit"])
    E={r["qid"]:r for r in csv.DictReader(open(f"{ed_dir}/ED_DISPO_QUESTIONS_{k}.csv"))}
    assert set(S)==set(E)
    res={"questions":len(E),"arms":sorted({a for d in S.values() for a in d})}
    for arm,col in (("G0","expo_G0"),("G1","expo_G1")):
        absent=[q for q in E if E[q][col]=="0"]
        res[arm]={"hits_total":sum(S[q][arm] for q in E),"reponse_absente":len(absent),"hits_si_absente":sum(S[q][arm] for q in absent),"hit_rate":round(sum(S[q][arm] for q in E)/len(E),3)}
    out[k]=res
print(json.dumps(out,indent=1))
