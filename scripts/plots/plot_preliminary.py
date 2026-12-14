"""Preliminary study: conditions E0 to E7, campaigns A and B.
(a) Hits@Hard per condition and graph: mean of the 8 cells (4 retrievers x 2 backbones); bars campaign A, ticks campaign B.
(b) Per-cell differences E2-E1, E3-E2, E7-E2; filled markers campaign A, hollow markers campaign B.
Usage: python3 -I plot_preliminary.py RESULTS_DIR OUT_DIR
Input: CAMPAIGN_A_MASTER_RESULTS.csv and CAMPAIGN_B_MASTER_RESULTS.csv (preliminary/results/).
Output: preliminary_conditions.pdf and preliminary_conditions_values.json (every plotted value)."""
import csv
import json
import os
import sys
from statistics import mean

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from plotstyle import GRAPH, INK, MUTED, panel_title, setup

data_dir, out_dir = sys.argv[1], sys.argv[2]
G = ["FrenchRoyalty", "YAGO3-10", "DB100K"]
LABEL = {"FrenchRoyalty": "FrenchRoyalty", "YAGO3-10": "YAGO3-10", "DB100K": "DB100K"}
E = ["E0", "E1", "E2", "E3", "E4", "E5", "E6", "E7"]
WHAT = ["$G^+$", "$G$", "+rules", "no PCA", "+random", "$G^+$+rules", "oracle", "gate"]

D = {}
for camp, col in [("A", "condition"), ("B", "cond")]:
    for x in csv.DictReader(open(f"{data_dir}/CAMPAIGN_{camp}_MASTER_RESULTS.csv")):
        D[(camp, x["model_id"], x["dataset"], x["retriever"], x[col][:2])] = float(x["hits_hard"])
cells = sorted({(k[1], k[3]) for k in D})
means = {c: {g: [round(mean(D[(c, m, g, r, e)] for m, r in cells), 3) for e in E] for g in G} for c in "AB"}
con = {}
for name, a, b in [("E2-E1", "E2", "E1"), ("E3-E2", "E3", "E2"), ("E7-E2", "E7", "E2")]:
    con[name] = {g: {c: [round(D[(c, m, g, r, a)] - D[(c, m, g, r, b)], 3) for m, r in cells] for c in "AB"} for g in G}
json.dump({"means": means, "contrasts": con, "cells": cells}, open(f"{out_dir}/preliminary_conditions_values.json", "w"), indent=1)

setup()
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.0, 2.25), gridspec_kw={"width_ratios": [1.5, 1]})

w = 0.27
for j, g in enumerate(G):
    xs = [i + (j - 1) * w for i in range(len(E))]
    ax1.bar(xs, means["A"][g], width=w, color=GRAPH[g], edgecolor="white", linewidth=0.6, label=LABEL[g])
    ax1.plot(xs, means["B"][g], ls="none", marker="_", ms=6.5, mew=1.3, color=INK)
ax1.set_xticks(range(len(E)))
ax1.set_xticklabels([f"{e}\n{t}" for e, t in zip(E, WHAT)])
ax1.set_ylabel("Hits@Hard (mean of 8 cells)")
ax1.set_ylim(0, 0.85)
ax1.set_xlim(-0.55, 7.55)
h = [plt.Rectangle((0, 0), 1, 1, color=GRAPH[g]) for g in G] + [Line2D([], [], ls="none", marker="_", ms=6.5, mew=1.3, color=INK)]
ax1.legend(h, [LABEL[g] for g in G] + ["campaign B"], frameon=False, ncol=4, loc="upper left",
           handlelength=1.1, columnspacing=1.0, borderaxespad=0.1)
panel_title(ax1, "a", "Hits@Hard per condition, campaign A (bars) and B (ticks)")

names = ["E2-E1", "E3-E2", "E7-E2"]
for k in range(3):
    if k % 2 == 0:
        ax2.axvspan(k * 4 - 0.55, k * 4 + 2.55, color="#F3F4F6", lw=0, zorder=0)
for k, n in enumerate(names):
    for j, g in enumerate(G):
        x0 = k * 4 + j
        for c, mk, dx in [("A", "o", -0.14), ("B", "s", 0.14)]:
            v = con[n][g][c]
            ax2.plot([x0 + dx] * len(v), v, ls="none", marker=mk, ms=3.0, mew=0.8, mec=GRAPH[g],
                     mfc=GRAPH[g] if c == "A" else "white", alpha=0.9, zorder=3)
ax2.axhline(0, color=MUTED, lw=0.7, zorder=2)
ax2.set_xticks([1, 5, 9])
ax2.set_xticklabels(["E2 minus E1\ncandidates", "E3 minus E2\nno PCA threshold", "E7 minus E2\nSHACL gate"])
ax2.set_xlim(-0.6, 10.6)
ax2.set_ylabel("Hits@Hard difference per cell")
ax2.legend([Line2D([], [], ls="none", marker="o", ms=3.2, mfc=INK, mec=INK),
            Line2D([], [], ls="none", marker="s", ms=3.2, mfc="white", mec=INK)],
           ["campaign A", "campaign B"], frameon=False, loc="upper right", handletextpad=0.2, borderaxespad=0.1)
panel_title(ax2, "b", "Contrasts per cell")

fig.tight_layout(pad=0.3, w_pad=1.2)
fig.savefig(f"{out_dir}/preliminary_conditions.pdf")
print(json.dumps(means))
print({n: {g: (min(con[n][g]["A"] + con[n][g]["B"]), max(con[n][g]["A"] + con[n][g]["B"])) for g in G} for n in names})
