# 托管后端

## Cloudflare Pages（默认优先）

使用自定义 API Token：`Account → Cloudflare Pages → Edit`；账号级新权限界面对应 `Pages Write`。资源范围选实际发布账号。网页、照片和静态图使用 Pages，同站资源不需要 Images、R2、DNS 或 Workers 编辑权限。

本机配置例子（不要把真实值写入 Skill 或仓库）：

```dotenv
CLOUDFLARE_API_TOKEN='在本机填写'
CLOUDFLARE_ACCOUNT_ID='账号 ID'
CLOUDFLARE_PAGES_PROJECT='web-publish-share'
```

保存于工作区 `.local/cloudflare.env` 或 `$XDG_CONFIG_HOME/web-publish/cloudflare.env`（默认 `~/.config/web-publish/cloudflare.env`），权限建议 `0600`。已有账号可在控制台搜索 `Copy account ID`；使用 Account ID，不用 Zone ID。

脚本使用 Node/npm 提供的 `npx`，固定已验证的 `wrangler@4.162.0`，npm 缓存放工作区 `.local/hosting/npm-cache`。Token 只通过子进程环境传递，日志开启脱敏并留在本次尝试目录。发现工具缺失时，自动模式可以使用匿名 EdgeOne；显式指定 Cloudflare 时直接报告。

```sh
python3 scripts/publish.py --check --root /path/to/workspace
python3 scripts/publish.py --input /path/to/site --state-dir /path/to/attempt \
  --root /path/to/workspace --provider cloudflare
```

先查询配置的 Pages 项目；不存在时经 API 创建 `production_branch=main` 的 Direct Upload 项目，再用 `wrangler pages deploy` 上传。这也避免新版 Wrangler 把新的 Pages 命令转成 Workers。复用已配置项目；返回本次部署的独立 URL，项目入口用于最新版本。

对于单文件 HTML，脚本只改图片资源地址；若包含可选的 `const travelMapDays = [...];`（`map-view` / `travel-page` 约定），会在挂载前把包内地址解析为当前 HTTPS origin；原点位、正文和署名不变。完整目录需要预先准备好入口与资源；不把工作区、配置目录或父目录当站点上传。

尝试目录保留 `publisher-state.json`、各后端的 `attempt.json`／`outcome.json`、Cloudflare `provider-response.json`、Wrangler JSONL、打包目录、`site.zip` 和 `package-manifest.json`。确认成功后生成总 `hosting-response.json`。

中断时复用原 `state-dir`。Cloudflare 用唯一 commit message 或部署 ID 只读查询远端；原部署仍在运行或查询失败时，不再发 POST、不切换后端。拿到确定 URL 后只做读取验证。

官方依据：[Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/)、[Token 权限](https://developers.cloudflare.com/workers/authorization/workers/#cloudflare-pages)、[API 项目接口](https://developers.cloudflare.com/api/resources/pages/subresources/projects/)。

## 匿名 EdgeOne（备用）

使用公开 `https://mcp-on-edge.edgeone.site/mcp-server` 的 `deploy-html`，不需要账号或 Token。接口只接收一份 HTML，业务 CSS／JS 内联，图片必须有现成无凭据 HTTPS 地址。分享页只接受 HTTPS 且主机属于 `.edgeone.site` 的 `/share/` 地址。

发布器对 JSON 请求设 400 KB 上限，这是本地保护值，不是 EdgeOne 全部托管产品的容量上限。响应可能为 JSON 或 SSE，按实际返回的 `/share/` URL 验证。平台可能注入统计脚本或标识，回执记录实际结果。

Cloudflare 的明确失败可在同一次自动发布中进入此后端；输入问题、Cloudflare 结果未知、EdgeOne 结果未知不自动重发。目录没有可用的单文件回退稿时报告缺项，不丢图片、不用 Base64 冒充完整部署。

## 已有图片仓库及其他后端

仅复用用户已明确用于公开资源的仓库。API 上传响应先保存，选择固定 commit 地址，并比较 HTTP、图片解码及原文件哈希；认证交给已有客户端，不输出 Token。没有 Cloudflare 且本地图片需要匿名分享时，先按授权准备这些资源，再形成回退 HTML。

其他静态站或 NAS 按用户明确目标使用，不把公网 Funnel 当私有托管。托管能力不顺带改变访问权限。
