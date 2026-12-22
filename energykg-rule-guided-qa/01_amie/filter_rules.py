"""Filter AMIE rules for MetaMine / SPaRKLE.

Usage: edit the settings below, then run  python filter_rules.py  (or the Run button).

Filters, in order:
  F1  no paper-specific constant (R<digits>__...)
  F2  no tautology (twin atoms ?i r ?x / ?i r ?y, head relation reused on ?a, or head copied
      from a sibling of ?a), no single-atom inverse, and no disconnected body
  F3  lift >= MIN_LIFT for rules whose head has a constant
      (lift = PCA confidence / share of subjects of the head relation having that constant)
  F4  supported by at least MIN_PAPERS distinct papers
  F5  keep the TOP_K best rules per conclusion (PCA, then support)

Outputs (in output_folder):
  rules_annotated.tsv   every rule with lift, papers, and the filter that removed it
  rules_selected.tsv    the rules that pass all filters
"""
from pathlib import Path
import os
from collections import defaultdict
import csv
import re
import sys

# ---------- EDIT YOUR SETTINGS HERE ----------
# Full paths: replace them with yours.
ROOT = Path(__file__).resolve().parents[1]
RULES_FILE = os.environ.get("AMIE_RULES_FILE", str(ROOT / "results/A/01_amie/run_20261018_153346_088228/rules_filtered.tsv"))
KG_FILE = str(ROOT / "data/A/energykg_clean.tsv")
OUTPUT_DIR = str(ROOT / "results/A/01_amie/selected")

MIN_LIFT = 1.2      # rule must beat the base rate of its conclusion by 20%
MIN_PAPERS = 3      # rule must be supported by at least 3 different papers
TOP_K = 3           # rules kept per conclusion
# --------------------------------------------

PAPER = re.compile(r"R\d+__")
NEQ = re.compile(r"(\S+)!=(\S+)")


def read_kg(path):
    by_p = defaultdict(list)
    sp = defaultdict(lambda: defaultdict(set))
    po = defaultdict(lambda: defaultdict(set))
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            s, p, o = (x.strip() for x in parts[:3])
            by_p[p].append((s, o))
            sp[p][s].add(o)
            po[p][o].add(s)
    return by_p, sp, po


def inverse_pairs(sp, threshold=0.95):
    """Relation pairs (p, q) such that p(x, y) almost always implies q(y, x)."""
    pairs = set()
    rels = list(sp)
    for p in rels:
        facts = [(x, y) for x, ys in sp[p].items() for y in ys]
        if not facts:
            continue
        for q in rels:
            hits = sum(1 for x, y in facts if x in sp[q].get(y, ()))
            if hits / len(facts) >= threshold:
                pairs.add((p, q))
    return pairs


INVERSES = set()


def parse_rule(text):
    body, head = text.split("=>")
    neqs = NEQ.findall(body)
    body = NEQ.sub(" ", body)
    bt, ht = body.split(), head.split()
    atoms = [tuple(bt[i:i + 3]) for i in range(0, len(bt) - len(bt) % 3, 3)]
    return atoms, tuple(ht[:3]), neqs


def is_var(t):
    return t.startswith("?")


def local(t):
    return re.split(r"[#/]", t.strip("<>"))[-1]


def matches(atom, binding, by_p, sp, po):
    s, p, o = atom
    s = binding.get(s, s)
    o = binding.get(o, o)
    if not is_var(s) and not is_var(o):
        if o in sp[p].get(s, ()):
            yield {}
    elif not is_var(s):
        for x in sp[p].get(s, ()):
            yield {o: x}
    elif not is_var(o):
        for x in po[p].get(o, ()):
            yield {s: x}
    else:
        for x, y in by_p[p]:
            if s == o and x != y:
                continue
            yield {s: x} if s == o else {s: x, o: y}


def order_atoms(atoms, bound, by_p):
    remaining, ordered, bound = list(atoms), [], set(bound)
    while remaining:
        def cost(a):
            n_bound = sum(1 for t in (a[0], a[2]) if not is_var(t) or t in bound)
            return (-n_bound, len(by_p[a[1]]))
        best = min(remaining, key=cost)
        ordered.append(best)
        remaining.remove(best)
        bound |= {t for t in (best[0], best[2]) if is_var(t)}
    return ordered


def support_papers(atoms, head, neqs, by_p, sp, po, limit=200000):
    """Distinct papers among bindings where body AND head hold."""
    papers, count = set(), 0
    for hb in matches(head, {}, by_p, sp, po):
        ordered = order_atoms(atoms, hb.keys(), by_p)
        stack = [(0, hb)]
        while stack:
            i, b = stack.pop()
            if i == len(ordered):
                if any(b.get(x, x) == b.get(y, y) for x, y in neqs):
                    continue
                for v in b.values():
                    m = PAPER.search(v)
                    if m:
                        papers.add(v[m.start():].split("__")[0])
                count += 1
                if count > limit:
                    return papers
                continue
            for ext in matches(ordered[i], b, by_p, sp, po):
                nb = dict(b)
                nb.update(ext)
                stack.append((i + 1, nb))
    return papers


def siblings(atoms, var):
    """Variables that AMIE may bind to `var` itself:
    - joined to `var` through the same relation and value (?var r ?y, ?z r ?y  or  ?y r ?var, ?y r ?z)
    - joined through a pair of inverse relations (?z p ?m, ?m q ?var  with q the inverse of p)."""
    out = set()
    for a in atoms:
        for c in atoms:
            if a is c:
                continue
            if a[1] == c[1]:
                if a[0] == var and c[2] == a[2] and is_var(c[0]) and c[0] != var:
                    out.add(c[0])
                if a[2] == var and c[0] == a[0] and is_var(c[2]) and c[2] != var:
                    out.add(c[2])
            if c[2] == var and a[2] == c[0] and is_var(a[0]) and a[0] != var and (a[1], c[1]) in INVERSES:
                out.add(a[0])
            if a[0] == var and c[0] == a[2] and is_var(c[2]) and c[2] != var and (a[1], c[1]) in INVERSES:
                out.add(c[2])
    return out


def tautology(atoms, head):
    # head relation reused on ?a in the body
    if any(a[1] == head[1] and a[0] == head[0] for a in atoms):
        return True
    # twin atoms ?i r ?x / ?i r ?y (true when ?x = ?y)
    if any(a[0] == c[0] and a[1] == c[1] and a[2] != c[2]
           for a in atoms for c in atoms if a is not c):
        return True
    # head copied from a sibling of ?a (true when the sibling is ?a itself)
    sib = siblings(atoms, head[0])
    return any(a[1] == head[1] and a[0] in sib and a[2] == head[2] for a in atoms)


def disconnected(atoms, head):
    """True when the body does not link ?a (and ?b) through variables.
    Example: ?i appliesToCountry nigeria, ?a employsModel weibull, ?i targetsEnergyResource ?b."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    variables = set()
    for s, _, o in atoms:
        vs = [t for t in (s, o) if is_var(t)]
        variables.update(vs)
        for v in vs:
            find(v)
        if len(vs) == 2:
            parent[find(vs[0])] = find(vs[1])
    anchors = [t for t in (head[0], head[2]) if is_var(t)]
    if any(a not in variables for a in anchors):
        return True
    root = find(anchors[0])
    return any(find(v) != root for v in variables)


def inverse(atoms, head):
    return len(atoms) == 1 and atoms[0][0] == head[2] and atoms[0][2] == head[0]


def readable(text):
    return re.sub(r"<[^>]*?([^/#>]+)>", r"\1", text).replace("  ", " ").strip()


def main():
    rules_path, kg_path, out_dir = Path(RULES_FILE), Path(KG_FILE), Path(OUTPUT_DIR)
    for path in (rules_path, kg_path):
        if not path.is_file():
            sys.exit(f"Missing file: {path}  (edit the settings at the top of filter_rules.py)")
    out_dir.mkdir(parents=True, exist_ok=True)

    print("Loading KG ...", flush=True)
    by_p, sp, po = read_kg(kg_path)
    INVERSES.update(inverse_pairs(sp))
    print("Inverse relation pairs found in the KG: " + ", ".join(f"{local(p)}/{local(q)}" for p, q in sorted(INVERSES)), flush=True)

    with rules_path.open(encoding="utf-8") as handle:
        rows = [r for r in csv.reader(handle, delimiter="\t") if r]
    header = next((r for r in rows if any("Head Coverage" in c for c in r)), None)
    rules = [r for r in rows if "=>" in r[0]]
    if header is not None and len(header) == len(rules[0]) - 1:
        header = ["Rule"] + header
    names = [h.lower() for h in header] if header else []
    i_pca = next((i for i, h in enumerate(names) if "pca" in h and "conf" in h), 3)
    i_sup = next((i for i, h in enumerate(names) if h in ("support", "positive examples")), 4)

    annotated, survivors = [], []
    for n, row in enumerate(rules, 1):
        if n % 200 == 0:
            print(f"  {n}/{len(rules)} rules checked", flush=True)
        atoms, head, neqs = parse_rule(row[0])
        pca, sup = float(row[i_pca]), float(row[i_sup])
        lift, n_papers, reason = "", "", ""

        if PAPER.search(row[0]):
            reason = "F1 paper-specific constant"
        elif tautology(atoms, head) or inverse(atoms, head) or disconnected(atoms, head):
            reason = "F2 tautology, inverse or disconnected body"
        else:
            if not is_var(head[2]):
                subjects = len(sp[head[1]])
                base = len(po[head[1]].get(head[2], ())) / subjects if subjects else 0
                lift = round(pca / base, 3) if base else ""
                if lift != "" and lift < MIN_LIFT:
                    reason = f"F3 lift < {MIN_LIFT}"
            if not reason:
                papers = support_papers(atoms, head, neqs, by_p, sp, po)
                n_papers = len(papers)
                if n_papers < MIN_PAPERS:
                    reason = f"F4 fewer than {MIN_PAPERS} papers"

        conclusion = f"{local(head[1])} {local(head[2])}" if not is_var(head[2]) else local(head[1])
        record = row + [readable(row[0]), conclusion, lift, n_papers, reason]
        annotated.append(record)
        if not reason:
            survivors.append((conclusion, pca, sup, record))

    by_conclusion = defaultdict(list)
    for conclusion, pca, sup, record in survivors:
        by_conclusion[conclusion].append((pca, sup, record))
    selected = []
    for conclusion, items in by_conclusion.items():
        items.sort(key=lambda t: (-t[0], -t[1]))
        for rank, (_, _, record) in enumerate(items):
            if rank < TOP_K:
                selected.append(record)
            else:
                record[-1] = f"F5 not in top {TOP_K} for its conclusion"

    extra = ["Readable rule", "Conclusion", "Lift", "Papers", "Removed by"]
    cols = (header or [f"col{i}" for i in range(len(rules[0]))]) + extra
    with (out_dir / "rules_annotated.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(cols)
        w.writerows(annotated)
    with (out_dir / "rules_selected.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(cols[:-1])
        w.writerows(r[:-1] for r in sorted(selected, key=lambda r: (r[-4], -float(r[i_pca]))))

    counts = defaultdict(int)
    for r in annotated:
        counts[r[-1].split(" ")[0] if r[-1] else "kept"] += 1
    print(f"\nRules read: {len(rules)}")
    for key in ("F1", "F2", "F3", "F4", "F5"):
        print(f"  removed by {key}: {counts[key]}")
    print(f"Selected: {len(selected)} rules, {len(by_conclusion)} conclusions")
    print(f"Files: {out_dir / 'rules_annotated.tsv'}\n       {out_dir / 'rules_selected.tsv'}")


if __name__ == "__main__":
    main()
