"""Rebuild the figures of the preliminary study from the committed result tables.

Usage: python preliminary/scripts/make_figures.py [RESULTS_DIR] [OUT_DIR]
Defaults: preliminary/results and preliminary/figures. Inputs are read only.
"""
import csv
import sys
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parents[1]
RES = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "results"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "figures"
OUT.mkdir(parents=True, exist_ok=True)

KG = ["FrenchRoyalty", "DB100K", "YAGO3-10"]
E = [f"E{i}" for i in range(8)]
COL = {"FrenchRoyalty": "#2A78D6", "DB100K": "#008300", "YAGO3-10": "#EDA100"}
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})


def load(camp):
    key = "condition" if camp == "A" else "cond"
    rows = list(csv.DictReader(open(RES / f"CAMPAIGN_{camp}_MASTER_RESULTS.csv")))
    for r in rows:
        r["cond"] = r[key][:2]
        for m in ("hits_hard", "hhr", "f1"):
            r[m] = float(r[m])
    return rows


A, B = load("A"), load("B")
RET = sorted({r["retriever"] for r in A})
MOD = sorted({r["model_id"] for r in A})


def avg(rows, metric, **flt):
    v = [r[metric] for r in rows if all(r[k] == x for k, x in flt.items())]
    return mean(v) if v else float("nan")


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / f"{name}.png", dpi=150)
    plt.close(fig)
    print("wrote", OUT / f"{name}.png")


def per_kg(rows, metric, name, ylabel):
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.2), sharey=True)
    for ax, g in zip(axes, KG):
        ax.bar(E, [avg(rows, metric, dataset=g, cond=e) for e in E], color=COL[g])
        ax.set_title(g)
    axes[0].set_ylabel(ylabel)
    save(fig, name)


per_kg(A, "hits_hard", "fig1_hits_hard_par_kg", "Hits@Hard, campaign A (mean of 8 cells)")
per_kg(A, "hhr", "fig_hhr_par_kg", "HHR, campaign A (mean of 8 cells)")
per_kg(B, "hits_hard", "fig_campaignB_hits_hard", "Hits@Hard, campaign B (mean of 8 cells)")

# Retriever comparison, mean over conditions and models.
fig, ax = plt.subplots(figsize=(7, 3))
w = 0.8 / len(RET)
for j, r in enumerate(RET):
    ax.bar([i + j * w for i in range(3)], [avg(A, "hits_hard", dataset=g, retriever=r) for g in KG], w, label=r)
ax.set_xticks([i + 0.4 - w / 2 for i in range(3)], KG)
ax.set_ylabel("Hits@Hard, campaign A")
ax.legend(frameon=False, ncol=len(RET))
save(fig, "fig2_retriever_par_kg")

# SHACL rejection rate of rule-derived candidates.
sh = list(csv.DictReader(open(RES / "SHACL_REJECTION_DIAGNOSTIC.csv")))
fig, ax = plt.subplots(figsize=(5, 3))
ax.bar([s["dataset"] for s in sh], [float(s["rejection_rate"]) for s in sh],
       color=[COL[s["dataset"]] for s in sh])
ax.set_ylabel("Rejected candidates (share)")
save(fig, "fig3_shacl_rejection_par_kg")

# Reader comparison.
fig, ax = plt.subplots(figsize=(7, 3))
for j, m in enumerate(MOD):
    ax.bar([i + j * 0.4 for i in range(8)], [avg(A, "hits_hard", model_id=m, cond=e) for e in E], 0.4, label=m)
ax.set_xticks([i + 0.2 for i in range(8)], E)
ax.set_ylabel("Hits@Hard, campaign A")
ax.legend(frameon=False)
save(fig, "fig5_qwen_vs_llama")

# Heatmaps graph x retriever for E1 (incomplete baseline) and E7 (derived facts + SHACL), mean of the two readers.
order = [r for r in ("onehop", "tog", "pog", "structgpt") if r in RET] or RET
fig, axes = plt.subplots(1, 2, figsize=(10, 3.4))
for ax, e in zip(axes, ("E1", "E7")):
    M = [[avg(A, "hits_hard", dataset=g, retriever=r, cond=e) for r in order] for g in KG]
    im = ax.imshow(M, cmap="YlGnBu", vmin=0, vmax=0.25)
    ax.set_xticks(range(len(order)), order)
    ax.set_yticks(range(3), KG if e == "E1" else [])
    ax.set_title(e)
    for i in range(3):
        for j in range(len(order)):
            ax.text(j, i, f"{M[i][j]:.2f}", ha="center", va="center", fontsize=8)
fig.colorbar(im, ax=axes, label="Hits@Hard, campaign A")
fig.savefig(OUT / "fig6_heatmap_kg_retriever.png", dpi=150, bbox_inches="tight")
plt.close(fig)
print("wrote", OUT / "fig6_heatmap_kg_retriever.png")
