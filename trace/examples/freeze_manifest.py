#!/usr/bin/env python3
"""Single manifest of the frozen results: path, size, SHA-256 of every file of every archive/directory given, plus campaign status.  Never modifies or overwrites the inputs.
Usage: python3 -I examples/freeze_manifest.py <out dir> LABEL=PATH [LABEL=PATH ...]     (PATH = file, directory or .tar.gz; a .tar.gz is hashed as a whole AND member by member)
Example labels: v24_qwen v24_llama E-C E-C2 natural_audit natural_audit_multi natural_audit_truth M3 code protocols"""
import hashlib, json, os, pathlib, platform, sys, tarfile, datetime

def sha(f):
    h = hashlib.sha256()
    for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

def entry(label, p):
    p = pathlib.Path(p).expanduser(); e = {"path": str(p), "exists": p.exists(), "files": []}
    if not p.exists(): return e
    if p.is_file():
        with open(p, "rb") as f: e["sha256"] = sha(f)
        e["size"] = p.stat().st_size
        if tarfile.is_tarfile(p):
            with tarfile.open(p) as t:
                for m in t.getmembers():
                    if m.isfile(): e["files"].append({"name": m.name, "size": m.size, "sha256": sha(t.extractfile(m))})
    else:
        for q in sorted(p.rglob("*")):
            if q.is_file():
                with open(q, "rb") as f: e["files"].append({"name": str(q.relative_to(p)), "size": q.stat().st_size, "sha256": sha(f)})
    return e

def main():
    out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); items = [a.split("=", 1) for a in sys.argv[2:]]
    man = {"created_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "python": platform.python_version(), "campaigns": {}}
    for lab, p in items: man["campaigns"][lab] = entry(lab, p)
    (out / "FREEZE_MANIFEST.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    with open(out / "FREEZE_SHA256SUMS.txt", "w") as f:
        for lab, e in man["campaigns"].items():
            if "sha256" in e: f.write(f'{e["sha256"]}  {lab}:{os.path.basename(e["path"])}\n')
    missing = [l for l, e in man["campaigns"].items() if not e["exists"]]
    print(f'{len(man["campaigns"])} entries; missing: {missing or "none"}; written to {out}')
    sys.exit(1 if missing else 0)

main()
