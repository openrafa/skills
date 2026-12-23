#!/usr/bin/env python3
"""Build AMap v3/staticmap URLs for birdseye overviews and regional close-ups.

Overview: bbox-fit with fat padding, no paths, one color per POI (stable
across the close-up cards). Close-up: same letters/colors, still no path.

Private URL helpers used by the local PNG renderer.
Key is read from AMAP_KEY or existing OMP/MCP configuration; never print these URLs.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
from bbox_fit import Coord, fit_view  # noqa: E402

PALETTE = [
    "0xC84B31",
    "0xE07B39",
    "0xB08336",
    "0x2E7D4F",
    "0x1F8A8A",
    "0x2F5DA8",
    "0x7B4FA8",
    "0xC0508A",
]
LABELS = "ABCDEFGH"
INK = "0x1B365D"
OV_SIZE = (750, 460)
CU_SIZE = (750, 280)


def load_key(config_path: Optional[str] = None) -> str:
    """Read an existing credential without printing it or modifying runtime state."""
    env = os.environ.get("AMAP_KEY")
    if env:
        return env
    if config_path:
        candidates = [Path(config_path)]
    else:
        candidates = [Path.cwd() / ".omp/mcp.json"]
        if os.environ.get("PI_CODING_AGENT_DIR"):
            candidates.append(Path(os.environ["PI_CODING_AGENT_DIR"]) / "mcp.json")
        candidates.append(Path.home() / ".omp/agent/mcp.json")
    for candidate in candidates:
        path = candidate.expanduser()
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        servers = data.get("mcpServers", {}) or data.get("mcp", {})
        for name, cfg in servers.items():
            if "amap" not in name.lower() or not isinstance(cfg, dict):
                continue
            query = urllib.parse.parse_qs(urllib.parse.urlparse(cfg.get("url") or "").query)
            if query.get("key"):
                return query["key"][0]
    raise RuntimeError("AMAP_KEY is unavailable; use the environment or an existing MCP JSON config")


def color_for(i: int) -> str:
    return PALETTE[i % len(PALETTE)]


def label_for(i: int) -> str:
    return LABELS[i % len(LABELS)]


def markers_param(
    coords: Sequence[Coord],
    indices: Optional[Sequence[int]] = None,
    size: str = "large",
) -> str:
    """`indices` are the global A/B/C slots so close-ups keep overview colors."""
    parts: List[str] = []
    for k, (lng, lat) in enumerate(coords):
        i = indices[k] if indices is not None else k
        parts.append(f"{size},{color_for(i)},{label_for(i)}:{lng:.6f},{lat:.6f}")
    return "|".join(parts)


def paths_param(coords: Sequence[Coord], weight: int = 5, color: str = INK, alpha: float = 1.0) -> str:
    pts = ";".join(f"{lng:.6f},{lat:.6f}" for lng, lat in coords)
    return f"{weight},{color},{alpha},,:{pts}"


def staticmap_url(
    key: str,
    coords: Sequence[Coord],
    *,
    indices: Optional[Sequence[int]] = None,
    width: int = OV_SIZE[0],
    height: int = OV_SIZE[1],
    pad_x: int = 90,
    pad_y: int = 80,
    extra_levels: int = 0,
    min_margin_px: int = 70,
    comfort_margin_px: int = 180,
    scale: int = 2,
    with_path: bool = False,
    zoom: Optional[int] = None,
    location: Optional[Coord] = None,
) -> Tuple[str, float, float, int]:
    clng, clat, z = fit_view(
        coords,
        width=width,
        height=height,
        pad_x=pad_x,
        pad_y=pad_y,
        extra_levels=extra_levels,
        min_margin_px=min_margin_px,
        comfort_margin_px=comfort_margin_px,
    )
    if location:
        clng, clat = location
    if zoom is not None:
        z = zoom
    params = {
        "location": f"{clng:.5f},{clat:.5f}",
        "markers": markers_param(coords, indices=indices),
        "zoom": str(z),
        "size": f"{width}*{height}",
        "scale": str(scale),
        "key": key,
    }
    if with_path and len(coords) >= 2:
        params["paths"] = paths_param(coords)
    url = "https://restapi.amap.com/v3/staticmap?" + urllib.parse.urlencode(params, safe=":,;|*")
    return url, clng, clat, z


def overview_url(key: str, coords: Sequence[Coord]) -> Tuple[str, float, float, int]:
    return staticmap_url(
        key, coords,
        width=OV_SIZE[0], height=OV_SIZE[1],
        pad_x=90, pad_y=80, extra_levels=0, min_margin_px=70, comfort_margin_px=180,
        with_path=False,
    )


def closeup_url(key: str, coords: Sequence[Coord], indices: Sequence[int]) -> Tuple[str, float, float, int]:
    """Regional card. Singleton: zoom 15 (venue scale). Multi: tight fit, no extra zoom-out.

    zoom 13 on a sparse suburb / new CBD (辽河碑林、浑南辽博) returns a pale
    empty-looking raster — the pin is there but the place is not. Venue-scale
    15 makes the park/museum itself the picture. Dense old-town singletons
    (北陵、山博) still read at 15.
    """
    if len(coords) == 1:
        return staticmap_url(
            key, coords, indices=indices,
            width=CU_SIZE[0], height=CU_SIZE[1],
            extra_levels=0, min_margin_px=50, comfort_margin_px=0,
            zoom=15, location=coords[0], with_path=False,
        )
    return staticmap_url(
        key, coords, indices=indices,
        width=CU_SIZE[0], height=CU_SIZE[1],
        pad_x=80, pad_y=48, extra_levels=0, min_margin_px=48, comfort_margin_px=80,
        with_path=False,
    )


def legend_html(names: Iterable[str]) -> str:
    bits = []
    for i, name in enumerate(names):
        bits.append(
            f'<span class="legend-swatch"><i style="background:#{color_for(i)[2:]}"></i>'
            f"{label_for(i)} {name}</span>"
        )
    return "".join(bits)
