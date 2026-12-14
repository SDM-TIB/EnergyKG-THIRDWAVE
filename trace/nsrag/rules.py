"""AMIE / CoPCA rules and a deterministic rule engine.

The engine was validated against the AMIE statistics stored in the CoPCA (E8) file: support, body size and PCA body size are identical for
94.9 % of the 312 FrenchRoyalty rules and the PCA agrees within 0.01 for all of them (see tests/test_integration_fr.py).
Everything is deterministic: atoms are joined most-selective-first and candidate lists are iterated in sorted order, so results do not
depend on PYTHONHASHSEED, on the machine or on the process.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .kg import Graph


def is_var(t: str) -> bool:
    return t.startswith("?")


@dataclass(frozen=True)
class Rule:
    idx: int
    body: tuple
    head: tuple
    fun_var: str
    pca: float
    pv: float          # CoPCA PCA_valid  (confidence among entities that satisfy the shapes)
    pi: float          # CoPCA PCA_invalid
    sv: float = 0.0    # Support_valid / Support_invalid / PCABody_valid / PCABody_invalid (counts behind pv, pi)
    si: float = 0.0
    bv: float = 0.0
    bi: float = 0.0
    support: float = 0.0
    pca_body: float = 0.0
    head_coverage: float = 0.0
    pca_subj: float = 0.0   # pair-count PCA anchored on the head SUBJECT for every rule (CoPCA's anchor), as opposed to `pca` (AMIE: anchored on the functional variable)

    @property
    def head_relation(self):
        return self.head[1]

    @property
    def fun_side(self) -> str:
        """'subject' / 'object' when the functional variable is the subject / object variable of the head, else 'other'."""
        return "subject" if self.fun_var == self.head[0] else "object" if self.fun_var == self.head[2] else "other"


def parse_rule(body: str, head: str):
    b, h = body.split(), head.split()
    return tuple(tuple(b[i:i + 3]) for i in range(0, len(b), 3)), tuple(h[:3])


COLUMN_ALIASES = {   # the E8 files of the three KGs do not share one schema (YAGO3-10 uses other names)
    "pca": ("PCA_Confidence", "Pca_Confidence"), "pv": ("PCA_valid",), "pi": ("PCA_invalid",),
    "sv": ("Support_valid",), "si": ("Support_invalid",), "bv": ("PCABody_valid",), "bi": ("PCABody_invalid",),
    "support": ("Positive Examples", "Support"), "pca_body": ("PCA Body size", "Pca_Body_Size"), "head_coverage": ("Head Coverage",),
    "fun_var": ("Functional_variable",), "body": ("Body",), "head": ("Head",)}
REQUIRED = ("body", "head", "fun_var", "pca", "pv", "pi")


def resolve_columns(columns) -> dict:
    out = {}
    for key, names in COLUMN_ALIASES.items():
        hit = next((n for n in names if n in columns), None)
        if hit is not None:
            out[key] = hit
    missing = [k for k in REQUIRED if k not in out]
    if missing:
        raise ValueError(f"E8 file lacks required columns for {missing}; columns found: {list(columns)}")
    return out


def load_rules(e8_csv: str, nan_policy: str = "error", info: dict | None = None) -> list[Rule]:
    """Rules in the order of the CoPCA E8 file (row i == CoPCA_R{i:05d}).

    A missing or non-numeric PCA / PCA_valid / PCA_invalid is an ERROR by default: silently replacing it by 0 would turn the CoPCA arm into a
    PCA arm without any warning.  nan_policy='pca' replaces a missing PCA_valid / PCA_invalid by the rule's PCA (neutral prior) and records how many.
    """
    E = pd.read_csv(e8_csv)
    col = resolve_columns(list(E.columns))
    # AMIE writes log lines after the rules ("Mining done in ...", "Total time ...", "N rules mined."); they have no head and are not rules.
    footer = E[col["head"]].isna() | (E[col["head"]].astype(str).str.strip() == "")
    if info is not None:
        info["footer_rows_dropped"] = int(footer.sum()); info["footer_examples"] = E.loc[footer, col["body"]].astype(str).head(3).tolist()
    E = E[~footer].reset_index(drop=True)
    for k in ("pca", "pv", "pi"):
        E[col[k]] = pd.to_numeric(E[col[k]], errors="coerce")
    bad = {k: int(E[col[k]].isna().sum()) for k in ("pca", "pv", "pi") if E[col[k]].isna().any()}
    if bad:
        if nan_policy == "error" or "pca" in bad:
            raise ValueError(f"{e8_csv}: missing or non-numeric values {bad}; refusing to substitute 0 (use nan_policy='pca' for PCA_valid / PCA_invalid)")
        for k in ("pv", "pi"):
            E[col[k]] = E[col[k]].fillna(E[col["pca"]])
    num = lambda r, k: float(r[col[k]]) if k in col and pd.notna(r[col[k]]) else 0.0
    out = []
    for i, r in E.iterrows():
        body, head = parse_rule(r[col["body"]], r[col["head"]])
        out.append(Rule(i, body, head, str(r[col["fun_var"]]), num(r, "pca"), num(r, "pv"), num(r, "pi"), num(r, "sv"), num(r, "si"), num(r, "bv"), num(r, "bi"),
                        num(r, "support"), num(r, "pca_body"), num(r, "head_coverage")))
    return out


def fun_side_table(rules) -> dict:
    """Counts of rules by the side of the head on which the functional variable sits (audit before using an entity-conditional score)."""
    c = defaultdict(int)
    for r in rules:
        c[r.fun_side] += 1
    return dict(c)


def solve(g: Graph, atoms, env, budget):
    """Yield every binding of the conjunction `atoms` that extends `env`; `budget` is a one-element list decremented per expansion."""
    if not atoms:
        yield env
        return
    best, bi = None, 0
    for i, (s, r, o) in enumerate(atoms):
        sv, ov = env.get(s, None if is_var(s) else s), env.get(o, None if is_var(o) else o)
        n = 0 if (sv is not None and ov is not None) else len(g.sp[(sv, r)]) if sv is not None else len(g.po[(r, ov)]) if ov is not None else len(g.rel[r])
        if best is None or n < best:
            best, bi = n, i
    s, r, o = atoms[bi]
    rest = atoms[:bi] + atoms[bi + 1:]
    sv, ov = env.get(s, None if is_var(s) else s), env.get(o, None if is_var(o) else o)
    if sv is not None and ov is not None:
        if (sv, r, ov) in g.facts:
            yield from solve(g, rest, env, budget)
    elif sv is not None:
        for x in sorted(g.sp[(sv, r)]):
            budget[0] -= 1
            if budget[0] < 0:
                return
            yield from solve(g, rest, {**env, o: x} if is_var(o) else env, budget)
    elif ov is not None:
        for x in sorted(g.po[(r, ov)]):
            budget[0] -= 1
            if budget[0] < 0:
                return
            yield from solve(g, rest, {**env, s: x} if is_var(s) else env, budget)
    else:
        for x, y in g.rel[r]:
            budget[0] -= 1
            if budget[0] < 0:
                return
            e = dict(env)
            if is_var(s):
                e[s] = x
            if is_var(o):
                if o in e and e[o] != y:
                    continue
                e[o] = y
            yield from solve(g, rest, e, budget)


def amie_metrics(g: Graph, rule: Rule, max_bindings: int = 2_000_000):
    """(support, body size, PCA body size) of `rule` on `g`, with AMIE's definitions; None if the binding budget is exhausted."""
    hr, hx, hy = rule.head[1], rule.head[0], rule.head[2]
    pairs, budget = set(), [max_bindings]
    for env in solve(g, list(rule.body), {}, budget):
        pairs.add((env[hx], env[hy]))
    if budget[0] < 0:
        return None
    sup = sum((x, hr, y) in g.facts for x, y in pairs)
    subj = rule.fun_var == hx
    pca = sum((len(g.sp[(x, hr)]) > 0) if subj else (len(g.po[(hr, y)]) > 0) for x, y in pairs)
    return sup, len(pairs), pca


def rescore(g: Graph, rules, max_bindings: int = 2_000_000) -> pd.DataFrame:
    """Recompute support / body / PCA body / PCA confidence of every rule on graph `g` (e.g. on G_I, to measure leakage)."""
    rows = []
    for r in rules:
        m = amie_metrics(g, r, max_bindings)
        rows.append({"rule": r.idx, "support": np.nan, "body": np.nan, "pca_body": np.nan, "pca": np.nan} if m is None else
                    {"rule": r.idx, "support": m[0], "body": m[1], "pca_body": m[2], "pca": (m[0] / m[2]) if m[2] else 0.0})
    return pd.DataFrame(rows)


def index_by_head(rules):
    d = defaultdict(list)
    for r in rules:
        d[r.head_relation].append(r.idx)
    return d


def derive(g: Graph, rules, by_head, entity: str, relation: str, max_bindings: int = 2_000_000):
    """{rule index: set(objects)} derived for the query (entity, relation, ?) on graph `g`."""
    res = {}
    for i in by_head.get(relation, []):
        rule = rules[i]
        if not is_var(rule.head[0]):
            continue
        ys = set()
        for env in solve(g, list(rule.body), {rule.head[0]: entity}, [max_bindings]):
            y = env.get(rule.head[2], None if is_var(rule.head[2]) else rule.head[2])
            if y is not None:
                ys.add(y)
        if ys:
            res[i] = ys
    return res


def conditional_stats(g: Graph, rules, invalid, k: float = 0.0, max_bindings: int = 2_000_000) -> list[Rule]:
    """OBSOLETE - NOT the CoPCA definition (use `copca_stats`).  Rules with ALL their statistics recomputed on graph `g`, including a CoPCA-STYLE conditional confidence.

    For each rule, every PCA-body instantiation is assigned to the validity of its FUNCTIONAL ENTITY (subject of the head if the functional variable is the
    head subject, object otherwise) according to `invalid` (entities violating a shape on `g`).  pv = support_valid / pca_body_valid and
    pi = support_invalid / pca_body_invalid, optionally shrunk toward the PCA with k pseudo-counts.

    This is NOT a reproduction of the CoPCA calculator (its exact counts could not be reproduced: at best 12.5 % of the FrenchRoyalty rules).  It is an
    independent, leak-free implementation of the same idea, so that the effect of validity-conditioned confidence can be measured with statistics that
    never saw the removed facts.  The rule STRUCTURES still come from the file (frozen-rule setting); re-mining on G_I is a separate step.
    """
    import dataclasses
    out = []
    for r in rules:
        hr, hx, hy = r.head[1], r.head[0], r.head[2]
        pairs, budget = set(), [max_bindings]
        for env in solve(g, list(r.body), {}, budget):
            pairs.add((env[hx], env[hy]))
        if budget[0] < 0:
            out.append(r); continue                                                   # budget exhausted: keep the file statistics, flagged by identity
        subj = r.fun_var == hx
        kept = [(x, y) for x, y in pairs if ((len(g.sp[(x, hr)]) > 0) if subj else (len(g.po[(hr, y)]) > 0))]
        sup = sum((x, hr, y) in g.facts for x, y in kept)
        sv = bv = si = bi = 0
        for x, y in kept:
            inv = (x if r.fun_var == hx else y) in invalid
            pos = (x, hr, y) in g.facts
            if inv:
                bi += 1; si += pos
            else:
                bv += 1; sv += pos
        pca = sup / len(kept) if kept else 0.0
        out.append(dataclasses.replace(r, pca=pca, pv=(sv + k * pca) / (bv + k) if (bv + k) else 0.0, pi=(si + k * pca) / (bi + k) if (bi + k) else 0.0,
                                       sv=float(sv), si=float(si), bv=float(bv), bi=float(bi), support=float(sup), pca_body=float(len(kept))))
    return out


def rule_variables(rule: Rule) -> list:
    """Variables of a rule, in a deterministic order."""
    vs = {t for a in rule.body + (rule.head,) for t in (a[0], a[2]) if is_var(t)}
    return sorted(vs)


def anchor_variable(rule: Rule) -> str:
    """The variable whose VALIDITY the CoPCA calculator conditions on: `?a` when the rule has it, else the first variable.
    (constraint-driven-pca-calculator.py: `entity_var = '?a' if '?a' in all_vars else list(all_vars)[0]`; the second branch iterates a Python set, which is not
    reproducible, so the first variable in sorted order is used here.)  It is NOT the functional variable of the rule."""
    vs = rule_variables(rule)
    return "?a" if "?a" in vs else (vs[0] if vs else "?a")


def _copca_sets(g: Graph, r: Rule, max_bindings: int):
    """(support anchors, PCA-body anchors, (support pairs, None, PCA-body pairs) anchored on the functional variable, same anchored on the head subject), or four None if the budget is exhausted.

    SEEDED enumeration: the PCA body only keeps instantiations whose head subject has some fact of the head relation, so the body is solved once per such subject (bound in
    advance) instead of joining the whole body first.  The result is identical to the full join and far cheaper when the body is a hub join (DB100K rule 3062,
    `?a type ?f  ?b type ?f => ?a similar ?b`: 16 head subjects against a cross product over classes that exceeded two million bindings)."""
    hs, hr, ho = r.head
    a = anchor_variable(r)
    sup_a, body_a, pairs_sup, pairs_body = set(), set(), set(), set()
    budget = [max_bindings]
    subj_seeds = sorted({x for x, _ in g.rel.get(hr, [])}) if is_var(hs) else ([hs] if g.sp.get((hs, hr)) else [])
    for s_val in subj_seeds:
        for env in solve(g, list(r.body), {hs: s_val} if is_var(hs) else {}, budget):
            if a not in env:
                continue
            body_a.add(env[a])
            o_val = env.get(ho, None if is_var(ho) else ho)
            hit = o_val is not None and (s_val, hr, o_val) in g.facts
            if hit:
                sup_a.add(env[a])
    if budget[0] < 0:
        return None, None, None, None
    # AMIE confidences (pairs): the functional variable is the head SUBJECT or OBJECT; seed on the one the rule uses
    fun_subject = r.fun_var == hs
    seeds = subj_seeds if fun_subject else sorted({y for _, y in g.rel.get(hr, [])})
    seed_var = hs if fun_subject else ho
    for v in seeds:
        if not is_var(seed_var):
            break
        for env in solve(g, list(r.body), {seed_var: v}, budget):
            x, y = env.get(hs, None if is_var(hs) else hs), env.get(ho, None if is_var(ho) else ho)
            if x is None or y is None:
                continue
            pairs_body.add((x, y))
            if (x, hr, y) in g.facts:
                pairs_sup.add((x, y))
    if budget[0] < 0:
        return None, None, None, None
    m_subj = (len(pairs_sup), None, len(pairs_body))
    if not fun_subject and is_var(hs):             # pair counts anchored on the head SUBJECT even when the functional variable is the object
        ps_sup, ps_body = set(), set()
        for v in subj_seeds:
            for env in solve(g, list(r.body), {hs: v}, budget):
                x, y = v, env.get(ho, None if is_var(ho) else ho)
                if y is None:
                    continue
                ps_body.add((x, y))
                if (x, hr, y) in g.facts:
                    ps_sup.add((x, y))
        if budget[0] < 0:
            return None, None, None, None
        m_subj = (len(ps_sup), None, len(ps_body))
    return sup_a, body_a, (len(pairs_sup), None, len(pairs_body)), m_subj


def copca_stats(g: Graph, rules, invalid, max_bindings: int = 2_000_000, cache: dict | None = None, report: dict | None = None) -> list[Rule]:
    """Re-implementation of the CoPCA constraint-driven PCA calculator on graph `g` (set semantics, no SPARQL).

    For each rule and the anchor variable `a` (see `anchor_variable`), over the DISTINCT entities bound to `a`:
        support_valid   = #{a valid   : body and head hold}          support_invalid   = same for invalid a
        pca_body_valid  = #{a valid   : body holds and the head SUBJECT has some object for the head relation}      pca_body_invalid = same for invalid a
        PCA_valid = support_valid / pca_body_valid ;  PCA_invalid = support_invalid / pca_body_invalid   (0 when the denominator is 0, as in the original)
    `invalid` = the entities of the validation report (every other entity is valid).  The head subject is the PCA anchor even when the rule's functional variable
    is the object (as in the original).  The standard AMIE confidences (pca, support, pca_body) are recomputed on `g` by `amie_metrics`.

    `cache` (a dict, one per graph) keeps, for each rule, the sets of anchor entities and the AMIE statistics: the expensive joins then run ONCE per graph, and
    several partitions of the same graph (regimes X1 / X2, X3 / X4) only re-count.
    `report` (a dict) receives `exhausted`: the indices of the rules whose join exceeded `max_bindings`; for those the file statistics are returned UNCHANGED and
    the rule must NOT be counted as reproduced."""
    import dataclasses
    out = []
    if report is not None:
        report.setdefault("exhausted", [])
    for r in rules:
        if cache is not None and r.idx in cache:
            sup_a, body_a, m, ms = cache[r.idx]
        else:
            sup_a, body_a, m, ms = _copca_sets(g, r, max_bindings)
            if cache is not None:
                cache[r.idx] = (sup_a, body_a, m, ms)
        if sup_a is None:
            if report is not None:
                report["exhausted"].append(r.idx)
            out.append(r); continue                                                     # budget exhausted: keep the file statistics
        sv = len([e for e in sup_a if e not in invalid]); si = len(sup_a) - sv
        bv = len([e for e in body_a if e not in invalid]); bi = len(body_a) - bv
        pca = (m[0] / m[2]) if m and m[2] else 0.0
        pca_s = (ms[0] / ms[2]) if ms and ms[2] else 0.0
        out.append(dataclasses.replace(r, pca=pca, pca_subj=pca_s, pv=(sv / bv) if bv else 0.0, pi=(si / bi) if bi else 0.0, sv=float(sv), si=float(si), bv=float(bv), bi=float(bi),
                                       support=float(m[0]) if m else r.support, pca_body=float(m[2]) if m else r.pca_body))
    return out


def derive_anchored(g: Graph, rules, by_head, entity: str, relation: str, max_bindings: int = 2_000_000):
    """{rule index: {candidate: set of ANCHOR entities}} for the query (entity, relation, ?).  The anchor of a derivation is the entity bound to the rule's
    anchor variable (`anchor_variable`, i.e. `?a`): the entity whose validity the CoPCA statistics PCA_valid / PCA_invalid are conditioned on."""
    res = {}
    for i in by_head.get(relation, []):
        rule = rules[i]
        if not is_var(rule.head[0]):
            continue
        a = anchor_variable(rule)
        per = {}
        for env in solve(g, list(rule.body), {rule.head[0]: entity}, [max_bindings]):
            y = env.get(rule.head[2], None if is_var(rule.head[2]) else rule.head[2])
            if y is not None:
                per.setdefault(y, set()).add(env.get(a, entity))
        if per:
            res[i] = per
    return res
