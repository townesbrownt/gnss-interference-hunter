// Regions, orientation cities and wording shared by both map views.
export const REGIONS = {
  baltic: { name: "Baltic", box: [14, 52.5, 34, 63] },
  black_sea: { name: "Black Sea", box: [27, 40.5, 42, 48] },
  east_med: { name: "Eastern Mediterranean", box: [25, 29, 37, 37.5] },
  middle_east: { name: "Middle East", box: [37, 24, 60, 40] },
};
// Approximate positions, most useful first: a label that would overlap an earlier one is skipped.
export const CITIES = [
  ["Stockholm", 18.07, 59.33],
  ["Riga", 24.11, 56.95],
  ["Helsinki", 24.94, 60.17],
  ["Kaliningrad", 20.51, 54.71],
  ["Vilnius", 25.28, 54.69],
  ["Gdańsk", 18.65, 54.35],
  ["Tallinn", 24.75, 59.44],
  ["Minsk", 27.56, 53.9],
  ["St Petersburg", 30.31, 59.94],
  ["Warsaw", 21.01, 52.23],
  ["Berlin", 13.4, 52.52],
  ["Copenhagen", 12.57, 55.68],
  ["Pskov", 28.33, 57.82],
  ["Visby", 18.3, 57.64],
  ["Turku", 22.27, 60.45],
  ["Petrozavodsk", 34.36, 61.79],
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
export const KM_PER_DEG = 111.195;

// Rough wording for a published source, from the middle of its coarse cell. Nothing finer exists in the public files.
export function place([lat, lon]) {
  const near = CITIES.map(([name, lo, la]) => {
    const x = (lon - lo) * KM_PER_DEG * Math.cos((la * Math.PI) / 180),
      y = (lat - la) * KM_PER_DEG;
    const dir = ["E", "NE", "N", "NW", "W", "SW", "S", "SE"][(Math.round(Math.atan2(y, x) / (Math.PI / 4)) + 8) % 8];
    return { name, km: Math.hypot(x, y), dir };
  }).reduce((a, b) => (b.km < a.km ? b : a));
  return near.km < 15 ? `Near ${near.name}` : `About ${Math.round(near.km / 10) * 10} km ${near.dir} of ${near.name}`;
}

export const date = (day, options = { day: "numeric", month: "short", year: "numeric" }) =>
  new Date(day + "T00:00:00Z").toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });
