// The street view: the same cells, colors and marks as the outline, over online map tiles.
// Loaded only when someone asks for it.
import { dayScale, deltaScale, PAPER } from "./render.mjs";
import { KM_PER_DEG } from "./places.mjs";

const LIBRARY = "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl";
const STYLE = "https://tiles.openfreemap.org/styles/positron";
const EMPTY = { type: "FeatureCollection", features: [] };

function load(tag, attributes) {
  return new Promise((ok, fail) => {
    const el = Object.assign(document.createElement(tag), attributes, { crossOrigin: "anonymous", onload: ok, onerror: fail });
    document.head.append(el);
  });
}

const get = k => ["get", k];
function paint({ k, both, strict }) {
  const key = "_ajs"[k],
    now = ["/", get(key), get("n")],
    before = get(key.toUpperCase());
  const change = ["-", now, ["/", before, ["max", get("N"), 1]]];
  // the same integer rule as coverage.mjs survives()
  const survives = [">", ["abs", ["-", ["*", get(key), get("N")], ["*", before, get("n")]]], ["+", get("n"), get("N")]];
  const value = both ? (strict ? ["case", survives, change, 0] : change) : now;
  const [first, ...rest] = both ? deltaScale : dayScale;
  const quiet = both ? 2 : 0; // the class that means nothing happened stays faint, so streets show through
  const step = pick => ["step", value, pick(first, 0), ...rest.flatMap((c, i) => [c[2], pick(c, i + 1)])];
  return { "fill-color": step(c => c[1]), "fill-opacity": step((_, i) => (i === quiet ? 0.4 : 0.78)) };
}

export async function createStreets(host, { onInspect, onMark, onLeave }) {
  const [style] = await Promise.all([
    fetch(STYLE).then(r => (r.ok ? r.json() : Promise.reject(Error("No street style")))),
    load("link", { rel: "stylesheet", href: LIBRARY + ".css", integrity: "sha384-MinO0mNliZ3vwppuPOUnGa+iq619pfMhLVUXfC4LHwSCvF9H+6P/KO4Q7qBOYV5V" }),
    load("script", { src: LIBRARY + ".js", integrity: "sha384-SYKAG6cglRMN0RVvhNeBY0r3FYKNOJtznwA0v7B5Vp9tr31xAHsZC0DqkQ/pZDmj" }),
  ]);
  // Sea, land, borders, main roads and names only, in the outline's paper colors. Everything else competes with the data.
  style.layers = style.layers.filter(l =>
    /^(background|water|waterway|boundary_2|boundary_disputed|highway_(motorway|major)_subtle|highway_motorway_inner|water_name.*|label_.*)$/.test(l.id)
  );
  for (const l of style.layers) {
    const water = l.id.startsWith("water");
    // One English name per place: easier to read, and phones need not draw a second script for every label.
    if (JSON.stringify(l.layout?.["text-field"] ?? "").includes("name"))
      l.layout["text-field"] = ["coalesce", get("name_en"), get("name:latin"), get("name")];
    Object.assign((l.paint ??= {}), {
      background: { "background-color": PAPER.land },
      fill: { "fill-color": PAPER.sea },
      line: { "line-color": water ? PAPER.sea : l.id.startsWith("boundary") ? PAPER.coast : "#cfc8b2" },
      symbol: { "text-color": water ? "#41665c" : PAPER.ink, "text-halo-color": water ? PAPER.sea : "#fffbec", "text-halo-width": 1.6, "text-halo-blur": 0 },
    }[l.type]);
  }
  maplibregl.importScriptInWorkers(new URL("map-worker.js", location).href);
  const map = new maplibregl.Map({
    container: host,
    style,
    center: [23, 57.5],
    zoom: 4,
    minZoom: 2.5,
    maxZoom: 11,
    pixelRatio: Math.min(devicePixelRatio, 2), // phones report 3 or more, which more than doubles the work for no visible gain
    fadeDuration: 0,
    renderWorldCopies: false,
    dragRotate: false,
    pitchWithRotate: false,
    attributionControl: false,
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.AttributionControl({ compact: false }), "bottom-right");
  await new Promise(ok => map.once("style.load", ok));
  const labels = map.getStyle().layers.find(l => l.type === "symbol")?.id; // place names stay above the cells
  map.addSource("cells", { type: "geojson", data: EMPTY, maxzoom: 8, buffer: 0 });
  map.addLayer({ id: "cells", type: "fill", source: "cells", paint: { "fill-antialias": false } }, labels);
  map.addSource("areas", { type: "geojson", data: EMPTY, tolerance: 0 });
  map.addLayer({ id: "area", type: "fill", source: "areas", paint: { "fill-color": get("color"), "fill-opacity": 0.11 } });
  map.addLayer({ id: "ring", type: "line", source: "areas", paint: { "line-color": get("color"), "line-width": 2.5, "line-dasharray": [2.4, 1.2] } });

  let box,
    grid,
    url,
    worker,
    hover = 0,
    markers = [];
  function drawCells(next) {
    worker?.terminate();
    const clear = () => {
      map.getSource("cells").setData(EMPTY);
      if (url) URL.revokeObjectURL(url);
      url = null;
    };
    if (!next) return clear();
    // The cells on screen stay until the new ones are ready, about a quarter of a second.
    const job = (worker = new Worker("cells-worker.js"));
    job.onmessage = ({ data }) => {
      job.terminate();
      if (worker !== job) return;
      if (url) URL.revokeObjectURL(url);
      url = URL.createObjectURL(data);
      map.getSource("cells").setData("cells://" + url);
    };
    job.onerror = () => worker === job && clear();
    const { vertices, offsets, counts } = next;
    job.postMessage({ vertices, offsets, counts });
  }
  function drawMarks(list) {
    markers.forEach(m => m.remove());
    map.getSource("areas").setData({
      type: "FeatureCollection",
      features: list.filter(m => m.radius).map(({ center: [lat, lon], radius, color }) => ({
        type: "Feature",
        properties: { color },
        geometry: {
          type: "Polygon",
          coordinates: [
            Array.from({ length: 73 }, (_, i) => {
              const t = (i * Math.PI) / 36;
              return [
                lon + (radius * Math.cos(t)) / (KM_PER_DEG * Math.cos((lat * Math.PI) / 180)),
                lat + (radius * Math.sin(t)) / KM_PER_DEG,
              ];
            }),
          ],
        },
      })),
    });
    markers = list.map(mark => {
      const { label, name, color, center: [lat, lon] } = mark;
      const element = document.createElement("button");
      element.className = "pin";
      element.textContent = label;
      element.style.background = color;
      element.setAttribute("aria-label", name);
      element.onclick = e => {
        e.stopPropagation();
        const p = map.project([lon, lat]);
        onMark(mark, p.x, p.y);
      };
      return new maplibregl.Marker({ element }).setLngLat([lon, lat]).addTo(map);
    });
  }
  map.on("mousemove", e => {
    if (map.isMoving()) return;
    cancelAnimationFrame(hover);
    if (e.originalEvent.target !== map.getCanvas()) return;
    hover = requestAnimationFrame(() => onInspect(e.lngLat.lat, e.lngLat.lng, e.point.x, e.point.y));
  });
  map.on("mouseout", () => {
    cancelAnimationFrame(hover);
    onLeave();
  });
  map.on("click", e => onInspect(e.lngLat.lat, e.lngLat.lng, e.point.x, e.point.y));
  map.on("movestart", onLeave);
  // The library already pans and zooms from the keyboard. These match the outline's other keys.
  const canvas = map.getCanvas();
  canvas.setAttribute("aria-label", "Street map of interference. Arrow keys move, plus and minus zoom, Enter inspects the center, Home resets.");
  canvas.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Escape") onLeave();
    else if (e.key === "Home") api.home();
    else if (e.key === "Enter") {
      const { lat, lng } = map.getCenter();
      onInspect(lat, lng, canvas.clientWidth / 2, canvas.clientHeight / 2);
    }
  });

  const fit = ([w, s, e, n], options) => map.fitBounds([[w, s], [e, n]], { duration: 0, ...options });
  const api = {
    region(next) {
      box = next;
      map.resize(); // a hidden map falls back to a size of its own
      api.home();
    },
    show(next, options) {
      if (next !== grid) drawCells(next);
      grid = next;
      const { cutoff, both } = options;
      for (const [name, value] of Object.entries(paint(options))) map.setPaintProperty("cells", name, value);
      map.setFilter("cells", ["all", [">=", get("n"), cutoff], [">=", get("N"), both ? cutoff : 0]]);
      drawMarks(options.marks);
    },
    home: () => fit(box, { padding: 12 }),
    fit,
    bounds: () => map.getBounds().toArray().flat(),
    zoom: factor => map.zoomTo(map.getZoom() + Math.log2(factor), { duration: 150 }),
    redraw() {},
  };
  return api;
}
