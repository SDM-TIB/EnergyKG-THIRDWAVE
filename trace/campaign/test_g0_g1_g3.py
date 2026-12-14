#!/usr/bin/env python3
"""Controlled tests for audit_g0/g1/g3 functions of audit_g3_g5.py.  Usage: python3 -I test_g0_g1_g3.py AUDITOR.py NSRAG_PKG_DIR"""
import sys, json, re, os, collections, hashlib, tempfile
aud, pkg = sys.argv[1:3]; sys.path.insert(0, pkg)
import rdflib
from nsrag.evidence import canonical_fact
from nsrag.kg import local_name
src = open(aud, encoding="utf-8").read(); i = src.index("import unicodedata"); j = src.index("os.makedirs(out_dir")
def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()
def norm(s): return re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", str(s))).strip().lower()
import time, unicodedata
ns = dict(time=time, unicodedata=unicodedata, os=os, sys=sys, json=json, re=re, collections=collections, rdflib=rdflib, canonical_fact=canonical_fact, local_name=local_name, sha=sha, norm=norm); exec(src[i:j], ns)
d = tempfile.mkdtemp()
# ---- G0
f = os.path.join(d, "s.ttl"); open(f, "w").write("x"); good = sha(f)
rep = lambda loc, eq: {"official_repo": "r", "official_commit": "c", "graphs": {"K": {"official_path": "p", "sha256_official": "o", "sha256_local": loc, "byte_identical": False, "semantically_equivalent_where_and_targets": eq}}}
def wr(o): p = os.path.join(d, "rep%d.json" % len(os.listdir(d))); json.dump(o, open(p, "w")); return p
r, _ = ns["audit_g0_shape_provenance"]("K", f, wr(rep(good, True))); assert r["where_and_targets_equivalent"] is True
r, _ = ns["audit_g0_shape_provenance"]("K", f, wr(rep("0" * 64, True))); assert r["where_and_targets_equivalent"] is False and not r["loaded_file_is_the_compared_file"]   # compared file != loaded file
r, _ = ns["audit_g0_shape_provenance"]("K", f, wr(rep(good, False))); assert r["where_and_targets_equivalent"] is False
r, note = ns["audit_g0_shape_provenance"]("Z", f, wr(rep(good, True))); assert r is None and note
# ---- G1
H = lambda *a: [("e%d" % x, "r", "o") for x in a]
n, det = ns["audit_g1_split_integrity"]([], {"ORIG": H(1, 2), "EXT": H(3, 4)}); assert n == 0
n, det = ns["audit_g1_split_integrity"]([], {"ORIG": H(1, 2), "EXT": H(2, 4)}); assert n == 1
n, det = ns["audit_g1_split_integrity"]([], {"ORIG": H(1, 2)}); assert n is None
# ---- G3
g = rdflib.Graph(); g.add((rdflib.URIRef("http://x/Paris"), rdflib.URIRef("http://x/label"), rdflib.Literal("Ville Lumière")))
mk = lambda txt, golds, head="Topic": ({"question_id": "q", "question": txt}, {"qid": "q", "removed_triple": [head, "r", golds[0]], "gold_answers": golds})
def run(txt, golds, head="Topic", graph=g):
    q, r = mk(txt, golds, head); return ns["audit_g3_answer_and_alias_leakage"]([q], [r], graph, None, 0.5)
x = run("Who is linked to Topic? Paris maybe", ["Paris"]);               assert x["answer_name_cited_qids"] == ["q"]                  # answer cited
x = run("Which city is nicknamed Ville Lumiere for Topic?", ["Paris"]);  assert x["alias_cited_qids"] == ["q"] and x["alias_leakage_count"] == 1   # alias cited (accent-folded)
x = run("What does Topic relate to?", ["Topic"]);                          assert x["answer_equals_topic_cited_qids"] == ["q"] and not x["answer_name_cited_qids"]   # answer = subject
x = run("Question about q11399 only", ["q1139"], graph=g);               assert not x["answer_name_cited_qids"]                       # partial match must not fire
x = run("nothing here Topic", ["Paris"], graph=rdflib.Graph());          assert x["alias_leakage_count"] is None                      # no alias source => unknown, not 0
# alias form equal to the topic's own name is not a leak (A_Coruna_(comarca) vs topic A_Coruna)
q, r = ({"question_id": "q", "question": "Where is A Coruña located?"}, {"qid": "q", "removed_triple": ["A_Coruña", "isLocatedIn", "Spain"], "gold_answers": ["A_Coruña_(comarca)", "Spain"]})
x = ns["audit_g3_answer_and_alias_leakage"]([q], [r], rdflib.Graph(), None, 0.0); assert not x["alias_cited_qids"], x
# ---- G5 delta accounting + signatures on a toy shape world
sys.path.insert(0, pkg)
from nsrag.constraints import ShapeAuditor
NS = "http://t.org/"; U = lambda x: rdflib.URIRef(NS + x)
dg = rdflib.Graph()
for a, b in (("f1", "c1"), ("f2", "c2")): dg.add((U(a), U("child"), U(b)))
dg.add((U("f1"), U("spouse"), U("m1"))); dg.add((U("f2"), U("spouse"), U("m2")))
for e in ("f1", "f2"): dg.add((U(e), rdflib.RDF.type, U("Person")))
sg = rdflib.Graph(); sg.parse(data="@prefix ex: <%s> .\n@prefix sh: <http://www.w3.org/ns/shacl#> .\nex:S a sh:NodeShape ; sh:sparql [ sh:select \"\"\"SELECT $this WHERE { $this <%schild> ?c . ?c <%smother> ?m . FILTER EXISTS { $this <%sspouse> ?m . } }\"\"\" ] ; sh:targetClass ex:Person .\n" % (NS, NS, NS, NS), format="turtle")
au = ShapeAuditor(dg, sg)
cl = [{"fact": ["c1", "mother", "m1"], "covered_by_shapes": ["S"], "shacl_status": "invalid"}, {"fact": ["c2", "mother", "zz"], "covered_by_shapes": ["S"], "shacl_status": "valid"}]
err, det = ns["audit_g5_delta_accounting"](au, cl, 5, 100, 100, False)
assert err == 0 and det["checked_sample"] == 2, (err, det)
err0, det0 = ns["audit_g5_delta_accounting"](au, [], 5, 100, 100, False); assert err0 is None            # nothing checked => unknown, not 0
e2, d2 = ns["audit_g5_signature_canonicalization"](au, {("S", "f1")}, {"f1"}); assert e2 == 0, d2
print("OK: G0/G1/G3 controlled tests passed")
