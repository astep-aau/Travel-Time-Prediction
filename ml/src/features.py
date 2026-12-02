"""
Training step 2: Feature Construction (report 6.3.2 and 6.3.4).

One example = one traversal of one directed segment at an (estimated) entry time.

Static:   segment length (m), speed limit (km/h) + missing indicator, road type (one-hot,
          unfamiliar types -> 'unknown')
Dynamic:  time of day as sin/cos of minute of day, day of week (one-hot)
History:  historical duration (6.3.3), log(1 + observations) for the segment+time group and for
          the segment, fallback level (one-hot)

Numerical features are standardised with training-set statistics; missing speed limits are
replaced by the training mean and flagged. The same fitted settings are applied at prediction.
"""
from __future__ import annotations

import json

import numpy as np

import config
from historical import N_LEVELS, HistoricalLookup
from preparation import local_time_parts

NUMERIC = ["length_m", "maxspeed_kmh", "hist_duration_s", "log_group_count", "log_segment_count",
           "tod_sin", "tod_cos"]
BINARY = (["maxspeed_missing"]
          + [f"road_{c}" for c in config.HIGHWAY_CLASSES]
          + [f"dow_{d}" for d in ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]]
          + [f"fallback_level_{k}" for k in range(N_LEVELS)])
FEATURE_NAMES = NUMERIC + BINARY


class SegmentFeatures:
    def __init__(self, hist: HistoricalLookup):
        self.hist = hist
        self.net = hist.net
        self.impute = None
        self.mean = None
        self.std = None

    def raw(self, seg, ts, own_duration=None):
        """Unscaled feature matrix and the historical duration (used as fallback)."""
        seg = np.asarray(seg, dtype=np.int64)
        n = len(seg)
        hval, level, c1, c2 = self.hist.lookup(seg, ts, own_duration)
        minute, weekday = local_time_parts(ts)
        angle = 2 * np.pi * minute / 1440.0
        ms = self.net.maxspeed[seg].astype(np.float64)
        X = np.zeros((n, len(FEATURE_NAMES)), dtype=np.float64)
        X[:, 0] = self.net.length[seg]
        X[:, 1] = ms
        X[:, 2] = hval
        X[:, 3] = np.log1p(c1)
        X[:, 4] = np.log1p(c2)
        X[:, 5] = np.sin(angle)
        X[:, 6] = np.cos(angle)
        b = len(NUMERIC)
        X[:, b] = np.isnan(ms)
        C = len(config.HIGHWAY_CLASSES)
        X[np.arange(n), b + 1 + self.net.road_class[seg]] = 1
        X[np.arange(n), b + 1 + C + weekday] = 1
        X[np.arange(n), b + 1 + C + 7 + level] = 1
        return X, hval

    def fit_scaler(self, X_raw):
        k = len(NUMERIC)
        ms = X_raw[:, 1]
        self.impute = float(np.nanmean(ms)) if np.isfinite(ms).any() else 50.0
        Xn = X_raw[:, :k].copy()
        Xn[:, 1] = np.where(np.isnan(ms), self.impute, ms)
        self.mean = Xn.mean(axis=0)
        self.std = np.where(Xn.std(axis=0) > 0, Xn.std(axis=0), 1.0)
        return self

    def transform(self, X_raw):
        k = len(NUMERIC)
        X = X_raw.copy()
        X[:, 1] = np.where(np.isnan(X[:, 1]), self.impute, X[:, 1])
        X[:, :k] = (X[:, :k] - self.mean) / self.std
        return X.astype(np.float32)

    def build(self, seg, ts, own_duration=None):
        X_raw, hval = self.raw(seg, ts, own_duration)
        return self.transform(X_raw), hval

    def to_json(self):
        return {"feature_names": FEATURE_NAMES, "numeric": NUMERIC, "impute_maxspeed": self.impute,
                "mean": self.mean.tolist(), "std": self.std.tolist()}

    @classmethod
    def from_json(cls, d, hist):
        f = cls(hist)
        if d["feature_names"] != FEATURE_NAMES:
            raise ValueError("Stored feature order does not match this code version")
        f.impute, f.mean, f.std = d["impute_maxspeed"], np.array(d["mean"]), np.array(d["std"])
        return f
