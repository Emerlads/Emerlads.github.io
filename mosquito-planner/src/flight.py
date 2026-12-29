"""Back-and-forth drone survey lines over a block."""
import math

import numpy as np
from shapely.geometry import LineString


def flight_plan(poly, gsd_cm=2.0, sidelap=0.75, sensor=(17.3, 13.0, 5280, 3956), focal=12.29):
    """Back-and-forth lines along the long side. Default camera: DJI Mavic 3 class, 4/3 sensor."""
    sw, _, px, _ = sensor
    alt = gsd_cm / 100 * focal * px / sw
    spacing = gsd_cm / 100 * px * (1 - sidelap)
    c = poly.centroid
    rect = poly.minimum_rotated_rectangle
    p = list(rect.exterior.coords)
    e = max(((p[i], p[i + 1]) for i in range(2)), key=lambda s: math.dist(*s))
    ang = math.atan2(e[1][1] - e[0][1], e[1][0] - e[0][0])
    u, v = np.array([math.cos(ang), math.sin(ang)]), np.array([-math.sin(ang), math.cos(ang)])
    q = np.array(poly.exterior.coords) - np.array([c.x, c.y])
    a0, a1, b0, b1 = (q @ u).min(), (q @ u).max(), (q @ v).min(), (q @ v).max()
    n = max(1, math.ceil((b1 - b0) / spacing))
    off = (b0 + b1) / 2 + (np.arange(n) - (n - 1) / 2) * spacing
    pts = []
    for i, b in enumerate(off):
        ends = [np.array([c.x, c.y]) + u * a + v * b for a in ((a0, a1) if i % 2 == 0 else (a1, a0))]
        pts += [tuple(x) for x in ends]
    line = LineString(pts)
    return line, {"altitude_m": round(alt, 1), "line_spacing_m": round(spacing, 1), "lines": n,
                  "path_km": round(line.length / 1000, 2), "minutes_at_8ms": round(line.length / 8 / 60, 1)}
