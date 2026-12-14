import json,csv,collections
import numpy as np
exec(open("audit_shacl.py").read().split("R={}")[0])  # reuse helpers
def full(p):
    D={}
    for r in csv.DictReader(open(p)):
        if r['vis']=='m': D[(r['qid'],r['arm'])]=(int(r['hit']),int(r['unknown'])|int(r['empty']))
    return D
rng=np.random.default_rng(1)
def bs(x,B=4000):
    x=np.asarray(x,float)
    if len(x)==0: return "n/a"
    if x.std()==0: return f"{x.mean():+.3f}"
    m=x[rng.integers(0,len(x),(B,len(x)))].mean(1); return f"{x.mean():+.3f} [{np.percentile(m,2.5):+.3f}, {np.percentile(m,97.5):+.3f}]"
out=["\n# Audit FrenchRoyalty / RND, Qwen v79 vs Llama R1 (descriptif, exploratoire)\n"]
for kg in ["FrenchRoyalty","DB100K"]:
    P={}
    for l in open(f"g79/G6_OUT_v79/ic_prompts_{kg}.jsonl"):
        x=json.loads(l)
        if x['vis']=='m' and x['arm'] in('N1','O'): P[(x['qid'],x['arm'])]=x
    Q=full(f"q79/SCORING_v79/SCORES_{kg}.csv"); L=full(f"r1b/SCORING_R1/SCORES_{kg}.csv")
    rnd=[q for q,a in Q if a=='G1' and "_TEST_" not in q and "_EXT_" not in q]
    out.append(f"## {kg} RND (n={len(rnd)})\n")
    for nm,S in (("Qwen",Q),("Llama",L)):
        g=[S[q,'G1'] for q in rnd]; n=[S[q,'N1'] for q in rnd]
        tr=collections.Counter((a[0],b[0]) for a,b in zip(g,n))
        ab_g=np.mean([a[1] for a in g]); ab_n=np.mean([b[1] for b in n])
        pg=sum(a[0] for a in g)/max(1,sum(1-a[1] for a in g)); pn=sum(b[0] for b in n)/max(1,sum(1-b[1] for b in n))
        out.append(f"- {nm}: G1 correct→N1 perdu {tr[(1,0)]}, G1 faux→N1 gagné {tr[(0,1)]}, stables corrects {tr[(1,1)]}; abstention G1 {ab_g:.3f} → N1 {ab_n:.3f}; Hits@Hard sachant réponse donnée {pg:.3f} → {pn:.3f}")
    # strata by candidates
    has=[];no=[];ans=[]
    for q in rnd:
        o=ctx(P[q,'O']['prompt']); tgt=o[-1].split(" | ")[3]
        c=cands(ctx(P[q,'N1']['prompt']))
        (has if c else no).append(q)
        if any(x[3]==tgt for x in c): ans.append(q)
    for lab,qs in (("sans candidat",no),("avec ≥1 candidat",has),("candidat portant l'entité réponse",ans)):
        dq=[Q[q,'N1'][0]-Q[q,'G1'][0] for q in qs]; dl=[L[q,'N1'][0]-L[q,'G1'][0] for q in qs]
        di=[b-a for a,b in zip(dq,dl)]
        out.append(f"- {lab} (n={len(qs)}): Qwen N1−G1 {bs(dq)} ; Llama {bs(dl)} ; interaction {bs(di)}")
    # divergence: Qwen loses & Llama doesn't
    qlose=[q for q in rnd if Q[q,'N1'][0]<Q[q,'G1'][0]]; llose=[q for q in rnd if L[q,'N1'][0]<L[q,'G1'][0]]
    qwin=[q for q in rnd if Q[q,'N1'][0]>Q[q,'G1'][0]]; lwin=[q for q in rnd if L[q,'N1'][0]>L[q,'G1'][0]]
    out.append(f"- pertes N1<G1: Qwen {len(qlose)}, Llama {len(llose)}, communes {len(set(qlose)&set(llose))}; gains: Qwen {len(qwin)}, Llama {len(lwin)}, communs {len(set(qwin)&set(lwin))}")
    # n candidates for Qwen losers vs others
    nc=lambda qs:np.mean([len(cands(ctx(P[q,'N1']['prompt']))) for q in qs]) if qs else float('nan')
    out.append(f"- nombre moyen de candidats: perdants Qwen {nc(qlose):.2f}, perdants Llama {nc(llose):.2f}, tous RND {nc(rnd):.2f}")
    # Qwen answers given where G1 was UNKNOWN (abstention->wrong)
    ab2w=[q for q in rnd if Q[q,'G1'][1] and not Q[q,'N1'][1] and Q[q,'N1'][0]==0]
    ab2r=[q for q in rnd if Q[q,'G1'][1] and not Q[q,'N1'][1] and Q[q,'N1'][0]==1]
    out.append(f"- Qwen abstention en G1 puis réponse en N1: fausse {len(ab2w)}, correcte {len(ab2r)}")
    ab2w=[q for q in rnd if L[q,'G1'][1] and not L[q,'N1'][1] and L[q,'N1'][0]==0]
    ab2r=[q for q in rnd if L[q,'G1'][1] and not L[q,'N1'][1] and L[q,'N1'][0]==1]
    out.append(f"- Llama abstention en G1 puis réponse en N1: fausse {len(ab2w)}, correcte {len(ab2r)}\n")
open("AUDIT_RND.md","w").write("\n".join(out)); print("\n".join(out))
