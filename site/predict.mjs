import { coastline, paintLayer } from "./render.mjs";

// No network or storage. The main thread sends only the selected public grid.
const surface = new OffscreenCanvas(1, 1);
let land, grid;
self.onmessage = ({ data }) => {
  if (data.polygons) land = coastline(data.polygons);
  if (data.grid) grid = data.grid;
  if (!data.options) return;
  const result = paintLayer(surface, land, grid, data.options);
  result.layer = surface.transferToImageBitmap();
  self.postMessage({ epoch: data.epoch, result }, [result.layer]);
};
