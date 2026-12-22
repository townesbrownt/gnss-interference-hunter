"""Distances, radio horizon and unit constants shared by detection, fitting and the synthetic tests."""

import numpy as np

EARTH_KM = 6371
KM_PER_DEG = 111.195  # of latitude
FT = 0.3048

# The same great-circle distance as ground_km, as a DuckDB macro
KM_MACRO = f"""create or replace macro km(la1, lo1, la2, lo2) as
    2 * {EARTH_KM} * asin(sqrt(pow(sin(radians(la2 - la1) / 2), 2)
        + cos(radians(la1)) * cos(radians(la2)) * pow(sin(radians(lo2 - lo1) / 2), 2)))"""


def ground_km(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(a))


def horizon_km(h_jammer_m, h_aircraft_m):
    """Radio horizon over a 4/3 earth, heights in metres."""
    return 4.12 * (np.sqrt(np.maximum(h_jammer_m, 0)) + np.sqrt(np.maximum(h_aircraft_m, 0)))
