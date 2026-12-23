#!/usr/bin/env python3
"""Render verified coordinates into local PNGs. No HTML, uploads, or credential URLs in output."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from cluster import cluster_indices
from staticmap import color_for, load_key, staticmap_url

SOURCE = "https://lbs.amap.com/api/webservice/guide/api/staticmaps"


def plan_maps(data, *, regions=False):
    if not isinstance(data, dict) or data.get("coordinateSystem") != "gcj02":
        raise ValueError("Input needs an explicit gcj02 coordinateSystem")
    points = data.get("pois")
    if not isinstance(points, list) or not points:
        raise ValueError("Input needs nonempty verified pois")
    for point in points:
        if not isinstance(point, dict) or not isinstance(point.get("name"), str) or not point["name"].strip():
            raise ValueError("Every point needs a name")
        if point.get("coordinateSystem", "gcj02") != "gcj02":
            raise ValueError("Do not mix coordinate systems or convert the original data implicitly")
        for key, bound in (("lng", 180), ("lat", 90)):
            value = point.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not -bound <= value <= bound:
                raise ValueError("Point coordinates must be finite and in range")
    days = data.get("days")
    if days is not None:
        if regions or not isinstance(days, list) or not days:
            raise ValueError("Use explicit nonempty days or regions, not both")
        plans = []
        for day in days:
            if not isinstance(day, dict) or not isinstance(day.get("title"), str) or not day["title"].strip():
                raise ValueError("Every day needs an explicit title")
            plans.append({"title": day["title"], "description": day.get("description", ""), "pointIndexes": day.get("pointIndexes"), "kind": "day"})
    else:
        plans = [{"title": str(data.get("name") or "地点分布"), "description": "", "pointIndexes": list(range(len(points))), "kind": "overview"}]
        if regions:
            groups = cluster_indices([(p["lng"], p["lat"]) for p in points])
            plans.extend({"title": "分区 " + str(i + 1), "description": "", "pointIndexes": group, "kind": "region"} for i, group in enumerate(groups))
    for plan in plans:
        indexes = plan["pointIndexes"]
        if not isinstance(indexes, list) or not indexes or len(indexes) > 10:
            raise ValueError("Each static map needs 1–10 explicit points; split the input rather than truncate it")
        if any(type(i) is not int or not 0 <= i < len(points) for i in indexes) or len(set(indexes)) != len(indexes):
            raise ValueError("Map indexes must be unique indexes into the original pois array")
        if not isinstance(plan["description"], str):
            raise ValueError("Map descriptions must be supplied text")
    return points, plans


def request_url(key, points, plan):
    """Private request URL. Text labels preserve global numeric IDs beyond 9."""
    indexes = plan["pointIndexes"]
    coords = [(points[i]["lng"], points[i]["lat"]) for i in indexes]
    args = {"indices": indexes}
    if len(coords) == 1:
        args.update(zoom=15, location=coords[0], comfort_margin_px=0)
    url, _, _, _ = staticmap_url(key, coords, **args)
    parts = urlsplit(url)
    params = {k: v[0] for k, v in parse_qs(parts.query).items()}
    params.pop("markers", None)
    params["labels"] = "|".join(
        f"{i+1},0,1,18,0xFFFFFF,{color_for(i)}:{points[i]['lng']:.6f},{points[i]['lat']:.6f}"
        for i in indexes
    )
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params, safe=":,;|*"), ""))


def fetch_png(url, opener=urlopen):
    try:
        with opener(Request(url, headers={"User-Agent": "local-static-map/2"}), timeout=30) as response:
            raw = response.read(15_000_001)
    except HTTPError as error:
        raise RuntimeError("Static-map service returned HTTP " + str(error.code)) from None
    except (URLError, OSError, TimeoutError):
        raise RuntimeError("Static-map request failed; request URL and credentials are omitted") from None
    if len(raw) > 15_000_000 or len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise RuntimeError("Static-map service did not return a PNG; sensitive response body is omitted")
    width, height = struct.unpack(">II", raw[16:24])
    if not width or not height:
        raise RuntimeError("Static-map PNG has invalid dimensions")
    return raw, width, height


def render_maps(data, output_dir, *, regions=False, key=None, opener=urlopen, sleeper=time.sleep):
    points, plans = plan_maps(data, regions=regions)
    output_dir = Path(output_dir)
    destinations = [output_dir / f"map-{i+1:02d}.png" for i in range(len(plans))]
    manifest = output_dir / "manifest.json"
    if any(p.exists() for p in destinations + [manifest]):
        raise FileExistsError("Output already exists; choose a new directory to preserve the previous maps")
    key = key or load_key()
    output_dir.mkdir(parents=True, exist_ok=True)
    result = {"format_version": 2, "coordinateSystem": "gcj02", "source": SOURCE, "generated_at": datetime.now(timezone.utc).isoformat(), "maps": []}
    for index, (plan, destination) in enumerate(zip(plans, destinations)):
        if index:
            sleeper(0.5)
        raw, width, height = fetch_png(request_url(key, points, plan), opener=opener)
        with destination.open("xb") as stream:
            stream.write(raw)
        result["maps"].append(dict(plan, path=str(destination.resolve()), image=destination.name, sha256=hashlib.sha256(raw).hexdigest(), width=width, height=height, numbers=[i+1 for i in plan["pointIndexes"]]))
    with manifest.open("x") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="Verified points JSON, or - for stdin")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--regions", action="store_true", help="Explicitly add geometric close-ups, not daily itineraries")
    parser.add_argument("--mcp-config", help="Existing MCP JSON to read; never modified")
    args = parser.parse_args()
    try:
        data = json.loads(sys.stdin.read() if args.input == "-" else Path(args.input).read_text())
        # Validate before reading credentials or making any requests.
        plan_maps(data, regions=args.regions)
        key = load_key(args.mcp_config)
        result = render_maps(data, args.output_dir, regions=args.regions, key=key)
    except (ValueError, OSError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
