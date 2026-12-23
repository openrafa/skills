#!/usr/bin/env python3
"""Split a city's POIs into close-up regions.

Complete-linkage agglomerative clustering on haversine km, then cap the
number of regions. A pair merges only when *every* cross pair is within
t_near (so a 7 km fly-out never joins a 2 km old-town blob). Leftover
singletons that are near each other get merged up to max_k, but never
across t_far (云冈 17 km, 海博 50 km stay their own cards).

Defaults tuned on a six-city northern-China POI set (not a trip template):
    t_near=6.5  山博 (~7 km) splits from 济南老城; 市博 joins 大同古城
    t_far=18    force-merge cap will not swallow 云冈 / 辽博 / 海博
    max_k=3     right-hand column stays readable
"""
from __future__ import annotations

import math
from itertools import combinations
from typing import List, Sequence, Tuple

Coord = Tuple[float, float]
R_KM = 6371.0088


def haversine_km(a: Coord, b: Coord) -> float:
    lng1, lat1 = a
    lng2, lat2 = b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lng2 - lng1)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * R_KM * math.asin(min(1.0, math.sqrt(h)))


def _centroid(coords: Sequence[Coord], idxs: Sequence[int]) -> Coord:
    return (
        sum(coords[i][0] for i in idxs) / len(idxs),
        sum(coords[i][1] for i in idxs) / len(idxs),
    )


def cluster_indices(
    coords: Sequence[Coord],
    t_near: float = 6.5,
    t_far: float = 18.0,
    max_k: int = 3,
) -> List[List[int]]:
    """Return clusters as lists of indices into `coords`.

    Order: largest cluster first, then west-to-east. Empty input → [].
    """
    n = len(coords)
    if n == 0:
        return []
    cl: List[set] = [{i} for i in range(n)]

    def complete(a, b) -> float:
        return max(haversine_km(coords[i], coords[j]) for i in a for j in b)

    def cent_dist(a, b) -> float:
        return haversine_km(_centroid(coords, list(a)), _centroid(coords, list(b)))

    while len(cl) > 1:
        best = None
        for i, j in combinations(range(len(cl)), 2):
            d = complete(cl[i], cl[j])
            if best is None or d < best[0]:
                best = (d, i, j)
        if best is None or best[0] > t_near:
            break
        _, i, j = best
        cl[i] = cl[i] | cl[j]
        del cl[j]

    while len(cl) > max_k:
        nearest = None
        for i, j in combinations(range(len(cl)), 2):
            d = cent_dist(cl[i], cl[j])
            if nearest is None or d < nearest[0]:
                nearest = (d, i, j)
        if nearest is None or nearest[0] > t_far:
            break
        _, i, j = nearest
        cl[i] = cl[i] | cl[j]
        del cl[j]

    def sort_key(s):
        c = _centroid(coords, list(s))
        return (-len(s), c[0], -c[1])

    return [sorted(s) for s in sorted(cl, key=sort_key)]


def cluster_diameter_km(coords: Sequence[Coord], idxs: Sequence[int]) -> float:
    if len(idxs) < 2:
        return 0.0
    return max(haversine_km(coords[i], coords[j]) for i, j in combinations(idxs, 2))


def cluster_gap_km(coords: Sequence[Coord], a: Sequence[int], b: Sequence[int]) -> float:
    """Centroid-to-centroid km between two clusters (captions like 离核心大约 N 公里)."""
    return haversine_km(_centroid(coords, a), _centroid(coords, b))


def cardinal_cn(origin: Coord, target: Coord) -> str:
    """Rough city-scale bearing in Chinese (往北 / 往东南)."""
    dlng = target[0] - origin[0]
    dlat = target[1] - origin[1]
    adx, ady = abs(dlng), abs(dlat)
    ns = "北" if dlat > 0 else "南"
    ew = "东" if dlng > 0 else "西"
    if ady >= adx * 1.15:
        return f"往{ns}"
    if adx >= ady * 1.15:
        return f"往{ew}"
    return f"往{ns}{ew}"


def caption_note(coords: Sequence[Coord], clusters: Sequence[Sequence[int]], cluster_i: int) -> str:
    """Reader subtitle for close-up card `cluster_i`. Empty string is fine.

    Multi-point + diameter ≤ 3.2 km → 走路就能串完.
    Singleton off the main cluster → 往北大约 7 公里.
    Known district names (浑南、滨海) are editorial — replace this hint when you have one.
    """
    this = list(clusters[cluster_i])
    main = list(clusters[0])
    if len(this) >= 2:
        d = cluster_diameter_km(coords, this)
        if d <= 3.2:
            return "走路就能串完"
        return f"大约 {max(1, round(d))} 公里范围"
    if this == main:
        return ""
    gap = cluster_gap_km(coords, main, this)
    card = cardinal_cn(_centroid(coords, main), _centroid(coords, this))
    return f"{card}大约 {max(1, round(gap))} 公里"


def default_title(names: Sequence[str], idxs: Sequence[int]) -> str:
    ns = [names[i] for i in idxs]
    if len(ns) == 1:
        return ns[0]
    if len(ns) == 2:
        return "、".join(ns)
    return ns[0] + "一带"
