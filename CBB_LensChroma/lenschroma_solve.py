"""Plate analysis for LensChroma. Needs numpy only; knows nothing about Nuke.

Red, green and blue are treated as the same picture at slightly different sizes.
solve() measures how far red and blue sit from green on strong edges and fits one
lens to all of them. knobs() turns that into LensChroma knob values.
"""
import struct

import numpy as np

PRE = 1.0            # px blur before differentiating, tames grain
WIN = 5.0            # px window for local colour matching
CORE, MARGIN = 32, 16
SIZE = CORE + 2 * MARGIN
GRID = (12, 8)       # frame split used to spread evidence evenly
PER_CELL = 4
MIN_CORR = 0.90      # an edge must look this alike in both channels to count


# ---------------------------------------------------------------- reading frames
def read_exr(path):
    """Uncompressed scanline EXR with R, G, B (what the Analyse button writes)."""
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] != b"\x76\x2f\x31\x01" or raw[5] & 0x1A:
        raise ValueError("not a plain scanline EXR: " + path)
    pos, head = 8, {}
    while raw[pos]:
        end = raw.index(b"\0", pos)
        name = raw[pos:end].decode("latin1")
        pos = raw.index(b"\0", end + 1) + 1
        size = struct.unpack_from("<i", raw, pos)[0]
        head[name] = raw[pos + 4:pos + 4 + size]
        pos += 4 + size
    pos += 1
    if head["compression"][0] != 0:
        raise ValueError("EXR is compressed; expected none: " + path)
    x0, y0, x1, y1 = struct.unpack("<4i", head["dataWindow"])
    w, h = x1 - x0 + 1, y1 - y0 + 1
    channels, p, data = [], 0, head["channels"]
    while data[p]:
        end = data.index(b"\0", p)
        kind = struct.unpack_from("<i", data, end + 1)[0]
        channels.append((data[p:end].decode("latin1"), {0: "<u4", 1: "<f2", 2: "<f4"}[kind]))
        p = end + 17
    row = np.dtype([("head", "<i4", 2)] + [("c%d" % i, t, (w,)) for i, (_, t) in enumerate(channels)])
    first = min(struct.unpack_from("<%dQ" % h, raw, pos))
    rows = np.frombuffer(raw, row, h, first)
    rows = rows[np.argsort(rows["head"][:, 0])]
    names = [n for n, _ in channels]
    if not all(c in names for c in "RGB"):
        raise ValueError("no R, G, B in " + path)
    data = np.dstack([rows["c%d" % names.index(c)].astype(np.float32) for c in "RGB"])
    # the data window follows the bounding box; the lens is measured on the format
    fx0, fy0, fx1, fy1 = struct.unpack("<4i", head["displayWindow"])
    out = np.zeros((fy1 - fy0 + 1, fx1 - fx0 + 1, 3), np.float32)
    l, r = max(x0, fx0), min(x1, fx1) + 1
    t, b = max(y0, fy0), min(y1, fy1) + 1
    if r > l and b > t:
        out[t - fy0:b - fy0, l - fx0:r - fx0] = data[t - y0:b - y0, l - x0:r - x0]
    return out


# ---------------------------------------------------------------- small image tools
def _blur(a, sigma):
    """Gaussian over the last two axes, edges replicated."""
    n = max(1, int(round(2.5 * sigma)))
    k = np.exp(-0.5 * (np.arange(-n, n + 1) / sigma) ** 2)
    k = (k / k.sum()).astype(np.float32)
    for axis in (-1, -2):
        pad = [(0, 0)] * a.ndim
        pad[axis] = (n, n)
        p = np.pad(a, pad, "edge")
        length = a.shape[axis]
        cut = [slice(None)] * a.ndim
        out = np.zeros(a.shape, np.float32)
        for i, v in enumerate(k):
            cut[axis] = slice(i, i + length)
            out += v * p[tuple(cut)]
        a = out
    return a


def _sample(im, x, y, cubic=True):
    h, w = im.shape
    ix, iy = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
    u, v = (x - ix).astype(np.float32), (y - iy).astype(np.float32)
    if cubic:
        def weights(t):
            return (((-.5 * t + 1) * t - .5) * t, (1.5 * t - 2.5) * t * t + 1,
                    ((-1.5 * t + 2) * t + .5) * t, (.5 * t - .5) * t * t)
        offs = (-1, 0, 1, 2)
    else:
        def weights(t):
            return 1 - t, t
        offs = (0, 1)
    flat, out = im.ravel(), 0
    wu = weights(u)
    cols = [np.clip(ix + o, 0, w - 1) for o in offs]
    for o, wv in zip(offs, weights(v)):
        base = np.clip(iy + o, 0, h - 1) * w
        out = out + wv * sum(a * flat[base + c] for a, c in zip(wu, cols))
    return out


def outward(x, y, w, h, centre, squeeze=1.):
    """Step away from the lens centre, and radius (frame corner = 1). y runs down.
    On a squeezed plate the field is round once x is stretched by squeeze, as in the node."""
    dx = x + .5 - w / 2. * (1 + centre[0])
    dy = y + .5 - h / 2. * (1 + centre[1])
    dist = np.maximum(np.hypot(dx * squeeze, dy), 1e-3)
    f = np.float32
    return (dx / dist).astype(f), (dy / dist).astype(f), (dist / (np.hypot(w * squeeze, h) / 2)).astype(f)


def curve(c, r):
    """Outward shift in px at radius r: c1*r + c3*r^3 + c5*r^5, one set per channel."""
    r2 = r * r
    return r * (c[0] + r2 * (c[1] + r2 * c[2]))


# ---------------------------------------------------------------- evidence
class Frame(object):
    """One plate frame, reduced to small patches around its best edges."""

    def __init__(self, img, squeeze=1.):
        self.squeeze = squeeze
        img = np.nan_to_num(np.asarray(img, np.float32), nan=0., posinf=0., neginf=0.)
        self.h, self.w = h, w = img.shape[:2]
        self.ch = [_blur(np.ascontiguousarray(img[..., c]), PRE) for c in range(3)]
        g = self.ch[1]
        gx, gy = np.zeros_like(g), np.zeros_like(g)
        gx[:, 1:-1] = g[:, 2:] - g[:, :-2]
        gy[1:-1] = g[2:] - g[:-2]
        ty, tx = h // CORE, w // CORE

        def tile(a, f):
            return f(a[:ty * CORE, :tx * CORE].reshape(ty, CORE, tx, CORE), axis=(1, 3))
        level = tile(g, np.mean)
        score = tile(gx * gx + gy * gy, np.mean) / (np.maximum(level, 0) + .02) ** 2
        top = img.max(axis=2)
        hot = top > .98 * top.max()
        if hot.mean() < .2:                                      # more than that is a chart, not clipping
            score[tile(hot, np.max) > 0] = 0                     # clipped highlights lie
        score[[0, -1]] = 0
        score[:, [0, -1]] = 0
        cell = (np.arange(ty) * GRID[1] // ty)[:, None] * GRID[0] + np.arange(tx) * GRID[0] // tx
        keep = []
        for c in range(GRID[0] * GRID[1]):
            idx = np.flatnonzero(cell.ravel() == c)
            idx = idx[np.argsort(-score.ravel()[idx])[:PER_CELL]]
            keep.extend(idx[score.ravel()[idx] > 1e-6])
        keep = np.array(keep, int)
        self.cell = cell.ravel()[keep]
        r = np.arange(SIZE) - MARGIN
        self.x = ((keep % tx) * CORE)[:, None, None] + r[None, None, :]
        self.y = ((keep // tx) * CORE)[:, None, None] + r[None, :, None]
        self.x, self.y = [np.broadcast_to(a, (len(keep), SIZE, SIZE)).astype(np.float32)
                          for a in (self.x, self.y)]
        self.cx = (keep % tx) * CORE + CORE / 2. - .5
        self.cy = (keep // tx) * CORE + CORE / 2. - .5
        self.g = self._norm(_sample(g, self.x, self.y, False)) if len(keep) else None

    @staticmethod
    def _norm(a):
        d = a - _blur(a, WIN)
        return d, _blur(d * d, WIN)

    def evidence(self, v):
        """Per patch: gradient tensor and shift still left after undoing the estimate."""
        ux, uy, rad = outward(self.x, self.y, self.w, self.h, v[6:8], self.squeeze)
        g, gv = self.g
        core = (slice(None), slice(MARGIN, -MARGIN), slice(MARGIN, -MARGIN))
        out = []
        for c, co in ((0, v[0:3]), (2, v[3:6])):
            s = curve(co, rad).astype(np.float32)
            a, av = self._norm(_sample(self.ch[c], self.x + s * ux, self.y + s * uy, bool(np.any(co))))
            floor = 1e-9 + 1e-3 * gv.mean()
            sa, sg = np.sqrt(av + floor), np.sqrt(gv + floor)
            corr = _blur(a * g, WIN) / (sa * sg)
            an, gn = a / sa, g / sg
            m = (an + gn) / 2
            gx, gy = np.zeros_like(m), np.zeros_like(m)
            gx[..., 1:-1] = (m[..., 2:] - m[..., :-2]) / 2
            gy[:, 1:-1] = (m[:, 2:] - m[:, :-2]) / 2
            e = gn - an
            wt = np.clip((corr - MIN_CORR) / (1 - MIN_CORR), 0, 1)
            out.append([(wt * q)[core].sum((1, 2), dtype=np.float64)
                        for q in (gx * gx, gx * gy, gy * gy, gx * e, gy * e)])
        return np.array(out)                                     # 2 x 5 x patches


# ---------------------------------------------------------------- fitting
def _fit(ev, cx, cy, w, h, applied, v0, squeeze=1.):
    """One lens through every patch: robust Gauss-Newton on whitened residuals.
    v = red c1 c3 c5, blue c1 c3 c5, centre x y. Red and blue each get their own curve."""
    xx, xy, yy, bx, by = ev.transpose(1, 0, 2)
    l11 = np.sqrt(xx + 1e-6)
    l21 = xy / l11
    l22 = np.sqrt(np.maximum(yy - l21 ** 2, 0) + 1e-6)
    z1 = bx / l11
    z2 = (by - l21 * z1) / l22
    use = (xx + yy) > .2
    eq = use / np.sqrt(1 + (xx + yy) / 5)
    lo, hi = np.r_[[-90.] * 6, -.6, -.6], np.r_[[90.] * 6, .6, .6]

    def resid(v):
        ux, uy, rad = outward(cx, cy, w, h, v[6:8], squeeze)
        out = []
        for i in (0, 1):
            s = curve(v[3 * i:3 * i + 3], rad)
            dx, dy = s * ux - applied[i][0], s * uy - applied[i][1]
            out += [(l11[i] * dx + l21[i] * dy - z1[i]) * eq[i], (l22[i] * dy - z2[i]) * eq[i]]
        # gentle pull towards a simple curve and a centred lens when evidence is thin
        return np.r_[np.concatenate(out), v[[2, 5]] * 1., v[[1, 4]] * .01, v[6:8] * .3]

    v = np.clip(np.asarray(v0, float), lo, hi)
    r = resid(v)
    nz = np.abs(r[r != 0])
    scale = max(1.4826 * np.median(nz), 1e-4) * 2 if len(nz) else 1.
    cost = lambda q: np.log1p((q / scale) ** 2).sum()
    lam = 1e-3
    for _ in range(40):
        J = np.array([(resid(v + np.eye(8)[i] * 1e-3) - r) / 1e-3 for i in range(8)]).T
        wt = 1 / (1 + (r / scale) ** 2)
        A, b = J.T @ (J * wt[:, None]), J.T @ (r * wt)
        done = False
        while lam < 1e8:
            d = np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-9), -b)
            nv = np.clip(v + d, lo, hi)
            nr = resid(nv)
            if cost(nr) < cost(r):
                done = np.abs(nv - v).max() < 1e-4
                v, r, lam = nv, nr, max(lam / 5, 1e-9)
                break
            lam *= 5
        else:
            break
        if done:
            break
    return v, use.any(0)


def _leftover(ev, cx, cy, w, h, v, squeeze=1.):
    """Undo the answer and look again: worst shift still there, as (px, share of the original).
    Checked separately in rings and quadrants, so one bad corner cannot hide in an average."""
    ux, uy, rad = outward(cx, cy, w, h, v[6:8], squeeze)
    quad = (ux > 0) * 2 + (uy > 0)
    spot = np.asarray(cy) * w + cx      # a still plate repeats its spots in every frame: count each once
    worst = (0., 0.)
    for i in (0, 1):
        xx, xy, yy, bx, by = ev[i]
        info = xx * ux ** 2 + 2 * xy * ux * uy + yy * uy ** 2
        push = bx * ux + by * uy
        ok = info > .3
        for lo, hi in ((.15, .4), (.4, .6), (.6, .8), (.8, 1.1)):
            for q in range(4):
                m = ok & (rad >= lo) & (rad < hi) & (quad == q)
                if len(np.unique(spot[m])) < 5:
                    continue
                left = abs(np.median(push[m] / info[m]))
                size = max(abs(curve(v[3 * i:3 * i + 3], np.linspace(.2, 1, 9))).max(), 1e-6)
                if left > worst[0]:
                    worst = (float(left), float(left / size))
    return worst


def solve(images, progress=None, squeeze=1.):
    """images: iterable of HxWx3 scene-linear arrays, same size and same lens.
    squeeze: the plate's pixel aspect, 2 for a squeezed 2x anamorphic."""
    tell = progress or (lambda f, m: None)
    frames = []
    for i, im in enumerate(images):
        tell(5, "Finding edges, frame %d" % (i + 1))
        frames.append(Frame(im, squeeze))
    w, h = frames[0].w, frames[0].h
    if any((f.w, f.h) != (w, h) for f in frames):
        raise ValueError("frames are not all the same size")
    frames = [f for f in frames if len(f.cx)]
    if not frames:
        raise ValueError("no usable edges anywhere in the plate")
    v = np.zeros(8)
    rounds = 8
    for it in range(rounds + 1):
        tell(15 + 75 * it // rounds, "Fitting lens, pass %d of %d" % (min(it + 1, rounds), rounds)
             if it < rounds else "Checking the answer")
        some = frames if it >= rounds - 3 else frames[:2]
        ev = np.concatenate([f.evidence(v) for f in some], axis=2)
        cx, cy = [np.concatenate([getattr(f, n) for f in some]) for n in ("cx", "cy")]
        if it == rounds:
            break
        ux, uy, rad = outward(cx, cy, w, h, v[6:8], squeeze)
        applied = [(curve(v[3 * i:3 * i + 3], rad) * ux, curve(v[3 * i:3 * i + 3], rad) * uy)
                   for i in (0, 1)]
        v, used = _fit(ev, cx, cy, w, h, applied, v, squeeze)
    # repeat the last fit on four separate quarters of the evidence
    ux, uy, rad = outward(cx, cy, w, h, v[6:8], squeeze)
    applied = [(curve(v[3 * i:3 * i + 3], rad) * ux, curve(v[3 * i:3 * i + 3], rad) * uy) for i in (0, 1)]
    pick = np.random.RandomState(1).permutation(len(cx)) % 4
    at = np.array([.4, .6, .8])
    parts = []
    for q in range(4):
        m = pick == q
        p = _fit(ev[..., m], cx[m], cy[m], w, h, [(a[m], b[m]) for a, b in applied], v, squeeze)[0]
        parts.append(np.r_[curve(p[:3], at), curve(p[3:6], at)])
    cells = np.concatenate([f.cell for f in frames])
    left = _leftover(ev, cx, cy, w, h, v, squeeze)
    tell(100, "Done")
    return dict(v=v, red=float(curve(v[:3], 1.)), blue=float(curve(v[3:6], 1.)),
                size=(w, h), frames=len(frames),
                coverage=len(np.unique(cells[used])) / float(GRID[0] * GRID[1]),
                error=float(np.std(parts, 0, ddof=1).max() / 2), left=left)


# ---------------------------------------------------------------- shift -> knobs
DEFAULT = (.8, .5, .4)      # density, core width, tail softness


def profile(a, b, density, core, tail, n=65):
    """Positions (in units of width) and RGB weights, exactly as the kernel builds them."""
    a, b = [np.asarray(c, float) / max(max(c), 1e-9) for c in (a, b)]
    t = np.linspace(-1, 1, n)
    u = np.abs(t)
    m = np.maximum(0, 1 - u / max(core, .02))
    e = np.clip((1 - u) / tail, 0, 1) if tail > 0 else np.ones(n)
    s = (1 - m) * e * e * (3 - 2 * e)
    sa, sb, sm = s[t < 0].sum(), s[t > 0].sum(), m.sum()
    total = sa + sb + sm
    need = a * sa + b * sb
    gain = density * total / need.max()
    mid = (total - gain * need) / sm
    wt = m[:, None] * mid + gain * s[:, None] * np.where(t[:, None] < 0, a, np.where(t[:, None] > 0, b, 0))
    return t, wt / total


_EDGES = None


def _edges():
    """A fixed row of ordinary edges: random steps with a little lens blur."""
    global _EDGES
    if _EDGES is None:
        rnd = np.random.RandomState(4)
        y = np.repeat(rnd.uniform(.05, 1, 700), rnd.choice([3, 5, 8, 13, 21, 34, 55], 700))[:12288]
        k = np.exp(-.5 * (np.arange(-4, 5) / .8) ** 2)
        _EDGES = np.convolve(y, k / k.sum(), "same")
    return _EDGES


def _seen(t, wt, width):
    """How far red and blue LOOK shifted from green, outward, once this fringe is on an edge.
    A soft fringe looks wider than its average shift. Measuring our own fringe with the
    solver's ruler, then matching readings, cancels that out."""
    y = _edges()
    pos = np.arange(len(y), dtype=float)
    inner = slice(80, -80)
    ch = [sum(k * np.interp(pos + d * width, pos, y) for d, k in zip(t, wt[:, c]) if k > 1e-9)
          for c in range(3)]
    g1 = _blur1
    ch = [g1(c, PRE) for c in ch]

    def norm(a):
        d = a - g1(a, WIN)
        return d, g1(d * d, WIN)
    g, gv = norm(ch[1])
    out = []
    for c in (0, 2):
        s = width * float((t * (wt[:, 1] - wt[:, c])).sum())      # start from the average shift
        for _ in range(8):
            a, av = norm(np.interp(pos + s, pos, ch[c]))
            fl = 1e-3 * gv.mean()
            sa, sg = np.sqrt(av + fl), np.sqrt(gv + fl)
            wgt = np.clip((g1(a * g, WIN) / (sa * sg) - MIN_CORR) / (1 - MIN_CORR), 0, 1)
            an, gn = a / sa, g / sg
            d = np.gradient((an + gn) / 2)
            s += (wgt * d * (gn - an))[inner].sum() / max((wgt * d * d)[inner].sum(), 1e-9)
        out.append(s)
    return np.array(out)                       # +ve = outward: sample t=-1 is the outer end


def _blur1(a, sigma):
    n = max(1, int(round(2.5 * sigma)))
    k = np.exp(-0.5 * (np.arange(-n, n + 1) / sigma) ** 2)
    return np.convolve(np.pad(a, n, "edge"), k / k.sum(), "valid")


def knobs(v, scale=1., softness=DEFAULT, squeeze=1.):
    """LensChroma knob values for a solved lens.

    The two colours, width and falloff are the closest simple fringe. What a simple fringe
    can't do, such as red turning back while blue keeps going, goes into six "lens detail"
    numbers: an extra shift for red and blue, r + r^3 + r^5.
    scale = element pixels per plate pixel. softness = the node's (density, core, tail)."""
    v = np.asarray(v, float)
    red, blue = v[:3] * scale, v[3:6] * scale
    r = np.linspace(.1, 1, 19)
    D = np.stack([curve(red, r), curve(blue, r)])                 # what must be seen
    if np.abs(D).max() < 1e-6:
        raise ValueError("no aberration to match")
    # closest single pattern: same falloff for both, weighted towards the edges
    best = None
    for f in np.arange(.5, 5.01, .05):
        k = r ** f
        q = (D * r * k).sum(1) / (r * k * k).sum()
        e = (r * (D - q[:, None] * k) ** 2).sum()
        if best is None or e < best[0]:
            best = (e, f, q)
    f, q = best[1], np.array([best[2][0], 0., best[2][1]])
    q = q - (q.max() + q.min()) / 2
    half = np.abs(q).max()
    if half < 1e-3:                                               # nothing simple to show
        q, half = np.array([1., -1., 1.]) * 1e-3, 1e-3
    a, b = np.maximum(q, 0) / half, np.maximum(-q, 0) / half
    soft = (min(max(softness[0], .05), 1.), softness[1], softness[2])
    t, wt = profile(a, b, *soft)
    c = -(t[:, None] * wt).sum(0)
    i, j = q.argmax(), q.argmin()
    guess = (q[i] - q[j]) / (c[i] - c[j])
    # measure our own fringe at several widths, then pick the width that reads right
    size = np.array([.25, .5, .75, 1., 1.25]) * abs(guess)
    seen = np.array([[0., 0.]] + [_seen(t, wt, z) for z in size])
    size = np.r_[0., size]
    look = lambda width: np.stack([np.interp(width * r ** f, size, seen[:, n]) for n in (0, 1)])
    tries = np.linspace(.3, 1.25, 96) * abs(guess)
    width = tries[np.argmin([(r * (look(z) - D) ** 2).sum() for z in tries])]
    X = np.stack([r, r ** 3, r ** 5], 1) * np.sqrt(r)[:, None]
    extra = np.linalg.lstsq(np.r_[X, np.eye(3) * [0, .02, .05]],
                            np.r_[((D - look(width)) * np.sqrt(r)).T, np.zeros((3, 2))], rcond=None)[0].T
    out = dict(amount=float(width), color_a=[float(z) for z in a], color_b=[float(z) for z in b],
               falloff=float(f), centre_x=float(v[6]), centre_y=float(-v[7]), directional=0., rotation=0.,
               reach_a=1., reach_b=1., glass=0., axis_bias=0., clean_centre=0., squeeze=float(squeeze),
               lens_detail=1., detail_width=float(width))
    for n, row in zip("rb", extra):
        for m, z in zip((1, 3, 5), row):
            out["%s%d" % (n, m)] = float(z)
    return out


def trust(r):
    """(ok, sentence) a compositor can act on."""
    at = np.linspace(.2, 1, 9)
    big = max(np.abs(curve(r["v"][:3], at)).max(), np.abs(curve(r["v"][3:6], at)).max())
    if big < max(.1, 3 * r["error"]):
        return False, "No measurable aberration."
    if r["coverage"] < .3:
        return False, "WEAK: usable edges in too little of the frame."
    if r["error"] > .15 * big:
        return False, "WEAK: different parts of the plate disagree."
    if r["left"][0] > max(.3, .1 * big):
        return False, "WEAK: up to %.1f px of fringing is left after undoing it." % r["left"][0]
    return True, "Good solve."
