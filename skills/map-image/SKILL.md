---
name: map-image
description: 从已核实的 GCJ-02 点位生成本地高德静态地图 PNG 和资源清单。用于静态地图、打印图、明确的按日地图或分区图；不写攻略、不拼网页、不上传图片或发布页面。交互组件交给 map-view。
license: LicenseRef-MITNC-1.0
metadata:
  author: openrafa
  version: "1.0.0"
---

# Map Image

只负责“点位 → 本地静态图片”。输出 PNG、点位编号、来源、生成时间和 SHA-256；不给页面定版式，不把距离聚类当行程安排。页面展示由 `travel-page` 组装，交互地图由 `map-view` 展示，已授权公开资源由 `web-publish` 上传。

## 输入与调用

先定位包含本 `SKILL.md` 的技能目录 `SKILL_DIR`，再使用 `SKILL_DIR/scripts/build_maps.py`（复用已有 `bbox_fit`／`cluster`／`staticmap` 几何，不另写投影或凭感觉填 zoom）：

```sh
python3 SKILL_DIR/scripts/build_maps.py \
  /path/to/verified-points.json --output-dir /path/to/local-maps
```

输入示例：`{"name":"示例城","coordinateSystem":"gcj02","pois":[{"name":"示例馆","lng":117.1,"lat":36.6}]}`。本技能不查询地点；名称、坐标和坐标系由调用者核实。WGS84 数据先由有来源的转换能力准备独立显示副本，不悄悄回写原坐标。

- 默认生成全点概览。显式传 `--regions` 才增加几何分区特写；分区不表示某天或必去路线。
- 有 `days:[{title,description,pointIndexes}]` 时只按显式日程生成地图；索引指向完整 `pois` 数组，单点日保留一个点。不要先按距离聚类再命名为“每日”。
- 标签使用全局下标 + 1；大于 9 的编号使用高德文本 labels，不把 10 写成不受支持的双字符 marker。每张静态图最多 10 个点，超限明确报错，不能截断；需要分图时由调用者给出有意义的分组。
- 输出目录不得覆盖已有文件。JSON 清单只含本地路径、哈希和公开 API 文档来源，不输出带 Key 的请求 URL，也不输出 HTML、照片卡片或网页骨架。

Key 优先取 `AMAP_KEY`，也可通过 `--mcp-config FILE` 指定已有 MCP JSON；若运行于 OMP/Pi，可读取当前 `<cwd>/.omp/mcp.json`、`$PI_CODING_AGENT_DIR/mcp.json` 或 `~/.omp/agent/mcp.json` 中的同名服务器配置。不会修改凭据或 MCP；错误只报告状态，不打印 Key、完整请求或原始敏感响应。

## 图片与几何

概览继续按 Web Mercator 包络和画布求视野；特写复用同一组全局编号和颜色。单点视野、边距与 scale 的处理见脚本，不把算法参数写进页面文案。默认不画直线交通路线；路线需要另有明确的顺序和交通证据。

请求结果必须确为 PNG，读取其尺寸并核对哈希；服务返回 JSON 错误不能按图片保存。请求做间隔控制，不把某个历史 Key 的配额当所有账号限制。

[高德官方静态图文档](https://lbs.amap.com/api/webservice/guide/api/staticmaps)是参数来源。markers 仅支持单字符；labels 可显示较长编号。

## 交给调用者的结果

本地预览使用本地图片与清单，无须先上传。需要在 `map-view` 中展示时，由 `travel-page` 把本地路径转为相对资源引用并显式启用 `local` 预览模式；公开发布授权到位后才由 `web-publish` 上传，调用者用返回映射准备最终公开 HTML。静态图生成不等同于地图浏览器验收或真实路线核验。
