"""Controlled distractors (DB100K, 291 questions), both readers.
Usage: python3 -I plot_distractors.py EC_RESULTS_qwen.csv EC_RESULTS_llama.csv OUT.pdf
Inputs: ec2_run/ec/analysis/EC_RESULTS.csv (freeze_v1.5/05_exploratoire/ec2_run.tar.gz) and
EC2_LLAMA_20261119T091913Z/ec2_analysis_llama/EC_RESULTS.csv (same folder).
Plots the rows `EC1 SF-RF` and `EC2 SF-NF` (kind D, all strata): mean and 95% bootstrap interval by level."""
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matplotlib.pyplot as plt
from plotstyle import MUTED, READER, panel_title, setup


def load(p):
    out = {}
    for r in csv.DictReader(open(p, newline="")):
        if r["contrast"] in ("EC1 SF-RF", "EC2 SF-NF") and r["kind"] == "D" and not r["stratum"]:
            out[(r["contrast"], int(float(r["level"])))] = (float(r["mean"]), float(r["ci_lo"]), float(r["ci_hi"]))
    return out


q, l, out = load(sys.argv[1]), load(sys.argv[2]), sys.argv[3]
setup()
fig, axes = plt.subplots(1, 2, figsize=(3.33, 1.6), sharey=True)
levels = [1, 2, 4, 8]
series = [("Qwen", q, "o", -0.13), ("Llama", l, "s", 0.13)]
titles = {"EC1 SF-RF": ("a", "filter vs random removal"), "EC2 SF-NF": ("b", "filter vs no filter")}
for ax, c in zip(axes, ("EC1 SF-RF", "EC2 SF-NF")):
    ax.axhspan(0, 0.5, color="#ECF6EE", lw=0, zorder=0)
    ax.axhline(0, color=MUTED, lw=0.7, zorder=1)
    for name, d, mk, dx in series:
        xs = [i + dx for i in range(4)]
        m = [d[(c, k)][0] for k in levels]
        lo = [d[(c, k)][0] - d[(c, k)][1] for k in levels]
        hi = [d[(c, k)][2] - d[(c, k)][0] for k in levels]
        ax.errorbar(xs, m, yerr=[lo, hi], fmt=mk, ms=3.4, color=READER[name], ecolor=READER[name],
                    elinewidth=1.0, capsize=1.5, capthick=0.8, label=name, zorder=3)
    ax.set_xticks(range(4))
    ax.set_xticklabels(levels)
    ax.set_xlabel("flagged distractors")
    ax.set_ylim(-0.48, 0.48)
    panel_title(ax, *titles[c])
axes[0].set_ylabel("Hits@Hard difference")
axes[0].text(-0.45, 0.45, "filter better", ha="left", va="top", fontsize=6.2, color="#1E8A3C")
axes[1].legend(loc="upper left", frameon=False, handletextpad=0.2, borderaxespad=0.1)
fig.tight_layout(pad=0.2, w_pad=0.5)
fig.savefig(out, bbox_inches="tight", pad_inches=0.02)
