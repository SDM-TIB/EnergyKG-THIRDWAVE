import json,sys,re,string,collections
R=sys.argv[1]; KG=sys.argv[2]; SET=sys.argv[3] if len(sys.argv)>3 else "RND"   # RND (default), EXT or ORIG
def norm(t):
    t="".join(c for c in str(t).lower() if c not in string.punctuation); return " ".join(w for w in t.split() if w not in {"a","an","the"})
def parse(r): return {n for n in (norm(p) for p in re.split(r"[,\n\r]+",str(r or "").strip())) if n}
resp={json.loads(l)["sha"]:json.loads(l) for l in open(f"{R}/responses.jsonl")}
pr={}
for l in open(f"{R}/build/unique_prompts_{KG}.jsonl"):
    d=json.loads(l); pr[d["sha"]]=d["prompt"]
Q=collections.defaultdict(dict)
for l in open(f"{R}/build/prompt_index_{KG}.jsonl"):
    r=json.loads(l)
    if r["set"]!=SET or r["cond"] not in("G1m","N1m"): continue
    a=resp[r["sha"]]["response"]; ctx=pr[r["sha"]].split("CONTEXT:\n")[1].split("\n")
    Q[r["qid"]][r["cond"]]=dict(hit=int(norm(r["hard"]) in parse(a)),ans=a,ctx=ctx,hard=r["hard"],rel=r["relation"],val=r["hard_is_value"])
def kind(c): return "INF" if c.startswith("INFERRED") else "DEC"
rows=[]
for q,v in Q.items():
    g,n=v["G1m"],v["N1m"]
    inf=[c for c in n["ctx"] if kind(c)=="INF"]
    gold_inf=[i for i,c in enumerate(inf) if norm(c.split("|")[-1])==norm(n["hard"])]
    gold_dec_g=any(norm(c.split("|")[-1])==norm(g["hard"]) for c in g["ctx"] if kind(c)=="DEC")
    rows.append(dict(q=q,rel=n["rel"],g=g["hit"],n=n["hit"],ninf=len(inf),gold_inf=bool(gold_inf),gold_in_G1=gold_dec_g,n_wrong_inf=len(inf)-len(gold_inf),ctxlen_g=len(g["ctx"]),ctxlen_n=len(n["ctx"]),gans=g["ans"],nans=n["ans"],hard=n["hard"],inf=inf))
import pandas as pd
D=pd.DataFrame(rows)
print(SET,"questions",len(D),"G1 context has gold as declared object:",D.gold_in_G1.sum(),"N1 has gold among inferred:",D.gold_inf.sum())
print(pd.crosstab([D.gold_in_G1,D.gold_inf],[D.g,D.n]))
print("\nby relation (n, G1 hit, N1 hit, loss, gain)")
D["loss"]=((D.g==1)&(D.n==0)).astype(int);D["gain"]=((D.g==0)&(D.n==1)).astype(int)
print(D.groupby("rel").agg(n=("q","size"),g=("g","mean"),nn=("n","mean"),loss=("loss","sum"),gain=("gain","sum"),ninf=("ninf","mean")).round(3).sort_values("loss",ascending=False).head(10))
print("\nby number of inferred lines shown")
D["ib"]=pd.cut(D.ninf,[-1,0,1,2,4,8,100])
print(D.groupby("ib",observed=True).agg(n=("q","size"),g=("g","mean"),nn=("n","mean"),loss=("loss","sum"),gain=("gain","sum")).round(3))
print("\nwhen gold is in G1 declared ctx: effect of N1 (inferred lines added)")
for k,sub in D.groupby(["gold_in_G1","gold_inf"]):
    print(k,len(sub),"G1",sub.g.mean().round(3),"N1",sub.n.mean().round(3),"loss",sub.loss.sum(),"gain",sub.gain.sum())
print("\nsample losses")
for r in D[D.loss==1].head(6).itertuples():
    print(r.rel,"| gold",r.hard,"| G1 ans:",r.gans,"| N1 ans:",r.nans,"| inferred shown:",r.inf[:4])
# do wrong answers in N1 come from inferred candidates?
L=D[D.loss==1]
fromInf=sum(any(norm(c.split("|")[-1]) in parse(r.nans) for c in r.inf) for r in L.itertuples())
print("\nlosses where the N1 answer reproduces an inferred (non-gold) object:",fromInf,"of",len(L))
