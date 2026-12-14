"""Check frozen prompt files against the prompt code of the repository.

For each file ic_prompts_<KG>.jsonl given on the command line:
  1. the recorded sha (16 hex) is the SHA-256 prefix of the prompt text;
  2. the instruction block before "QUESTION:" is the v1.4 text built by
     trace/campaign/build_g6_prompts.py (system_v14) from nsrag.controls.V20_SYSTEM_PROMPT,
     except for the bridge arms G1v24 and N1v24 (amendment A2), which keep the v24 text itself;
  3. every prompt has a question and a non-empty context.
Also checks that V20_SYSTEM_PROMPT has the SHA-256 recorded in the code.

Usage: python -I scripts/check_prompts.py PATH/ic_prompts_*.jsonl
Exit status 0 when every check passes.
"""
import collections
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "trace"))
sys.path.insert(0, str(ROOT / "trace" / "campaign"))
from nsrag.controls import V20_PROMPT_SHA256, V20_SYSTEM_PROMPT  # noqa: E402
from build_g6_prompts import system_v14  # noqa: E402

SYS14 = system_v14(V20_SYSTEM_PROMPT)
ok = hashlib.sha256(V20_SYSTEM_PROMPT.encode()).hexdigest() == V20_PROMPT_SHA256
print(f"V20 system text hash matches code constant: {ok}")
bad = 0 if ok else 1
for path in sys.argv[1:]:
    n = sha_bad = head_bad = empty = 0
    arms = collections.Counter()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            p = r["prompt"]
            n += 1
            arms[r["arm"]] += 1
            sha_bad += not hashlib.sha256(p.encode()).hexdigest().startswith(r["sha"])
            head, _, rest = p.partition("\n\nQUESTION:\n")
            head_bad += head != (V20_SYSTEM_PROMPT if r["arm"].endswith("v24") else SYS14)
            q, _, ctx = rest.partition("\n\nCONTEXT:\n")
            empty += not q.strip() or not ctx.strip()
    print(f"{Path(path).name}: {n} prompts, arms {dict(sorted(arms.items()))}, "
          f"sha mismatches {sha_bad}, instruction mismatches {head_bad}, empty question or context {empty}")
    bad += sha_bad + head_bad + empty
sys.exit(1 if bad else 0)
