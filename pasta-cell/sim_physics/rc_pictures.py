"""Two pictures for rev C from the files in results/:   python3 rc_pictures.py"""
import json, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from geom import HERE, Drum
import rc_pour as r

INK, SOFT, GRID, BLUE, ORANGE, AQUA = "#191919", "#666666", "#e6e6e6", "#257de0", "#f47230", "#00b894"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": INK, "axes.edgecolor": GRID})
J = lambda n: json.load(open(os.path.join(HERE, "results", n + ".json")))


def dip():
    t = J("rc_dip")["until_coldest_1_percent_is_75C"]
    rows = [("penne", 60), ("ravioli 8 mm", None), ("ravioli 12 mm", 210), ("ravioli 15 mm", None), ("gnocchi 12 mm", 200), ("gnocchi 15 mm", 200)]
    S = [("loose, hangs still", "loose", "hangs still", BLUE), ("clump, moved up and down", "clump", "moved up and down", AQUA), ("clump, hangs still", "clump", "hangs still", ORANGE)]
    fig, ax = plt.subplots(figsize=(8.6, 5.4))
    for i, (k, rec) in enumerate(rows):
        for j, (lab, st, mv, col) in enumerate(S):
            v = t[f"{k}, {st}, holes bottom + walls, {mv}"]["seconds_50_90_99_percent_of_kitchens"][2]
            ax.barh(i + (j - 1) * 0.26, v, 0.23, color=col, label=lab if i == 0 else None)
            ax.text(v + 6, i + (j - 1) * 0.26, str(v), va="center", fontsize=8.5, color=SOFT)
        if rec:
            ax.plot([rec, rec], [i - 0.42, i + 0.42], color=INK, lw=1.6, ls=(0, (3, 2)), label="demo recipe" if i == 0 else None)
    ax.set_yticks(range(len(rows)), [k for k, _ in rows]); ax.invert_yaxis()
    ax.set_xlabel("seconds in 96 °C water until the coldest 1 % of the pieces is at 75 °C (99 % of the simulated kitchens)")
    ax.xaxis.grid(True, color=GRID); ax.set_axisbelow(True); ax.spines[["top", "right", "left"]].set_visible(False); ax.tick_params(length=0); ax.set_xlim(0, 800)
    ax.set_title("The demo dip times are too short for clumps and thick pieces", loc="left", fontsize=13, pad=30)
    ax.legend(loc="lower left", bbox_to_anchor=(-0.01, 1.0), ncol=4, frameon=False, fontsize=9)
    fig.tight_layout(); fig.savefig(os.path.join(HERE, "pictures", "rc_dip_times.png"), dpi=130); plt.close(fig)


def funnel():
    F, S = r.LOW, r.SPEC
    D = Drum()
    fig, ax = plt.subplots(figsize=(8.6, 6.4))
    m, a = D.mouth(-45) * 1000, D.axis(-45)
    n = np.array([-a[1], a[0]])
    c0 = D.closed(-45) * 1000
    P = np.array([c0 + n * 195, m + n * 195, m - n * 195, c0 - n * 195, c0 + n * 195])
    ax.plot(P[:, 0], P[:, 1], color=SOFT, lw=1.2); ax.text(330, 1180, "drum while pouring\n(-45°)", color=SOFT, fontsize=9)
    def sect(F, col, lw, ls="-"):
        y0, y1, o = (F["y"] - F["front"]) * 1000, (F["y"] + F["back"]) * 1000, F["out_d"] * 500
        ax.plot([y0, 245 - o], [F["top_z"] * 1000, F["out_z"] * 1000], color=col, lw=lw, ls=ls); ax.plot([y1, 245 + o], [F["rear_top_z"] * 1000, F["out_z"] * 1000], color=col, lw=lw, ls=ls)
    sect(S, SOFT, 1.4, (0, (3, 2))); sect(F, BLUE, 3)
    for y in (165, 325):
        ax.plot([y, y], [695, 792], color=AQUA, lw=3)
    ax.plot([153, 170, 320, 337], [690, 622, 622, 690], color=ORANGE, lw=2.5)
    L = J("rc_pour")["landing"]["cases"]
    for nm, col, dz in (("drum turns at 0 rpm", BLUE, 0), ("drum turns at 18 rpm", ORANGE, 9)):
        q = L[nm]["Z985"]["Y_mm"]
        ax.plot([q[0], q[4]], [985 + dz, 985 + dz], color=col, lw=5, alpha=0.45, solid_capstyle="round"); 
    ax.text(-52, 1072, "orange: food falls here when\nthe drum turns while it tips\nblue: here when it stands still", color=INK, fontsize=9)
    for y, z, s, dx, dy, ha in ((30, 1030, "Y 30, Z 1030", -4, 10, "left"), (295, 888, "Y 295, Z 888", 12, 6, "left"), (170, 795, "outlet 150 mm round\nY 245, Z 795", -14, -8, "right"), (325, 735, "tube on the trough slide,\n160 mm inside, Z 792 to 695", 12, -8, "left"), (337, 690, "bowl, rim Z 690 (60 mm lower)", 12, -30, "left"), (330, 870, "dashed: spec rev C", 12, -10, "left")):
        ax.text(y + dx, z + dy, s, fontsize=9, ha=ha, color=INK)
    ax.set_xlim(-60, 560); ax.set_ylim(600, 1260); ax.set_aspect("equal"); ax.set_xlabel("Y, mm (front on the left)"); ax.set_ylabel("Z, mm")
    ax.grid(True, color=GRID); ax.set_axisbelow(True); ax.spines[["top", "right"]].set_visible(False); ax.tick_params(length=0)
    ax.set_title("Funnel that came out of the pouring tests, cut through the middle", loc="left", fontsize=13)
    fig.tight_layout(); fig.savefig(os.path.join(HERE, "pictures", "rc_funnel.png"), dpi=130); plt.close(fig)


dip(); funnel()
