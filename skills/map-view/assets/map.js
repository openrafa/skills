(function () {
  'use strict';

  function validatePoint(point) {
    if (!point || typeof point.name !== 'string' || !point.name.trim() ||
        !Number.isFinite(point.lng) || !Number.isFinite(point.lat) ||
        point.lng < -180 || point.lng > 180 || point.lat < -90 || point.lat > 90 ||
        (point.coordinateSystem !== 'gcj02' && point.coordinateSystem !== 'wgs84')) {
      throw new TypeError('地图点位必须包含名称、有效经纬度及明确的 gcj02/wgs84 坐标系。');
    }
    if (point.poiId !== undefined && (typeof point.poiId !== 'string' || !point.poiId.trim())) {
      throw new TypeError('poiId 必须是非空字符串。');
    }
    if (point.description !== undefined && typeof point.description !== 'string') {
      throw new TypeError('description 必须是字符串。');
    }
  }

  // Independent of the embedded map and display-coordinate conversion.
  function amapUrl(point) {
    validatePoint(point);
    var url = new URL('https://uri.amap.com/marker');
    var params = new URLSearchParams();
    if (point.poiId) {
      params.set('poiid', point.poiId);
    } else {
      params.set('position', point.lng + ',' + point.lat);
      params.set('name', point.name);
      params.set('coordinate', point.coordinateSystem === 'gcj02' ? 'gaode' : 'wgs84');
    }
    params.set('src', 'travel-page');
    params.set('callnative', '0');
    url.search = params.toString();
    return url.href;
  }

  function amapAnchor(point, label) {
    var anchor = document.createElement('a');
    anchor.href = amapUrl(point);
    anchor.target = '_blank';
    anchor.rel = 'noopener noreferrer';
    anchor.textContent = label;
    anchor.setAttribute('aria-label', label + '（在新窗口打开高德地图）');
    return anchor;
  }

  function displayCoordinate(point) {
    validatePoint(point);
    if (point.coordinateSystem === 'gcj02') return [point.lng, point.lat];
    if (!window.coordtransform || typeof window.coordtransform.wgs84togcj02 !== 'function') {
      throw new Error('WGS84 坐标转换组件不可用。');
    }
    return window.coordtransform.wgs84togcj02(point.lng, point.lat);
  }

  function embedUrl(point) {
    var coordinate = displayCoordinate(point);
    var url = new URL('https://www.amap.com/ssr/embed/place');
    url.search = new URLSearchParams({lng: coordinate[0], lat: coordinate[1],
      name: point.name, address: point.description || '', zoom: 15,
      source: 'poi_detail', platform: 'pc'}).toString();
    if (point.poiId) url.searchParams.set('id', point.poiId);
    return url.href;
  }

  function overviewUrl(points) {
    if (!Array.isArray(points) || !points.length || points.length > 10) {
      throw new TypeError('高德多点视图每图支持 1–10 个点；更多点请使用 Leaflet。');
    }
    var markers = points.map(function (point) {
      var coordinate = displayCoordinate(point);
      // URI protocol reserves ASCII comma and pipe as separators.
      var name = point.name.replace(/,/g, '，').replace(/\|/g, '｜');
      return coordinate[0].toFixed(6) + ',' + coordinate[1].toFixed(6) + ',' + name;
    });
    var url = new URL('https://uri.amap.com/marker');
    url.search = new URLSearchParams({markers: markers.join('|'), src: 'travel-page', callnative: '0'}).toString();
    return url.href;
  }

  function imageUrl(value, options) {
    var mode = (options || {}).assetMode || 'public';
    if (mode !== 'public' && mode !== 'local') throw new TypeError('未知图片资源模式。');
    if (typeof value !== 'string' || !value.trim() || value !== value.trim() || /[\\\x00-\x20\x7f]/.test(value)) {
      throw new TypeError('每日地图图片引用无效。');
    }
    var url;
    try { url = new URL(value, 'https://local-preview.invalid/'); }
    catch (_) { throw new TypeError('每日地图图片引用无效。'); }
    var secret = Array.from(url.searchParams.keys()).some(function (key) {
      return /^(key|securityjscode)$/i.test(key);
    });
    if (url.username || url.password || secret) throw new TypeError('地图图片不能包含私有凭据。');
    if (/^https:\/\//i.test(value) && url.protocol === 'https:' && url.hostname) return url.href;
    var path;
    try { path = decodeURIComponent(value.split(/[?#]/)[0]); }
    catch (_) { throw new TypeError('本地地图图片路径无效。'); }
    if (mode === 'local' && !/^[a-z][a-z0-9+.-]*:/i.test(value) && !value.startsWith('/') &&
        !path.startsWith('/') && !/[\\\x00-\x20\x7f]/.test(path) &&
        !/(^|\/)\.{1,2}(\/|$)/.test(path.replace(/^\.\//, '')) && path) return value;
    throw new TypeError('公开地图需无凭据 HTTPS 图片；本地预览仅增加包内相对路径。');
  }

  function mount(rootElement, points, options) {
    if (!rootElement || rootElement.nodeType !== 1) throw new TypeError('地图容器必须是 DOM 元素。');
    if (!Array.isArray(points) || !points.length) throw new TypeError('地图需要至少一个点位。');
    points.forEach(validatePoint);
    if (rootElement.querySelector('.travel-map-switcher')) throw new Error('地图已经挂载。');
    options = options || {};
    var days = options.days || [];
    days.forEach(function (day) {
      imageUrl(day.image, options);
      if (typeof day.title !== 'string' || !Array.isArray(day.pointIndexes) ||
          day.pointIndexes.some(function (i) { return !Number.isInteger(i) || i < 0 || i >= points.length; })) {
        throw new TypeError('每日地图需有允许的图片引用、标题和有效的共同点位下标。');
      }
    });
    var wrapper = document.createElement('section'); wrapper.className = 'travel-map-switcher';
    wrapper.setAttribute('aria-label', '地图视图');
    var tabs = document.createElement('div'); tabs.className = 'map-tabs';
    tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', '切换地图类型');
    var prefix = (rootElement.id || 'travel-map') + '-';
    var keys = ['amap', 'leaflet', 'static'];
    var labels = ['高德动态地图', 'Leaflet 动态地图', '按日静态图'];
    var panels = {}, buttons = {}, leafletMap = null, iframe = null, timer;
    keys.forEach(function (key, index) {
      var button = document.createElement('button'); button.type = 'button';
      button.id = prefix + 'tab-' + key; button.textContent = labels[index]; button.setAttribute('role', 'tab');
      button.setAttribute('aria-controls', prefix + 'panel-' + key);
      button.addEventListener('click', function () { activate(key); });
      button.addEventListener('keydown', function (event) {
        var target = event.key === 'Home' ? 0 : event.key === 'End' ? keys.length - 1 :
          event.key === 'ArrowRight' ? (index + 1) % keys.length :
          event.key === 'ArrowLeft' ? (index + keys.length - 1) % keys.length : -1;
        if (target >= 0) { event.preventDefault(); activate(keys[target]); buttons[keys[target]].focus(); }
      });
      buttons[key] = button; tabs.appendChild(button);
      var panel = document.createElement('div'); panel.className = 'map-pane map-pane--' + key;
      panel.id = prefix + 'panel-' + key; panel.setAttribute('role', 'tabpanel');
      panel.setAttribute('aria-labelledby', button.id); panel.hidden = true; panels[key] = panel;
    });
    wrapper.append(tabs, panels.amap, panels.leaflet, panels.static);
    var amapIntro = document.createElement('p'); amapIntro.className = 'map-pane__intro';
    amapIntro.textContent = '同图查看 ' + points.length + ' 个地点的位置关系，可拖动、缩放。高德若提示登录，可关闭弹窗，或切换另外两个页签。';
    var amapTools = document.createElement('div'); amapTools.className = 'map-pane__actions';
    var reset = document.createElement('button'); reset.type = 'button'; reset.textContent = '重新查看全部点位';
    var external = document.createElement('a'); external.target = '_blank'; external.rel = 'noopener noreferrer';
    external.textContent = '在高德打开多点地图 ↗';
    amapTools.append(reset, external);
    var amapStatus = document.createElement('p'); amapStatus.className = 'map-pane__status';
    amapStatus.setAttribute('role', 'status'); amapStatus.setAttribute('aria-live', 'polite');
    panels.amap.append(amapIntro, amapTools, amapStatus);
    function startAmap() {
      try {
        var url = overviewUrl(points); external.href = url;
        if (!iframe) {
          iframe = document.createElement('iframe'); iframe.className = 'map-pane__iframe';
          iframe.title = '高德动态多点地图'; iframe.referrerPolicy = 'strict-origin-when-cross-origin';
          iframe.setAttribute('allowfullscreen', ''); panels.amap.appendChild(iframe);
          iframe.addEventListener('load', function () {
            clearTimeout(timer);
            amapStatus.textContent = '若地图被登录提示遮挡，可关闭提示，或切换 Leaflet／按日静态图。';
          });
          iframe.addEventListener('error', function () {
            clearTimeout(timer); amapStatus.textContent = '高德暂未加载，请切换另外两个页签；下方地点链接仍可使用。';
          });
        }
        iframe.src = url; clearTimeout(timer); amapStatus.textContent = '正在加载高德多点地图。';
        timer = setTimeout(function () { amapStatus.textContent = '高德加载较慢，可切换 Leaflet／按日静态图。'; }, 12000);
      } catch (error) { amapStatus.textContent = error.message; external.hidden = true; reset.disabled = true; }
    }
    reset.addEventListener('click', startAmap);
    var dayNav = document.createElement('div'); dayNav.className = 'map-day-tabs';
    dayNav.setAttribute('role', 'group'); dayNav.setAttribute('aria-label', '选择单日地图');
    var gallery = document.createElement('div'); gallery.className = 'map-daily-gallery';
    var dayButtons = [], figures = [];
    function selectDay(index) {
      if (index !== null && (!Number.isInteger(index) || index < 0 || index >= days.length)) return;
      dayButtons.forEach(function (button, i) { button.setAttribute('aria-pressed', String(i === (index === null ? 0 : index + 1))); });
      figures.forEach(function (figure, i) { figure.hidden = index !== null && i !== index; });
      gallery.classList.toggle('map-daily-gallery--single', index !== null);
    }
    [null].concat(days.map(function (_, i) { return i; })).forEach(function (index) {
      var button = document.createElement('button'); button.type = 'button';
      button.textContent = index === null ? '全部日期' : days[index].title.split(' · ')[0];
      button.addEventListener('click', function () { selectDay(index); });
      dayButtons.push(button); dayNav.appendChild(button);
    });
    days.forEach(function (day) {
      var figure = document.createElement('figure'); figure.className = 'map-daily-figure';
      var heading = document.createElement('h3'); heading.textContent = day.title;
      var imageLink = document.createElement('a'); imageLink.href = day.image;
      imageLink.target = '_blank'; imageLink.rel = 'noopener noreferrer';
      imageLink.setAttribute('aria-label', '打开 ' + day.title + ' 地图原图（新窗口）');
      var image = document.createElement('img'); image.src = day.image; image.loading = 'lazy';
      image.referrerPolicy = 'no-referrer';
      image.alt = day.title + '：' + day.pointIndexes.map(function (i) { return (i + 1) + '. ' + points[i].name; }).join('、');
      imageLink.appendChild(image);
      var caption = document.createElement('figcaption');
      var description = document.createElement('p'); description.textContent = day.description || '';
      var legend = document.createElement('p'); legend.className = 'map-daily-legend';
      legend.textContent = day.pointIndexes.map(function (i) { return (i + 1) + ' ' + points[i].name; }).join(' · ');
      var source = document.createElement('p'); source.className = 'map-daily-source';
      source.textContent = '高德静态地图 · 点击查看原图';
      caption.append(description, legend, source);
      var failure = document.createElement('p'); failure.className = 'map-pane__status'; failure.hidden = true;
      failure.textContent = '静态图暂未加载，可点击打开原图，或查看下方地点卡片。';
      image.addEventListener('error', function () { image.hidden = true; failure.hidden = false; });
      figure.append(heading, imageLink, failure, caption); gallery.appendChild(figure); figures.push(figure);
    });
    var staticIntro = document.createElement('p'); staticIntro.className = 'map-pane__intro';
    staticIntro.textContent = days.length ? '按当天活动范围取景；编号与下方地点卡片一致。图片只表示位置，不代表已核实的交通路线。' : '尚未收集按日静态图，可使用动态图及下方地点卡片。';
    panels.static.append(staticIntro);
    if (days.length) panels.static.append(dayNav, gallery);
    selectDay(null);
    var links = document.createElement('ol'); links.className = 'map-shared-legend';
    links.setAttribute('aria-label', '地点编号与高德入口');
    points.forEach(function (point) { var item = document.createElement('li'); item.appendChild(amapAnchor(point, point.name)); links.appendChild(item); });
    wrapper.appendChild(links); rootElement.appendChild(wrapper);
    function activate(key) {
      if (keys.indexOf(key) < 0) throw new TypeError('未知地图页签。');
      keys.forEach(function (item) {
        var active = item === key; panels[item].hidden = !active;
        buttons[item].setAttribute('aria-selected', String(active)); buttons[item].tabIndex = active ? 0 : -1;
      });
      if (key === 'amap' && !iframe) startAmap();
      if (key === 'leaflet') {
        if (!leafletMap && window.TravelLeaflet) leafletMap = window.TravelLeaflet.mount(panels.leaflet, points);
        if (leafletMap) requestAnimationFrame(function () { leafletMap.invalidateSize({pan: false}); });
      }
      if (key === 'static') gallery.querySelectorAll('img').forEach(function (image) { image.loading = 'eager'; });
    }
    var beforePrint = function () { gallery.querySelectorAll('img').forEach(function (image) { image.loading = 'eager'; }); };
    window.addEventListener('beforeprint', beforePrint);
    activate(options.defaultTab || 'amap');
    return {show: activate, showDay: function (index) { activate('static'); selectDay(index); }, getLeafletMap: function () { return leafletMap; },
      remove: function () { clearTimeout(timer); if (leafletMap) leafletMap.remove(); window.removeEventListener('beforeprint', beforePrint); wrapper.remove(); }};
  }

  window.TravelMap = Object.freeze({amapUrl: amapUrl, imageUrl: imageUrl, embedUrl: embedUrl, overviewUrl: overviewUrl, mount: mount});
}());
