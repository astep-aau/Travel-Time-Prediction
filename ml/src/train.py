"""
Train the travel-time model.

  python train.py --data-dir <bj_data> --train-file traj_train_100.csv

Steps
  1. Load the road network (cached to models/network.npz after the first run).
  2. Stream the training trajectories and build the historical edge profile.
  3. Build route features for every training trip with a LEAVE-ONE-OUT profile
     (the trip's own observations are removed, so the model never sees its own label).
  4. Fit a gradient-boosted tree model that corrects the historical baseline:
        target = log(1 + travel_time) - log(1 + baseline_time)
  5. Evaluate baseline vs model on the validation and test files.
  6. Save models/profile.npz, models/model.joblib, models/meta.json and plots.
"""
from __future__ import annotations

import argparse
import json
import os
import time

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from features import FEATURE_NAMES, build_features
from historical import ProfileBuilder, interior_observations
from preprocessing import TripBatch, iter_trajectories, load_network, load_trajectories

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MODEL_DIR = os.path.join(HERE, "..", "models")


def metrics(y, p):
    err = p - y
    return {
        "MAE_s": float(np.mean(np.abs(err))),
        "RMSE_s": float(np.sqrt(np.mean(err ** 2))),
        "MAPE_pct": float(100 * np.mean(np.abs(err) / y)),
        "median_APE_pct": float(100 * np.median(np.abs(err) / y)),
        "n": int(len(y)),
    }


def trip_features(net, pace_fn, class_slot_pace, b: TripBatch):
    return build_features(net, pace_fn, class_slot_pace, b.edge_ptr, b.edge_id, b.start_off, b.end_off,
                          b.start_ts, b.start_lonlat, b.end_lonlat)


def to_target(y, base):
    return np.log1p(y) - np.log1p(base)


def from_target(r, base):
    return np.expm1(np.log1p(base) + r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.environ.get("TTP_DATA_DIR", "data/bj_data"))
    ap.add_argument("--map-dir", default=os.environ.get("TTP_MAP_DIR"))
    ap.add_argument("--train-file", default="traj_train_20.csv")
    ap.add_argument("--valid-file", default="traj_valid.csv")
    ap.add_argument("--test-file", default="traj_test.csv")
    ap.add_argument("--format", default="drpk", help="trajectory format: drpk | matched")
    ap.add_argument("--model-dir", default=DEFAULT_MODEL_DIR)
    ap.add_argument("--max-train-trips", type=int, default=None, help="cap trips read from the train file")
    ap.add_argument("--max-model-trips", type=int, default=1_000_000, help="cap trips used to fit the GBM")
    ap.add_argument("--max-eval-trips", type=int, default=None, help="cap trips read from valid/test")
    ap.add_argument("--iters", type=int, default=600)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    map_dir = args.map_dir or os.path.join(args.data_dir, "map")
    os.makedirs(args.model_dir, exist_ok=True)
    t0 = time.time()

    def log(msg):
        print(f"[{time.time() - t0:7.1f}s] {msg}", flush=True)

    net = load_network(map_dir, cache_path=os.path.join(args.model_dir, "network.npz"))
    log(f"network: {net.n_edges} edges, {net.n_nodes} nodes")

    # 1) historical profile, streamed
    builder = ProfileBuilder(net)
    batches = []
    for b in iter_trajectories(os.path.join(args.data_dir, args.train_file), args.format,
                               max_trips=args.max_train_trips):
        builder.add(b)
        batches.append(b)
        log(f"read {sum(x.n for x in batches)} training trips")
    profile = builder.build()
    profile.save(os.path.join(args.model_dir, "profile.npz"))
    log("historical profile saved")

    # 2) leave-one-out features for training trips
    rng = np.random.default_rng(args.seed)
    n_total = sum(x.n for x in batches)
    keep_frac = min(1.0, args.max_model_trips / n_total)
    Xs, ys, bases = [], [], []
    for b in batches:
        own_pace, own_slot = interior_observations(b, net)

        def loo(e, s, own_pace=own_pace, own_slot=own_slot):
            return builder.pace_at(e, s, own_pace, own_slot)

        X, base = trip_features(net, loo, builder.class_slot_pace, b)
        m = rng.random(b.n) < keep_frac
        Xs.append(X[m]); ys.append(b.travel_time[m]); bases.append(base[m])
    del batches
    X, y, base = np.vstack(Xs), np.concatenate(ys), np.concatenate(bases)
    log(f"training matrix {X.shape}")

    # 3) model
    model = HistGradientBoostingRegressor(
        loss="squared_error", learning_rate=0.08, max_iter=args.iters, max_leaf_nodes=63,
        min_samples_leaf=50, l2_regularization=1.0, early_stopping=True, validation_fraction=0.1,
        n_iter_no_change=30, random_state=args.seed,
    )
    model.fit(X, to_target(y, base))
    log(f"model fitted, {model.n_iter_} iterations")
    train_metrics = {"baseline": metrics(y, base), "model": metrics(y, from_target(model.predict(X), base))}

    # 4) evaluation
    results = {"train_loo": train_metrics}
    eval_preds = {}
    for name, fn in [("valid", args.valid_file), ("test", args.test_file)]:
        path = os.path.join(args.data_dir, fn)
        if not fn or not os.path.exists(path):
            log(f"skip {name}: {path} not found")
            continue
        b = load_trajectories(path, args.format, max_trips=args.max_eval_trips)
        Xe, be = trip_features(net, profile.pace_at, profile.class_slot_pace, b)
        pe = from_target(model.predict(Xe), be)
        results[name] = {"baseline": metrics(b.travel_time, be), "model": metrics(b.travel_time, pe)}
        eval_preds[name] = (b.travel_time, be, pe, Xe[:, FEATURE_NAMES.index("hour")])
        log(f"{name}: baseline {results[name]['baseline']}")
        log(f"{name}: model    {results[name]['model']}")

    joblib.dump(model, os.path.join(args.model_dir, "model.joblib"))
    meta = {
        "feature_names": FEATURE_NAMES, "train_file": args.train_file, "format": args.format,
        "n_training_trips": int(n_total), "n_model_rows": int(len(y)), "iterations": int(model.n_iter_),
        "metrics": results, "target": "log1p(travel_time) - log1p(hist_time_slot)",
    }
    with open(os.path.join(args.model_dir, "meta.json"), "w") as f:
        json.dump(meta, f, indent=2)
    log("saved model.joblib and meta.json")

    if "test" in eval_preds or "valid" in eval_preds:
        plot(eval_preds.get("test") or eval_preds["valid"], args.model_dir)
        log("saved evaluation.png")


def plot(pred, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    y, base, p, hour = pred
    rng = np.random.default_rng(0)
    idx = rng.choice(len(y), size=min(5000, len(y)), replace=False)
    fig, ax = plt.subplots(1, 2, figsize=(12, 5))
    lim = np.percentile(y, 99)
    ax[0].scatter(y[idx], p[idx], s=3, alpha=0.3, label="model")
    ax[0].plot([0, lim], [0, lim], "k--", lw=1)
    ax[0].set(xlim=(0, lim), ylim=(0, lim), xlabel="actual travel time (s)", ylabel="predicted (s)",
              title="Predicted vs actual (test sample)")
    h = hour.astype(int)
    ape_b = np.abs(base - y) / y
    ape_m = np.abs(p - y) / y
    hours = np.arange(24)
    ax[1].bar(hours - 0.2, [100 * ape_b[h == k].mean() if (h == k).any() else 0 for k in hours], 0.4, label="historical baseline")
    ax[1].bar(hours + 0.2, [100 * ape_m[h == k].mean() if (h == k).any() else 0 for k in hours], 0.4, label="model")
    ax[1].set(xlabel="departure hour (Beijing)", ylabel="MAPE (%)", title="Error by hour of day")
    ax[1].legend()
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "evaluation.png"), dpi=120)


if __name__ == "__main__":
    main()
