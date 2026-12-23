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

  // Always available, even when Leaflet, its CSS, the converter, or tiles fail.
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

  function popupContent(point, number) {
    var content = document.createElement('div');
    content.className = 'travel-map__popup';
    var name = document.createElement('strong');
    name.textContent = number + '. ' + point.name;
    content.appendChild(name);
    if (point.description) {
      var description = document.createElement('p');
      description.textContent = point.description;
      content.appendChild(description);
    }
    content.appendChild(amapAnchor(point, '在高德地图查看'));
    return content;
  }

  function mount(rootElement, points) {
    if (!rootElement || rootElement.nodeType !== 1) {
      throw new TypeError('TravelMap.mount 的 rootElement 必须是 DOM 元素。');
    }
    if (!Array.isArray(points) || points.length === 0) {
      throw new TypeError('TravelMap.mount 需要至少一个点位。');
    }
    points.forEach(validatePoint);
    if (rootElement.querySelector('.travel-map')) {
      throw new Error('此容器已经挂载地图；请先移除旧地图并使用空容器。');
    }

    var wrapper = document.createElement('section');
    wrapper.className = 'travel-map';
    wrapper.setAttribute('aria-label', '景点交互地图');
    var toolbar = document.createElement('div');
    toolbar.className = 'travel-map__toolbar';
    var instruction = document.createElement('p');
    instruction.textContent = '拖动或缩放地图；点选编号查看景点。键盘可聚焦编号并按 Enter 打开。';
    var reset = document.createElement('button');
    reset.type = 'button';
    reset.className = 'travel-map__reset';
    reset.textContent = '查看全部景点';
    reset.disabled = true;
    toolbar.append(instruction, reset);

    var status = document.createElement('p');
    status.className = 'travel-map__status';
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    status.textContent = '底图加载中；下方高德链接可直接使用。';
    var canvas = document.createElement('div');
    canvas.className = 'travel-map__canvas';
    canvas.setAttribute('aria-label', '景点地图，方向键平移，加减键缩放');

    var links = document.createElement('ol');
    links.className = 'travel-map__links';
    links.setAttribute('aria-label', '全部景点高德链接（在新窗口打开）');
    points.forEach(function (point) {
      var item = document.createElement('li');
      item.appendChild(amapAnchor(point, point.name));
      links.appendChild(item);
    });
    wrapper.append(toolbar, status, canvas, links);
    rootElement.appendChild(wrapper);

    function unavailable(message) {
      canvas.hidden = true;
      status.hidden = false;
      status.textContent = message + ' 下方高德链接仍可使用。';
    }
    if (!window.L || typeof window.L.map !== 'function') {
      unavailable('交互地图未能加载：Leaflet 脚本不可用，请检查网络或 CDN。');
      return null;
    }
    var cssProbe = document.createElement('div');
    cssProbe.className = 'leaflet-pane';
    cssProbe.hidden = true;
    canvas.appendChild(cssProbe);
    var hasLeafletCSS = window.getComputedStyle(cssProbe).position === 'absolute';
    cssProbe.remove();
    if (!hasLeafletCSS) {
      unavailable('交互地图未能加载：Leaflet 样式不可用，请检查网络或 CDN。');
      return null;
    }
    var needsConversion = points.some(function (point) { return point.coordinateSystem === 'gcj02'; });
    if (needsConversion && (!window.coordtransform || typeof window.coordtransform.gcj02towgs84 !== 'function')) {
      unavailable('交互地图未能加载：GCJ-02 坐标转换依赖不可用，未使用偏移的坐标冒充正确地图。');
      return null;
    }

    var map;
    var tileTimer;
    var resizeObserver;
    try {
      var positions = points.map(function (point) {
        var display = point.coordinateSystem === 'gcj02'
          ? window.coordtransform.gcj02towgs84(point.lng, point.lat)
          : [point.lng, point.lat];
        return [display[1], display[0]];
      });
      map = window.L.map(canvas, {
        dragging: true,
        touchZoom: true,
        keyboard: true,
        zoomControl: true,
        scrollWheelZoom: true
      });
      var bounds = window.L.latLngBounds(positions);
      function fitAll() {
        map.invalidateSize({ pan: false });
        map.fitBounds(bounds, { padding: [36, 36], maxZoom: 16 });
      }
      fitAll();
      points.forEach(function (point, index) {
        var number = index + 1;
        var icon = window.L.divIcon({
          className: 'travel-map__marker',
          html: '<span aria-hidden="true">' + number + '</span>',
          iconSize: [34, 34],
          iconAnchor: [17, 17],
          popupAnchor: [0, -19]
        });
        var marker = window.L.marker(positions[index], {
          icon: icon,
          keyboard: true,
          title: number + '. ' + point.name,
          alt: number + '. ' + point.name
        }).addTo(map).bindPopup(popupContent(point, number));
        marker.getElement().setAttribute('aria-label', number + '. ' + point.name + '，按 Enter 查看详情');
      });
      reset.disabled = false;
      var zoomControls = map.zoomControl.getContainer();
      zoomControls.querySelector('.leaflet-control-zoom-in').setAttribute('aria-label', '放大地图');
      zoomControls.querySelector('.leaflet-control-zoom-out').setAttribute('aria-label', '缩小地图');
      reset.addEventListener('click', fitAll);
      canvas.setAttribute('tabindex', '0');

      var sawTileError = false;
      var tiles = window.L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors'
      });
      tileTimer = window.setTimeout(function () {
        status.hidden = false;
        status.textContent = '底图尚未加载，请检查当前网络；地图编号与下方高德链接仍可使用。';
      }, 12000);
      tiles.on('tileload', function () {
        window.clearTimeout(tileTimer);
        if (!sawTileError) status.hidden = true;
      });
      tiles.on('tileerror', function () {
        sawTileError = true;
        window.clearTimeout(tileTimer);
        status.hidden = false;
        status.textContent = '部分或全部底图加载失败，请检查当前网络；地图编号与下方高德链接仍可使用。';
      });
      tiles.addTo(map);
      if (window.ResizeObserver) {
        resizeObserver = new ResizeObserver(function () { map.invalidateSize({ pan: false }); });
        resizeObserver.observe(canvas);
      }
      map.on('unload', function () {
        window.clearTimeout(tileTimer);
        if (resizeObserver) resizeObserver.disconnect();
        reset.disabled = true;
        reset.removeEventListener('click', fitAll);
      });
      return map;
    } catch (error) {
      console.error('交互地图初始化失败', error);
      window.clearTimeout(tileTimer);
      if (resizeObserver) resizeObserver.disconnect();
      if (map) map.remove();
      unavailable('交互地图初始化失败；请检查依赖与点位数据。');
      return null;
    }
  }

  window.TravelLeaflet = { amapUrl: amapUrl, mount: mount };
}());
