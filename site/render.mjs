import { eligible, share, survives, STRIDE } from "./coverage.mjs";

export const dayScale = [
  ["0%", "#8eb9aa"],
  [">0–5%", "#047a6b"],
  ["5–15%", "#e9ae32"],
  ["15–30%", "#ed642d"],
  ["30–60%", "#be351e"],
  ["≥60%", "#66202a"],
];
export const deltaScale = [
  ["≤−10", "#175565"],
  ["Decrease", "#55a7a3"],
  ["Equal", "#b6bfaf"],
  ["Increase", "#e78242"],
  ["≥+10", "#a82c1a"],
];

export function coastline(polygons) {
  const land = new Path2D();
  for (const poly of polygons)
    for (const ring of poly) {
      land.moveTo(ring[0], ring[1]);
      for (let i = 2; i < ring.length; i += 2) land.lineTo(ring[i], ring[i + 1]);
      land.closePath();
    }
  return land;
}

// Both the visible fallback and speculative worker use the same projection and filters.
export function paintLayer(layer, land, grid, { p, ratio, width, height, zoom, k, cutoff, both, strict, rings }) {
  const ctx = layer.getContext("2d", { alpha: false, willReadFrequently: true });
  const padX = Math.min(320, Math.ceil(width * 0.4)),
    padY = Math.min(260, Math.ceil(height * 0.4));
  const layerWidth = width + padX * 2,
    layerHeight = height + padY * 2;
  const density = Math.min(ratio, Math.sqrt(4000000 / (layerWidth * layerHeight)));
  const w = Math.ceil(layerWidth * density),
    h = Math.ceil(layerHeight * density);
  if (layer.width !== w) layer.width = w;
  if (layer.height !== h) layer.height = h;
  const { x, y } = p,
    ox = p.ox + padX,
    oy = p.oy + padY,
    X = lon => ox + x * lon,
    Y = lat => oy - y * lat;
  ctx.setTransform(density, 0, 0, density, 0, 0);
  ctx.fillStyle = "#bcd8d0";
  ctx.fillRect(0, 0, layerWidth, layerHeight);
  ctx.save();
  ctx.transform(x / 1000, 0, 0, -y / 1000, ox, oy);
  ctx.fillStyle = "#f1ecd9";
  ctx.strokeStyle = "#77978a";
  ctx.lineWidth = 800 / y;
  ctx.fill(land, "evenodd");
  ctx.stroke(land);
  ctx.restore();

  const step = zoom >= 4 ? 1 : 5;
  ctx.beginPath();
  for (let i = -30; i < 95; i += step) {
    ctx.moveTo(X(i), 0);
    ctx.lineTo(X(i), layerHeight);
  }
  for (let i = 0; i < 80; i += step) {
    ctx.moveTo(0, Y(i));
    ctx.lineTo(layerWidth, Y(i));
  }
  ctx.lineWidth = 0.65;
  ctx.strokeStyle = "#36584c50";
  ctx.setLineDash([2, 4]);
  ctx.stroke();
  ctx.setLineDash([]);

  if (grid) {
    const { vertices: v, offsets: o, counts: c } = grid;
    const scale = both ? deltaScale : dayScale;
    const paths = scale.map(() => []);
    for (let z = 0; z < o.length - 1; z++) {
      const i = z * STRIDE;
      if (!eligible(c, i, cutoff, both)) continue;
      const start = o[z],
        px = X(v[start]),
        py = Y(v[start + 1]),
        margin = y * 0.15;
      if (px < -margin || px > layerWidth + margin || py < -margin || py > layerHeight + margin) continue;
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
      // Bound fill complexity even when thousands of neighboring cells share a color.
      const group = paths[bin];
      if (!group.length || group.at(-1).size === 64) group.push({ path: new Path2D(), size: 0 });
      const batch = group.at(-1);
      batch.size++;
      const path = batch.path;
      path.moveTo(px, py);
      for (let j = start + 2; j < o[z + 1]; j += 2) path.lineTo(X(v[j]), Y(v[j + 1]));
      path.closePath();
    }
    paths.forEach((group, i) => {
      for (const { path } of group) {
        ctx.fillStyle = scale[i][1];
        ctx.fill(path);
        if (zoom > 3) {
          ctx.strokeStyle = "#f4efe280";
          ctx.lineWidth = 0.6;
          ctx.stroke(path);
        }
      }
    });
    if (rings && grid.sources) {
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
  return { layer, y, ox, oy, padX, padY, density, w, h, step };
}
