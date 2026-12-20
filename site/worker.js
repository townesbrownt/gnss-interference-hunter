// Loads one region-day and turns H3 cells into polygons off the main thread, so the map never freezes.
importScripts("vendor/h3.js");

const cache = new Map(); // only the last three days keep their large GeoJSON blobs
let active;

function build(cells) {
  const features = [],
    hit = { a: 0, j: 0, s: 0 },
    b = [180, 90, -180, -90];
  let total = 0;
  for (const cell in cells) {
    const [n, a, j = 0, s = 0] = cells[cell],
      ring = h3.cellToBoundary(cell, true);
    const [x, y] = ring[0];
    if (x < b[0]) b[0] = x;
    if (y < b[1]) b[1] = y;
    if (x > b[2]) b[2] = x;
    if (y > b[3]) b[3] = y;
    total++;
    if (a) hit.a++;
    if (j) hit.j++;
    if (s) hit.s++;
    features.push({
      type: "Feature",
      properties: { n, a, j, s },
      geometry: { type: "Polygon", coordinates: [ring] },
    });
  }
  // a blob URL lets MapLibre's own worker read the data without copying it through the page
  const url = URL.createObjectURL(
    new Blob([JSON.stringify({ type: "FeatureCollection", features })], { type: "application/json" })
  );
  return { url, total, hit, bounds: total ? b : null };
}

function buildSources(list) {
  return list.map(s => {
    const [lat, lon] = h3.cellToLatLng(s.cell),
      circle = [];
    for (let i = 0; i <= 72; i++) {
      const t = (i * Math.PI) / 36;
      circle.push([
        lon + (s.radius_km * Math.cos(t)) / (111.195 * Math.cos((lat * Math.PI) / 180)),
        lat + (s.radius_km * Math.sin(t)) / 111.195,
      ]);
    }
    return { lat, lon, circle, cell: h3.cellToBoundary(s.cell, true), radius: s.radius_km, windows: s.windows };
  });
}

async function load({ region, day, sources }, signal) {
  const key = `data/${region}/${day}`;
  const cached = cache.get(key);
  const needsSources = sources && region === "baltic" && !cached?.sources;
  const [grid, src] = await Promise.all([
    cached ? null : fetch(key + ".json", { signal }),
    needsSources ? fetch(key + "-sources.json", { signal }).catch(() => null) : null,
  ]);
  if (grid && !grid.ok) throw new Error(`HTTP ${grid.status}`);
  const cells = grid ? (await grid.json()).cells : null;
  let list = cached?.sources ?? null;
  try {
    if (src?.ok) list = buildSources((await src.json()).sources);
  } catch {
    // Preserve the daily grid and retry the missing overlay on the next selection.
  }
  if (signal.aborted) throw Error("Selection changed");
  const out = { ...(cached ?? build(cells)), sources: list };
  cache.delete(key);
  cache.set(key, out);
  if (cache.size > 3) {
    const oldest = cache.keys().next().value;
    URL.revokeObjectURL(cache.get(oldest).url);
    cache.delete(oldest);
  }
  return out;
}

onmessage = async ({ data: { id, entry } }) => {
  active?.abort();
  active = new AbortController();
  try {
    postMessage({ id, result: await load(entry, active.signal) });
  } catch (e) {
    postMessage({ id, error: String(e) });
  }
};
