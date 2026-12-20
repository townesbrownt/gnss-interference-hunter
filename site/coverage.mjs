// Public cells contain [seen, affected, jamming, spoofing]. Never infer an unknown count by
// subtraction. An aircraft with multiple events can appear in more than one category.
export const MAX_SUPPORT = 100;
export const STRIDE = 8;

export function packCounts(ids, cells, previous = {}) {
  const counts = new Uint32Array(ids.length * STRIDE);
  ids.forEach((id, i) => {
    counts.set(cells[id], STRIDE * i);
    if (previous[id]) counts.set(previous[id], STRIDE * i + 4);
  });
  return counts;
}

// A cell contributes to every cutoff up to the aircraft count (smaller count for comparisons).
// Compute suffix sums once. Column zero counts eligible cells, others count positive cells or increases.
export function indexCounts(counts) {
  const tables = Array.from({ length: 3 }, () => new Uint32Array(4 * (MAX_SUPPORT + 1)));
  for (let i = 0; i < counts.length; i += STRIDE) {
    const n = counts[i],
      b = counts[i + 4];
    const day = Math.min(n, MAX_SUPPORT) * 4,
      both = Math.min(n, b, MAX_SUPPORT) * 4;
    tables[0][day]++;
    if (both) {
      tables[1][both]++;
      tables[2][both]++;
    }
    for (let k = 1; k <= 3; k++) {
      if (counts[i + k]) tables[0][day + k]++;
      if (both && counts[i + k] * b > counts[i + 4 + k] * n) {
        tables[1][both + k]++;
        if (survives(counts, i, k)) tables[2][both + k]++;
      }
    }
  }
  for (const table of tables) {
    for (let j = table.length - 5; j >= 0; j--) table[j] += table[j + 4];
  }
  return tables;
}

export function summary(tables, threshold, kind, compare, stress = false) {
  const t = tables[compare ? (stress ? 2 : 1) : 0],
    p = threshold * 4;
  return [t[p], t[p + kind]];
}

export function share(counts, i, k, compare) {
  return counts[i + k] / counts[i] - (compare ? counts[i + 4 + k] / counts[i + 4] : 0);
}

// Could changing one aircraft's classification on each date erase the direction of change?
// Exact integer comparison against 1/n + 1/b. This is a sensitivity check, not a confidence interval.
export function survives(counts, i, k) {
  const n = counts[i],
    b = counts[i + 4];
  return Math.abs(counts[i + k] * b - counts[i + 4 + k] * n) > n + b;
}

export function eligible(counts, i, min, compare) {
  return counts[i] >= min && (!compare || counts[i + 4] >= min);
}
