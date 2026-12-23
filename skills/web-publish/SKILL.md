---
name: web-publish
description: 发布已准备的 HTML、静态目录或图片资源并保存实际 URL 与回执；默认优先 Cloudflare Pages，未配置或明确失败时使用匿名 EdgeOne。用于发布、部署、托管或分享链接，不负责写攻略、布局或生成图片。
license: LicenseRef-MITNC-1.0
metadata:
  author: openrafa
  version: "1.0.0"
---

# Web Publish

接收已检查的公开内容及发布授权。默认 `auto`：Cloudflare Pages 优先，匿名 EdgeOne 备用；用户明确指定后端时按指定执行。仅做本地网页或预览不触发上传，同一任务的发布授权沿用。

## 调用入口

先定位包含本 `SKILL.md` 的技能目录 `SKILL_DIR`，再运行 `SKILL_DIR/scripts/publish.py`。脚本只处理上传、图片资源本地化、哈希校验和回执，不改文案或页面布局。

- **独立 HTML**：直接传 `--input /path/to/page.html`。若使用 Cloudflare Pages，脚本会抓取页面中引用的无凭据 HTTPS `<img>` 图片以及可选的 `travelMapDays` 日图（如由 `map-view` / `travel-page` 生成的页面）并同站打包。
- **完整静态目录**：传 `--input /path/to/site-dir`（目录内须含 `index.html`）。需要自动回退至匿名 EdgeOne 时，另提供 `--fallback-html`：业务样式和脚本已内联、图片使用现成无凭据 HTTPS 地址的 HTML。不能将目录、包内图片或 Base64 强塞入匿名分享接口。
- **单独图片等资源**：准备包含资源与入口的静态目录交给 Cloudflare，再按回执地址引用文件；或使用用户已有且授权的公开资源后端。匿名 EdgeOne 只收 HTML，不能上传 PNG。不要自动新建公开仓库。

```sh
python3 SKILL_DIR/scripts/publish.py --input /path/to/page.html \
  --state-dir /path/to/attempt --root /path/to/workspace --provider auto
```

## 默认后端与凭证

Cloudflare 按以下优先级读取 `CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID` 与可选的 `CLOUDFLARE_PAGES_PROJECT`（默认 `web-publish-share`）：

1. 当前进程环境变量
2. 工作区 `.local/cloudflare.env`
3. `$XDG_CONFIG_HOME/web-publish/cloudflare.env`（未设置 `XDG_CONFIG_HOME` 时为 `~/.config/web-publish/cloudflare.env`）

也可通过 `--config` 指定其他 env 文件。凭证不打印、不进入发布包和 Git。

Cloudflare 同站托管网页及图片，原稿 HTML 不覆盖，部署副本与压缩包分别留哈希。首次配置、所需权限、Wrangler 和恢复细节按需读 [后端调用](references/backends.md)。运行 `--check --root 工作区` 可只核验凭证及 Pages 访问，不创建项目或部署。

## 失败与恢复

每次发布使用一个独立 `state-dir`，重试复用同一路径。请求前保存输入哈希和尝试状态；真实返回结果先落盘，再更新正式回执。

Cloudflare 没配置、工具不可用、API 明确拒绝，或已有确定部署 URL 但 HTTP 内容核对失败时，`auto` 可转匿名 EdgeOne，保留失败原因和已返回 URL。凭证泄露、输入冲突等内容问题不通过换后端绕过。

POST 超时、进程中断等**结果未知**时，先按已保存的部署 ID／唯一标记查询 Cloudflare。查到成功部署就继续验证，不能再上传一遍；无法判定时保留恢复资料并报告，不能盲目切换后端。EdgeOne 没有可查询的部署 ID，未知且无 URL 时停止重发。

## 验证边界

发布前检查公开包无凭证、私有 Key URL、未经同意的个人住址和内部路径。后端检查 HTTP、版本和资源哈希；页面、地图组件负责图片解码、交互、手机和打印。HTTP 200、iframe 加载、底图及标记成功分别报告，不能互相代替。上传与实际网络验证结果一起保存；不承诺所有网络可达或链接永久有效。
