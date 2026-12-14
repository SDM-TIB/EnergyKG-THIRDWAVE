#!/usr/bin/env python3
"""Check the resource register v27 against the raw logs and recompute its totals.

Usage: python3 -I check_resources_register.py RESOURCES_v27.csv LOGS_DIR
LOGS_DIR is the folder `logs/` of LOGS_RESSOURCES_v27 (paths of the register without `EK_ROOT/`).
For each distinct source: present, and SHA-256 starting with the 16 hex of the register.
Totals are recomputed from the column `secondes`, rounded once at the end.  Read-only.
"""
import csv
import hashlib
import os
import sys

reg, logs = sys.argv[1], sys.argv[2]
rows = list(csv.DictReader(open(reg, encoding="utf-8")))
ok = bad = missing = 0
for src, h in sorted({(r["source"], r["sha256_16"]) for r in rows if r["sha256_16"]}):
    p = os.path.join(logs, src.replace("EK_ROOT/", "", 1))
    if not os.path.isfile(p):
        missing += 1; print("MISSING  ", src); continue
    d = hashlib.sha256(open(p, "rb").read()).hexdigest()
    if d.startswith(h): ok += 1
    else: bad += 1; print("DIFFERENT", src, d[:16], "register", h)
print(f"sources: {ok} OK, {bad} DIFFERENT, {missing} MISSING; rows without log: {sum(1 for r in rows if not r['sha256_16'])}")
gpu = [r for r in rows if r["ressource"] == "GPU"]
sec = lambda rs: sum(float(r["secondes"]) for r in rs if r["secondes"])
meas = [r for r in gpu if r["nature_mesure"].startswith("mesure")]
ded = [r for r in gpu if r["nature_mesure"].startswith("dedu")]
print(f"GPU hours: measured {sec(meas)/3600:.4f}, deduced {sec(ded)/3600:.4f}, total {sec(gpu)/3600:.4f} (rounded once: {sec(gpu)/3600:.2f})")
print(f"GPU prompts with hours: {sum(int(float(r['unites'])) for r in gpu if r['secondes'])}; without hours: {sum(int(float(r['unites'])) for r in gpu if not r['secondes'])}")
cpu = [r for r in rows if r["ressource"] == "CPU"]
print(f"CPU hours: {sec(cpu)/3600:.4f} over {len(cpu)} rows (rounded once: {sec(cpu)/3600:.2f})")
