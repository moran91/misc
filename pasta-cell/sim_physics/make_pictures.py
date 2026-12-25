"""Draws the pictures in pictures/.   python3 make_pictures.py [tip pour stream heat cold]"""
from __future__ import annotations
import json, os, sys
import numpy as np
import render as R                                      # sets MUJOCO_GL before mujoco is imported
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from geom import HERE, Drum, Funnel, Bowl

PIC = os.path.join(HERE, "pictures")
INK, INK2, GRID = "#191919", "#666666", "#e4e4e4"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"   # slots 1-3 of a palette checked for colour-blind readers
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10.5, "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
                     "text.color": INK, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
                     "axes.axisbelow": True, "xtick.major.size": 0, "ytick.major.size": 0, "figure.facecolor": "white", "savefig.facecolor": "white"})


def head(fig, title, sub, x=0.055, y=0.965, dy=0.055):
    fig.text(x, y, title, fontsize=14, fontweight="bold", va="top")
    fig.text(x, y - dy, sub, fontsize=10.5, color=INK2, va="top")


def limit(ax, y, text, x=0.99, below=0.0):
    ax.axhline(y, color=INK2, lw=1.5, dashes=(6, 4), zorder=1.5)
    ax.text(x, y - below, text, transform=ax.get_yaxis_transform(), ha="right", va="top" if below else "bottom", color=INK2, fontsize=9.5)


def two_rows(rows, name, title):
    from PIL import Image, ImageDraw
    ims = [R.strip(fr, labels=lb, title=tt) for fr, lb, tt in rows]
    W, H = max(i.size[0] for i in ims), sum(i.size[1] for i in ims)
    out = Image.new("RGB", (W, H + 54), "white")
    ImageDraw.Draw(out).text((12, 14), title, fill=INK, font=R.font(27))
    y = 54
    for i in ims:
        out.paste(i, (0, y))
        y += i.size[1]
    out = out.resize((1500, int(out.size[1] * 1500 / W)), Image.LANCZOS)
    out.save(os.path.join(PIC, name), optimize=True)


def tip():
    import a_tip as a
    cam = lambda z: R.camera((0, 0.19, z), 1.30, 25, -4)
    old, new = R.Shots([0.05, 1.0, 1.25, 1.6, 3.0], cam(1.33), 470, 500), R.Shots([0.05, 0.95, 1.2, 1.4, 3.0], cam(1.40), 470, 500)
    p = a.sample(3)
    r0 = a.run_tip({**p, "rev": "A", "load": "penne_tomato"}, hook=old)
    r1 = a.run_tip({**p, "load": "penne_tomato"}, hook=new)
    print("tip: old", round(r0["in_drum"], 3), "new", round(r1["in_drum"], 3))
    lb = lambda fr: [f"{t:.2f} s" for t, _ in fr]
    two_rows([(old.frames, lb(old.frames), f"Rev A: tips to the front. {r0['in_drum']*100:.0f} % of the food reaches the drum"),
              (new.frames, lb(new.frames), f"Rev B: tips to the back, no gripper above the cup. {r1['in_drum']*100:.0f} % reaches the drum")],
             "a_tipping_revA_revB.png", "Test A: tipping a kit cup of penne into the drum")
    old.r.close(), new.r.close()


def pour():
    import c_pour as c, c_campaign as k
    from dataclasses import asdict
    cam = R.camera((0, 0.17, 0.95), 1.80, 14, -5)
    rows, res = [], []
    for F, kw, tt, times in ((k.SPEC, {}, "Funnel as in the spec", None), (k.NEW_LOW, dict(deck_drop=k.DROP, sleeve=0.160, rpm_after=12.0, hold=4.0), "New funnel, 80 mm further forward, deck 60 mm lower, sleeve down to the bowl", None)):
        p = c.sample(4)
        p.update(load="d_penne", funnel={**asdict(Funnel()), **F}, pour_y=F["y"], tilt_dps=12.0, **kw)
        sh = R.Shots([0.05, 3.2, 3.6, 4.1, 7.0], cam, 470, 560)
        r = c.run_pour(p, hook=sh)
        print("pour:", tt, {q: round(v, 3) for q, v in r.items() if q in ("solid_in_bowl", "lost_g", "drum_g")})
        rows.append((sh.frames, [f"{t:.1f} s" for t, _ in sh.frames], f"{tt}: {r['solid_in_bowl']*100:.0f} % of the pieces reach the bowl"))
        sh.r.close()
    two_rows(rows, "c_pour_spec_vs_new.png", "Test C: pouring 580 g of pasta and sauce lumps through the funnel into the bowl")


def stream():
    """side view: where the food really falls, what the swinging cook head sweeps, old and new funnel"""
    import pickle, c_campaign as k
    d = Drum()
    L = json.load(open(os.path.join(HERE, "results", "c_landing.json")))
    fig, ax = plt.subplots(figsize=(8.6, 7.6))
    fig.subplots_adjust(left=0.09, right=0.97, top=0.86, bottom=0.08)
    zs = np.array([p["z_mm"] for p in L["planes"]])
    lo, mid, hi = (np.array([p["y_mm"][q] for p in L["planes"]]) for q in ("1", "50", "99"))
    ax.fill_betweenx(zs, lo, hi, color=BLUE, alpha=0.16, lw=0)
    ax.plot(mid, zs, color=BLUE, lw=2, solid_capstyle="round")
    # swept outline of the cook head: lowest reach over all drum angles
    ys = np.linspace(-20, 420, 300)
    Rc = np.hypot((d.length - d.pivot_from_closed), d.casing_r + d.coil_below) * 1000
    with np.errstate(invalid="ignore"):
        env = d.pivot_z * 1000 - np.sqrt(Rc ** 2 - (ys - d.pivot_y * 1000) ** 2)
    ok = np.isfinite(env)
    ax.fill_between(ys[ok], env[ok], 1130, color="#9c9c9c", alpha=0.18, lw=0)
    ax.text(300, 1045, "swept by the cook head\n(coil box size is assumed)", color=INK2, ha="center", fontsize=10)

    def funnel(F, col, lw, ls="-"):
        yf, yr = (F["y"] - F["front"]) * 1000, (F["y"] + F["back"]) * 1000
        r = F["out_d"] * 500
        zt, zr, zo = F["top_z"] * 1000, (F["rear_top_z"] or F["top_z"]) * 1000, F["out_z"] * 1000
        ax.plot([yf, F["y"] * 1000 - r], [zt, zo], color=col, lw=lw, ls=ls, solid_capstyle="round")
        ax.plot([yr, F["y"] * 1000 + r], [zr, zo], color=col, lw=lw, ls=ls, solid_capstyle="round")

    def bowl(y, rim, col, lw):
        ax.plot([y - 92, y - 75, y + 75, y + 92], [rim, rim - 68, rim - 68, rim], color=col, lw=lw, solid_capstyle="round", solid_joinstyle="round")

    funnel(k.SPEC, ORANGE, 2)
    bowl(245, 750, ORANGE, 2)
    funnel(k.NEW_LOW, AQUA, 3)
    bowl(165, 690, AQUA, 3)
    for s in (-1, 1):
        ax.plot([165 + s * 80] * 2, [705, 792], color=AQUA, lw=3, solid_capstyle="round")
    ax.annotate("sleeve on\nthe trough\nslide", (84, 745), (-14, 745), fontsize=10, color=INK, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8), va="center")
    ax.annotate("spec funnel starts\nbehind half of the food", (137, 984), (180, 1010), fontsize=10, color=INK, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8), va="center")
    ax.annotate("falling food:\nmedian and\nmiddle 98 %", (float(np.interp(858, zs[::-1], lo[::-1])), 858), (-14, 815), fontsize=10, color=INK, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8), va="center")
    ax.plot([], [], color=ORANGE, lw=2, label="funnel and bowl in the spec")
    ax.plot([], [], color=AQUA, lw=3, label="proposed funnel, sleeve and bowl")
    ax.plot([], [], color=BLUE, lw=2, label="where the food falls (no funnel)")
    fig.legend(loc="upper left", bbox_to_anchor=(0.045, 0.915), ncol=3, frameon=False, fontsize=10, columnspacing=1.6)
    ax.set_xlim(-20, 420), ax.set_ylim(610, 1110)
    ax.set_aspect("equal")
    ax.set_xlabel("Y, distance from the staff side of the machine (mm)")
    ax.set_ylabel("Z, height above the floor (mm)")
    head(fig, "The food leaves the drum early and lands in front of the spec funnel", "Side view. 80 random pours of 5 dishes. The drum is only at -10 to -40 degrees when the food falls.", y=0.975, dy=0.038)
    fig.savefig(os.path.join(PIC, "c_stream_and_funnel.png"), dpi=150)
    plt.close(fig)


def heat():
    import d_heat as h, d_recipes as r
    fig, axs = plt.subplots(1, 2, figsize=(11.2, 5.0), sharey=True)
    fig.subplots_adjust(left=0.065, right=0.985, top=0.78, bottom=0.125, wspace=0.06)
    for ax, below, (key, name) in zip(axs, (0.0, 1.5), (("cream_mushroom", "Penne in cream"), ("ravioli_cream", "Ravioli in cream, 12 mm thick"))):
        d = r.D[key]
        S = h.draw(d, 500, 3, rpm=r.RPM(d))
        O, TR = h.simulate(S, h.control(3500.0, 90.0, 2000.0, Phold=1500.0), 720.0, 0.05, True)
        t = np.arange(TR.shape[1])
        for col, c, nm in ((0, ORANGE, "infrared sensor reads"), (2, BLUE, "coldest core")):
            q = np.percentile(TR[:, :, col], [5, 50, 95], axis=0)
            k = slice(2, 715)
            ax.fill_between(t[k], q[0][k], q[2][k], color=c, alpha=0.13, lw=0)
            ax.plot(t[k], q[1][k], color=c, lw=2, label=nm)
        limit(ax, 75, "75 °C needed in the core", below=below)
        c = d["cook"]
        o, _, _ = h.run(d, h.control(r.POW[c["power"]], c["target_c"], c["hold_s"], mix=0.0), n=1000, rpm=r.RPM(d))
        tm = float(np.median(o["t_off"]))
        ax.axvline(tm, color=INK2, lw=1)
        ax.text(tm + 8, 8, f"demo recipe\nstops here", color=INK2, fontsize=9.5, va="bottom")
        ax.set_title(name, loc="left", fontsize=11.5, color=INK)
        ax.set_xlim(0, 715), ax.set_ylim(0, 102)
        ax.set_xlabel("seconds after heat on (3500 W, target 90 °C)")
    axs[0].set_ylabel("°C")
    axs[0].legend(loc="lower right", frameon=False)
    head(fig, "The sensor is hot long before the pasta is", "Line = middle of 500 random kitchens, band = 5 to 95 %. Heat transfer between sauce and pasta is a guessed range.", y=0.965, dy=0.062)
    fig.savefig(os.path.join(PIC, "d_heating_band.png"), dpi=150)
    plt.close(fig)


def cold():
    import e_cold as e
    fig, axs = plt.subplots(1, 2, figsize=(11.2, 5.0), sharey=True)
    fig.subplots_adjust(left=0.065, right=0.985, top=0.78, bottom=0.125, wspace=0.06)
    P = "loose pasta 300 g"
    cs = (("open cup", "open", {}, ORANGE), ("clear cover that opens at each pick", "clear single sheet", dict(fopen=(0.03, 0.10)), AQUA),
          ("steel cover, flap over one column, cold air under it", "stainless sheet", dict(fopen=(0.005, 0.02), hcold=(6, 12)), BLUE))
    for nm, cv, kw, c in cs:
        _, RR, t = e.evaluate(P, cv, **kw)
        for ax, i in zip(axs, (2, 1)):
            q = np.percentile(RR[:, :, i], [5, 50, 95], axis=0)
            ax.fill_between(t, q[0], q[2], color=c, alpha=0.13, lw=0)
            ax.plot(t, q[1], color=c, lw=2, label=nm)
    for ax, below, top, nm in zip(axs, (0.0, 0.2), (15.5, 10.0), ("Top 10 mm of the food", "Core of the food")):
        limit(ax, 5, "5 °C limit", below=below)
        ax.plot([120, 120], [0, top], color=INK2, lw=1)
        ax.text(118, top - 0.9, "120 min", color=INK2, ha="right", fontsize=9.5)
        ax.set_title(nm, loc="left", fontsize=11.5, color=INK)
        ax.set_xlim(0, 180), ax.set_ylim(0, 15.5)
        ax.set_xlabel("minutes in the counter")
        ax.set_xticks(range(0, 181, 30))
    axs[0].set_ylabel("°C")
    h_, l_ = axs[0].get_legend_handles_labels()
    axs[1].legend(h_, l_, loc="upper left", frameon=False, bbox_to_anchor=(0.0, 0.93))
    head(fig, "An open cup warms past 5 °C from the top within minutes", "300 g pasta, in at 3 °C, counter air 1 to 2 °C, kitchen 25 to 30 °C. Line = middle, band = 5 to 95 % of 400 random cases.", y=0.965, dy=0.062)
    fig.savefig(os.path.join(PIC, "e_cold_holding.png"), dpi=150)
    plt.close(fig)


ALL = dict(tip=tip, pour=pour, stream=stream, heat=heat, cold=cold)
if __name__ == "__main__":
    os.makedirs(PIC, exist_ok=True)
    for n in sys.argv[1:] or list(ALL):
        print("drawing", n, flush=True)
        ALL[n]()
