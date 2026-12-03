"""
Training step 1: Data Preparation (report 6.3.1 and 6.3.4).

Trip window: road_points describes the taxi's whole matched movement and continues before the
trip's start and after its end (on average 2.2 segments are entered after the trip has ended).
Each trip is therefore trimmed to the segments whose time interval overlaps [start, end]; the
first and last kept segments are the ones containing the start and end points. Without this,
segments driven after one trip would also be counted again as part of the taxi's next trip.

Cleaning rules, applied per trip:
  - duplicate trips (same departure, arrival and segment sequence) are kept once
  - segment ids that are not in the road network          -> trip removed
  - consecutive segments that are not connected (v != u)   -> trip removed ("disconnected match")
  - entry timestamps that do not increase                  -> trip removed
  - non-positive travel time                               -> trip removed
Rules per segment traversal (used as training observations):
  - only interior segments: the first and last segment are only partly driven
  - non-positive or non-finite duration                    -> not used
  - implausible speed (> config.MAX_PLAUSIBLE_SPEED_MS)     -> not used
  - long durations are KEPT (they can be real congestion)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

import config
from data_access import RoadNetwork, TripBatch


def local_time_parts(ts):
    """minute of day (0..1439) and weekday (Monday=0) in Beijing local time."""
    local = np.asarray(ts, dtype=np.float64) + config.TS_TO_LOCAL_OFFSET_S
    minute = ((local % 86400) // 60).astype(np.int64)
    weekday = (((local // 86400) + 3) % 7).astype(np.int64)  # 1970-01-01 was a Thursday
    return minute, weekday


def trim_to_trip_window(trips: TripBatch):
    """Keep only the segments whose [entry, exit) interval overlaps the trip's [start, end]."""
    counts = np.diff(trips.edge_ptr)
    trip_of = np.repeat(np.arange(trips.n), counts)
    enter, exit_ = trips.edge_enter, trips.edge_enter + trips.edge_dur
    keep = (enter < trips.end_ts[trip_of]) & (exit_ > trips.start_ts[trip_of])
    new_counts = np.bincount(trip_of[keep], minlength=trips.n)
    t = TripBatch(
        dataset=trips.dataset, start_ts=trips.start_ts, end_ts=trips.end_ts,
        start_off=trips.start_off, end_off=trips.end_off,
        edge_ptr=np.concatenate([[0], np.cumsum(new_counts)]).astype(np.int64),
        edge_id=trips.edge_id[keep], edge_enter=trips.edge_enter[keep], edge_dur=trips.edge_dur[keep])
    return t, int((~keep).sum())


class WindowTrimmer:
    """Applies trim_to_trip_window chunk by chunk while reading and counts what it drops."""

    def __init__(self):
        self.dropped = 0

    def __call__(self, batch):
        batch, dropped = trim_to_trip_window(batch)
        self.dropped += dropped
        return batch


def clean_trips(trips: TripBatch, net: RoadNetwork, already_trimmed=None):
    """
    Returns the cleaned trips and a dict with how many trips each rule removed.
    already_trimmed: number of segments dropped by WindowTrimmer while reading (None = trim here).
    """
    report = {"trips_in": int(trips.n)}
    if already_trimmed is None:
        trips, already_trimmed = trim_to_trip_window(trips)
    report["segments_outside_trip_window_dropped"] = int(already_trimmed)
    counts = np.diff(trips.edge_ptr)
    trip_of = np.repeat(np.arange(trips.n), counts)
    first = np.zeros(len(trips.edge_id), dtype=bool)
    first[trips.edge_ptr[:-1]] = True

    unknown = (trips.edge_id < 0) | (trips.edge_id >= net.n_edges)
    bad_unknown = np.bincount(trip_of[unknown], minlength=trips.n) > 0
    e = np.where(unknown, 0, trips.edge_id)
    disconnected = np.zeros(len(e), dtype=bool)
    disconnected[1:] = (net.edge_v[e[:-1]] != net.edge_u[e[1:]]) & ~first[1:]
    bad_disc = np.bincount(trip_of[disconnected], minlength=trips.n) > 0
    nonincr = np.zeros(len(e), dtype=bool)
    nonincr[1:] = (np.diff(trips.edge_enter) <= 0) & ~first[1:]
    bad_time = np.bincount(trip_of[nonincr], minlength=trips.n) > 0
    bad_tt = ~(trips.travel_time >= config.MIN_TRIP_SECONDS)
    bad_empty = counts == 0

    # duplicates: identical departure, arrival, length and first/last segment
    last_edge = trips.edge_id[np.maximum(trips.edge_ptr[1:] - 1, 0)]
    key = np.column_stack([trips.start_ts, trips.end_ts, counts, trips.edge_id[trips.edge_ptr[:-1].clip(max=len(e) - 1)], last_edge])
    _, first_idx = np.unique(key, axis=0, return_index=True)
    dup = np.ones(trips.n, dtype=bool)
    dup[first_idx] = False

    report.update({
        "removed_unknown_segment": int(bad_unknown.sum()),
        "removed_disconnected": int((bad_disc & ~bad_unknown).sum()),
        "removed_non_increasing_time": int(bad_time.sum()),
        "removed_non_positive_travel_time": int(bad_tt.sum()),
        "removed_empty": int(bad_empty.sum()),
        "removed_duplicate": int(dup.sum()),
    })
    keep = ~(bad_unknown | bad_disc | bad_time | bad_tt | bad_empty | dup)
    report["trips_out"] = int(keep.sum())
    return trips.subset(keep), report


def split_trips(trips: TripBatch, mode="files"):
    """
    files:         the DRPK files as named: traj_train_100 -> train, traj_valid -> valid,
                   traj_test -> test (the default)
    chronological: by departure date (config.SPLIT_*); comparison option
    random:        the same trips assigned at random, with exactly the same subset sizes as the
                   chronological split, so the two differ ONLY in how trips are assigned
                   (used for the comparison/reflection, not for the deployed model)
    Returns a dict name -> boolean mask over trips.
    """
    day = np.floor((trips.start_ts + config.TS_TO_LOCAL_OFFSET_S) / 86400)
    v = np.datetime64(config.SPLIT_VALID_START).astype("datetime64[D]").astype(np.int64)
    t = np.datetime64(config.SPLIT_TEST_START).astype("datetime64[D]").astype(np.int64)
    chrono = {"train": day < v, "valid": (day >= v) & (day < t), "test": day >= t}
    if mode == "files":
        return {"train": trips.dataset == 0, "valid": trips.dataset == 1, "test": trips.dataset == 2}
    if mode == "chronological":
        return chrono
    if mode == "random":
        order = np.random.default_rng(config.RANDOM_SEED).permutation(trips.n)
        n_tr, n_va = int(chrono["train"].sum()), int(chrono["valid"].sum())
        out = {k: np.zeros(trips.n, dtype=bool) for k in chrono}
        out["train"][order[:n_tr]] = True
        out["valid"][order[n_tr:n_tr + n_va]] = True
        out["test"][order[n_tr + n_va:]] = True
        return out
    raise ValueError(mode)


@dataclass
class Traversals:
    """Usable segment traversals (training observations)."""
    segment: np.ndarray   # (N,) fid
    entry_ts: np.ndarray  # (N,)
    duration: np.ndarray  # (N,) seconds (the target)


def interior_traversals(trips: TripBatch, net: RoadNetwork):
    """Returns Traversals plus counts of what was excluded."""
    M = len(trips.edge_id)
    interior = np.ones(M, dtype=bool)
    interior[trips.edge_ptr[:-1]] = False
    interior[np.maximum(trips.edge_ptr[1:] - 1, 0)] = False
    dur = trips.edge_dur
    length = net.length[trips.edge_id]
    finite_pos = np.isfinite(dur) & (dur > 0)
    speed = np.divide(length, dur, out=np.full(M, np.inf), where=finite_pos)
    plausible = speed <= config.MAX_PLAUSIBLE_SPEED_MS
    ok = interior & finite_pos & plausible & (length > 0)
    info = {
        "interior_traversals": int(interior.sum()),
        "excluded_non_positive_duration": int((interior & ~finite_pos).sum()),
        "excluded_implausible_speed": int((interior & finite_pos & ~plausible).sum()),
        "used_traversals": int(ok.sum()),
    }
    return Traversals(trips.edge_id[ok], trips.edge_enter[ok], dur[ok].astype(np.float64)), info


def route_fractions(trips: TripBatch, net: RoadNetwork):
    """Driven fraction of every segment of every trip (partial first/last segment)."""
    counts = np.diff(trips.edge_ptr)
    trip_of = np.repeat(np.arange(trips.n), counts)
    pos = np.arange(len(trips.edge_id)) - trips.edge_ptr[trip_of]
    first, last = pos == 0, pos == counts[trip_of] - 1
    L = np.maximum(net.length[trips.edge_id], 1e-9)
    s = np.clip(trips.start_off[trip_of] / L, 0, 1)
    e = np.clip(trips.end_off[trip_of] / L, 0, 1)
    frac = np.ones(len(L))
    frac = np.where(first & ~last, 1 - s, frac)
    frac = np.where(last & ~first, e, frac)
    frac = np.where(first & last, np.abs(e - s), frac)
    return frac
