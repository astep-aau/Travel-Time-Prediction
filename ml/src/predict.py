"""
Prediction: route + departure time -> travel time.

The route comes from the route-finding algorithm (not part of this module). It must be given as
  edge_ids   list of road edge fids in driving order
  start_off  metres from the start node of the first edge to the start point
  end_off    metres from the start node of the last edge to the end point

Command line (example route taken from the training data):
  python predict.py --edges 90593,92133,69829,69831,140810 --start-off 50 --end-off 20 --departure 2026-12-01T08:30

Python:
  from predict import TravelTimePredictor
  p = TravelTimePredictor()          # loads ml/models/
  p.predict_edges([90593, 92133, 69829], start_off=50, end_off=20, departure="2026-12-01T08:30")
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta, timezone

import joblib
import numpy as np

from features import build_features
from historical import EdgeProfile
from preprocessing import RoadNetwork, load_network

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MODEL_DIR = os.path.join(HERE, "..", "models")
BEIJING = timezone(timedelta(hours=8))


def to_unix(departure) -> float:
    """
    Convert a departure time to the dataset's clock: Beijing wall-clock time encoded as if it
    were UTC (that is how the trajectory timestamps are stored).
    None -> now. Accepts dataset-clock unix seconds, datetime, or ISO string
    (naive = Beijing time, aware = converted to Beijing first).
    """
    if departure is None:
        departure = datetime.now(BEIJING)
    if isinstance(departure, (int, float)):
        return float(departure)
    if isinstance(departure, str):
        departure = datetime.fromisoformat(departure)
    if departure.tzinfo is not None:
        departure = departure.astimezone(BEIJING)
    return departure.replace(tzinfo=timezone.utc).timestamp()


class TravelTimePredictor:
    def __init__(self, model_dir=None, map_dir=None):
        model_dir = model_dir or os.environ.get("TTP_MODEL_DIR", DEFAULT_MODEL_DIR)
        cache = os.path.join(model_dir, "network.npz")
        if os.path.exists(cache):
            self.net = RoadNetwork.load(cache)
        else:
            map_dir = map_dir or os.environ.get("TTP_MAP_DIR")
            if not map_dir:
                raise FileNotFoundError("No network cache in model dir; pass map_dir or set TTP_MAP_DIR")
            self.net = load_network(map_dir, cache_path=cache)
        self.profile = EdgeProfile.load(os.path.join(model_dir, "profile.npz"))
        self.model = joblib.load(os.path.join(model_dir, "model.joblib"))
        with open(os.path.join(model_dir, "meta.json")) as f:
            self.meta = json.load(f)

    def predict_edges(self, edge_ids, start_off=0.0, end_off=None, departure=None,
                      origin_lonlat=None, dest_lonlat=None):
        """
        Predicted travel time (seconds) for one route.
        end_off defaults to the full length of the last edge. origin/dest lon,lat are optional
        (used for the straight-line distance feature); default = route start/end nodes.
        """
        edge_ids = np.asarray(edge_ids, dtype=np.int64)
        if len(edge_ids) == 0:
            raise ValueError("Route has no edges")
        if edge_ids.min() < 0 or edge_ids.max() >= self.net.n_edges:
            raise ValueError("Route contains an edge id that is not in the road network")
        net = self.net
        if end_off is None:
            end_off = float(net.edge_length[edge_ids[-1]])
        ts = to_unix(departure)
        if origin_lonlat is None:
            origin_lonlat = net.node_xy[net.edge_u[edge_ids[0]]]
        if dest_lonlat is None:
            dest_lonlat = net.node_xy[net.edge_v[edge_ids[-1]]]
        X, base = build_features(
            net, self.profile.pace_at, self.profile.class_slot_pace,
            np.array([0, len(edge_ids)]), edge_ids, np.array([start_off]), np.array([end_off]),
            np.array([ts]), np.asarray(origin_lonlat)[None], np.asarray(dest_lonlat)[None],
        )
        r = self.model.predict(X)
        return {
            "predicted_travel_time_s": float(np.expm1(np.log1p(base[0]) + r[0])),
            "historical_baseline_s": float(base[0]),
            "distance_m": float(X[0, 3]),
            "departure_beijing": datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=BEIJING).isoformat(),
        }

    def edge_times(self, departure=None):
        """
        Expected traversal time (s) of every edge for a departure time, indexed by fid.
        Can be handed to the route-finding algorithm as edge weights.
        """
        from preprocessing import time_slot
        slot = int(time_slot([to_unix(departure)])[0])
        return self.profile.edge_times(self.net, slot)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--edges", required=True, help="comma separated edge fids in driving order")
    ap.add_argument("--start-off", type=float, default=0.0)
    ap.add_argument("--end-off", type=float, default=None)
    ap.add_argument("--departure", default=None, help="ISO time, Beijing if no timezone (default now)")
    ap.add_argument("--model-dir", default=None)
    ap.add_argument("--map-dir", default=None)
    args = ap.parse_args()
    p = TravelTimePredictor(args.model_dir, args.map_dir)
    edges = [int(x) for x in args.edges.split(",")]
    print(json.dumps(p.predict_edges(edges, args.start_off, args.end_off, args.departure), indent=2))


if __name__ == "__main__":
    main()
