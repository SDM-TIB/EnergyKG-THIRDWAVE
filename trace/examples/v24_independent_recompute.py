import json,sys,re,string,collections
import numpy as np
R=sys.argv[1]
def norm(t):
    t="".join(c for c in str(t).lower() if c not in string.punctuation); return " ".join(w for w in t.split() if w not in {"a","an","the"})
def parse(r): return {n for n in (norm(p) for p in re.split(r"[,\n\r]+",str(r or "").strip())) if n}
resp={}
for l in open(f"{R}/responses.jsonl"):
    r=json.loads(l); resp[r["sha"]]=r
print("unique responses",len(resp),"backend",collections.Counter(r["backend_kind"] for r in resp.values()),"batch",collections.Counter(r["batch_size"] for r in resp.values()))
rng=np.random.default_rng(0)
def boot(d,B=5000):
    d=np.asarray(d,float); m=d.mean(); i=rng.integers(0,len(d),(B,len(d))); b=d[i].mean(1); return m,*np.percentile(b,[2.5,97.5])
for kg in ["FrenchRoyalty","YAGO3-10","DB100K"]:
    Q=collections.defaultdict(dict); miss=0
    for l in open(f"{R}/build/prompt_index_{kg}.jsonl"):
        r=json.loads(l); a=resp.get(r["sha"])
        if a is None: miss+=1; continue
        Q[r["qid"]][r["cond"]]=dict(hit=int(norm(r["hard"]) in parse(a["response"])),ctx=r["answer_in_ctx"],set=r["set"],val=r["hard_is_value"],unk=a["response"].strip().upper().startswith("UNKNOWN"),n_inf=r["n_inferred_shown"])
    print("\n==",kg,"missing",miss,"questions",len(Q))
    def c(a,b,sets,extra=lambda q:True,lab=""):
        d=[q[a]["hit"]-q[b]["hit"] for q in Q.values() if a in q and b in q and q[a]["set"] in sets and not q[a]["val"] and extra(q)]
        if not d: return
        m,lo,hi=boot(d); print(f"{lab or a+'-'+b:38s} {'+'.join(sets):12s} n={len(d):5d} {m:+.4f} [{lo:+.4f},{hi:+.4f}] disc={sum(x!=0 for x in d)}")
    for sets in (["ORIG"],["EXT"],["RND"]):
        c("N1m","G1m",sets); c("PSm","G1m",sets); c("PLm","G1m",sets); c("N1m","PSm",sets)
    # RND FR: what happens by whether N1 has the answer; and whether N1 prompt differs from G1 at all
    if kg=="FrenchRoyalty":
        for lab,f in (("N1 ctx has answer",lambda q:q["N1m"]["ctx"]),("N1 ctx lacks answer",lambda q:not q["N1m"]["ctx"])):
            c("N1m","G1m",["RND"],f,"RND "+lab)
        c("N1m","G1m",["RND"],lambda q:q["N1m"]["n_inf"]>0,"RND n_inferred>0")
        c("N1m","G1m",["RND"],lambda q:q["N1m"]["n_inf"]==0,"RND n_inferred==0")
        # direction of losses
        loss=[q for q in Q.values() if "N1m" in q and q["N1m"]["set"]=="RND" and q["G1m"]["hit"]==1 and q["N1m"]["hit"]==0]
        gain=[q for q in Q.values() if "N1m" in q and q["N1m"]["set"]=="RND" and q["G1m"]["hit"]==0 and q["N1m"]["hit"]==1]
        print("RND losses",len(loss),"gains",len(gain),"losses with N1 unk",sum(q["N1m"]["unk"] for q in loss),"losses N1 ctx has ans",sum(q["N1m"]["ctx"] for q in loss),"gains N1 ctx has ans",sum(q["N1m"]["ctx"] for q in gain))
