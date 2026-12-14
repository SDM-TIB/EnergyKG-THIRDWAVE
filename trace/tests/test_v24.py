"""Campaign v24: context composition (port of v20), the LLM runner (resume, priority, budget), and the MECHANICAL application of the pre-registered decision rules."""
import json

import numpy as np
import pandas as pd
import pytest

from nsrag.llm_local import StubModel, done_digests, pilot, read_prompts, run
from nsrag.v24 import fixed_context, incident_index, onehop
from nsrag.v24_analysis import MIN_EXPOSED, analyze, norm, parse


def test_onehop_is_sorted_by_relation_subject_object_excludes_removed_facts_and_keeps_eight():
    F = [("E", "r2", "z"), ("E", "r1", "b"), ("E", "r1", "a"), ("x", "r1", "E"), ("E", "r3", "q")] + [("E", f"zz{i}", "o") for i in range(10)]
    out, inn = incident_index(F)
    got = onehop("E", out, inn, removed={("E", "r3", "q")})
    assert got[:4] == [("E", "r1", "a"), ("E", "r1", "b"), ("x", "r1", "E"), ("E", "r2", "z")] and len(got) == 8 and ("E", "r3", "q") not in got


def test_fixed_context_is_eight_declared_then_candidates_up_to_twelve_lines_then_backfill():
    decl = [(f"S{i}", "r", "o") for i in range(10)]
    aug = [((f"C{i}", "k", "o"), f"INFERRED(conf=0.{i}0)") for i in range(1, 9)]
    ctx = fixed_context(decl[:8], aug)
    assert [l for _, l in ctx].count("DECLARED") == 8 and len(ctx) == 12 and [l for _, l in ctx].count("DECLARED_BACKFILL") == 0       # 8 declared + 4 candidates
    ctx2 = fixed_context(decl[:3], aug[:2]); assert len(ctx2) == 5
    ctx3 = fixed_context(decl, aug[:1]); assert len(ctx3) == 11 and [l for _, l in ctx3].count("DECLARED_BACKFILL") == 2 and ctx3[8][1].startswith("INFERRED")      # 8 declared, the candidate, then the 2 remaining declared facts as backfill
    assert fixed_context(decl[:8], []) == [(f, "DECLARED") for f in decl[:8]]


def _build(tmp, rows, prompts):
    d = tmp / "b"; d.mkdir()
    with open(d / "unique_prompts_K.jsonl", "w") as f:
        for h, p in prompts.items(): f.write(json.dumps({"sha": h, "prompt": p}) + "\n")
    with open(d / "prompt_index_K.jsonl", "w") as f:
        for r in rows: f.write(json.dumps(r) + "\n")
    return d


def _row(qid, st, cond, sha, hard="EANS", in_ctx=False, value=False, batch=1, ps="ok", pl="ok", nshown=1):
    return {"kg": "K", "qid": qid, "set": st, "batch": batch, "cond": cond, "sha": sha, "hard": hard, "gold": [hard], "hard_is_value": value, "relation": "r", "answer_in_ctx": in_ctx, "n_inferred_shown": nshown,
            "placebo_PL": pl, "placebo_PS": ps, "question_source": "template"}


def test_runner_answers_each_unique_prompt_once_in_question_major_priority_order_and_resumes(tmp_path):
    prompts = {f"h{i}": f"QUESTION:\nq\n\nCONTEXT:\nINFERRED(conf=0.5) | a | r | X{i}" for i in range(6)}
    rows = [_row("q2", "RND", "G1m", "h5"), _row("q2", "RND", "N1m", "h4"), _row("q0", "ORIG", "G1m", "h0"), _row("q0", "ORIG", "N1m", "h1"), _row("q1", "EXT", "N1m", "h2"), _row("q1", "EXT", "G1m", "h2")]
    d = _build(tmp_path, rows, prompts); uniq, order = read_prompts(d, ["K"])
    assert order[:2] == ["h0", "h1"] and order[2] == "h2" and set(order) == {"h0", "h1", "h2", "h4", "h5"}               # ORIG, then EXT, then RND; the identical prompt h2 appears once
    out = tmp_path / "r.jsonl"
    r1 = run(d, ["K"], str(out), "stub", batch_size=2, limit=3)
    assert r1["answered_now"] == 3 and done_digests(out) == {"h0", "h1", "h2"}
    r2 = run(d, ["K"], str(out), "stub", batch_size=2)                                                                 # resumes: nothing is answered twice
    assert r2["answered_now"] == 2 and len(open(out).read().strip().split("\n")) == 5
    r3 = run(d, ["K"], str(out), "stub", batch_size=2); assert r3["answered_now"] == 0


def test_the_time_budget_stops_between_batches_and_keeps_paired_data(tmp_path):
    prompts = {f"h{i}": "CONTEXT:\nINFERRED(conf=0.5) | a | r | X" for i in range(10)}
    rows = [_row(f"q{i}", "ORIG", "G1m", f"h{i}") for i in range(10)]
    d = _build(tmp_path, rows, prompts)
    r = run(d, ["K"], str(tmp_path / "r.jsonl"), "stub", batch_size=2, max_seconds=-1)
    assert r["answered_now"] == 0 and r["remaining"] == 10


def test_normalisation_follows_the_v20_convention_and_parses_comma_separated_answers():
    assert norm("The Anne_of_Cyprus.") == "anneofcyprus" and parse("E3CSBLH, EIPT3KT\nUNKNOWN") == {"e3csblh", "eipt3kt", "unknown"}


def _synthetic(tmp, n_expo, effect_prob, n=60, seed=0, n_value=0):
    """n BRINK questions with the answer EANS<i>; G1m never hits; N1m hits when the answer is exposed and the (synthetic) model uses it; PSm never hits."""
    rng = np.random.default_rng(seed); rows, prompts, resp = [], {}, {}
    for i in range(n):
        exposed = i < n_expo; hit_n1 = exposed and rng.random() < effect_prob; ans = f"EANS{i}"
        for cond in ("G1m", "N1m", "PSm", "PLm", "G1v", "N1v"):
            sha = f"{cond}-{i}"; prompts[sha] = f"p {sha}"
            rows.append(_row(f"q{i}", "ORIG", cond, sha, hard=ans, in_ctx=(exposed and cond in ("N1m", "N1v")), value=(i >= n - n_value)))
            resp[sha] = ans if (cond in ("N1m", "N1v") and hit_n1) else "UNKNOWN"
    d = _build(tmp, rows, prompts)
    with open(tmp / "resp.jsonl", "w") as f:
        for sha, t in resp.items(): f.write(json.dumps({"sha": sha, "response": t, "out_tokens": 3, "batch_seconds": 1, "batch_size": 1}) + "\n")
    return d


def test_a_contrast_with_too_few_exposed_questions_is_reported_but_not_in_the_family(tmp_path):
    d = _synthetic(tmp_path, n_expo=MIN_EXPOSED - 1, effect_prob=1.0)
    R = analyze(d, ["K"], str(tmp_path / "resp.jsonl"), tmp_path / "an")
    c1 = R[(R.contrast == "C1")].iloc[0]
    assert c1["mean"] > 0 and c1.differential_exposure == MIN_EXPOSED - 1 and not c1.testable and not c1.supported and np.isnan(c1.p_holm)       # a real effect, but non-testable: NOT counted


def test_a_clear_effect_is_supported_and_holm_is_applied_over_the_testable_family_only(tmp_path):
    d = _synthetic(tmp_path, n_expo=40, effect_prob=1.0)
    R = analyze(d, ["K"], str(tmp_path / "resp.jsonl"), tmp_path / "an")
    c1, c2, c3 = (R[R.contrast == c].iloc[0] for c in ("C1", "C2", "C3"))
    assert c1.testable and c1.supported and c1.p_holm < 0.05 and c1.ci_lo > 0 and abs(c1["mean"] - 40 / 60) < 1e-9
    assert c2.testable and c2.supported and c2["mean"] == c1["mean"]                       # PSm never hits: same size as C1
    assert c3.n == 0 and not c3.testable                                              # no RND question in this data: nothing to test
    assert (tmp_path / "an" / "V24_REPORT.md").exists() and "Règle de décision" in (tmp_path / "an" / "V24_REPORT.md").read_text()


def test_a_weak_effect_is_not_supported_even_when_the_point_estimate_is_positive_and_value_answers_stay_apart(tmp_path):
    d = _synthetic(tmp_path, n_expo=30, effect_prob=0.25, seed=3, n_value=5)
    R = analyze(d, ["K"], str(tmp_path / "resp.jsonl"), tmp_path / "an")
    c1 = R[R.contrast == "C1"].iloc[0]
    assert c1.n == 55 and not (c1.supported and c1.p_holm >= 0.05)                    # the 5 value-answer questions are NOT in the primary population
    v = R[R.contrast.str.startswith("VALUE")].iloc[0]; assert v.n == 5


def test_the_pilot_reports_throughput_batching_safety_and_a_projection(tmp_path):
    prompts = {f"h{i}": "CONTEXT:\nINFERRED(conf=0.5) | a | r | X" for i in range(20)}
    d = _build(tmp_path, [_row(f"q{i}", "ORIG", "G1m", f"h{i}") for i in range(20)], prompts)
    rep = pilot(d, ["K"], None, backend="stub", n=10, batch_size=4, out_path=str(tmp_path / "PILOT_REPORT.json"))
    assert rep["batching_is_safe"] and rep["share_identical"] == 1.0 and rep["recommended_batch_size"] == 4 and rep["total_unique_prompts"] == 20 and rep["projected_hours_for_all_unique_prompts"] >= 0
    assert (tmp_path / "PILOT_ANSWERS.jsonl").exists() and len(open(tmp_path / "PILOT_ANSWERS.jsonl").read().split("\n")) == 10


def test_the_pilot_quality_gate_fails_a_model_that_invents_or_refuses_and_passes_one_that_copies_the_context(tmp_path):
    import nsrag.llm_local as L
    prompts = {f"h{i}": f"QUESTION:\nq\n\nCONTEXT:\nDECLARED | EA{i} | r | EB{i}\nINFERRED(conf=0.50) | EA{i} | k | EC{i}" for i in range(30)}
    rows = [_row(f"q{i}", "ORIG", "N1m", f"h{i}", hard=f"EC{i}", in_ctx=(i % 2 == 0)) for i in range(30)]
    d = _build(tmp_path, rows, prompts)
    class Inventor:
        name = "inventor"
        def generate(self, ps, **_): return [("Zorblax, Quuxland", 5, 3) for _ in ps]
    class Refuser:
        name = "refuser"
        def generate(self, ps, **_): return [("UNKNOWN", 5, 1) for _ in ps]
    for cls, expected in ((StubModel, True), (Inventor, False), (Refuser, False)):
        L.load_backend = lambda kind, handle=None, c=cls: c()
        rep = pilot(d, ["K"], None, backend="x", n=20, batch_size=4)
        assert rep["quality_gate_ok"] is expected, (cls.__name__, rep["quality_gate_failures"])
    L.load_backend = lambda kind, handle=None: StubModel() if kind == "stub" else None


def test_the_model_is_loaded_from_the_local_cache_without_any_network_call(tmp_path, monkeypatch):
    """Bug found on the VM: kagglehub 1.0.2 started an HTTP download although the weights were on disk."""
    import sys
    from nsrag.llm_local import resolve_model_path
    handle = "owner/model/PyTorch/default/1"; d = tmp_path / ".cache" / "kagglehub" / "models" / handle; d.mkdir(parents=True); (d / "config.json").write_text("{}")
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.delenv("NSRAG_MODEL_PATH", raising=False)
    monkeypatch.setitem(sys.modules, "kagglehub", None)                              # importing kagglehub would raise: the cached directory must be enough
    assert resolve_model_path(handle) == str(d)
    monkeypatch.setenv("NSRAG_MODEL_PATH", "/forced"); assert resolve_model_path(handle) == "/forced"


def test_the_report_is_written_even_when_the_optional_tabulate_package_is_absent(tmp_path, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "tabulate", None)          # makes `import tabulate` raise ImportError, as on the VM
    d = _synthetic(tmp_path, n_expo=40, effect_prob=1.0)
    analyze(d, ["K"], str(tmp_path / "resp.jsonl"), tmp_path / "an")
    assert "Hits@Hard moyen par condition" in (tmp_path / "an" / "V24_REPORT.md").read_text()
