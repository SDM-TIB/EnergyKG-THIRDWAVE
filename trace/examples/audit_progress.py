#!/usr/bin/env python3
"""Progress of a RUNNING (or finished) run_audit_batch.sh, without touching it.  Read-only.

    python3 examples/audit_progress.py                      # default folder ~/audit_batch, all three KGs, seeds 42 7 11
    python3 examples/audit_progress.py --out ~/audit_batch --kgs "FrenchRoyalty YAGO3-10 DB100K" --seeds "42 7 11"
    watch -n 60 python3 examples/audit_progress.py          # refresh every minute

What it shows: steps done / planned, the step running NOW (command and elapsed time read from the process table), failed steps, an ETA and an expected end time.
The ETA uses DEFAULT durations per step type and KG (ESTIMATES, see DEFAULT_MIN) rescaled by the ratio actual/default measured on the steps already finished on THIS machine: the first
steps of the first KG make it accurate for the rest.  It cannot know a duration it has never seen: the DB100K figures (run last) stay estimates until DB100K has started."""
import argparse, datetime as dt, os, re, subprocess, sys, statistics
from pathlib import Path
import pandas as pd

# default minutes per step type, MEASURED on the user's VM with the REAL shapes (relaunch of 9 October 2026: 36 steps in 9 h 10 min; the 72-step batch of the same day: 2 h 27 min with empty shapes).
# Every step that reads the shapes re-validates ALL shapes from scratch in its own process: on DB100K that is 983 s each time (the dominant cost); on YAGO3-10 78 s.
# Rescaled at run time by the ratio actual/default measured on the steps already finished.
DEFAULT_MIN = {
    "FrenchRoyalty": dict(provenance=0.02, latency=0.07, verify=0.07, decomp=0.06, decomp_brink=0.05, subsets=0.11, deltarerank=0.07, deltarerank_brink=0.05, audit_object=0.18, audit_subject=0.18, leakage_brink=0.17, leakage=0.21, fusion=0.2, fusion_confirm=0.5, evidence_eq=0.1, controls_audit=0.2),
    "YAGO3-10":      dict(provenance=0.43, latency=3.7, verify=1.2, decomp=1.3, decomp_brink=1.25, subsets=4.2, deltarerank=3.8, deltarerank_brink=3.8, audit_object=3.0, audit_subject=8.9, leakage_brink=7.4, leakage=7.5, fusion=4.3, fusion_confirm=9.0, evidence_eq=6.0, controls_audit=6.0),   # fusion: MEASURED (4.3 min); fusion_confirm: ESTIMATE
    "DB100K":        dict(provenance=0.25, latency=17.9, verify=2.9, decomp=3.0, decomp_brink=2.9, subsets=20.4, deltarerank=18.1, deltarerank_brink=18.1, audit_object=20.3, audit_subject=20.3, leakage_brink=40.5, leakage=40.4, fusion=20.7, fusion_confirm=25.0, evidence_eq=12.0, controls_audit=12.0),   # fusion: MEASURED (20.7 min); fusion_confirm: ESTIMATE
}

def plan(kgs, seeds, no_quest, delta=True, fusion=True):
    P = []
    for kg in kgs:
        q = kg not in no_quest
        P += [(f"{kg}_01_provenance", kg, "provenance"), (f"{kg}_02_latency", kg, "latency"), (f"{kg}_03_verify_copca_strict", kg, "verify")]
        P += [(f"{kg}_04_decomp_s{s}", kg, "decomp") for s in seeds]
        if q: P += [(f"{kg}_04_decomp_brink", kg, "decomp_brink")]
        P += [(f"{kg}_05_subsets_s{s}", kg, "subsets") for s in seeds]
        if delta:
            P += [(f"{kg}_09_deltarerank_s{s}", kg, "deltarerank") for s in seeds]
            if q: P += [(f"{kg}_09_deltarerank_brink", kg, "deltarerank_brink")]
        P += [(f"{kg}_06_audit_s{s}_{m}", kg, f"audit_{m}") for s in seeds for m in ("object", "subject")]
        if q: P += [(f"{kg}_07_leakage_brink", kg, "leakage_brink")]
        P += [(f"{kg}_08_leakage_s{s}", kg, "leakage") for s in seeds]
        if fusion: P += [(f"{kg}_10_fusion_s{s}", kg, "fusion") for s in seeds] + [(f"{kg}_11_fusion_confirm", kg, "fusion_confirm")]
        if fusion: P += [(f"{kg}_12_evidence_equivalence", kg, "evidence_eq"), (f"{kg}_13_controls_audit", kg, "controls_audit")]
    return P

def fmt(m):
    m = max(m, 0); h, mm = divmod(int(round(m)), 60); return f"{h} h {mm:02d} min" if h else f"{mm} min"

ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.expanduser("~/audit_batch")); ap.add_argument("--kgs", default="FrenchRoyalty YAGO3-10 DB100K")
ap.add_argument("--seeds", default="42 7 11"); ap.add_argument("--no-questions", default="", help="KGs without test_questions.json")
ap.add_argument("--only", default="", help="regex of the step names of a RELAUNCH made with ONLY=... (same regex); restricts the plan to those steps")
ap.add_argument("--log", default="", help="the .out file of the batch: its last '== batch start' line gives --since (so that old OK lines of an earlier, invalidated run are not counted)")
ap.add_argument("--since", default="", help="ISO time: only status lines finished at or after it count (use for a relaunch in a folder that already holds an older run)")
ap.add_argument("--no-fusion", action="store_true", help="the batch was launched before the fusion-probe steps existed")
ap.add_argument("--no-deltarerank", action="store_true", help="the batch was launched BEFORE the delta-rerank steps existed (20 steps per KG instead of 24)"); a = ap.parse_args()
out = Path(a.out); kgs = a.kgs.split(); seeds = a.seeds.split(); P = plan(kgs, seeds, a.no_questions.split(), delta=not a.no_deltarerank, fusion=not a.no_fusion)
if a.only: P = [x for x in P if re.search(a.only, x[0])]
since = a.since
if a.log and not since:
    m = re.findall(r"== batch start (\S+)", Path(os.path.expanduser(a.log)).read_text(errors="replace")) if Path(os.path.expanduser(a.log)).exists() else []
    since = m[-1] if m else ""
S = out / "STATUS.tsv"
if not S.exists(): sys.exit(f"{S} not found: the batch has not started, or --out is wrong")
st = pd.read_csv(S, sep="\t")
if since:
    st = st[pd.to_datetime(st.finished_at, utc=True) >= pd.to_datetime(since, utc=True)]          # ignore the lines of an earlier run
    if st.empty: sys.exit(f"no status line at or after {since}: the relaunch has not recorded a step yet (or --since is wrong)")
last = st.drop_duplicates("step", keep="last").set_index("step")
real = st[st.status.isin(["OK", "FAIL", "TIMEOUT", "EMPTY_OUTPUT"])].drop_duplicates("step", keep="last").set_index("step")
planned = {n for n, _, _ in P}
done = {n for n in last.index if last.loc[n, "status"] in ("OK", "SKIP_DONE") and n in planned}      # only steps of the chosen plan
bad = [(n, last.loc[n, "status"], int(last.loc[n, "exit_code"])) for n in last.index if last.loc[n, "status"] in ("FAIL", "TIMEOUT", "EMPTY_OUTPUT")]
# what is running now: the nsrag process (command and elapsed seconds) and whether the batch itself is alive
ps = subprocess.run(["ps", "-eo", "pid,etimes,args"], capture_output=True, text=True).stdout.splitlines()
cmds = [l for l in ps if "nsrag.cli" in l and "grep" not in l and "audit_progress" not in l]
batch_alive = any("run_audit_batch.sh" in l and "grep" not in l for l in ps)
# time scale: actual / default over the finished steps that really ran (not skipped)
ratios = []
for n, kg, ty in P:
    if n in real.index and real.loc[n, "status"] == "OK" and float(real.loc[n, "seconds"]) >= 20:
        ratios.append((float(real.loc[n, "seconds"]) / 60.0) / DEFAULT_MIN[kg][ty])
scale = statistics.median(ratios) if len(ratios) >= 3 else 1.0
tot_def = sum(DEFAULT_MIN[kg][ty] for _, kg, ty in P); rem = [(n, kg, ty) for n, kg, ty in P if n not in done]
eta = sum(DEFAULT_MIN[kg][ty] for _, kg, ty in rem) * scale
run_name = None
if cmds:
    pid, et, *args = cmds[0].split(None, 2)[0], cmds[0].split()[1], cmds[0].split(None, 2)[2]
    run_el = float(cmds[0].split()[1]) / 60.0
    run_cmd = re.sub(r"--(kg|e8|shapes|copca-violated)\s+\S+", "", cmds[0].split(None, 2)[2])[:150]
    for n, kg, ty in rem:                       # the first remaining step is the running one (the batch is sequential)
        run_name = n; run_def = DEFAULT_MIN[kg][ty] * scale; break
    if run_name: eta = max(eta - min(run_el, run_def), 0)      # time already spent on the running step is not remaining
t0 = pd.to_datetime(st.started_at.min()); now = pd.Timestamp.now(tz=t0.tz) if t0.tzinfo else pd.Timestamp.now()
print(f"== {out}   (started {t0:%d/%m %H:%M} ; now {now:%d/%m %H:%M} ; elapsed {fmt((now - t0).total_seconds() / 60)})")
print(f"== steps : {len(done)} / {len(P)} done ({100 * len(done) / len(P):.0f} %)   |   time-weighted : {100 * (1 - sum(DEFAULT_MIN[kg][ty] for _, kg, ty in rem) / tot_def):.0f} %   |   time scale vs default estimates : x{scale:.2f}"
      + ("" if len(ratios) >= 3 else "  (not calibrated yet: fewer than 3 finished steps of >= 20 s)"))
for kg in kgs:
    ks = [n for n, k, _ in P if k == kg]; print(f"   {kg:15s} {sum(n in done for n in ks):2d} / {len(ks)}")
if cmds and run_name: print(f"== RUNNING NOW : {run_name}   for {fmt(float(cmds[0].split()[1]) / 60)}   (expected about {fmt(run_def)})\n   {run_cmd}")
elif batch_alive: print("== the batch is alive and between two steps")
else: print("== NO batch process found" + ("  -> finished" if not rem else f"  -> INTERRUPTED with {len(rem)} steps left: rerun the same command, finished steps are skipped"))
if bad: print("== STEPS NOT SUCCESSFUL (their results must not be read):\n" + "\n".join(f"   {n}  {s}  rc={c}   see {out}/logs/{n}.log" for n, s, c in bad))
if rem:
    end = now + pd.Timedelta(minutes=eta)
    print(f"== remaining : about {fmt(eta)}   ->   expected end around {end:%d/%m %H:%M}   (ESTIMATE; the DB100K steps are the longest and come last)")
else:
    print("== ALL PLANNED STEPS ARE DONE" + (" ; archive: " + str(out) + ".tar.gz" if Path(str(out) + ".tar.gz").exists() else "") + " ; read SUMMARY.md")
