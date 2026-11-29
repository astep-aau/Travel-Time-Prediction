"""
Route-level features for the travel-time model.

A route = sequence of edge fids + offset on the first edge + offset on the last edge
+ departure time. The same function is used for
  - training trips (their map-matched edge sequence, leave-one-out profile)
  - evaluation trips (map-matched sequence, full profile)
  - prediction (route from the route-finding algorithm, full profile)
"""
from __future__ import annotations

import numpy as np

from preprocessing import TS_TO_LOCAL_OFFSET_S, HIGHWAY_CLASSES, N_CLASSES, RoadNetwork, local_hour_weekday, time_slot

FEATURE_NAMES = (
    ["hist_time_slot", "hist_time_static", "class_time_slot", "length_m", "n_edges",
     "n_intersections", "straight_dist_m", "detour_ratio", "first_part_m", "last_part_m",
     "coverage", "mean_lanes", "hour_sin", "hour_cos", "hour", "weekday", "is_weekend"]
    + [f"share_{c}" for c in HIGHWAY_CLASSES]
)


def haversine_m(lonlat_a, lonlat_b):
    a = np.radians(np.asarray(lonlat_a, dtype=np.float64))
    b = np.radians(np.asarray(lonlat_b, dtype=np.float64))
    dlon, dlat = b[..., 0] - a[..., 0], b[..., 1] - a[..., 1]
    h = np.sin(dlat / 2) ** 2 + np.cos(a[..., 1]) * np.cos(b[..., 1]) * np.sin(dlon / 2) ** 2
    return 2 * 6371000.0 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


def covered_lengths(net: RoadNetwork, edge_ptr, edge_id, start_off, end_off):
    """Metres actually driven on each flat edge entry (partial first/last edge)."""
    counts = np.diff(edge_ptr)
    trip = np.repeat(np.arange(len(counts)), counts)
    pos = np.arange(len(edge_id)) - edge_ptr[trip]
    first, last = pos == 0, pos == counts[trip] - 1
    L = net.edge_length[edge_id]
    so = np.clip(start_off[trip], 0, L)
    eo = np.clip(end_off[trip], 0, L)
    cov = L.copy()
    cov = np.where(first & ~last, L - so, cov)
    cov = np.where(last & ~first, eo, cov)
    cov = np.where(first & last, np.abs(eo - so), cov)
    return cov, trip, first, last


def build_features(net, pace_fn, class_slot_pace, edge_ptr, edge_id, start_off, end_off,
                   dep_ts, origin_lonlat, dest_lonlat):
    """
    pace_fn(edges, slots) -> (pace s/m, obs count, edge mean pace s/m), vectorised.
    Returns X (T, F) float32 and the slot-aware historical baseline time (T,).
    """
    edge_id = np.asarray(edge_id, dtype=np.int64)
    edge_ptr = np.asarray(edge_ptr, dtype=np.int64)
    T = len(edge_ptr) - 1
    cov, trip, first, last = covered_lengths(net, edge_ptr, edge_id, np.asarray(start_off, float),
                                             np.asarray(end_off, float))
    dep_ts = np.asarray(dep_ts, dtype=np.float64)
    slot_trip = time_slot(dep_ts)
    slot = slot_trip[trip]
    pace, cnt, epace = pace_fn(edge_id, slot)
    cls = net.edge_class[edge_id].astype(np.int64)

    def per_trip(w):
        return np.bincount(trip, weights=w, minlength=T)

    length = per_trip(cov)
    safe_len = np.maximum(length, 1.0)
    t_slot = per_trip(cov * pace)
    t_static = per_trip(cov * epace)
    t_class = per_trip(cov * class_slot_pace[cls, slot])
    n_edges = np.diff(edge_ptr).astype(np.float64)
    inter = per_trip(((net.node_street_count[net.edge_v[edge_id]] >= 3) & ~last).astype(np.float64))
    straight = haversine_m(origin_lonlat, dest_lonlat)
    detour = length / np.maximum(straight, 50.0)
    first_part = per_trip(np.where(first, cov, 0.0))
    last_part = per_trip(np.where(last & ~first, cov, 0.0))
    coverage = per_trip(cov * (cnt >= 3)) / safe_len
    lanes = net.edge_lanes[edge_id].astype(np.float64)
    has_l = ~np.isnan(lanes)
    lane_w = per_trip(np.where(has_l, cov, 0.0))
    mean_lanes = np.where(lane_w > 0, per_trip(np.where(has_l, cov * lanes, 0.0)) / np.maximum(lane_w, 1e-9), np.nan)
    hour_f = ((dep_ts + TS_TO_LOCAL_OFFSET_S) % 86400) / 3600.0
    _, weekday = local_hour_weekday(dep_ts)
    shares = np.bincount(trip * N_CLASSES + cls, weights=cov, minlength=T * N_CLASSES).reshape(T, N_CLASSES)
    shares /= safe_len[:, None]

    X = np.column_stack([
        t_slot, t_static, t_class, length, n_edges, inter, straight, detour, first_part, last_part,
        coverage, mean_lanes, np.sin(2 * np.pi * hour_f / 24), np.cos(2 * np.pi * hour_f / 24),
        hour_f, weekday, (weekday >= 5).astype(float), shares,
    ]).astype(np.float32)
    return X, t_slot
