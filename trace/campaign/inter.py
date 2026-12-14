import csv,random,json,sys
import numpy as np
def load(p):
    D={}
    for r in csv.DictReader(open(p)):
        if r['vis']=='m': D[(r['qid'],r['arm'])]=int(r['hit'])
    return D
def st(q): return "ORIG" if "_TEST_" in q else "EXT" if "_EXT_" in q else "RND"
rng=np.random.default_rng(0)
def boot(x,B=4000):
    x=np.asarray(x,float); n=len(x)
    if n==0: return None
    if x.std()==0: return (x.mean(),x.mean(),x.mean())
    idx=rng.integers(0,n,(B,n)); m=x[idx].mean(1)
    return (x.mean(),*np.percentile(m,[2.5,97.5]))
f=lambda t:"n/a" if t is None else f"{t[0]:+.3f} [{t[1]:+.3f}, {t[2]:+.3f}]"
out=[]
for kg in ["FrenchRoyalty","YAGO3-10","DB100K"]:
    Q=load(f"q79/SCORING_v79/SCORES_{kg}.csv"); L=load(f"r1b/SCORING_R1/SCORES_{kg}.csv")
    qids=sorted({q for q,a in Q if (q,'G1') in Q and (q,'N1') in Q and (q,'G1') in L and (q,'N1') in L})
    print(kg,len(qids))
    for s in ["ALL","ORIG","EXT","RND"]:
        qs=[q for q in qids if s=="ALL" or st(q)==s]
        dq=[Q[q,'N1']-Q[q,'G1'] for q in qs]; dl=[L[q,'N1']-L[q,'G1'] for q in qs]
        di=[b-a for a,b in zip(dq,dl)]
        print(f"  {s:4} n={len(qs):5} Qwen {f(boot(dq))} | Llama {f(boot(dl))} | I(L-Q) {f(boot(di))}")
    # agreement
    both=[(Q[q,'G1'],L[q,'G1']) for q in qids]
    a=np.array(both); print("  G1 hit Qwen/Llama: both",int(((a[:,0]==1)&(a[:,1]==1)).sum()),"Q only",int(((a[:,0]==1)&(a[:,1]==0)).sum()),"L only",int(((a[:,0]==0)&(a[:,1]==1)).sum()))
