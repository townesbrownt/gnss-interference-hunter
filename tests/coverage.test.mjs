import { test } from "node:test";
import assert from "node:assert/strict";
import { packCounts, indexCounts, summary, share, eligible, survives } from "../site/coverage.mjs";

test("comparison needs both days, equal rates stay equal, high support survives capping", () => {
  const a = { a: [5, 1, 0, 1], b: [10, 2, 1, 0], c: [201, 50, 0, 0], d: [3, 3, 3, 0] };
  const b = { a: [10, 2, 1, 0], c: [150, 5, 0, 0], d: [3, 0, 0, 0], e: [33, 5, 1, 1] };
  const c = packCounts(Object.keys(a), a, b),
    tables = indexCounts(c);
  assert.deepEqual(summary(tables, 3, 1, false), [4, 4]);
  assert.deepEqual(summary(tables, 3, 1, true), [3, 2]);
  assert.deepEqual(summary(tables, 5, 2, true), [2, 0]);
  assert.deepEqual(summary(tables, 5, 3, true), [2, 1]);
  assert.deepEqual(summary(tables, 100, 1, true), [1, 1]);
  assert.equal(eligible(c, 8, 3, true), false);
  assert.equal(share(c, 0, 1, true), 0);
  assert.equal(share(c, 0, 2, true), -0.1);
  assert.deepEqual(summary(indexCounts(new Uint32Array()), 3, 1, false), [0, 0]);
});

test("one relabel per day must not be enough to erase a highlighted change", () => {
  const a = { a: [10, 4], b: [10, 5], c: [5, 0], d: [5, 0] };
  const b = { a: [5, 1], b: [5, 1], c: [10, 4], d: [10, 3] };
  const c = packCounts(Object.keys(a), a, b);
  assert.deepEqual(
    [0, 8, 16, 24].map(i => survives(c, i, 1)),
    [false, false, true, false]
  );
  assert.deepEqual(summary(indexCounts(c), 3, 1, true, true), [4, 0]);
  c[9] = 6;
  assert.deepEqual(summary(indexCounts(c), 3, 1, true, true), [4, 1]);
});

test("sensitivity agrees with explicit one-aircraft changes on small samples", () => {
  for (let n = 3; n <= 16; n++)
    for (let b = 3; b <= 16; b++) {
      for (let a = 0; a <= n; a++)
        for (let p = 0; p <= b; p++) {
          const direction = Math.sign(a * b - p * n);
          let stable = direction !== 0;
          for (let u = Math.max(0, a - 1); u <= Math.min(n, a + 1); u++) {
            for (let v = Math.max(0, p - 1); v <= Math.min(b, p + 1); v++) {
              if (Math.sign(u * b - v * n) !== direction) stable = false;
            }
          }
          assert.equal(survives([n, a, 0, 0, b, p, 0, 0], 0, 1), stable);
        }
    }
});
