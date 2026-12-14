#!/usr/bin/env python3
"""Builds the M3 summary tables (Markdown + LaTeX) STRAIGHT from the archived JSON, one table per grounding mode, so that no number is ever typed by hand.
Usage: python3 -I examples/m3_table.py <m3_run dir> <out dir> [KG ...]"""
import json, sys, pathlib

def main():
    run = pathlib.Path(sys.argv[1]); out = pathlib.Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    kgs = sys.argv[3:] or ["FrenchRoyalty", "YAGO3-10", "DB100K"]
    md, tex = [], []
    for mode, label in (("primary", "groundings on the INCOMPLETE graph (primary)"), ("sensitivity", "groundings on the COMPLETE graph (sensitivity, v20/v24 behaviour)")):
        md += [f"### Replay, {label}", "", "| KG | set | rules PCA>=0.4 | groundings | questions with a candidate | answer entity in a candidate | candidates |", "|---|---|---:|---:|---:|---:|---:|"]
        tex += [f"% {label}", "\\begin{tabular}{llrrrrr}", "KG & set & rules & groundings & with cand. & answer entity & candidates \\\\ \\hline"]
        ident = []
        for kg in kgs:
            r = json.load(open(run / "results" / f"replay_{kg}.json")); x = r if mode == "primary" else r["sensitivity_grounding_on_complete_graph"]
            for s in ("H", "F", "A"):
                v = x[s]; row = (kg, s, v["rules_pca_ge_tau"], v["groundings"], f'{v["with_a_candidate"]}/{v["questions"]}', v["answer_entity_in_a_candidate"], v["candidates_total"])
                md.append("| " + " | ".join(map(str, row)) + " |"); tex.append(" & ".join(map(str, row)) + " \\\\")
            ident.append((kg, x["pairwise_identical_candidate_lists"], x["F"]["questions"]))
        md += ["", "Identical candidate lists: " + "; ".join(f"{kg}: " + ", ".join(f"{k} {v}/{n}" for k, v in p.items()) for kg, p, n in ident), ""]
        tex += ["\\end{tabular}", ""]
    md += ["### Rule sets (F versus A primary, H versus F tool/parameters only)", "", "| KG | F rules | A rules | common | only F | only A | Jaccard | H rules>=0.4 | H common with F | H only |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for kg in kgs:
        c = json.load(open(run / "results" / f"compare_F_vs_A_{kg}.json"))["all_rules"]; h = json.load(open(run / "results" / f"compare_H_vs_F_{kg}.json"))["pca_ge_0.4"]
        md.append(f'| {kg} | {c["rules_a"]} | {c["rules_b"]} | {c["common"]} | {c["only_a"]} | {c["only_b"]} | {c["jaccard"]} | {h["rules_a"]} | {h["common"]} | {h["only_a"]} |')
    (out / "M3_tables.md").write_text("\n".join(md) + "\n", encoding="utf-8"); (out / "M3_tables.tex").write_text("\n".join(tex) + "\n", encoding="utf-8"); print("\n".join(md))

main()
