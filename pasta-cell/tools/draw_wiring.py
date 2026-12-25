"""Draws docs/img/wiring-overview.svg: power, stop circuit and data lines on one sheet. Overview only, not a circuit diagram."""
from html import escape
from pathlib import Path

W, H = 1500, 1402
out = []
INK, RED, BLUE, GREY = "#2b1512", "#c62a1c", "#1f5f8b", "#6d5a55"


def text(x, y, s, size=15, weight=400, anchor="start", color=INK):
    out.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{color}">{escape(s)}</text>')


def box(x, y, w, h, lines, fill="#fff", stroke=INK, color=INK, bold_first=True, size=15):
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
    lines = [lines] if isinstance(lines, str) else lines
    y0 = y + h / 2 - (len(lines) - 1) * 9.5 + 5
    for i, s in enumerate(lines):
        text(x + w / 2, y0 + i * 19, s, size if i == 0 else 14, 600 if i == 0 and bold_first else 400, "middle", color)


def line(*pts, color=INK, width=2, arrow=True, dash=False):
    p = " ".join(f"{a},{b}" for a, b in pts)
    m = f' marker-end="url(#a{color[1:]})"' if arrow else ""
    d = ' stroke-dasharray="6 5"' if dash else ""
    out.append(f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="{width}"{m}{d}/>')


def contactor(x, y, name):
    box(x, y, 54, 40, name, fill="#ffe1db", stroke=RED, color=RED)


def head(y, s, sub):
    text(30, y, s, 23, 700)
    text(30, y + 23, sub, 15, 400, color=GREY)


# 1. power
head(42, "1. Power", "Red boxes are contactors: the stop circuit opens all of them. One lockable main switch in front of cooker, bath and cabinet (not of the counter).")
rows = [92, 156, 220, 330, 470]
box(30, rows[0], 270, 46, ["32 A breaker, 30 mA RCD", "type F, own circuit, cable 6 mm2"])
line((300, 115), (560, 115)); contactor(560, 95, "K1"); line((614, 115), (650, 115), arrow=False); contactor(650, 95, "K2")
line((704, 115), (1060, 115)); box(1060, 92, 400, 46, ["Drum cooker", "230 V, 5 kW, always earthed"])
box(30, rows[1], 270, 46, ["16 A breaker, 30 mA RCD", "type A, own circuit, cable 2.5 mm2"])
line((300, 179), (605, 179)); contactor(605, 159, "K6"); line((659, 179), (1060, 179))
box(1060, 156, 400, 46, ["Water bath", "230 V, 3.4 kW, keeps its own thermostat and cut-out"])
box(30, rows[2], 270, 46, ["Socket on another circuit", "never switched off by the machine"])
line((300, 243), (1060, 243)); box(1060, 220, 400, 46, ["Chilled counter", "food has to stay cold after a stop"])
box(30, rows[3], 270, 46, ["10 A breaker, 30 mA RCD", "type A, for the control cabinet"])
line((300, 353), (340, 353), (340, 329), (370, 329)); line((340, 353), (340, 443), (370, 443))
box(370, 306, 160, 46, ["48 V supply", "480 W"]); line((530, 329), (560, 329)); contactor(560, 309, "K3"); line((614, 329), (650, 329), arrow=False)
contactor(650, 309, "K4"); line((704, 329), (1060, 329)); box(1060, 306, 400, 46, ["Drives: left-right, forward, lift, bowl wheel", "48 V DC"])
box(370, 420, 160, 46, ["24 V supply", "240 W"])
line((530, 443), (545, 443), (545, 393), (1060, 393)); box(1060, 370, 400, 46, ["Always on: controller, screen, modules, sensors,", "lights, air pump for the lenses, door locks (by a 2 s timer)"], bold_first=False, size=14)
line((545, 443), (560, 443)); contactor(560, 423, "K5"); line((614, 443), (650, 443), arrow=False); contactor(650, 423, "K7"); line((704, 443), (1060, 443))
box(1060, 424, 400, 62, ["Sauce pumps, cup tilt, grip, trough, lids, water valves,", "coil of K6. Tilt and grip take 36 V at most:", "never connect them to 48 V"], bold_first=False)
line((545, 443), (545, 520), (605, 520)); box(605, 497, 130, 46, ["Relay 22.5", "software"]); line((735, 520), (775, 520), arrow=False)
box(775, 497, 105, 46, ["extra contact", "of K3"], fill="#ffe1db", stroke=RED, color=RED, bold_first=False); line((880, 520), (905, 520), arrow=False)
box(905, 497, 105, 46, ["extra contact", "of K4"], fill="#ffe1db", stroke=RED, color=RED, bold_first=False)
line((1010, 520), (1060, 520)); box(1060, 497, 400, 46, ["Lift brake", "needs current to open: no 48 V, brake closed"])

# 2. stop circuit
y = 610
head(y, "2. Stop circuit", "Hardware only. Two separate channels through every contact. The software can read it, never override it.")
names = [["Stop button", "front right"], ["Stop button", "left end"], ["Loading door", "switch with lock"], ["Wet door", "switch with lock"], ["Cleaning door", "switch with lock"]]
x = 30
for i, n in enumerate(names):
    box(x, y + 45, 150, 52, n)
    if i < 4:
        line((x + 150, y + 64), (x + 172, y + 64), color=RED, arrow=False); line((x + 150, y + 78), (x + 172, y + 78), color=RED, arrow=False)
    x += 172
line((868, y + 64), (930, y + 64), color=RED); line((868, y + 78), (930, y + 78), color=RED)
box(930, y + 40, 190, 62, ["Safety relay, two steps", "both channels must agree"], fill="#ffc83d")
line((1120, y + 71), (1180, y + 71), color=RED); box(1180, y + 33, 280, 76, ["At once: K1, K2, K5, K7 (and K6),", "loader and wheel drives brake;", "0.5 s later: K3 and K4"], fill="#ffe1db", stroke=RED, color=RED)
box(700, y + 130, 420, 46, ["Reset button (blue) in series with one feedback", "contact each of K1 to K7: a stuck one blocks the start"], bold_first=False)
line((1025, y + 130), (1025, y + 104))
text(30, y + 196, "The three doors also open without any power: a red pull handle beside each door pulls its lock open. The drives never have power while a door is open.", 15, 400, color=GREY)
text(30, y + 226, "These act on their own as well:", 16, 600)
own = [("Infrared eye on the pot, 230 C, manual reset", "opens K1 and K2"), ("Overheat sensor on the drum housing, manual reset", "opens K1 and K2"), ("Level switch in the water bath", "opens K6: no water, no heat"),
       ("Switch: trough stands under the funnel", "lets the wash water valve open"), ("Flap of the bowl window with lock, own safety relay", "cuts power of bowl wheel and trough"),
       ("Air flow at the infrared lenses", "opens K1 and K2: no air, no heat"),
       ("Both counter doors in front of the sauce pumps", "cut the 24 V of the four pumps"),
       ("Software release for heat and for motion", "in series with those coils")]
for i, (a, b) in enumerate(own):
    xx, yy = 30 + (i % 2) * 730, y + 240 + (i // 2) * 56
    box(xx, yy, 380, 42, a, bold_first=False); line((xx + 380, yy + 21), (xx + 430, yy + 21), color=RED); box(xx + 430, yy, 270, 42, b, fill="#ffe1db", stroke=RED, color=RED, bold_first=False)

# 3. data
y = 1122
head(y, "3. Data lines", "Three RS485 pairs, one line each, 120 ohm at both ends. The number is the address (Modbus RTU).")
box(30, y + 95, 160, 62, ["Controller", "small Linux computer"], fill="#ffc83d"); line((190, y + 126), (230, y + 126), color=BLUE, arrow=False)
box(230, y + 95, 170, 62, ["4-port converter", "isolated"])
buses = [("A motion", ["1 left-right", "2 forward", "3 lift", "4 cup tilt", "5 bowl wheel", "9 cup grip"]),
         ("B pumps, switches", ["11 cream", "12 tomato", "13 spice mix", "14 salt water", "21, 22, 24 switches", "23 heat, speed"]),
         ("C sensors", ["31 cup weight", "32 bowl weight", "37 jug weight", "33 infrared", "34 drum angle", "35 temperatures", "36 water meter"])]
for i, (n, dev) in enumerate(buses):
    yy = y + 48 + i * 62
    line((400, y + 126), (425, y + 126), (425, yy + 21), (450, yy + 21), color=BLUE, arrow=False)
    text(455, yy + 26, n, 15, 600, color=BLUE)
    line((600, yy + 21), (1460, yy + 21), color=BLUE, arrow=False)
    step = 860 / len(dev)
    for k, d in enumerate(dev):
        box(604 + k * step, yy, step - 8, 42, d, bold_first=False, stroke=BLUE, size=13)
text(30, H - 22, "Overview for planning. The licensed electrician draws the final circuit diagram and decides every protective device; the machine-safety engineer approves the stop circuit.", 15, 600, color=RED)

mk = "".join(f'<marker id="a{c[1:]}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="{c}"/></marker>' for c in (INK, RED, BLUE))
svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Barlow, Segoe UI, Arial, sans-serif" role="img" aria-label="Wiring overview: power, stop circuit and data lines of the pasta machine"><defs>{mk}</defs><rect width="{W}" height="{H}" fill="#fff"/>{"".join(out)}</svg>'
p = Path(__file__).resolve().parent.parent / "docs" / "img" / "wiring-overview.svg"
p.parent.mkdir(exist_ok=True)
p.write_text(svg, encoding="utf-8")
print(p, len(svg))
