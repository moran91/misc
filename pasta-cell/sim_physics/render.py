"""Software rendering helpers (needs libosmesa6)."""
import os
os.environ.setdefault("MUJOCO_GL", "osmesa")
import numpy as np
import mujoco
from PIL import Image, ImageDraw, ImageFont


def camera(look, dist, az, el):
    c = mujoco.MjvCamera()
    c.lookat[:] = look
    c.distance, c.azimuth, c.elevation = dist, az, el
    return c


class Shots:
    """call as hook(m, d, t, i): saves a frame at each wanted time"""

    def __init__(self, times, cam, w=560, h=560):
        self.times = list(times)
        self.cam, self.w, self.h = cam, w, h
        self.frames, self.r = [], None

    def __call__(self, m, d, t, i):
        if self.times and t >= self.times[0]:
            self.times.pop(0)
            if self.r is None:
                self.r = mujoco.Renderer(m, self.h, self.w)
            self.r.update_scene(d, self.cam)
            self.frames.append((t, self.r.render().copy()))


def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    import matplotlib
    return ImageFont.truetype(os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data/fonts/ttf/DejaVuSans.ttf"), size)


def strip(frames, labels=None, title=None, pad=8, cols=None):
    ims = [Image.fromarray(f) for _, f in frames]
    w, h = ims[0].size
    cols = cols or len(ims)
    rows = -(-len(ims) // cols)
    top = 44 if title else 0
    lab = 34
    W = cols * w + (cols + 1) * pad
    H = top + rows * (h + lab) + (rows + 1) * pad
    out = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(out)
    if title:
        dr.text((pad + 4, 10), title, fill="#111827", font=font(22))
    for i, im in enumerate(ims):
        x = pad + (i % cols) * (w + pad)
        y = top + pad + (i // cols) * (h + lab + pad)
        out.paste(im, (x, y))
        t = labels[i] if labels else f"t = {frames[i][0]:.2f} s"
        dr.text((x + 4, y + h + 6), t, fill="#374151", font=font(17))
    return out
