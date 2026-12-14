"""Shared matplotlib style for the TRACE plots (Linux Biolinum when LaTeX is available, DejaVu Sans otherwise)."""
import shutil
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, MUTED, GRID = "#2E3440", "#6B7280", "#E5E7EB"
GRAPH = {"FrenchRoyalty": "#2A6FC9", "YAGO3-10": "#C9790A", "DB100K": "#1E8A3C"}
READER = {"Qwen": "#5B4BB7", "Llama": "#C8323F"}


def _common():
    plt.rcParams.update({
        "font.size": 7.2, "axes.titlesize": 7.4, "axes.labelsize": 7.2,
        "xtick.labelsize": 6.8, "ytick.labelsize": 6.8, "legend.fontsize": 6.8,
        "axes.edgecolor": MUTED, "axes.linewidth": 0.6, "axes.labelcolor": INK, "text.color": INK,
        "xtick.color": INK, "ytick.color": INK, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
        "xtick.major.size": 2.5, "ytick.major.size": 2.5,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.6,
        "axes.axisbelow": True, "pdf.fonttype": 42,
    })


def setup():
    """Typeset all plot text with LaTeX and Linux Biolinum when TeX is installed."""
    if shutil.which("latex") is None:  # no TeX installed: same layout, DejaVu Sans
        plt.rcParams.update({"font.family": "DejaVu Sans"})
        _common()
        return
    plt.rcParams.update({
        "text.usetex": True,
        "text.latex.preamble": r"\usepackage[T1]{fontenc}\usepackage{libertine}\usepackage[libertine]{newtxmath}"
                               r"\renewcommand{\familydefault}{\sfdefault}",
        "font.family": "sans-serif",
    })
    _common()


def panel_title(ax, letter, text):
    if plt.rcParams["text.usetex"]:
        ax.set_title(r"\textbf{(%s) %s}" % (letter, text), loc="left", pad=4)
    else:
        ax.set_title("(%s) %s" % (letter, text), loc="left", pad=4, fontweight="bold")
