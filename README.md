# openrafa/skills

[English](README.md) · [中文](README.zh-CN.md)

Standalone, engineering-grade [Agent Skills](https://skills.sh/) packaged for the `npx skills add` CLI and compatible runtimes (OMP, Codex, Cursor, OpenCode, and more).

No root `SKILL.md` is shipped; every skill lives cleanly under `skills/<name>/SKILL.md` with exact frontmatter `name` matching for reliable discovery.

## Install

```bash
# Install all 4 skills
npx skills add openrafa/skills

# Pick specific skills
npx skills add openrafa/skills --skill web-publish
npx skills add openrafa/skills --skill map-image --skill map-view

# Install globally and non-interactively
npx skills add openrafa/skills@web-publish -g -y

# Install directly from the Git URL
npx skills add https://github.com/openrafa/skills.git --skill map-image --skill map-view
```

List discovered skills without installing:

```bash
npx skills add openrafa/skills --list
```

## Skill catalog

| Skill | Purpose | Runtime / Dependencies |
| --- | --- | --- |
| [`web-publish`](skills/web-publish/SKILL.md) | Publish prepared HTML or static directories with idempotent state, SHA-256 verification, and resume guards. Prefers Cloudflare Pages; falls back to anonymous EdgeOne for single-file HTML. | Python 3.9+ stdlib; optional `npx` (uses `wrangler@4.162.0`) for Cloudflare Pages |
| [`map-image`](skills/map-image/SKILL.md) | Render verified GCJ-02 POIs into local AMap static-map PNGs with Web Mercator framing, clustering, global numbering, and SHA-256 manifests. | Python 3.9+ stdlib + `AMAP_KEY` (or MCP JSON via `--mcp-config`) |
| [`map-view`](skills/map-view/SKILL.md) | Standalone interactive map component with three tabs: AMap multi-point, Leaflet (inlined), and daily static maps. XSS-safe with offline link fallback. | Vanilla JS/CSS (Leaflet 1.9.4 + coordtransform 2.1.2 bundled inline) |
| [`travel-page`](skills/travel-page/SKILL.md) | Assemble verified itinerary content, `map-view`, and optional static PNGs into responsive, printable local HTML with accessible point cards. | Vanilla JS/CSS; composes with `map-view` |

## Composition

```text
verified Markdown & POIs (GCJ-02 / WGS84)
        │
        ├──▶ map-image   ──▶ local static PNGs + manifest.json
        │                           │
        ├──▶ map-view    ◀──────────┘   (AMap / Leaflet / static tabs)
        │         │
        └──▶ travel-page ──▶ local HTML preview + spot cards
                                    │
                                    ▼ (only with explicit publish approval)
                               web-publish ──▶ Cloudflare Pages / EdgeOne + receipt
```

Each skill is independently usable and keeps clear boundaries: `map-image` does not build HTML, `map-view` does not generate PNGs, `travel-page` does not deploy, and `web-publish` does not rewrite content or layout.

## Configuration notes

- **`web-publish`**: Reads `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, and optional `CLOUDFLARE_PAGES_PROJECT` (default `web-publish-share`) from env vars > `<workspace>/.local/cloudflare.env` > `$XDG_CONFIG_HOME/web-publish/cloudflare.env` (`~/.config/web-publish/cloudflare.env`). Run `python3 scripts/publish.py --check --root <workspace>` to verify credentials without deploying.
- **`map-image`**: Reads `AMAP_KEY` from env vars, `--mcp-config FILE`, `<cwd>/.omp/mcp.json`, `$PI_CODING_AGENT_DIR/mcp.json`, or `~/.omp/agent/mcp.json`.

## Validation

Run repository checks and offline unit tests:

```bash
bash scripts/validate.sh
```

## License & third-party notices

- Repository original code & skills: MIT + NO CLAUDE License ([MITNC-1.0](LICENSE), `LicenseRef-MITNC-1.0`) — Copyright (c) 2026 [Cyame](https://github.com/Cyame).
- Bundled third-party assets inside `skills/map-view/assets/`:
  - [Leaflet 1.9.4](https://leafletjs.com/) — BSD 2-Clause ([`leaflet.LICENSE`](skills/map-view/assets/leaflet.LICENSE))
  - [coordtransform 2.1.2](https://github.com/wandergis/coordtransform) — MIT ([`coordtransform.LICENSE`](skills/map-view/assets/coordtransform.LICENSE))
