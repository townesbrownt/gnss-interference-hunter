"""Time extraction twice vs once on an existing private day. Emit only timings and row counts."""

import argparse
from pathlib import Path
from statistics import median
from time import perf_counter

from gnss_hunter.detect import detect, events_and_points, mlat_file, points
from gnss_hunter.ingest import be_gentle, check_disk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parquet", type=Path)
    path = parser.parse_args().parquet
    be_gentle()
    check_disk(path.parent, 2)
    ref = mlat_file(path)
    times = [[], []]
    for i in range(3):
        results = {}
        for shared in ([0, 1] if i % 2 == 0 else [1, 0]):
            t = perf_counter()
            results[shared] = (events_and_points(path, ref) if shared else (detect(path, ref), points(path, ref)))
            times[shared].append(perf_counter() - t)
        for a, b, key in zip(results[0], results[1], ["event_no", "ts"]):
            order = [("icao", "ascending"), (key, "ascending")]
            left, right = a.sort_by(order), b.sort_by(order)
            if not left.equals(right):
                different = [k for k in left.column_names if not left[k].equals(right[k])]
                raise RuntimeError(f"Mismatch for {key} in columns {different}, sizes {len(a)}, {len(b)}")
        print("Verified event and point counts:", *(len(a) for a in results[0]), flush=True)
    old, new = map(median, times)
    print(f"Median extraction, MLAT={bool(ref)}: {old:.3f} -> {new:.3f} s ({old/new:.2f}x)")


if __name__ == "__main__":
    main()
