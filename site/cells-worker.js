// Turns the packed grid into GeoJSON for the street view, away from the page, so switching never freezes it.
onmessage = ({ data: { vertices: v, offsets: o, counts: c } }) => {
  const features = [];
  for (let z = 0; z < o.length - 1; z++) {
    const ring = [];
    for (let j = o[z]; j < o[z + 1]; j += 2) ring.push([v[j], v[j + 1]]);
    ring.push(ring[0]);
    const [n, a, j, s, N, A, J, S] = c.subarray(8 * z, 8 * z + 8);
    features.push({
      type: "Feature",
      properties: { n, a, j, s, N, A, J, S },
      geometry: { type: "Polygon", coordinates: [ring] },
    });
  }
  postMessage(new Blob([JSON.stringify({ type: "FeatureCollection", features })], { type: "application/json" }));
};
