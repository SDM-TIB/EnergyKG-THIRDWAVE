#!/usr/bin/env python3
"""End-to-end smoke test of audit_g3_g5.py on a synthetic family KG (checks wiring, not science).
Usage: python3 -I smoke_e2e.py PKG_DIR_OF_AUDITOR NSRAG_PKG_DIR WORK_DIR(new, empty)"""
import sys, os, json, subprocess, hashlib
here, nspkg, work = [os.path.abspath(x) for x in sys.argv[1:4]]; os.makedirs(work, exist_ok=True)
NS = "http://t.org/"; TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
T = []
for i in range(10):
    p = "p%d" % i
    for j in (1, 2):
        c = "c%d%d" % (i, j); T += [(p, "parent", c), (c, "child", p)]
    T += [(p, "spouse", "q%d" % i), ("q%d" % i, "spouse", p)]
heads = [("c%d1" % i, "child", "p%d" % i) for i in range(6)]
open(work + "/kg.nt", "w").write("".join("<%s%s> <%s%s> <%s%s> .\n" % (NS, s, NS, p, NS, o) for s, p, o in T) + '<%sp0> <%slabel> "Pere Zero" .\n' % (NS, NS))
open(work + "/e8.csv", "w").write("Body,Head,Functional_variable,PCA_Confidence,PCA_valid,PCA_invalid,Support_valid,Support_invalid,PCABody_valid,PCABody_invalid,Positive Examples,PCA Body size,Head Coverage\n"
    "?a  parent  ?b,?b  child  ?a,?b,0.9,0.8,0.2,8,1,10,5,18,20,0.9\n?a  spouse  ?b,?b  spouse  ?a,?b,0.5,0.4,0.6,4,6,10,10,10,20,0.5\n?a  child  ?b,?b  parent  ?a,?b,0.9,0.8,0.2,8,1,10,5,18,20,0.9\n")
open(work + "/shape.ttl", "w").write('@prefix ex: <%s> .\n@prefix exS: <%sshapes/> .\n@prefix sh: <http://www.w3.org/ns/shacl#> .\nexS:S a sh:NodeShape ; sh:sparql [ sh:select """SELECT $this WHERE { $this <%schild> ?c . ?c <%smother> ?m . FILTER EXISTS { $this <%sspouse> ?m . } }""" ] ; sh:targetClass ex:Person .\n' % (NS, NS, NS, NS, NS))
qs = lambda hs, tag: [{"question_id": "%s_%d" % (tag, k), "topic_entity": h[0], "relation": "child", "hard_answer": h[2], "head": list(h), "gold_answers": [h[2]], "question": "Who is a child of %s?" % h[0] + (" Hint: p0" if k == 0 else "")} for k, h in enumerate(hs)]
json.dump(qs(heads, "F"), open(work + "/questions.json", "w")); json.dump(qs(heads[4:] + [("c71", "child", "p7")], "E"), open(work + "/ext.json", "w"))
sh = hashlib.sha256(open(work + "/shape.ttl", "rb").read()).hexdigest()
json.dump({"official_repo": "r", "official_commit": "c", "graphs": {"S": {"official_path": "x", "sha256_official": "o", "sha256_local": sh, "byte_identical": False, "semantically_equivalent_where_and_targets": True}}}, open(work + "/rep.json", "w"))
json.dump({"tau": 0.4, "cap": 30, "max_candidates": 4, "max_proofs": 2000, "prove_budget": None, "k_min": 20, "shape_report": work + "/rep.json", "kgs": {"S": {"graph": work + "/kg.nt", "questions": work + "/questions.json", "rules": work + "/e8.csv", "shapes": work + "/shape.ttl", "extra_question_sets": {"EXT": work + "/ext.json"}}}}, open(work + "/cfg.json", "w"))
r = subprocess.run([sys.executable, "-I", here + "/audit_g3_g5.py", nspkg, work + "/cfg.json", work + "/OUT"], capture_output=True, text=True, cwd=work + "/OUT" if os.path.isdir(work + "/OUT") else "/")
print(r.stdout[-800:], r.stderr[-1500:]); assert r.returncode == 0
rep = json.load(open(work + "/OUT/S/audit_report.json")); man = json.load(open(work + "/OUT/S/manifest.json"))
assert rep["integrity"]["split_overlap_count"] == 2, rep["integrity"]          # c41/c51 heads shared by ORIG and EXT
assert man["shape_files"][0]["where_and_targets_equivalent"] is True
assert rep["question_audit"]["alias_leakage_count"] is not None or rep["g3_leakage_detail"]["alias_source_coverage"] is not None
print("leak:", {k: rep["question_audit"][k] for k in ("answer_leakage_count", "alias_leakage_count")}, "| coverage", rep["g3_leakage_detail"]["alias_source_coverage"])
print("OK: end-to-end smoke test passed")
