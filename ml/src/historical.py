"""
Historical context per segment (report 6.3.3).

Observations are grouped by directed segment, day (7 weekdays, or weekday/weekend) and a
time-of-day interval. For a segment and an entry time the historical duration is taken from
the first level that has enough observations:

  level 0  mean duration of the segment in that day + time interval   (count >= min_count)
  level 1  overall mean duration of the segment                        (count >= min_count)
  level 2  segment length / historical average speed of its road type
  level 3  segment length / fixed average speed (overall historical average)

Interval width, day grouping and min_count are chosen on the validation data (tune()).
"""
from __future__ import annotations

import json

import numpy as np

import config
from data_access import RoadNetwork
from preparation import Traversals, local_time_parts

N_LEVELS = 4


class HistoricalLookup:
    def __init__(self, net: RoadNetwork, day_mode="dow", interval_min=60, min_count=3):
        self.net = net
        self.day_mode, self.interval_min, self.min_count = day_mode, int(interval_min), int(min_count)
        self.n_days = 7 if day_mode == "dow" else 2
        self.per_day = 1440 // self.interval_min
        self.n_slots = self.n_days * self.per_day

    # ------------------------------------------------------------------ fitting
    def slot_of(self, ts):
        minute, weekday = local_time_parts(ts)
        day = weekday if self.day_mode == "dow" else (weekday >= 5).astype(np.int64)
        return day * self.per_day + minute // self.interval_min

    def fit(self, trav: Traversals):
        seg, dur = trav.segment.astype(np.int64), trav.duration
        keys = seg * self.n_slots + self.slot_of(trav.entry_ts)
        self.keys, inv = np.unique(keys, return_inverse=True)
        self.key_sum = np.bincount(inv, weights=dur)
        self.key_cnt = np.bincount(inv).astype(np.int64)
        E = self.net.n_edges
        self.seg_sum = np.bincount(seg, weights=dur, minlength=E)
        self.seg_cnt = np.bincount(seg, minlength=E).astype(np.int64)
        length = self.net.length[seg]
        cls = self.net.road_class[seg].astype(np.int64)
        C = len(config.HIGHWAY_CLASSES)
        cl_len = np.bincount(cls, weights=length, minlength=C)
        cl_dur = np.bincount(cls, weights=dur, minlength=C)
        self.class_speed = np.where(cl_dur > 0, cl_len / np.maximum(cl_dur, 1e-9), np.nan)
        self.fixed_speed = float(length.sum() / dur.sum())  # m/s
        return self

    # ------------------------------------------------------------------ lookup
    def lookup(self, seg, ts, own_duration=None):
        """
        Returns (historical duration s, fallback level 0-3, slot count, segment count).
        own_duration: for training rows, the row's own duration is removed from the sums
        (leave-one-out), so a training example never sees its own target.
        """
        seg = np.asarray(seg, dtype=np.int64)
        keys = seg * self.n_slots + self.slot_of(ts)
        idx = np.searchsorted(self.keys, keys)
        idx_c = np.minimum(idx, len(self.keys) - 1)
        found = self.keys[idx_c] == keys
        s1 = np.where(found, self.key_sum[idx_c], 0.0)
        c1 = np.where(found, self.key_cnt[idx_c], 0)
        s2, c2 = self.seg_sum[seg].copy(), self.seg_cnt[seg].copy()
        if own_duration is not None:
            s1, c1 = s1 - own_duration, c1 - 1
            s2, c2 = s2 - own_duration, c2 - 1
        L = self.net.length[seg]
        v3 = L / self.class_speed[self.net.road_class[seg]]
        v4 = L / self.fixed_speed
        level = np.where(c1 >= self.min_count, 0,
                         np.where(c2 >= self.min_count, 1, np.where(np.isfinite(v3), 2, 3)))
        value = np.select(
            [level == 0, level == 1, level == 2],
            [s1 / np.maximum(c1, 1), s2 / np.maximum(c2, 1), v3], default=v4)
        return value, level, np.maximum(c1, 0), np.maximum(c2, 0)

    # ------------------------------------------------------------------ storage
    def save(self, path):
        np.savez_compressed(
            path, keys=self.keys, key_sum=self.key_sum, key_cnt=self.key_cnt, seg_sum=self.seg_sum,
            seg_cnt=self.seg_cnt, class_speed=self.class_speed, fixed_speed=self.fixed_speed,
            settings=json.dumps({"day_mode": self.day_mode, "interval_min": self.interval_min,
                                 "min_count": self.min_count}))

    @classmethod
    def load(cls, path, net):
        z = np.load(path)
        h = cls(net, **json.loads(str(z["settings"])))
        for k in ["keys", "key_sum", "key_cnt", "seg_sum", "seg_cnt", "class_speed"]:
            setattr(h, k, z[k])
        h.fixed_speed = float(z["fixed_speed"])
        return h


def tune(net, train: Traversals, valid: Traversals, log=print):
    """Grid search of day grouping x interval x min_count on validation MAE (seconds per segment)."""
    results = []
    for day_mode in config.HIST_DAY_MODES:
        for interval in config.HIST_INTERVALS_MIN:
            h = HistoricalLookup(net, day_mode, interval).fit(train)
            for mc in config.HIST_MIN_COUNTS:
                h.min_count = mc
                pred, level, _, _ = h.lookup(valid.segment, valid.entry_ts)
                mae = float(np.mean(np.abs(pred - valid.duration)))
                results.append({"day_mode": day_mode, "interval_min": interval, "min_count": mc,
                                "valid_MAE_s": mae, "share_level0": float(np.mean(level == 0))})
                log(f"  hist {day_mode:8s} {interval:4d} min  min_count {mc:2d}: MAE {mae:6.2f} s, "
                    f"{100 * results[-1]['share_level0']:.0f}% from segment+time group")
    best = min(results, key=lambda r: r["valid_MAE_s"])
    return best, results
