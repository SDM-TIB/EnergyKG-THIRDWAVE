"""Run the same four context conditions on either packaged dataset."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from experiment import SETUPS, write_json

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("check", "train", "report"))
    parser.add_argument("--setups", nargs="+", choices=SETUPS, default=SETUPS)
    parser.add_argument("--model", default="unsloth/Llama-3.2-3B-Instruct")
    args = parser.parse_args()
    results = {}
    for setup in args.setups:
        dest = HERE / "runs" / setup
        if args.stage in ("check", "train"):
            command = [sys.executable, str(HERE / "run_training.py"), "--model", args.model,
                       "--data", str(HERE / "prepared" / setup), "--output", str(dest),
                       "--max-seq-len", "8192", "--max-new-tokens", "2048",
                       "--runs", "nocot", "cot"]
            subprocess.run(command + ["--check-data"], check=True)
            if args.stage == "train":
                subprocess.run(command, check=True)
            continue
        version = (dest / "latest_run.txt").read_text(encoding="utf-8").strip()
        run = dest / version
        scores = {}
        for mode in ("nocot", "cot"):
            folder = run / mode
            report = json.loads((folder / "scores.json").read_text(encoding="utf-8"))
            scores[mode] = {k: v for k, v in report.items() if k != "per_question"}
        scores["CoT_minus_NoCoT"] = {metric: scores["cot"][metric] - scores["nocot"][metric]
                                     for metric in ("Hits@Hard", "F1", "Accuracy", "Precision")}
        results[setup] = scores
    if results:
        dataset = json.loads((HERE / "data/manifest.json").read_text(encoding="utf-8"))
        write_json(HERE / "runs" / "comparison.json", dict(dataset=dataset, setups=results))
        print("Comparison saved in runs/comparison.json")


if __name__ == "__main__":
    main()
