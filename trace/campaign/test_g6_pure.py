import sys, importlib.util
spec = importlib.util.spec_from_file_location("g6", sys.argv[1]); g6 = importlib.util.module_from_spec(spec); spec.loader.exec_module(g6)
f = lambda i: (("s%d" % i, "r", "o%d" % i))
n1 = [(f(0), "DECLARED"), (f(1), "INFERRED(conf=0.90)"), (f(2), "INFERRED(conf=0.80)")]
sa = g6.annotate(n1, ["valid", "invalid"]); sp = g6.annotate(n1, ["invalid", "valid"])
assert sa[1][1] == "INFERRED(conf=0.90) | CONSTRAINT_STATUS=COMPLIANT" and sa[2][1].endswith("VIOLATES_SHAPE_AS_WRITTEN") and sa[0] == n1[0]
assert g6.strip_status(sa) == n1 and g6.strip_status(sp) == n1
c = g6.check_arms({"q": {"G1": n1[:1], "N1": n1, "SA": sa, "SP": sp}}, {"q": 2}, 12); assert not c, c
bad = [(f(0), "DECLARED"), (f(2), "INFERRED(conf=0.80) | CONSTRAINT_STATUS=COMPLIANT"), (f(1), "INFERRED(conf=0.90) | CONSTRAINT_STATUS=COMPLIANT")]
c = g6.check_arms({"q": {"G1": n1[:1], "N1": n1, "SA": bad, "SP": sp}}, {"q": 2}, 12); assert c["sa_facts_or_order_differ_from_n1"] == 1, c
p = g6.permute(["valid"] * 5 + ["invalid"] * 3, 42); assert sorted(p) == sorted(["valid"] * 5 + ["invalid"] * 3) and p == g6.permute(["valid"] * 5 + ["invalid"] * 3, 42)
t = "x CONFLICTING means it induced a new violation, y CONFLICTING/UNKNOWN do not mean FALSE z"; o = g6.system_v14(t); assert "CONFLICTING" not in o and "VIOLATES_SHAPE_AS_WRITTEN/UNKNOWN" in o
try: g6.annotate(n1, ["valid"]); raise SystemExit("should fail")
except (AssertionError, IndexError): pass
print("OK: G6 pure functions")
