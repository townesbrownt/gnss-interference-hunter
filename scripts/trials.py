"""Shared by the *_eval.py scripts: run the real pipeline on a synthetic table, and score aircraft."""

import tempfile
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

from gnss_hunter.aggregate import region_day


def run_table(table, mlat=None):
    """(events, kept events, points) for an in-memory region-day table. Temporary files are removed."""
    with tempfile.TemporaryDirectory() as tmp:
        day, ref = Path(tmp) / "day.parquet", Path(tmp) / "mlat.parquet"
        pq.write_table(table, day)
        if mlat is not None:
            pq.write_table(mlat, ref)
        return region_day(day, ref if mlat is not None else None)


def aircraft_hit(table, hit, at_least):
    """Aircraft with at least this many points marked in the boolean array hit."""
    counts = Counter(a for a, h in zip(table.column("icao").to_pylist(), hit) if h)
    return {a for a, n in counts.items() if n >= at_least}


def pooled(rows, trials):
    """rows: (truth, detected, both) aircraft counts per trial."""
    t, d, h = (sum(r[i] for r in rows) for i in range(3))
    return f"pooled over {trials} trials: recall {h / max(t, 1):.3f}, precision {h / max(d, 1):.3f} (truth {t}, detected {d})"
