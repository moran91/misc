"""Rev C, short check: does the hot, wet portion leave the basket?  Same model as a_tip.py (tip to 145 deg, 3 shakes of 12 deg).

    python3 rc_tip.py             writes results/rc_tip.json

The stickiness of hot wet pasta on steel is not known, so it is the thing that is varied: N per touching point.  A penne weighs 37 mN, a ravioli 164 mN.
"""
from __future__ import annotations
import json, os, sys
import numpy as np
import a_tip as a
from geom import HERE

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    fn, t = os.path.join(HERE, "results", "rc_tip.json"), {}
    for load in ("penne", "ravioli", "gnocchi"):
        for mn in (10, 20, 40):
            r = np.random.default_rng(5)
            name = f"{load}, {mn} mN per touching point"
            s, _ = a.campaign({name: dict(load=load, posts="revc", a_cup=mn / 1000, a_ff=mn / 1000, a_drum=mn / 1000, mu_cup=float(r.uniform(0.2, 0.5)))}, n, first=300)
            t.update(s)
            json.dump(dict(note="hot wet portion out of the basket; friction on the basket wall 0.44, all other errors random", cases=t), open(fn, "w"), indent=1)
