"""
Historical travel-time profiles per road edge and time slot.

For every edge e and slot s (hour of day x weekday/weekend, Beijing time) we store the
mean pace (seconds per metre) observed in the historical trajectories.

Only interior edges of a trip are used: the first and last edge of a trip are only
partially driven, so their durations are not reliable.

Sparse cells are smoothed with an empirical-Bayes prior:
  class_pace[c]          road-class mean pace
  class_slot_pace[c, s]  road-class mean pace in slot s
  edge_pace[e]           edge mean pace, shrunk towards class_pace
  pace[e, s]             edge-slot mean pace, shrunk towards edge_pace[e] * slot_factor[c, s]
"""
from __future__ import annotations

import numpy as np

from preprocessing import N_CLASSES, N_SLOTS, RoadNetwork, TripBatch, time_slot

MIN_SPEED, MAX_SPEED = 0.3, 35.0  # m/s, clip for outliers


def interior_observations(batch: TripBatch, net: RoadNetwork):
    """Per flat edge entry: pace (s/m) for usable interior edges, NaN otherwise, and its slot."""
    M = len(batch.edge_id)
    usable = np.ones(M, dtype=bool)
    usable[batch.edge_ptr[:-1]] = False      # first edge of each trip
    usable[batch.edge_ptr[1:] - 1] = False   # last edge of each trip
    e = batch.edge_id
    valid_id = (e >= 0) & (e < net.n_edges)
    e_safe = np.where(valid_id, e, 0)
    length = net.edge_length[e_safe]
    usable &= valid_id & (length > 0) & (batch.edge_dur > 0)
    speed = np.divide(length, batch.edge_dur, out=np.zeros(M), where=batch.edge_dur > 0)
    pace = 1.0 / np.clip(speed, MIN_SPEED, MAX_SPEED)
    pace[~usable] = np.nan
    slot = time_slot(batch.edge_enter)
    return pace, slot


class ProfileBuilder:
    """Accumulates raw sums. Also used during training for leave-one-out features."""

    def __init__(self, net: RoadNetwork, prior_strength: float = 3.0):
        self.net = net
        self.m = prior_strength
        E = net.n_edges
        self.es_sum = np.zeros(E * N_SLOTS, dtype=np.float64)
        self.es_cnt = np.zeros(E * N_SLOTS, dtype=np.int32)
        self.e_sum = np.zeros(E, dtype=np.float64)
        self.e_cnt = np.zeros(E, dtype=np.int64)
        self.cs_sum = np.zeros(N_CLASSES * N_SLOTS, dtype=np.float64)
        self.cs_cnt = np.zeros(N_CLASSES * N_SLOTS, dtype=np.int64)
        self._finalized = False

    def add(self, batch: TripBatch):
        pace, slot = interior_observations(batch, self.net)
        ok = ~np.isnan(pace)
        e, s, p = batch.edge_id[ok].astype(np.int64), slot[ok], pace[ok]
        E = self.net.n_edges
        self.es_sum += np.bincount(e * N_SLOTS + s, weights=p, minlength=E * N_SLOTS)
        self.es_cnt += np.bincount(e * N_SLOTS + s, minlength=E * N_SLOTS).astype(np.int32)
        self.e_sum += np.bincount(e, weights=p, minlength=E)
        self.e_cnt += np.bincount(e, minlength=E)
        c = self.net.edge_class[e].astype(np.int64)
        self.cs_sum += np.bincount(c * N_SLOTS + s, weights=p, minlength=N_CLASSES * N_SLOTS)
        self.cs_cnt += np.bincount(c * N_SLOTS + s, minlength=N_CLASSES * N_SLOTS)
        self._finalized = False

    def _finalize_priors(self):
        m = self.m
        cs_sum = self.cs_sum.reshape(N_CLASSES, N_SLOTS)
        cs_cnt = self.cs_cnt.reshape(N_CLASSES, N_SLOTS)
        self.global_pace = cs_sum.sum() / max(cs_cnt.sum(), 1)
        self.class_pace = (cs_sum.sum(1) + m * self.global_pace) / (cs_cnt.sum(1) + m)
        self.class_slot_pace = (cs_sum + m * self.class_pace[:, None]) / (cs_cnt + m)
        self.slot_factor = self.class_slot_pace / self.class_pace[:, None]
        self._finalized = True

    def pace_at(self, e, s, own_pace=None, own_slot=None):
        """
        Smoothed pace for (edge, slot) pairs.
        own_pace/own_slot: the trip's own observation on that edge (NaN if none); it is
        removed from the sums, giving leave-one-out estimates for training trips.
        Returns (pace, edge-slot observation count, edge mean pace).
        """
        if not self._finalized:
            self._finalize_priors()
        m = self.m
        e = np.asarray(e, dtype=np.int64)
        s = np.asarray(s, dtype=np.int64)
        flat = e * N_SLOTS + s
        es_s, es_c = self.es_sum[flat].copy(), self.es_cnt[flat].astype(np.float64)
        e_s, e_c = self.e_sum[e].copy(), self.e_cnt[e].astype(np.float64)
        if own_pace is not None:
            has = ~np.isnan(own_pace)
            own = np.where(has, own_pace, 0.0)
            e_s -= own
            e_c -= has
            same = has & (own_slot == s)
            es_s -= np.where(same, own, 0.0)
            es_c -= same
        c = self.net.edge_class[e]
        edge_pace = (e_s + m * self.class_pace[c]) / (e_c + m)
        prior = edge_pace * self.slot_factor[c, s]
        pace = (es_s + m * prior) / (es_c + m)
        return pace, es_c, edge_pace

    def build(self) -> "EdgeProfile":
        if not self._finalized:
            self._finalize_priors()
        E = self.net.n_edges
        e = np.repeat(np.arange(E), N_SLOTS)
        s = np.tile(np.arange(N_SLOTS), E)
        pace, cnt, edge_pace = self.pace_at(e, s)
        return EdgeProfile(
            pace=pace.reshape(E, N_SLOTS).astype(np.float32),
            count=np.minimum(cnt, 65535).reshape(E, N_SLOTS).astype(np.uint16),
            edge_pace=edge_pace.reshape(E, N_SLOTS)[:, 0].astype(np.float32),
            class_slot_pace=self.class_slot_pace.astype(np.float32),
        )


class EdgeProfile:
    """Final smoothed profile used at prediction time."""

    def __init__(self, pace, count, edge_pace, class_slot_pace):
        self.pace = pace                    # (E, 48) s/m
        self.count = count                  # (E, 48) observations
        self.edge_pace = edge_pace          # (E,)    s/m
        self.class_slot_pace = class_slot_pace  # (C, 48)

    def pace_at(self, e, s):
        return self.pace[e, s].astype(np.float64), self.count[e, s].astype(np.float64), \
            self.edge_pace[e].astype(np.float64)

    def edge_times(self, net: RoadNetwork, slot: int):
        """Expected full traversal time (s) of every edge in the given slot."""
        return self.pace[:, slot].astype(np.float64) * net.edge_length

    def save(self, path):
        np.savez_compressed(path, pace=self.pace, count=self.count, edge_pace=self.edge_pace,
                            class_slot_pace=self.class_slot_pace)

    @classmethod
    def load(cls, path):
        z = np.load(path)
        return cls(z["pace"], z["count"], z["edge_pace"], z["class_slot_pace"])
