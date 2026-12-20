import { eligible, share, summary, survives, STRIDE } from "./coverage.mjs";

const $ = id => document.getElementById(id),
  canvas = $("map"),
  ctx = canvas.getContext("2d");
const names = {
  baltic: "Baltic",
  black_sea: "Black Sea",
  east_med: "Eastern Mediterranean",
  middle_east: "Middle East",
};
const boxes = {
  baltic: [14, 52.5, 34, 63],
  black_sea: [27, 40.5, 42, 48],
  east_med: [25, 29, 37, 37.5],
  middle_east: [37, 24, 60, 40],
};
// Approximate city anchors for orientation on the overview only.
const cities = [
  ["Stockholm", 18.07, 59.33],
  ["Riga", 24.11, 56.95],
  ["Helsinki", 24.94, 60.17],
  ["Vilnius", 25.28, 54.69],
  ["Gdańsk", 18.65, 54.35],
  ["Tallinn", 24.75, 59.44],
  ["Minsk", 27.56, 53.9],
  ["St Petersburg", 30.31, 59.94],
  ["Warsaw", 21.01, 52.23],
  ["Berlin", 13.4, 52.52],
  ["Copenhagen", 12.57, 55.68],
  ["Istanbul", 28.98, 41.01],
  ["Odesa", 30.72, 46.48],
  ["Batumi", 41.64, 41.65],
  ["Bucharest", 26.1, 44.43],
  ["Ankara", 32.86, 39.93],
  ["Nicosia", 33.38, 35.17],
  ["Beirut", 35.5, 33.9],
  ["Cairo", 31.24, 30.04],
  ["Amman", 35.93, 31.95],
  ["Baghdad", 44.37, 33.32],
  ["Tehran", 51.39, 35.69],
  ["Riyadh", 46.68, 24.71],
  ["Dubai", 55.27, 25.2],
  ["Kuwait City", 47.98, 29.38],
  ["Baku", 49.87, 40.41],
  ["Izmir", 27.14, 38.42],
  ["Athens", 23.73, 37.98],
];
const dayScale = [
  ["0%", "#8eb9aa"],
  [">0–5%", "#047a6b"],
  ["5–15%", "#e9ae32"],
  ["15–30%", "#ed642d"],
  ["30–60%", "#be351e"],
  ["≥60%", "#66202a"],
];
const deltaScale = [
  ["≤−10", "#175565"],
  ["Decrease", "#55a7a3"],
  ["Equal", "#b6bfaf"],
  ["Increase", "#e78242"],
  ["≥+10", "#a82c1a"],
];
const date = d =>
  new Date(d + "T00:00:00Z").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
const fmt = n => n.toLocaleString("en-US");
const kind = () => +document.querySelector("#kind :checked").value;
const min = () => +$("support").value;
const compare = () => $("compare").checked;
const stress = () => compare() && $("stress").checked;
let index,
  land,
  grid,
  entry,
  previous,
  worker,
  view,
  drag,
  raf = 0;
let width = 0,
  height = 0,
  wantComparison = false;
function message(text) {
  $("message").hidden = !text;
  $("message").textContent = text;
}
function link(e) {
  return "detail.html?" + new URLSearchParams({ region: e.region, day: e.day, kind: " ajs"[kind()] });
}
function reset() {
  const [west, south, east, north] = boxes[entry.region];
  const lat = (south + north) / 2;
  view = { lon: (west + east) / 2, lat, aspect: Math.cos((lat * Math.PI) / 180), zoom: 1 };
  redraw();
}
function projection() {
  const [west, south, east, north] = boxes[entry.region];
  const y = Math.min(width / ((east - west) * view.aspect), height / (north - south)) * 0.93 * view.zoom;
  const x = y * view.aspect;
  return { x, y, ox: width / 2 - view.lon * x, oy: height / 2 + view.lat * y };
}
function redraw() {
  $("tip").hidden = true;
  if (!raf) raf = requestAnimationFrame(draw);
}
function draw() {
  raf = 0;
  if (!view || !width || !height) return;
  const { x, y, ox, oy } = projection(),
    X = lon => ox + x * lon,
    Y = lat => oy - y * lat;
  const ratio = Math.min(devicePixelRatio, 2);
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.fillStyle = "#bcd8d0";
  ctx.fillRect(0, 0, width, height);
  ctx.save();
  ctx.transform(x / 1000, 0, 0, -y / 1000, ox, oy);
  ctx.fillStyle = "#f1ecd9";
  ctx.strokeStyle = "#77978a";
  ctx.lineWidth = 800 / y;
  ctx.fill(land, "evenodd");
  ctx.stroke(land);
  ctx.restore();

  const step = view.zoom >= 4 ? 1 : 5;
  ctx.beginPath();
  for (let i = -30; i < 95; i += step) {
    ctx.moveTo(X(i), 0);
    ctx.lineTo(X(i), height);
  }
  for (let i = 0; i < 80; i += step) {
    ctx.moveTo(0, Y(i));
    ctx.lineTo(width, Y(i));
  }
  ctx.lineWidth = 0.65;
  ctx.strokeStyle = "#36584c50";
  ctx.setLineDash([2, 4]);
  ctx.stroke();
  ctx.setLineDash([]);

  if (grid) {
    const { vertices: v, offsets: o, counts: c } = grid;
    const k = kind(),
      cutoff = min(),
      both = compare(),
      strict = stress(),
      scale = both ? deltaScale : dayScale;
    const paths = scale.map(() => new Path2D());
    for (let z = 0; z < o.length - 1; z++) {
      const i = z * STRIDE;
      if (!eligible(c, i, cutoff, both)) continue;
      const start = o[z],
        px = X(v[start]),
        py = Y(v[start + 1]),
        margin = y * 0.15;
      if (px < -margin || px > width + margin || py < -margin || py > height + margin) continue;
      const f = strict && !survives(c, i, k) ? 0 : share(c, i, k, both);
      const bin = both
        ? f <= -0.1 + 1e-12
          ? 0
          : f < 0
            ? 1
            : f === 0
              ? 2
              : f < 0.1 - 1e-12
                ? 3
                : 4
        : f === 0
          ? 0
          : f < 0.05
            ? 1
            : f < 0.15
              ? 2
              : f < 0.3
                ? 3
                : f < 0.6
                  ? 4
                  : 5;
      const path = paths[bin];
      path.moveTo(px, py);
      for (let j = start + 2; j < o[z + 1]; j += 2) path.lineTo(X(v[j]), Y(v[j + 1]));
      path.closePath();
    }
    paths.forEach((path, i) => {
      ctx.fillStyle = scale[i][1];
      ctx.fill(path);
      if (view.zoom > 3) {
        ctx.strokeStyle = "#f4efe280";
        ctx.lineWidth = 0.6;
        ctx.stroke(path);
      }
    });
    if ($("rings").checked && grid.sources) {
      ctx.save();
      for (const {
        center: [lat, lon],
        radius,
      } of grid.sources) {
        const ry = (y * radius) / 111.195,
          rx = (x * radius) / (111.195 * Math.cos((lat * Math.PI) / 180));
        ctx.beginPath();
        ctx.ellipse(X(lon), Y(lat), rx, ry, 0, 0, 2 * Math.PI);
        ctx.fillStyle = "#56145218";
        ctx.fill();
        ctx.lineWidth = 2.5;
        ctx.strokeStyle = "#551854";
        ctx.setLineDash([6, 3]);
        ctx.stroke();
      }
      ctx.restore();
    }
  }
  ctx.font = "bold 12px Arial";
  ctx.lineWidth = 3;
  ctx.lineJoin = "round";
  const taken = [];
  for (const [name, lon, lat] of cities) {
    const a = X(lon),
      b = Y(lat),
      w = ctx.measureText(name).width + 12;
    if (a < 12 || a + w > width - 8 || b < 20 || b > height - 19 || (b < 155 && a + w > width - 60)) continue;
    if (taken.some(([u, v, r]) => a < u + r + 5 && a + w + 5 > u && Math.abs(b - v) < 17)) continue;
    taken.push([a, b, w]);
    ctx.strokeStyle = "#fffbec";
    ctx.fillStyle = "#122721";
    ctx.beginPath();
    ctx.arc(a, b, 2.7, 0, Math.PI * 2);
    ctx.stroke();
    ctx.fill();
    ctx.strokeText(name, a + 6, b + 4);
    ctx.fillText(name, a + 6, b + 4);
  }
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

function inspect(px, py) {
  if (!grid) return;
  const { x, y, ox, oy } = projection();
  const i = grid.byId.get(h3.latLngToCell((oy - py) / y, (px - ox) / x, 6));
  const c = grid.counts,
    k = kind(),
    both = compare(),
    tip = $("tip");
  let text = "No qualifying cell here";
  if (i !== undefined && eligible(c, i, min(), both)) {
    const fraction = j => c[j + k] + " of " + c[j] + " (" + ((100 * c[j + k]) / c[j]).toFixed(1) + "%)";
    text = ["", "Affected", "Jamming", "Spoofing"][k] + " · " + fraction(i);
    if (both) {
      const difference = share(c, i, k, true) * 100;
      text +=
        "\nEarlier · " +
        fraction(i + 4) +
        "\nChange · " +
        (difference > 0 ? "+" : "") +
        difference.toFixed(1) +
        " pp";
      if (stress()) text += survives(c, i, k) ? "\nDirection survives check" : "\nWithin sensitivity limit";
    } else text += "\nJamming " + c[i + 2] + " · Spoofing " + c[i + 3];
  } else if (i !== undefined)
    text = both ? "Insufficient coverage on one or both dates" : "Below the selected minimum";
  tip.textContent = text;
  tip.hidden = false;
  tip.style.left = Math.max(6, Math.min(width - tip.offsetWidth - 6, px + 13)) + "px";
  tip.style.top = Math.max(6, Math.min(height - tip.offsetHeight - 6, py + 13)) + "px";
}
function update() {
  $("cutoff").textContent = min();
  if (entry) $("detail").href = link(entry);
  if (!grid) return;
  const both = compare();
  const [n, hit] = summary(grid.tables, min(), kind(), both, stress());
  $("sensitivity").hidden = !both;
  const b = document.createElement("b");
  b.textContent = fmt(hit);
  $("summary").replaceChildren(
    b,
    "of " + fmt(n) + (stress() ? " cells rose after the check" : both ? " cells rose" : " cells affected")
  );
  $("context").textContent = !n
    ? "No cells meet the selected coverage."
    : both
      ? "Shared coverage · " + date(previous.day) + " → " + date(entry.day)
      : fmt(grid.ids.length - n) + " published cells filtered out";
  $("scaleTitle").textContent = both ? "Change in affected share (pp)" : "Share of aircraft affected";
  $("scale").replaceChildren(
    ...(both ? deltaScale : dayScale).map(([name, color]) => {
      const item = document.createElement("span"),
        swatch = document.createElement("i");
      swatch.style.background = color;
      item.append(swatch, stress() && name === "Equal" ? "Within limit" : name);
      return item;
    })
  );
  $("dateTitle").textContent = both ? date(previous.day) + " → " + date(entry.day) : date(entry.day) + " · UTC";
  $("rings").disabled = both;
  $("sources").hidden = !grid.sources?.length || both;
  if (both) $("rings").checked = false;
  message(n ? "" : "No cells meet this minimum");
  redraw();
}
function days(region) {
  return index.filter(e => e.region === region);
}
function choose(e) {
  if (!e) return;
  const newRegion = e.region !== entry?.region,
    list = days(e.region),
    n = list.indexOf(e);
  entry = e;
  previous = list[n + 1];
  grid = null;
  worker?.terminate();
  $("region").value = entry.region;
  $("regionTitle").textContent = names[e.region];
  $("dateTitle").textContent = date(e.day) + " · UTC";
  $("day").replaceChildren(...list.map(v => new Option(date(v.day), v.day)));
  $("day").value = e.day;
  $("prev").disabled = !previous;
  $("next").disabled = n === 0;
  $("compare").disabled = true;
  $("compare").checked = false;
  $("sensitivity").hidden = true;
  $("compareText").textContent = previous ? "Compare with " + date(previous.day) : "No earlier date available";
  $("rings").checked = false;
  $("sources").hidden = true;
  $("summary").textContent = "Loading observations…";
  $("context").textContent = "";
  $("detail").href = link(e);
  const latest = index.find(d => d.region === "baltic" && d.sources);
  $("recent").hidden = !latest;
  if (latest) $("recent").href = link(latest);
  $("scale").replaceChildren();
  $("scaleTitle").textContent = "";
  if (newRegion) reset();
  else redraw();
  message("Loading observations…");
  const job = (worker = new Worker("atlas-worker.js"));
  const fail = () => {
    if (worker !== job) return;
    job.terminate();
    message("Could not load this day");
    $("summary").textContent = "Data unavailable. Try another day.";
  };
  job.onerror = fail;
  job.onmessage = ({ data }) => {
    if (worker !== job) return;
    if (data.error) return fail();
    job.terminate();
    grid = data;
    grid.byId = new Map(grid.ids.map((id, i) => [id, i * STRIDE]));
    $("compare").disabled = !data.hasPrevious;
    $("compare").checked = wantComparison && data.hasPrevious;
    if (previous && !data.hasPrevious) $("compareText").textContent = "Earlier data unavailable";
    $("sourceNote").textContent =
      "Dashed rings show uncertainty in the Baltic estimates for this day. A missing ring cannot rule out a source.";
    update();
  };
  job.postMessage({ entry, previous });
}
function move(dx, dy) {
  if (!view) return;
  const { x, y } = projection(),
    [w, s, e, n] = boxes[entry.region];
  view.lon = Math.max(w, Math.min(e, view.lon - dx / x));
  view.lat = Math.max(s, Math.min(n, view.lat + dy / y));
  redraw();
}
function zoom(factor, px = width / 2, py = height / 2) {
  if (!view) return;
  const old = view.zoom;
  view.zoom = Math.min(16, Math.max(1, old * factor));
  const change = 1 - view.zoom / old;
  move((px - width / 2) * change, (py - height / 2) * change);
}
$("plus").onclick = () => zoom(1.6);
$("minus").onclick = () => zoom(1 / 1.6);
$("home").onclick = () => entry && reset();
canvas.onwheel = e => {
  e.preventDefault();
  zoom(e.deltaY < 0 ? 1.25 : 0.8, e.offsetX, e.offsetY);
};
canvas.onpointerdown = e => {
  if (!e.isPrimary) return;
  canvas.setPointerCapture(e.pointerId);
  drag = { x: e.offsetX, y: e.offsetY, moved: false };
};
canvas.onpointermove = e => {
  if (!e.isPrimary) return;
  if (!drag) {
    if (e.pointerType === "mouse") inspect(e.offsetX, e.offsetY);
    return;
  }
  const dx = e.offsetX - drag.x,
    dy = e.offsetY - drag.y;
  if (Math.abs(dx) + Math.abs(dy) > 3 || drag.moved) {
    drag = { x: e.offsetX, y: e.offsetY, moved: true };
    move(dx, dy);
  }
};
canvas.onpointerup = e => {
  if (!e.isPrimary) return;
  if (drag && !drag.moved) inspect(e.offsetX, e.offsetY);
  drag = null;
};
canvas.onpointercancel = () => {
  drag = null;
};
canvas.onpointerleave = e => {
  if (e.pointerType === "mouse" && !drag) $("tip").hidden = true;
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
    Home: reset,
    Escape: () => {
      $("tip").hidden = true;
    },
  };
  if (view && Object.hasOwn(keys, e.key)) {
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
  redraw();
}).observe(canvas);
$("support").oninput = $("kind").onchange = $("stress").onchange = update;
$("compare").onchange = () => {
  wantComparison = compare();
  update();
};
$("rings").onchange = redraw;
$("region").onchange = () => {
  const list = days($("region").value);
  choose(list.find(e => e.day === entry.day) || list[0]);
};
$("day").onchange = () => choose(days(entry.region).find(e => e.day === $("day").value));
$("prev").onclick = () => choose(previous);
$("next").onclick = () => {
  const list = days(entry.region);
  choose(list[list.indexOf(entry) - 1]);
};

try {
  const json = async path => {
    const r = await fetch(path);
    if (!r.ok) throw Error(path);
    return r.json();
  };
  const [data, polygons] = await Promise.all([json("data/index.json"), json("vendor/land.json")]);
  land = new Path2D();
  for (const poly of polygons)
    for (const ring of poly) {
      land.moveTo(ring[0], ring[1]);
      for (let i = 2; i < ring.length; i += 2) land.lineTo(ring[i], ring[i + 1]);
      land.closePath();
    }
  index = data.filter(e => Object.hasOwn(names, e.region)).sort((a, b) => b.day.localeCompare(a.day));
  const query = new URLSearchParams(location.search);
  for (const r of Object.keys(names)) if (days(r).length) $("region").add(new Option(names[r], r));
  if (!index.length) throw Error("empty index");
  $("region").disabled = $("day").disabled = false;
  const list = days(query.get("region") || $("region").value);
  choose(list.find(e => e.day === query.get("day")) || list[0] || days($("region").value)[0]);
  document.fonts.ready.then(redraw);
} catch {
  message("Atlas unavailable");
  $("summary").textContent = "Serve the complete site over HTTP, including data and vendor files.";
}
