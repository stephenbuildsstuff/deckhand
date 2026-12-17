# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Openseason's mark: a buck, head on. One description, as curves, for every size: the app draws it with pygame
and `openseason --write-icon mark.svg` writes the same shapes as an SVG. Coordinates are in a unit square; the
right half is described and the left is its mirror."""

import math

AMBER, DARK, RIM = (255, 182, 66), (6, 10, 20), (150, 98, 32)


def _bez(p0, c1, c2, p1, n=28):
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
        out.append((a * p0[0] + b * c1[0] + c * c2[0] + d * p1[0], a * p0[1] + b * c1[1] + c * c2[1] + d * p1[1]))
    return out


def _chain(*segs):
    """Cubic segments joined end to start: each is (p0, c1, c2, p1)."""
    pts = []
    for s in segs:
        b = _bez(*s)
        pts += b if not pts else b[1:]
    return pts


def _taper(line, w0, w1, ease=1.0):
    """A stroke along `line`, w0 wide at its start and w1 at its tip, closed round the tip: a filled outline."""
    n = len(line) - 1
    left, right = [], []
    for i, (x, y) in enumerate(line):
        ax, ay = line[max(0, i - 1)]
        bx, by = line[min(n, i + 1)]
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        t = (i / n) ** ease
        w = (w0 + (w1 - w0) * t) / 2
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    tx, ty = line[-1][0] - line[-2][0], line[-1][1] - line[-2][1]
    tl = math.hypot(tx, ty) or 1.0
    tip = (line[-1][0] + tx / tl * w1 * 0.9, line[-1][1] + ty / tl * w1 * 0.9)
    return left + [tip] + right[::-1]


def _half():
    """The right half: (amber shapes, dark shapes), x measured from the middle."""
    amber, dark = [], []
    # the main beam: up from the crown, out, round in a C, in again at the top
    beam = _chain(((0.052, 0.415), (0.066, 0.322), (0.268, 0.412), (0.356, 0.282)),
                  ((0.356, 0.282), (0.398, 0.212), (0.374, 0.112), (0.294, 0.056)))
    amber.append(_taper(beam, 0.050, 0.007, 0.8))
    # the tines rise from the beam, each a little shorter and finer than the one before
    for at, c1, c2, tip, w in ((7, (0.030, -0.070), (0.010, -0.150), (-0.014, -0.218), 0.032),
                               (17, (0.034, -0.085), (0.010, -0.195), (-0.006, -0.290), 0.034),
                               (25, (0.010, -0.058), (0.002, -0.122), (-0.022, -0.184), 0.027)):
        bx, by = beam[at]
        amber.append(_taper(_bez((bx, by + 0.003), (bx + c1[0], by + c1[1]), (bx + c2[0], by + c2[1]),
                                 (bx + tip[0], by + tip[1])), w, 0.005, 0.9))
    # the ear: a leaf, out and a little down, clear of the antler
    ear = _chain(((0.096, 0.500), (0.150, 0.452), (0.236, 0.440), (0.306, 0.468)),
                 ((0.306, 0.468), (0.276, 0.540), (0.198, 0.586), (0.112, 0.584)))
    amber.append(ear)
    dark.append(_chain(((0.166, 0.512), (0.200, 0.490), (0.236, 0.480), (0.266, 0.482)),
                       ((0.266, 0.482), (0.244, 0.518), (0.208, 0.542), (0.168, 0.546)),
                       ((0.168, 0.546), (0.160, 0.535), (0.160, 0.523), (0.166, 0.512))))
    # the head: a full brow, cheeks drawn in to a long muzzle
    head = _chain(((0.000, 0.398), (0.052, 0.398), (0.100, 0.424), (0.118, 0.486)),
                  ((0.118, 0.486), (0.146, 0.570), (0.118, 0.644), (0.092, 0.720)),
                  ((0.092, 0.720), (0.078, 0.770), (0.082, 0.840), (0.062, 0.884)),
                  ((0.062, 0.884), (0.048, 0.912), (0.020, 0.920), (0.000, 0.920)))
    amber.append(head)
    # the eye, slanted, and the nose
    dark.append(_chain(((0.046, 0.596), (0.066, 0.566), (0.100, 0.558), (0.118, 0.566)),
                       ((0.118, 0.566), (0.112, 0.602), (0.086, 0.622), (0.054, 0.622)),
                       ((0.054, 0.622), (0.048, 0.614), (0.045, 0.605), (0.046, 0.596))))
    dark.append(_chain(((0.000, 0.826), (0.022, 0.826), (0.046, 0.828), (0.052, 0.842)),
                       ((0.052, 0.842), (0.050, 0.872), (0.022, 0.890), (0.000, 0.890))))
    return amber, dark


def shapes():
    """[(colour, [(x, y), ...]), ...] in a unit square, back to front: both halves of the buck."""
    amber, dark = _half()
    out = []
    for col, polys in ((AMBER, amber), (DARK, dark)):
        for p in polys:
            for side in (1, -1):
                out.append((col, [(0.5 + side * x, y) for x, y in p]))
    return out


def svg(size=512):
    """The mark as an SVG: the dark tile with its rim, and the buck on it."""
    r = size * 0.2
    rim = size / 32.0
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d">' % (size, size, size, size),
             '<title>Openseason</title>',
             '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="#%02x%02x%02x" stroke="#%02x%02x%02x" '
             'stroke-width="%.1f"/>' % ((rim / 2, rim / 2, size - rim, size - rim, r - rim / 2) + DARK + RIM + (rim,))]
    for col, pts in shapes():
        d = "M" + " L".join("%.1f %.1f" % (x * size, y * size) for x, y in pts) + " Z"
        parts.append('<path fill="#%02x%02x%02x" d="%s"/>' % (col + (d,)))
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
