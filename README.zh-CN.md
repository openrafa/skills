# openrafa/skills

[English](README.md) · [中文](README.zh-CN.md)

面向工程实践的独立 [Agent Skills](https://skills.sh/) 套件，遵循 `npx skills add` 发现标准，可直接用于 OMP、Codex、Cursor、OpenCode 等兼容运行时。

仓库根目录不放 `SKILL.md`；每个技能统一平铺在 `skills/<name>/SKILL.md`，且目录名与 YAML frontmatter `name` 严格一致。

## 安装

```bash
# 安装全部 4 个技能
npx skills add openrafa/skills

# 按需选装
npx skills add openrafa/skills --skill web-publish
npx skills add openrafa/skills --skill map-image --skill map-view

# 全局非交互安装
npx skills add openrafa/skills@web-publish -g -y

# 直接从 Git URL 安装
npx skills add https://github.com/openrafa/skills.git --skill map-image --skill map-view
```

仅查看可发现技能列表（不安装）：

```bash
npx skills add openrafa/skills --list
```

## 技能清单

| 技能 | 职责 | 运行时与依赖 |
| --- | --- | --- |
| [`web-publish`](skills/web-publish/SKILL.md) | 发布已准备的 HTML 或静态目录，带幂等状态目录、中断恢复保护与哈希校验；优先 Cloudflare Pages，单文件 HTML 可自动回退匿名 EdgeOne。 | Python 3.9+ 标准库；Cloudflare Pages 可选依赖 `npx`（固定 `wrangler@4.162.0`） |
| [`map-image`](skills/map-image/SKILL.md) | 将已核实的 GCJ-02 点位渲染为高德静态地图 PNG（Web Mercator 视野拟合、几何聚类、全局编号）与不含 Key 的 SHA-256 清单。 | Python 3.9+ 标准库 + `AMAP_KEY`（或 `--mcp-config`） |
| [`map-view`](skills/map-view/SKILL.md) | 独立交互地图组件：高德多点、内联 Leaflet、按日静态图三视图；防 XSS，断网时保留高德外链入口。 | 原生 JS/CSS（内联 Leaflet 1.9.4 与 coordtransform 2.1.2） |
| [`travel-page`](skills/travel-page/SKILL.md) | 将已核实行程内容、`map-view` 与可选静态 PNG 组装为响应式、可打印的本地 HTML 与可访问地点图卡。 | 原生 JS/CSS；组合 `map-view` |

## 组合关系

```text
已核实 Markdown 与点位（GCJ-02 / WGS84）
        │
        ├──▶ map-image   ──▶ 本地静态 PNG + manifest.json
        │                           │
        ├──▶ map-view    ◀──────────┘   （高德 / Leaflet / 静态图三视图）
        │         │
        └──▶ travel-page ──▶ 本地 HTML 预览 + 地点图卡
                                    │
                                    ▼ （仅在明确发布授权下）
                               web-publish ──▶ Cloudflare Pages / EdgeOne + 回执
```

每个技能边界清晰、均可独立使用：`map-image` 不拼网页，`map-view` 不生图，`travel-page` 不部署，`web-publish` 不改内容或版式。

## 配置说明

- **`web-publish`**：按「环境变量 > `<workspace>/.local/cloudflare.env` > `$XDG_CONFIG_HOME/web-publish/cloudflare.env`（默认 `~/.config/web-publish/cloudflare.env`）」顺序读取 `CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID` 和可选 `CLOUDFLARE_PAGES_PROJECT`（默认 `web-publish-share`）。可用 `python3 scripts/publish.py --check --root <workspace>` 只读校验凭证。
- **`map-image`**：按 `AMAP_KEY`、`--mcp-config FILE`、`<cwd>/.omp/mcp.json`、`$PI_CODING_AGENT_DIR/mcp.json`、`~/.omp/agent/mcp.json` 顺序读取高德 Key。

## 校验与测试

```bash
bash scripts/validate.sh
```

## 许可与第三方声明

- 仓库原创代码与技能：MIT + NO CLAUDE License（[MITNC-1.0](LICENSE)，`LicenseRef-MITNC-1.0`）— Copyright (c) 2026 [Cyame](https://github.com/Cyame)。
- `skills/map-view/assets/` 内联的第三方资源：
  - [Leaflet 1.9.4](https://leafletjs.com/) — BSD 2-Clause（[`leaflet.LICENSE`](skills/map-view/assets/leaflet.LICENSE)）
  - [coordtransform 2.1.2](https://github.com/wandergis/coordtransform) — MIT（[`coordtransform.LICENSE`](skills/map-view/assets/coordtransform.LICENSE)）
