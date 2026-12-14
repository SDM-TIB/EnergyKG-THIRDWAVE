"""E-C : at which rate of DETECTABLE errors does a constraint filter pay off?   Builder of the prompts (pure CPU, deterministic, no LLM call).  Protocol: docs/Protocole_E-C_declare_avant_execution.md

SCOPE (declared, narrow on purpose).  One KG (DB100K), ONE constraint, the only one admitted by the shape audit: MusicianBandShape,
    ?x associatedBand ?b  with no  ?b associatedMusicalArtist ?x     (a pattern of reciprocity; the audit found it discriminating by the SUBJECT).
QUESTIONS : "associatedBand of X", random held-out facts, one per subject, whose subject does NOT already violate the shape in the incomplete graph (otherwise a new bad candidate creates no NEW violating entity).
EVIDENCE  : the real rule candidates (same generator as v24: target relation first, then PCA confidence = P1 order) plus m INJECTED DISTRACTORS (false facts, never an answer), ordered by confidence like real ones; 4 candidate lines at most are shown (12-line context).
DISTRACTORS: kind D = DETECTABLE  (adding it creates a NEW violation of the shape: the differential check flags it);
             kind U = UNDETECTABLE BY CONSTRUCTION (the reciprocal fact is added to the VALIDATION copy of the graph only, never to the prompt: the filter cannot see the error; an artificial limit case, declared as such).
FILTERS    : NF none | SF differential SHACL check (remove every flagged candidate, real or injected) | RF random removal of the SAME NUMBER of candidates | OF oracle (remove the injected ones).
Nested design: the m=2 distractors are the first 2 of the m=4 ones, and so on, so that the levels are paired.
"""
from __future__ import annotations

import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

from .benchmark import make_question_template
from .controls import EntityMasker, _ngram_hits, render_prompt
from .evidence import build_indexes, ground_rule_pool, ns_retrieve_like, rules_by_head_relation, rules_flat, semantic_facts_v20_order
from .v24 import MAX_INFERRED, fixed_context, incident_index, onehop, sha16

REL, REV, SHAPE = "associatedBand", "associatedMusicalArtist", "MusicianBandShape"
LEVELS = (2, 4, 8)                      # numbers of injected distractors per question
M_MAX = max(LEVELS)
ARMS = ("NF", "SF", "RF", "OF")
KINDS = ("D", "U")
MIN_ELIGIBLE = 100                      # fewer eligible questions: the build stops (declared)
MIN_FLAGGED_SHARE = 0.9                 # gate: among the random wrong objects checked for kind D, the share the differential check flags must be at least this (else the shape does not act on this graph)


def restrict_shapes(au, names):
    """Keep only the named shapes in a ShapeAuditor (the others would cost minutes on a large graph and are not admitted)."""
    names = set(names)
    for attr in ("queries", "patterns", "shape_targets"):
        d = getattr(au, attr)
        for k in [k for k in d if k not in names]:
            del d[k]
    au._base, au._memo = None, {}
    missing = names - set(au.queries)
    if missing:
        raise SystemExit(f"shape(s) {sorted(missing)} not found in the shape file")


def flagged(au, fact, coherent: bool = False, rev: str = REV) -> bool:
    """Does adding `fact` create a NEW violation?  coherent=True: the reciprocal fact is added to the validation copy first (the error becomes invisible to this constraint)."""
    t_rev = None
    if coherent:
        s, r, o = fact
        t_rev = au._triple((o, rev, s))
        if t_rev is None:
            return True                                                    # cannot be made coherent: report it as flagged so that the caller rejects it
        au.rdf.add(t_rev)
    try:
        return au.delta_new(fact)["status"] == "invalid"
    finally:
        if t_rev is not None:
            au.rdf.remove(t_rev)


def draw_fakes(qid, kind, s, gold, band_pool, G, is_flagged, conf_pool, seed, rel=REL, rev=REV, m_max=M_MAX, max_tries=3000, avoid=frozenset()):
    """Ordered list of up to m_max false candidates (fact, confidence) for question `qid`.  Deterministic.  A distractor is never a true fact of the graph, never an answer, never a self-loop,
    never has its reciprocal in the graph (it would then be a plausible TRUE answer), never duplicates a real candidate (`avoid`: their objects).  Kind D must be flagged by the check, kind U must not (coherent validation copy)."""
    rng = random.Random(f"{seed}|{qid}|{kind}")
    out, seen, tries, checked, flagged_n = [], set(), 0, 0, 0
    while len(out) < m_max and tries < max_tries:
        tries += 1
        o = rng.choice(band_pool)
        if o == s or o in gold or o in seen or o in avoid or (s, rel, o) in G or (o, rev, s) in G:
            continue
        f = (s, rel, o)
        fl = is_flagged(f, kind == "U")
        checked += 1; flagged_n += fl
        if (kind == "D") != fl:
            continue
        seen.add(o); out.append((f, rng.choice(conf_pool)))
    return out, {"tries": tries, "accepted": len(out), "checked": checked, "flagged_among_checked": flagged_n}


def assemble(real, fakes, flags, arm, key):
    """Candidate list shown to the model for a filter arm.  `real`, `fakes`: lists of (fact, confidence); `flags`: fact -> flagged by the check.  Ordered like the v20 generator (P1): lines of the TARGET relation first, then by confidence; real before injected on ties.
    Returns the kept items [(fact, conf, injected)] BEFORE the 4-line display cap."""
    items = [(f, c, False) for f, c in real] + [(f, c, True) for f, c in fakes]
    items.sort(key=lambda x: (x[0][1] != REL, -x[1], x[2], repr(x[0])))
    if arm == "NF":
        return items
    if arm == "SF":
        return [x for x in items if not flags.get(x[0], False)]
    if arm == "OF":
        return [x for x in items if not x[2]]
    if arm == "RF":
        k = sum(bool(flags.get(x[0], False)) for x in items)
        drop = set(random.Random(f"{key}|RF").sample(range(len(items)), min(k, len(items))))
        return [x for i, x in enumerate(items) if i not in drop]
    raise ValueError(arm)


def labelled(kept):
    return [(f, "INFERRED(conf=%.2f)" % c) for f, c, _ in kept]


LEVELS_EC2 = (1, 2, 4, 8)
KINDS_EC2 = ("D",)


def build_ec(name, kg_nt, shapes_ttl, e8_csv=None, n_q=500, seed=42, cap=100, pool_factor=3, log=print, levels=LEVELS, kinds=KINDS, true_candidate=False):
    """true_candidate=True (E-C2): the TRUE answer fact is injected as one more INFERRED candidate (confidence drawn from the PCA pool, ΔSHACL status computed), so that the filter has something to gain (it removes distractors) and something to lose (it removes the true candidate when the shape flags it)."""
    import rdflib
    from .constraints import ShapeAuditor
    from .rules import load_rules
    t0 = time.time()
    log(f"[{name}] loading the semantic graph")
    facts = semantic_facts_v20_order(kg_nt); G = set(facts); out_idx, in_idx = incident_index(facts)
    cidx = defaultdict(set)
    for s, r, o in facts:
        cidx[(s, r)].add(o)
    band_pool = sorted({o for s, r, o in facts if r == REL})
    by_subject = defaultdict(list)
    for s, r, o in facts:
        if r == REL:
            by_subject[s].append(o)
    rng = random.Random(f"{seed}|ec|{name}")
    subjects = sorted(by_subject); rng.shuffle(subjects)
    pool = [(s, REL, rng.choice(sorted(by_subject[s]))) for s in subjects[: pool_factor * n_q]]
    removed = set(pool)
    log(f"[{name}] relation {REL}: {len(by_subject)} subjects, {len(band_pool)} distinct objects; pool of {len(pool)} held-out facts (one per subject)")
    # ---- the constraint engine on the INCOMPLETE graph ----------------------------------------------------------------------------------------------------------------------
    data = rdflib.Graph(); data.parse(str(kg_nt), format="nt"); shapes = rdflib.Graph(); shapes.parse(str(shapes_ttl), format="turtle")
    au = ShapeAuditor(data, shapes, removed=removed); del data
    restrict_shapes(au, [SHAPE]); targets = au.shape_targets.get(SHAPE)
    viol = au.violating_entities()
    log(f"[{name}] constraint engine ready ({time.time() - t0:.0f} s): shape targets {None if targets is None else len(targets)}, violating entities {len(viol)}")
    eligible = [h for h in pool if h[0] not in viol][:n_q]
    if len(eligible) < MIN_ELIGIBLE:
        raise SystemExit(f"GATE FAILED: only {len(eligible)} eligible questions (< {MIN_ELIGIBLE}): {len(pool)} pool, {len([h for h in pool if h[0] in viol])} subjects already violate the shape")
    # ---- EARLY GATE: does the shape act on this graph?  (a wrong target class would make every check say "valid" and the draw of detectable distractors would run for hours) ------------------------
    probe_rng = random.Random(f"{seed}|probe|{name}"); probe, hit = 0, 0
    for h in eligible[:40]:
        o = probe_rng.choice(band_pool)
        if o in cidx[(h[0], REL)] or (o, REV, h[0]) in G or o == h[0]:
            continue
        probe += 1; hit += flagged(au, (h[0], REL, o))
    log(f"[{name}] early gate: {hit}/{probe} random wrong objects are flagged by {SHAPE}")
    if probe and hit / probe < MIN_FLAGGED_SHARE:
        raise SystemExit(f"GATE FAILED: only {hit}/{probe} random wrong objects are flagged by {SHAPE} (< {MIN_FLAGGED_SHARE}): the shape does not act on this graph (empty target class? wrong namespace?)")
    # ---- real evidence ---------------------------------------------------------------------------------------------------------------------------------------------------------
    rules_info = {"rules_in_file": 0, "rules_for_relation": 0, "groundings": 0}
    GR, rbr, conf_pool = [], {}, []
    if e8_csv:
        rules = load_rules(e8_csv); rbr = rules_by_head_relation(rules, 0.4); rf_all = rules_flat(rules, 0.4)
        rf = [r for r in rf_all if r["head"][1] == REL]
        conf_pool = sorted(r["pca_confidence"] for r in rf) or sorted(r["pca_confidence"] for r in rf_all)
        rules_info.update(rules_in_file=len(rf_all), rules_for_relation=len(rf))
        if rf_all:
            GR = ground_rule_pool(facts, rf_all, cap); rules_info["groundings"] = len(GR)           # ALL rules, as the v24 random set: the evidence is what the pipeline would show
        log(f"[{name}] rules with PCA >= 0.4: {len(rf_all)}, with head {REL}: {len(rf)}, groundings (cap {cap}): {len(GR)} ({time.time() - t0:.0f} s)")
    if not conf_pool:
        conf_pool = [round(0.40 + 0.02 * i, 2) for i in range(30)]
    GI = G - removed; idx = build_indexes(sorted(GI))
    masker = EntityMasker.from_graph(facts, extra=[x for h in eligible for x in (h[0], h[2])], salt=f"nsrag-ec|{name}"); names = set(masker.entities)
    # ---- questions, candidates, statuses, prompts --------------------------------------------------------------------------------------------------------------------------
    unique, index, residual, stats = {}, [], [], Counter()
    lat, shortage, checked_D, flagged_D = [], 0, 0, 0
    for qi, head in enumerate(eligible):
        s, _, hard = head; qid = f"{name}-{'EC2' if true_candidate else 'EC'}_{qi:05d}"; gold = cidx[(s, REL)]
        decl = onehop(s, out_idx, in_idx, removed)
        cands = ns_retrieve_like(s, GI, idx, GR, rbr, REL, removed, max_facts=MAX_INFERRED, max_proofs=200, prove_budget=40) if GR else []
        real, selfloops = [], 0
        for c in cands:
            f = tuple(c["head"])
            if f[0] == f[2]:
                selfloops += 1; continue                                  # a candidate whose subject and object coincide is a generator defect (seen in v24 prompts)
            real.append((f, float(c["pca_confidence"])))
        stats["self_loops_dropped"] += selfloops
        if true_candidate:
            real.append((head, random.Random(f"{seed}|{qid}|T").choice(conf_pool)))
        fl = {}
        for f, _ in real:
            t1 = time.perf_counter(); fl[f] = flagged(au, f); lat.append((time.perf_counter() - t1) * 1000)
        hard_flaggable = flagged(au, head)
        fakes, info = {}, {}
        for kind in kinds:
            def isf(f, coh, _au=au):
                t1 = time.perf_counter(); r = flagged(_au, f, coh); lat.append((time.perf_counter() - t1) * 1000); return r
            fakes[kind], info[kind] = draw_fakes(qid, kind, s, gold, band_pool, G, isf, conf_pool, seed, avoid={f[2] for f, _ in real})
            shortage += len(fakes[kind]) < max(levels)
        checked_D += info["D"]["checked"]; flagged_D += info["D"]["flagged_among_checked"]
        stats["real_candidates"] += len(real) - bool(true_candidate); stats["real_flagged"] += sum(v for f, v in fl.items() if not (true_candidate and f == head)); stats["hard_flaggable"] += hard_flaggable
        stats["questions_with_real_candidates"] += bool(len(real) - bool(true_candidate)); stats["real_target_relation"] += sum(f[1] == REL for f, _ in real if not (true_candidate and f == head))
        question = make_question_template(name, head); qtext = masker.mask_question(question, [s, hard]); hard_m = masker.pseudonym(hard)
        gold_m = [masker.pseudonym(g) for g in sorted(gold)]
        conds = {"G1": fixed_context(decl, [])}
        inj = {}
        conds.update({f"M0-{a}": fixed_context(decl, labelled(assemble(real, [], fl, a, f"{qid}|M0"))) for a in ("NF", "SF", "RF")})
        meta = {"M0": (len(real), 0)}
        for kind in kinds:
            for m in levels:
                fk = fakes[kind][:m]; flags = dict(fl); flags.update({f: (kind == "D") for f, _ in fk})
                for a in ARMS:
                    inj[f"{kind}{m}-{a}"] = {f for f, _ in fk}
                    conds[f"{kind}{m}-{a}"] = fixed_context(decl, labelled(assemble(real, fk, flags, a, f"{qid}|{kind}{m}")))
                meta[f"{kind}{m}"] = (len(real), len(fk))
        for cond, ctx in conds.items():
            cm = [(masker.fact(f), l) for f, l in ctx]
            prompt = render_prompt(qtext, cm); h = sha16(prompt); unique[h] = prompt
            dyn = qtext + "\n" + "\n".join(f"{f[0]} {f[2]}" for f, _ in cm)
            hits = _ngram_hits(dyn, names)
            if hits:
                residual.append((qid, cond, hits[:3]))
            lvl = cond.split("-")[0]; nr, nf = meta.get(lvl, (len(real), 0))
            shown_inj = sum(1 for f, l in ctx if l.startswith("INFERRED") and f in inj.get(cond, set()))
            index.append({"kg": name, "qid": qid, "set": "EC", "batch": 0, "cond": cond, "sha": h, "hard": hard_m, "gold": gold_m, "hard_is_value": False, "relation": REL, "subject_pseudonym": masker.pseudonym(s),
                          "answer_in_ctx": any(hard_m in (f[0], f[2]) for f, _ in cm), "n_inferred_shown": sum(l.startswith("INFERRED") for _, l in ctx), "n_injected_shown": shown_inj,
                          "n_real": nr, "n_injected": nf, "n_real_flagged": sum(fl.values()), "hard_would_be_flagged": bool(hard_flaggable), "question_source": "template"})
        if qi % 50 == 0:
            log(f"[{name}] EC question {qi}/{len(eligible)} ({time.time() - t0:.0f} s)")
    share = flagged_D / max(checked_D, 1)
    rep = {"kg": name, "shape": SHAPE, "relation": REL, "reciprocal": REV, "levels": list(levels), "kinds": list(kinds), "true_candidate_injected": bool(true_candidate), "pool": len(pool), "subjects_already_violating": len([h for h in pool if h[0] in viol]), "questions": len(eligible),
           "shape_targets": None if targets is None else len(targets), "violating_entities_in_incomplete_graph": len(viol), "distinct_objects": len(band_pool), **rules_info, "cap": cap,
           "questions_with_real_candidates": stats["questions_with_real_candidates"], "real_candidates": stats["real_candidates"], "real_candidates_on_target_relation": stats["real_target_relation"], "real_candidates_flagged": stats["real_flagged"],
           "share_real_flagged": round(stats["real_flagged"] / max(stats["real_candidates"], 1), 4), "self_loops_dropped": stats["self_loops_dropped"], "hard_answer_would_be_flagged": stats["hard_flaggable"],
           "share_hard_answer_flagged": round(stats["hard_flaggable"] / max(len(eligible), 1), 4), "questions_short_of_distractors": shortage, "share_of_random_objects_flagged_for_D": round(share, 4),
           "delta_ms_median": round(sorted(lat)[len(lat) // 2], 3) if lat else None, "delta_ms_p95": round(sorted(lat)[int(len(lat) * 0.95)], 3) if lat else None, "delta_calls": len(lat),
           "unique_prompts": len(unique), "prompt_index_rows": len(index), "residual_entity_names_in_masked_prompts": len(residual), "residual_examples": residual[:5], "seconds": round(time.time() - t0, 1)}
    return {"report": rep, "unique": unique, "index": index, "residual": residual}


def gates(rep) -> list[str]:
    """Reasons to stop, evaluated on the build report (declared before the run)."""
    bad = []
    if rep["residual_entity_names_in_masked_prompts"]:
        bad.append(f"{rep['residual_entity_names_in_masked_prompts']} masked prompt(s) still contain an entity name")
    if rep["share_of_random_objects_flagged_for_D"] < MIN_FLAGGED_SHARE:
        bad.append(f"only {rep['share_of_random_objects_flagged_for_D']:.2f} of random wrong objects are flagged by the shape (< {MIN_FLAGGED_SHARE}): it does not act on this graph (empty target class?)")
    if rep["questions_short_of_distractors"] > 0.2 * rep["questions"]:
        bad.append(f"{rep['questions_short_of_distractors']} questions could not get {M_MAX} distractors of both kinds")
    return bad


def write_ec(res, out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True); name = res["report"]["kg"]
    with open(out / f"unique_prompts_{name}.jsonl", "w", encoding="utf-8") as f:
        for h, p in res["unique"].items():
            f.write(json.dumps({"sha": h, "prompt": p}, ensure_ascii=False) + "\n")
    with open(out / f"prompt_index_{name}.jsonl", "w", encoding="utf-8") as f:
        for r in res["index"]:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (out / f"EC_BUILD_REPORT_{name}.json").write_text(json.dumps(res["report"], indent=1, ensure_ascii=False))
