import sys; sys.path.insert(0,"" + (sys.argv[1] if len(sys.argv)>1 else ".") + "")
from nsrag.evidence import prove_goal, build_indexes
facts={("a","p","b1"),("a","p","b2"),("b2","q","c")}
idx=build_indexes(sorted(facts))
rule={"rule_id":"R1","text":"t","head":("?x","r","?z"),"body":[("?x","p","?y"),("?y","q","?z")],"pca_confidence":0.9}
rbr={"r":[rule]}
for mp in (1,2,20,2000): print(mp, len(prove_goal(("a","r","c"),idx,rbr,3,mp)))
assert len(prove_goal(("a","r","c"),idx,rbr,3,1))==0, "documents the max_proofs=1 incompleteness"
assert len(prove_goal(("a","r","c"),idx,rbr,3,2000))==1
print("OK: derivability must be tested with max_proofs>=2 (audit uses the retrieval cap)")
