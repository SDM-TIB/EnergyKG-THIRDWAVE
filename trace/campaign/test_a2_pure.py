"""Unit tests of the Amendment A2 construction (G0, O, check_a2) on a synthetic graph, using the real nsrag.v24 onehop/fixed_context.
Usage: python3 test_a2_pure.py build_g6_prompts.py NSRAG_PKG"""
import sys, importlib.util
spec = importlib.util.spec_from_file_location("g6", sys.argv[1]); g6 = importlib.util.module_from_spec(spec); spec.loader.exec_module(g6)
sys.path.insert(0, sys.argv[2]); from nsrag import v24 as V
facts = [("t", "r%02d" % i, "o%d" % i) for i in range(12)] + [("x", "p", "t"), ("t", "z", "hard")]
out, inn = V.incident_index(facts)
target = ("t", "z", "hard"); removed = {target}
g1 = V.fixed_context(V.onehop("t", out, inn, removed), [])
g0 = V.fixed_context(V.onehop("t", out, inn, set()), [])
o = g6.o_context(g1, target)
assert all(f != target for f, _ in g1) and sum(f == target for f, _ in o) == 1 and len(o) == len(g1) + 1
assert o == V.fixed_context([f for f, _ in g1], [(target, "ORACLE")])   # identical to the historical E6 call
assert o[-1] == (target, "ORACLE") and o[:-1] == g1
assert all(l == "DECLARED" for _, l in g0)
n1 = g1 + [(("t", "q", "c"), "INFERRED(conf=0.80)")]
arms = {"q": {"G1": g1, "N1": n1, "SA": n1, "SP": n1, "G0": g0, "O": o}}
c = g6.check_a2(arms, {"q": target}, 12)
assert not any(c[x] for x in ("target_in_G1", "target_missing_in_O", "O_differs_from_G1_plus_target", "target_not_exactly_once_in_O", "non_declared_line_in_G0_or_O", "context_budget_exceeded")), c
# negative controls
leak = dict(arms["q"]); leak["G1"] = g1 + [(target, "DECLARED")]
assert g6.check_a2({"q": leak}, {"q": target}, 12)["target_in_G1"] == 1
noO = dict(arms["q"]); noO["O"] = g1
c = g6.check_a2({"q": noO}, {"q": target}, 12); assert c["target_missing_in_O"] == 1 and c["target_not_exactly_once_in_O"] == 1, c
try: g6.o_context(g1 + [(target, "DECLARED")], target); raise SystemExit("should fail")
except AssertionError: pass
print("OK: A2 pure functions; |G1|=%d |G0|=%d |O|=%d target_in_G0=%s" % (len(g1), len(g0), len(o), any(f == target for f, _ in g0)))
