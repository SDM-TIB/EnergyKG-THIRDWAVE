import json,csv,collections,re
import numpy as np
KG=["FrenchRoyalty","YAGO3-10","DB100K"]
def ctx(p): return [l for l in p.split("CONTEXT:\n",1)[1].split("\n") if l.strip()]
def cands(lines):
    out=[]
    for l in lines:
        if not l.startswith("INFERRED"): continue
        f=[x.strip() for x in l.split(" | ")]
        st="NONE"
        if f[1].startswith("CONSTRAINT_STATUS="): st=f[1].split("=",1)[1]; f=[f[0]]+f[2:]
        out.append((st,f[1],f[2],f[3]))
    return out
def hits(p):
    D={}
    for r in csv.DictReader(open(p)):
        if r['vis']=='m': D[(r['qid'],r['arm'])]=int(r['hit'])
    return D
R={}
md=["# Audit SHACL des statuts et de l'interaction FR/RND (sans LLM, descriptif)\n"]
for kg in KG:
    P={}
    for l in open(f"g79/G6_OUT_v79/ic_prompts_{kg}.jsonl"):
        x=json.loads(l)
        if x['vis']=='m': P[(x['qid'],x['arm'])]=x
    qids=sorted({q for q,a in P if a=='SA'})
    Q=hits(f"q79/SCORING_v79/SCORES_{kg}.csv"); L=hits(f"r1b/SCORING_R1/SCORES_{kg}.csv")
    stc=collections.Counter(); stp=collections.Counter(); tgt_st=collections.Counter(); oth_st=collections.Counter()
    nq_c=0; ncand=0; diff_sa_sp=0; diff_sa_n1_prompt=0; uniform=0; nonc=[]; qtc=0; mixed=0
    sa_cand_stat={}
    for q in qids:
        o=ctx(P[q,'O']['prompt']); tgt=o[-1].split(" | ")[3]
        sa=cands(ctx(P[q,'SA']['prompt'])); sp=cands(ctx(P[q,'SP']['prompt']))
        if P[q,'SA']['sha']!=P[q,'SP']['sha']: diff_sa_sp+=1
        if sa:
            nq_c+=1; ncand+=len(sa)
            sts={s for s,*_ in sa}
            if len(sts)==1: uniform+=1
            else: mixed+=1
            if any(s!='COMPLIANT' for s,*_ in sa): nonc.append(q)
            if any(c[3]==tgt for c in sa): qtc+=1
        for s,*_r in sa:
            stc[s]+=1
        for s,*_r in sp: stp[s]+=1
        for c in sa:
            (tgt_st if c[3]==tgt else oth_st)[c[0]]+=1
    n=len(qids)
    def fr(c):
        t=sum(c.values()); return {k:f"{v} ({v/t:.1%})" for k,v in sorted(c.items())} if t else {}
    md.append(f"## {kg} (n={n} questions)\n")
    md.append(f"- Questions avec ≥1 candidat dans SA : {nq_c} ({nq_c/n:.1%}) ; candidats au total : {ncand}")
    md.append(f"- Répartition des statuts, SA : {fr(stc)}")
    md.append(f"- Répartition des statuts, SP : {fr(stp)}")
    md.append(f"- Questions où le prompt SA diffère du prompt SP : {diff_sa_sp} ({diff_sa_sp/n:.1%})")
    md.append(f"- Questions à candidats avec statut unique : {uniform}/{nq_c} ; statuts mixtes : {mixed}/{nq_c}")
    md.append(f"- Candidats dont l'objet = entité réponse (autre relation que la cible) : {sum(tgt_st.values())} ; statuts {fr(tgt_st)}")
    md.append(f"- Autres candidats : {sum(oth_st.values())} ; statuts {fr(oth_st)}")
    md.append(f"- Questions avec ≥1 candidat portant l'entité réponse : {qtc}")
    # outcomes on questions with non-COMPLIANT status
    for nm,S in (("Qwen",Q),("Llama",L)):
        if nonc:
            d_sa_n1=np.mean([S[q,'SA']-S[q,'N1'] for q in nonc]); d_sa_sp=np.mean([S[q,'SA']-S[q,'SP'] for q in nonc])
            md.append(f"- {nm}, questions avec ≥1 statut non COMPLIANT (n={len(nonc)}) : SA−N1 {d_sa_n1:+.3f}, SA−SP {d_sa_sp:+.3f}")
    R[kg]=dict(n=n,nq_c=nq_c,ncand=ncand,stc=stc,stp=stp,diff=diff_sa_sp,nonc=len(nonc),tgt=sum(tgt_st.values()),qtc=qtc)
    md.append("")
open("AUDIT_SHACL.md","w").write("\n".join(md)); print("\n".join(md))
