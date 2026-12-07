"""
Minimal 2D LiDAR scan clustering (preliminary).

Consecutive-point breakpoint segmentation: a new cluster starts whenever the
distance between consecutive returns exceeds ``break_dist``. Adequate for
isolated traffic cones on open asphalt. LiDAR model / 3D handling PENDING.
"""
from __future__ import annotations

import numpy as np

from .types import LidarCluster


def cluster_scan(ranges, angles, t: float = 0.0, max_range: float = 20.0,
                 min_range: float = 0.2, break_dist: float = 0.25,
                 min_points: int = 2) -> list[LidarCluster]:
    r = np.asarray(ranges, float)
    a = np.asarray(angles, float)
    ok = np.isfinite(r) & (r > min_range) & (r < max_range)
    r, a = r[ok], a[ok]
    if r.size == 0:
        return []
    order = np.argsort(a)
    pts = np.column_stack([r[order] * np.cos(a[order]), r[order] * np.sin(a[order])])
    gaps = np.linalg.norm(np.diff(pts, axis=0), axis=1) > break_dist
    starts = np.concatenate([[0], np.nonzero(gaps)[0] + 1])
    ends = np.concatenate([starts[1:], [len(pts)]])
    # centroids of every segment at once (the per-segment .mean() loop dominated the time
    # with ~500 segments per VLP-16 turn on the Orin Nano)
    n = ends - starts
    cent = np.add.reduceat(pts, starts, axis=0) / n[:, None]
    out = []
    for s0, e0, c, k in zip(starts, ends, cent, n):
        if k < min_points:
            continue
        seg = pts[s0:e0]
        ext = float(np.max(np.linalg.norm(seg[:, None, :] - seg[None, :, :], axis=2))) if k > 1 else 0.0
        out.append(LidarCluster(x=float(c[0]), y=float(c[1]), extent=ext, n_points=int(k), t=t))
    return out
