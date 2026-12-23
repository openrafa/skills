/* Load map-view/assets/map.js first: its AMap link helper does not depend on tiles or SDKs. */
(function (global) {
  "use strict";

  function photoUrl(value) {
    if (typeof value !== "string" || !value.trim()) return null;
    try {
      const url = new URL(value);
      return url.protocol === "https:" && !url.username && !url.password
        ? url.href
        : null;
    } catch (_) {
      return null;
    }
  }

  function mount(rootElement, points) {
    if (!rootElement || rootElement.nodeType !== 1) {
      throw new TypeError("TravelCards.mount requires a root element.");
    }
    if (!Array.isArray(points)) {
      throw new TypeError("TravelCards.mount requires a points array.");
    }
    if (!global.TravelMap || typeof global.TravelMap.amapUrl !== "function") {
      throw new Error("Load map-view/assets/map.js before spot-cards.js.");
    }

    const document = rootElement.ownerDocument;
    const list = document.createElement("ul");
    list.className = "travel-cards";
    list.setAttribute("role", "list");

    points.forEach(function (point, index) {
      const item = document.createElement("li");
      item.className = "travel-cards__item";
      const card = document.createElement("a");
      card.className = "travel-card";
      card.href = global.TravelMap.amapUrl(point);
      card.target = "_blank";
      card.rel = "noopener noreferrer";
      card.setAttribute(
        "aria-label",
        "第 " + (index + 1) + " 个地点：" + point.name + "；在高德地图打开（新窗口）"
      );

      const photo = photoUrl(point.photo);
      if (photo) {
        const image = document.createElement("img");
        image.className = "travel-card__photo";
        image.src = photo;
        image.alt = "";
        image.loading = "lazy";
        image.decoding = "async";
        image.referrerPolicy = "no-referrer";
        image.addEventListener("error", function () { image.remove(); }, { once: true });
        card.appendChild(image);
      }

      const body = document.createElement("div");
      body.className = "travel-card__body";
      const title = document.createElement("h3");
      title.className = "travel-card__title";
      const number = document.createElement("span");
      number.className = "travel-card__number";
      number.textContent = String(index + 1);
      number.setAttribute("aria-hidden", "true");
      const name = document.createElement("span");
      name.textContent = point.name;
      title.append(number, name);
      body.appendChild(title);

      if (typeof point.description === "string" && point.description.trim()) {
        const description = document.createElement("p");
        description.className = "travel-card__description";
        description.textContent = point.description;
        body.appendChild(description);
      }

      const action = document.createElement("span");
      action.className = "travel-card__action";
      action.textContent = "在高德地图打开 ↗";
      const newWindow = document.createElement("span");
      newWindow.className = "travel-card__new-window";
      newWindow.textContent = "（新窗口）";
      action.appendChild(newWindow);
      body.appendChild(action);
      card.appendChild(body);
      item.appendChild(card);
      list.appendChild(item);
    });

    rootElement.replaceChildren(list);
    return list;
  }

  global.TravelCards = Object.freeze({ mount: mount });
})(window);
