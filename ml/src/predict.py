"""
Travel Time Prediction: Computation (Feature Builder + Segment Predictor, report 4.2.4).

Input is the route found by the C# route planner: segments in driving order, each with the
driven part of the segment as fractions (0 = start, 1 = end), plus the departure time.
Output is the predicted total travel time. Loads the model set in models/LATEST.

  python predict.py                     runs an example route
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import joblib
import numpy as np

import config
import models as M
from data_access import RoadNetwork
from features import SegmentFeatures
from historical import HistoricalLookup
from route import predict_routes

BEIJING = timezone(timedelta(hours=8))


def to_dataset_clock(departure) -> float:
    """
    Departure time -> the dataset's clock (Beijing wall-clock time stored as unix seconds).
    None = now. A time without timezone is read as Beijing time; one with a timezone is
    converted to Beijing time first.
    """
    if departure is None:
        departure = datetime.now(BEIJING)
    if isinstance(departure, (int, float)):
        return float(departure)
    if isinstance(departure, str):
        departure = datetime.fromisoformat(departure.replace("Z", "+00:00"))
    if departure.tzinfo is not None:
        departure = departure.astimezone(BEIJING)
    return departure.replace(tzinfo=timezone.utc).timestamp() - config.TS_TO_LOCAL_OFFSET_S


class TravelTimePredictor:
    def __init__(self, model_dir=None):
        store = os.path.abspath(config.MODEL_STORE)
        if model_dir is None:
            with open(os.path.join(store, "LATEST")) as f:
                model_dir = os.path.join(store, f.read().strip())
        self.model_dir = model_dir
        self.net = RoadNetwork.load(os.path.join(model_dir, "network.npz"))
        hist = HistoricalLookup.load(os.path.join(model_dir, "historical.npz"), self.net)
        with open(os.path.join(model_dir, "features.json")) as f:
            self.features = SegmentFeatures.from_json(json.load(f), hist)
        stored = joblib.load(os.path.join(model_dir, "model.joblib"))
        self.model_name = stored["name"]
        self.predictor = (M.HistoricalPredictor(self.features) if stored["estimator"] is None
                          else M.LearnedPredictor(stored["name"], self.features, stored["estimator"]))

    def predict(self, segments, departure=None):
        """
        segments: [{"segment_id": "10", "from_fraction": 0.5, "to_fraction": 1.0}, ...]
        Returns {"travel_time_seconds": ..., "segments": n, "fallback_segments": k, ...}.
        """
        if not segments:
            return {"travel_time_seconds": 0.0, "segments": 0, "fallback_segments": 0, "model": self.model_name}
        ids = np.array([int(s["segment_id"]) for s in segments], dtype=np.int64)
        if ids.min() < 0 or ids.max() >= self.net.n_edges:
            raise ValueError("unknown segment_id in route")
        frac = np.array([float(s.get("to_fraction", 1.0)) - float(s.get("from_fraction", 0.0))
                         for s in segments])
        if (frac < 0).any() or (frac > 1).any():
            raise ValueError("fractions must satisfy 0 <= from_fraction <= to_fraction <= 1")
        ts = to_dataset_clock(departure)
        total, rate = predict_routes(self.predictor, [0, len(ids)], ids, frac, [ts])
        return {"travel_time_seconds": float(total[0]), "segments": int(len(ids)),
                "fallback_segments": int(round(rate * len(ids))), "model": self.model_name,
                "departure_beijing": datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=BEIJING).isoformat()}


if __name__ == "__main__":
    p = TravelTimePredictor()
    route = [{"segment_id": "90593", "from_fraction": 0.5, "to_fraction": 1.0},
             {"segment_id": "92133", "from_fraction": 0.0, "to_fraction": 1.0},
             {"segment_id": "69829", "from_fraction": 0.0, "to_fraction": 1.0},
             {"segment_id": "69831", "from_fraction": 0.0, "to_fraction": 0.25}]
    for dep in ["2026-12-01T03:00", "2026-12-01T08:30", "2026-12-01T17:30", "2026-12-05T08:30"]:
        print(dep, json.dumps(p.predict(route, dep)))
