// One dedicated worker per open atlas. Terminate obsolete work when a new day is selected.
importScripts("vendor/h3.js");

async function read({ region, day }, sources = false) {
  const url = "data/" + region + "/" + day + (sources ? "-sources" : "") + ".json";
  const response = await fetch(url);
  if (!response.ok) throw Error("Missing public file");
  const data = await response.json();
  if (sources) {
    if (region !== "baltic" || data.res !== 5) throw Error("Unexpected source layer");
    return data.sources.map(({ cell, windows, radius_km: radius }) => {
      if (h3.getResolution(cell) !== 5 || windows < 2 || !(radius > 0) || radius % 5)
        throw Error("Invalid source");
      return { center: h3.cellToLatLng(cell), windows, radius };
    });
  }
  if (data.region !== region || data.day !== day || data.res !== 6) throw Error("Unexpected grid");
  return data.cells;
}

onmessage = async ({ data: { entry, previous } }) => {
  try {
    const [{ packCounts, indexCounts }, cells, before, sources] = await Promise.all([
      import("./coverage.mjs"),
      read(entry),
      previous ? read(previous).catch(() => null) : null,
      entry.region === "baltic" && entry.sources ? read(entry, true).catch(() => null) : null,
    ]);
    const ids = Object.keys(cells);
    // Reserve up to 10 vertices per H3 cell. Never round an ID to a JS number.
    const offsets = new Uint32Array(ids.length + 1),
      vertices = new Float32Array(ids.length * 20);
    let p = 0;
    ids.forEach((id, i) => {
      offsets[i] = p;
      if (h3.getResolution(id) !== 6 || cells[id][0] < 3) throw Error("Invalid daily cell");
      for (const [lat, lon] of h3.cellToBoundary(id)) {
        vertices[p++] = lon;
        vertices[p++] = lat;
      }
    });
    offsets[ids.length] = p;
    const counts = packCounts(ids, cells, before || {}),
      tables = indexCounts(counts);
    postMessage({ ids, counts, tables, offsets, vertices, sources, hasPrevious: !!before }, [
      counts.buffer,
      offsets.buffer,
      vertices.buffer,
    ]);
  } catch (error) {
    postMessage({ error: error.message });
  }
};
