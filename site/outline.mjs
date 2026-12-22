// The default map: a local coastline and cells on a canvas. Works offline.
import { coastline, paintLayer, PAPER } from "./render.mjs";
import { CITIES, KM_PER_DEG } from "./places.mjs";

export function createOutline(canvas, polygons, { onInspect, onSource, onLeave }) {
  const ctx = canvas.getContext("2d"),
    land = coastline(polygons);
  let box, view, drag, grid, options, wanted;
  let width = 0,
    height = 0,
    raf = 0;

  const scale = () => {
    const [west, south, east, north] = box;
    return Math.min(width / ((east - west) * view.aspect), height / (north - south)) * 0.93;
  };
  function projection() {
    const y = scale() * view.zoom,
      x = y * view.aspect;
    return { x, y, ox: width / 2 - view.lon * x, oy: height / 2 + view.lat * y };
  }

  // Keep a padded raster of the expensive geography and observations. During movement
  // only the crop, labels and source rings change. Keep the overview for zooming back out
  // after a pause, and reuse one detail surface across all higher scales.
  const overview = document.createElement("canvas"),
    detail = document.createElement("canvas");
  let base = null,
    raster = null,
    settle = 0,
    hover = 0;
  function redraw() {
    cancelAnimationFrame(hover);
    onLeave();
    if (!raf) raf = requestAnimationFrame(draw);
  }
  function invalidate() {
    clearTimeout(settle);
    settle = 0;
    discardPrediction();
    lastProjection = null;
    useRaster(null);
    base = null;
    redraw();
  }
  const request = (p, ratio) => ({ p, ratio, width, height, zoom: view.zoom, ...options });

  // Bound speculative work to one request and one prepared bitmap. A missed
  // prediction falls back to painting the requested view synchronously.
  let lastProjection,
    predictor,
    epoch = 0,
    busy = false,
    ready = null;
  function discardPrediction() {
    epoch++;
    ready?.layer.close();
    ready = null;
  }
  function useRaster(next) {
    if (raster !== next) raster?.layer.close?.();
    raster = next;
  }
  function stopPredictor() {
    predictor?.terminate();
    predictor = null;
    discardPrediction();
  }
  if (typeof OffscreenCanvas !== "undefined")
    try {
      predictor = new Worker("predict.mjs", { type: "module" });
      predictor.onerror = e => {
        e.preventDefault();
        stopPredictor();
      };
      predictor.onmessageerror = stopPredictor;
      predictor.onmessage = ({ data }) => {
        busy = false;
        if (data.epoch !== epoch) data.result.layer.close();
        else ready = data.result;
      };
      predictor.postMessage({ polygons });
    } catch {
      stopPredictor();
    }
  function predict(p, ratio) {
    const last = lastProjection;
    lastProjection = p;
    if (!last || last.y !== p.y || !predictor || busy || !grid || settle || p.y !== raster.y) return;
    const { padX, padY } = raster;
    const dx = p.ox - (raster.ox - padX),
      dy = p.oy - (raster.oy - padY);
    const distance = Math.max(Math.abs(dx) / padX, Math.abs(dy) / padY);
    // A new crop can put the pointer behind its center. Don't immediately
    // prepare the way back unless the user is actually reversing direction.
    if (distance < 0.22 || dx * (p.ox - last.ox) + dy * (p.oy - last.oy) <= 0) return;
    // Extrapolate the current displacement to just beyond the cached border.
    // Aim far enough to cross it but leave overlap for turns and reversals.
    const lead = 1.3 / distance - 1;
    const target = { ...p, ox: p.ox + Math.round(lead * dx), oy: p.oy + Math.round(lead * dy) };
    if (ready && crop(target, ready)) return;
    discardPrediction();
    busy = true;
    try {
      predictor.postMessage({ epoch, options: request(target, ratio) });
    } catch {
      stopPredictor();
    }
  }

  function crop(p, r) {
    const k = (r.density * r.y) / p.y;
    const left = r.ox * r.density - p.ox * k,
      top = r.oy * r.density - p.oy * k;
    const w = width * k,
      h = height * k;
    if (left < 0 || top < 0 || left + w > r.w || top + h > r.h) return null;
    return { left, top, w, h };
  }

  function draw() {
    raf = 0;
    if (!view || !options || !width || !height) return;
    if (wanted) {
      const [w, s, e, n] = wanted;
      wanted = null;
      view.lon = (w + e) / 2;
      view.lat = (s + n) / 2;
      const zoom = Math.min(width / ((e - w) * view.aspect), height / (n - s)) / scale();
      view.zoom = Math.min(16, Math.max(1, zoom));
      if (view.zoom === 1) home();
    }
    const p = projection(),
      { x, y, ox, oy } = p,
      X = lon => ox + x * lon,
      Y = lat => oy - y * lat;
    const ratio = Math.min(devicePixelRatio, 2);
    let src = raster && crop(p, raster);
    if (!src && ready && ready.y === y) {
      src = crop(p, ready);
      if (src) {
        useRaster(ready);
        ready = null;
      }
    }
    if (!src && base && settle) {
      src = crop(p, base);
      if (src) useRaster(base);
    }
    if (!src) {
      discardPrediction();
      useRaster(paintLayer(view.zoom === 1 ? overview : detail, land, grid, request(p, ratio)));
      if (view.zoom === 1) base = raster;
      src = crop(p, raster);
    }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.drawImage(raster.layer, src.left, src.top, src.w, src.h, 0, 0, width, height);
    predict(p, ratio);
    const step = raster.step,
      sources = shownSources();
    for (const { center, radius } of sources) {
      const [lat, lon] = center;
      ctx.beginPath();
      ctx.ellipse(X(lon), Y(lat), (x * radius) / (KM_PER_DEG * Math.cos((lat * Math.PI) / 180)), (y * radius) / KM_PER_DEG, 0, 0, 2 * Math.PI);
      ctx.fillStyle = PAPER.source + "1c";
      ctx.fill();
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = PAPER.source;
      ctx.setLineDash([6, 3]);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.lineWidth = 3;
    ctx.lineJoin = "round";
    const taken = sources.map(({ center: [lat, lon] }) => [X(lon) - 14, Y(lat), 28]);
    ctx.font = "bold 12px Arial";
    for (const [name, lon, lat] of CITIES) {
      const a = X(lon),
        b = Y(lat),
        w = ctx.measureText(name).width + 12;
      if (a < 12 || a + w > width - 8 || b < 20 || b > height - 19 || (b < 155 && a + w > width - 60)) continue;
      if (taken.some(([u, v, r]) => a < u + r + 5 && a + w + 5 > u && Math.abs(b - v) < 17)) continue;
      taken.push([a, b, w]);
      ctx.strokeStyle = "#fffbec";
      ctx.fillStyle = PAPER.ink;
      ctx.beginPath();
      ctx.arc(a, b, 2.7, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fill();
      ctx.strokeText(name, a + 6, b + 4);
      ctx.fillText(name, a + 6, b + 4);
    }
    sources.forEach(({ center: [lat, lon] }, i) => {
      ctx.beginPath();
      ctx.arc(X(lon), Y(lat), 13, 0, 2 * Math.PI);
      ctx.fillStyle = PAPER.source;
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#fffbec";
      ctx.stroke();
      ctx.fillStyle = "#fffbec";
      ctx.font = "bold 14px Plex,monospace";
      ctx.textAlign = "center";
      ctx.fillText(i + 1, X(lon), Y(lat) + 5);
      ctx.textAlign = "start";
    });
    ctx.lineWidth = 3;
    ctx.font = "11px Plex,monospace";
    ctx.fillStyle = "#273e39";
    ctx.strokeStyle = "#f4efe2";
    for (let i = 0; i < 90; i += step)
      if (X(i) > 25 && X(i) < width - 22) {
        ctx.strokeText(i + "°E", X(i) - 12, height - 6);
        ctx.fillText(i + "°E", X(i) - 12, height - 6);
      }
    for (let i = 0; i < 80; i += step)
      if (Y(i) > 16 && Y(i) < height - 20) {
        ctx.strokeText(i + "°N", 5, Y(i) + 3);
        ctx.fillText(i + "°N", 5, Y(i) + 3);
      }
  }
  const shownSources = () => (options.sources && grid?.sources) || [];

  function inspect(px, py) {
    if (!view || !width) return;
    const { x, y, ox, oy } = projection();
    const i = shownSources().findIndex(({ center: [lat, lon] }) => Math.hypot(ox + x * lon - px, oy - y * lat - py) < 16);
    if (i >= 0) onSource(i, px, py);
    else onInspect((oy - py) / y, (px - ox) / x, px, py);
  }
  function move(dx, dy) {
    if (!view || !width) return;
    const { x, y } = projection(),
      [w, s, e, n] = box;
    view.lon = Math.max(w, Math.min(e, view.lon - dx / x));
    view.lat = Math.max(s, Math.min(n, view.lat + dy / y));
    redraw();
  }
  function zoom(factor, px = width / 2, py = height / 2) {
    if (!view || !width) return;
    const old = view.zoom;
    view.zoom = Math.min(16, Math.max(1, old * factor));
    if (view.zoom === old) return;
    discardPrediction();
    clearTimeout(settle);
    settle = setTimeout(() => {
      settle = 0;
      if (raster && raster.y !== projection().y) {
        useRaster(view.zoom === 1 ? base : null);
        redraw();
      }
    }, 130);
    const change = 1 - view.zoom / old;
    move((px - width / 2) * change, (py - height / 2) * change);
  }
  function home() {
    const [west, south, east, north] = box,
      lat = (south + north) / 2;
    view = { lon: (west + east) / 2, lat, aspect: Math.cos((lat * Math.PI) / 180), zoom: 1 };
    wanted = null;
  }

  canvas.onwheel = e => {
    e.preventDefault();
    const pixels = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? height : 1);
    zoom(1.25 ** Math.max(-1, Math.min(1, -pixels / (e.ctrlKey ? 20 : 90))), e.offsetX, e.offsetY);
  };
  // One pointer drags, two pinch. drag holds the last midpoint, and the finger spread while pinching.
  const fingers = new Map();
  const grip = () => {
    const [a, b = a] = fingers.values();
    return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, spread: Math.hypot(a.x - b.x, a.y - b.y) };
  };
  canvas.onpointerdown = e => {
    if (fingers.size === 2) return;
    cancelAnimationFrame(hover);
    canvas.setPointerCapture(e.pointerId);
    fingers.set(e.pointerId, { x: e.offsetX, y: e.offsetY });
    drag = { ...grip(), moved: fingers.size > 1 };
  };
  canvas.onpointermove = e => {
    const { offsetX: x, offsetY: y } = e;
    if (!fingers.has(e.pointerId)) {
      if (e.pointerType === "mouse") {
        cancelAnimationFrame(hover);
        hover = requestAnimationFrame(() => inspect(x, y));
      }
      return;
    }
    fingers.set(e.pointerId, { x, y });
    const now = grip(),
      dx = now.x - drag.x,
      dy = now.y - drag.y;
    if (!drag.moved && Math.abs(dx) + Math.abs(dy) <= 3) return;
    if (now.spread && drag.spread) zoom(now.spread / drag.spread, now.x, now.y);
    move(dx, dy);
    drag = { ...now, moved: true };
  };
  canvas.onpointerup = canvas.onpointercancel = e => {
    if (!fingers.delete(e.pointerId)) return;
    if (fingers.size) drag = { ...grip(), moved: true };
    else if (e.type === "pointerup" && !drag.moved) inspect(e.offsetX, e.offsetY);
  };
  canvas.onpointerleave = e => {
    cancelAnimationFrame(hover);
    if (e.pointerType === "mouse" && !fingers.size) onLeave();
  };
  canvas.onkeydown = e => {
    const keys = {
      ArrowRight: () => move(-50, 0),
      ArrowLeft: () => move(50, 0),
      ArrowUp: () => move(0, 50),
      ArrowDown: () => move(0, -50),
      "+": () => zoom(1.5),
      "=": () => zoom(1.5),
      "-": () => zoom(2 / 3),
      Home: api.home,
      Escape: onLeave,
      Enter: () => inspect(width / 2, height / 2),
    };
    if (view && !e.ctrlKey && !e.metaKey && !e.altKey && Object.hasOwn(keys, e.key)) {
      e.preventDefault();
      keys[e.key]();
    }
  };
  new ResizeObserver(() => {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    const ratio = Math.min(devicePixelRatio, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    invalidate();
  }).observe(canvas);

  const api = {
    region(next) {
      box = next;
      api.home();
    },
    show(nextGrid, nextOptions) {
      if (nextGrid && nextGrid !== grid)
        try {
          const { vertices, offsets, counts } = nextGrid;
          predictor?.postMessage({ grid: { vertices, offsets, counts } });
        } catch {
          stopPredictor();
        }
      grid = nextGrid;
      options = nextOptions;
      invalidate();
    },
    home() {
      home();
      invalidate();
    },
    fit(bounds) {
      wanted = bounds;
      invalidate();
    },
    bounds() {
      if (!width) return null;
      const { x, y, ox, oy } = projection();
      return [-ox / x, (oy - height) / y, (width - ox) / x, oy / y];
    },
    zoom,
    redraw,
  };
  return api;
}
