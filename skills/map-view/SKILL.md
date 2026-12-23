---
name: map-view
description: 将已核实点位与已准备的日图装配成可交互地图组件，支持高德多点、Leaflet、按日静态三个视图。用于地图组件、地点编号和高德链接；不查地点、不规划、不生成 PNG、不拼整页或发布资源。
license: LicenseRef-MITNC-1.0
metadata:
  author: openrafa
  version: "1.0.0"
---

# Map View

输入是已核实的 `points` 和可选 `days`；输出是可挂载的 DOM 组件及控制接口。它消费静态图片，不生成图片或调用托管。只要地图时可以独立使用，不必经过 `travel-page`。

```ts
type Point = {name:string; lng:number; lat:number;
  coordinateSystem:'gcj02'|'wgs84'; poiId?:string; description?:string};
type DayMap = {title:string; description?:string; image:string; pointIndexes:number[]};
```

点位数组顺序确定全局编号（下标 + 1）；`days` 的索引指向同一数组。输入来自调用者，缺坐标不猜点，分日不由地图组件推导。页面中的未定位文字卡片由 `travel-page` 保留。

## 接口

```js
TravelMap.amapUrl(point);       // 单地点 HTTPS 高德入口
TravelMap.overviewUrl(points);  // 高德多点，1–10 点
TravelMap.imageUrl(image, {assetMode:'public'}); // 检查日图引用
const control = TravelMap.mount(root, points, {days, assetMode:'public'});
control.show('leaflet');        // amap | leaflet | static
control.showDay(0);
control.getLeafletMap();
control.remove();
```

`assetMode:'public'` 是默认值，只接收无凭据的 HTTPS 图片。独立本地预览可显式用 `assetMode:'local'`，增加对包内相对图片的支持；不得接收绝对本机路径、上级目录、`data`/`file`/`javascript` URL 或带私有 Key 的 API URL。`local` 模式不上传资源；公开前由调用者准备符合目标后端的资源清单。

## 组件实现与组合

按顺序内联 `leaflet.css`、`map.css` 和 `leaflet.js`、`coordtransform.js`、`leaflet-map.js`、`map.js`，保留许可证。单文件页面不引用本机技能目录。与 `travel-page` 的卡片组合时，两个组件共用数组，先挂卡片，地图失败也不影响卡片入口。

高德使用官方多点 URI，超过 10 点明确保留提示并引导 Leaflet，不截断。跨域 iframe 的 load 不是底图成功；不叠加不能随缩放同步的假图钉。单点入口保留 POI ID 或原坐标及显式坐标系。高德显示 GCJ-02，Leaflet 显示 WGS84；只用随包 `coordtransform` 转换显示副本，不改原数据。

Leaflet 1.9.4 和 coordtransform 2.1.2 随包内联并保留 BSD/MIT 许可；瓦片仍需联网。视图懒挂载，切回 Leaflet 复用实例并 `invalidateSize`。键盘页签、手机手势、编号、弹窗、日期选择、打印及网络失败状态都由组件负责。

## 与其他能力的接口

- 静态 PNG 由 `map-image` 提供；输入缺图时显示缺项，不自动查询、生成或上传。
- `travel-page` 负责整页、地点卡片、照片、来源与局部导航；本技能不规定行程章节、主题或整页样式。
- `web-publish` 仅在当前任务已授权公开时处理最终页面／资源；本技能不调用它。

用安全 JSON 序列化 `points`／`days`，转义 `<` 与 U+2028/U+2029；名称与说明用 `textContent`。保留提供方版权、审图号和外部链接，不请求读者定位。

验证组件的多点、拖动缩放、编号、页签往返和实例复用、静态图解码、键盘、手机及打印；阻断地图网络后仍保留点位入口。整页集成验证交给 `travel-page`，公网可达验证交给 `web-publish`，三者各报告实际结果，不以 HTTP 200 冒充地图成功。
