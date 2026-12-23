#!/usr/bin/env python3
"""Fit a Web Mercator center + integer zoom so every GCJ-02 point sits inside
the raster with a readable margin. AMap `large` pins are ~30×44 CSS px and
anchor at the coordinate (the pin tip). A tight floor() fit parks letters
on the frame; a blind extra zoom-out collapses a 2 km old town into a blob.

Defaults for a birdseye overview
    Modest pad so pins are not clipped, then *at most one* extra zoom-out
    if the worst point still sits inside comfort_margin_px of the edge.
    Close-ups should pass smaller pads / comfort (see staticmap.closeup_url).

Coverage is computed on `size=W*H`. `scale=2` only doubles PNG resolution.
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence, Tuple

Coord = Tuple[float, float]
MAX_LAT = 85.05112878


def merc_x(lng: float) -> float:
    return (lng + 180.0) / 360.0


def merc_y(lat: float) -> float:
    lat = max(min(lat, MAX_LAT), -MAX_LAT)
    r = math.radians(lat)
    return (1.0 - math.log(math.tan(r) + 1.0 / math.cos(r)) / math.pi) / 2.0


def unmerc(cx: float, cy: float) -> Coord:
    lng = cx * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * cy))))
    return lng, lat


def point_margins(
    coords: Sequence[Coord],
    center_lng: float,
    center_lat: float,
    zoom: int,
    width: int = 750,
    height: int = 460,
) -> Iterable[Tuple[float, float, float, float]]:
    """Yield (nx, ny, margin_x_px, margin_y_px). nx/ny in image space [0, 1]."""
    cx, cy = merc_x(center_lng), merc_y(center_lat)
    world = 256.0 * (2 ** zoom)
    span_x, span_y = width / world, height / world
    for lng, lat in coords:
        x, y = merc_x(lng), merc_y(lat)
        nx = (x - (cx - span_x / 2.0)) / span_x
        ny = (y - (cy - span_y / 2.0)) / span_y
        mx = min(nx, 1.0 - nx) * width
        my = min(ny, 1.0 - ny) * height
        yield nx, ny, mx, my


def worst_margin_px(coords, clng, clat, z, width, height) -> float:
    return min(min(mx, my) for _, _, mx, my in point_margins(coords, clng, clat, z, width, height))


def fit_view(
    coords: Sequence[Coord],
    width: int = 750,
    height: int = 460,
    pad_x: int = 90,
    pad_y: int = 80,
    extra_levels: int = 0,
    min_margin_px: int = 70,
    comfort_margin_px: int = 180,
    zmin: int = 3,
    zmax: int = 17,
) -> Tuple[float, float, int]:
    """Return (center_lng, center_lat, zoom).

    Center is the mercator bbox midpoint, never the mean of a dense cluster.
    """
    if not coords:
        raise ValueError("fit_view: empty coords")
    xs = [merc_x(lng) for lng, lat in coords]
    ys = [merc_y(lat) for lng, lat in coords]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
    clng, clat = unmerc(cx, cy)
    dx = max(maxx - minx, 1e-12)
    dy = max(maxy - miny, 1e-12)
    uw = max(width - 2 * pad_x, 1)
    uh = max(height - 2 * pad_y, 1)
    z = int(math.floor(min(math.log2(uw / (dx * 256.0)), math.log2(uh / (dy * 256.0)))))
    z = max(zmin, min(zmax, z - extra_levels))
    while z > zmin and worst_margin_px(coords, clng, clat, z, width, height) < min_margin_px:
        z -= 1
    if (
        comfort_margin_px
        and z > zmin
        and worst_margin_px(coords, clng, clat, z, width, height) < comfort_margin_px
    ):
        z -= 1
    return clng, clat, z
