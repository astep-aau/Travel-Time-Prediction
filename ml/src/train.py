"""
Training component (report 4.2.4 and figure 6.1): five steps, each using the previous result.

  1. Data Preparation     read trips, clean them, split chronologically, extract traversals
  2. Feature Construction tune + fit the historical lookup, build segment features
  3. Model Fitting        mlp (hyperparameters chosen on validation), linear, gbm
  4. Model Selection      compare all models on the validation data
  5. Evaluation           segment- and route-level results on the test data

Usage (database, the normal case; set PGPASSWORD first):
  python train.py
Other options:
  python train.py --split random            comparison run on the ready-made DRPK files
  python train.py --source csv --data-dir <bj_data>     without the database
  python train.py --quick                   small, fast run to check that everything works

Output: models/<run id>/ (the versioned Model Store set) and models/LATEST.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import time

import joblib
import numpy as np

import config
import models as M
from data_access import RoadNetwork, TripBatch, load_network_db, load_network_shapefile, load_trips
from features import FEATURE_NAMES, SegmentFeatures
from historical import HistoricalLookup, tune
from preparation import (Traversals, WindowTrimmer, clean_trips, interior_traversals, local_time_parts,
                         route_fractions, split_trips)
from route import predict_routes


def metrics(actual, pred):
    err = pred - actual
    return {"MAE_s": float(np.mean(np.abs(err))), "RMSE_s": float(np.sqrt(np.mean(err ** 2))),
            "MAPE_pct": float(100 * np.mean(np.abs(err) / actual)),
            "median_APE_pct": float(100 * np.median(np.abs(err) / actual)), "n": int(len(actual))}


def sample_traversals(t: Traversals, n, rng):
    if len(t.duration) <= n:
        return t
    i = rng.choice(len(t.duration), size=n, replace=False)
    return Traversals(t.segment[i], t.entry_ts[i], t.duration[i])


def sample_trips(trips: TripBatch, n, rng):
    if trips.n <= n:
        return trips
    keep = np.zeros(trips.n, dtype=bool)
    keep[rng.choice(trips.n, size=n, replace=False)] = True
    return trips.subset(keep)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="db", choices=["db", "db-matched", "csv"])
    ap.add_argument("--data-dir", help="folder with the DRPK csv files (--source csv)")
    ap.add_argument("--map-dir", help="folder with edges.dbf (--source csv; default <data-dir>/map)")
    ap.add_argument("--split", default="chronological", choices=["chronological", "random"])
    ap.add_argument("--deploy", default="mlp", choices=["mlp", "gbm", "linear", "historical"],
                    help="model saved for the prediction service (report: the neural network)")
    ap.add_argument("--max-trips", type=int, default=None, help="cap trips per dataset (testing)")
    ap.add_argument("--quick", action="store_true", help="small grid and samples (testing)")
    ap.add_argument("--refresh-cache", action="store_true", help="re-read data instead of the cache")
    args = ap.parse_args()

    if args.quick:
        config.MLP_GRID = {"hidden": [64], "learning_rate": [0.01], "alpha": [1e-4]}
        config.TRAIN_ROWS, config.VALID_ROWS, config.EVAL_TRIPS = 300_000, 100_000, 20_000
        config.MLP_TUNE_ROWS, config.MLP_MAX_EPOCHS = 100_000, 8
        config.HIST_INTERVALS_MIN = [60, 120]

    store = os.path.abspath(config.MODEL_STORE)
    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + args.split + ("-quick" if args.quick else "")
    out = os.path.join(store, run_id)
    cache = os.path.join(store, "cache")
    os.makedirs(out, exist_ok=True)
    os.makedirs(cache, exist_ok=True)
    logf = open(os.path.join(out, "train.log"), "w", encoding="utf-8")
    t0 = time.time()

    def log(msg):
        line = f"[{time.time() - t0:7.1f}s] {msg}"
        print(line, flush=True)
        logf.write(line + "\n")
        logf.flush()

    rng = np.random.default_rng(config.RANDOM_SEED)
    meta = {"run_id": run_id, "source": args.source, "split": args.split, "deployed_model": args.deploy,
            "quick": args.quick}

    # ------------------------------------------------------------------ 1. Data Preparation
    log("1. Data Preparation")
    suffix = f"v2-{args.source}{'' if not args.max_trips else f'-{args.max_trips}'}"
    net_cache, trips_cache = os.path.join(cache, f"network-{args.source}.npz"), os.path.join(cache, f"trips-{suffix}.npz")
    if os.path.exists(net_cache) and not args.refresh_cache:
        net = RoadNetwork.load(net_cache)
    elif args.source == "csv":
        net = load_network_shapefile(args.map_dir or os.path.join(args.data_dir, "map"))
        net.save(net_cache)
    else:
        net = load_network_db()
        net.save(net_cache)
    log(f"  road network: {net.n_edges} segments")
    if os.path.exists(trips_cache) and not args.refresh_cache:
        z = np.load(trips_cache.replace(".npz", "-info.npz"))
        trimmed = int(z["trimmed"])
        trips = TripBatch.load(trips_cache)
        log(f"  {trips.n} trips from cache ({trips_cache}); use --refresh-cache to re-read")
    else:
        trimmer = WindowTrimmer()
        trips = load_trips(args.source, args.data_dir, args.max_trips, log=lambda m: log("  " + m),
                           per_batch=trimmer)
        trimmed = trimmer.dropped
        trips.save(trips_cache)
        np.savez(trips_cache.replace(".npz", "-info.npz"), trimmed=trimmed)
    trips, quality = clean_trips(trips, net, already_trimmed=trimmed)
    log(f"  cleaning: {quality}")
    masks = split_trips(trips, args.split)
    parts = {k: trips.subset(m) for k, m in masks.items()}
    del trips
    meta["data_quality"] = quality
    meta["split_trips"] = {k: int(v.n) for k, v in parts.items()}
    log(f"  split ({args.split}): {meta['split_trips']}")
    trav, trav_info = {}, {}
    for k, p in parts.items():
        trav[k], trav_info[k] = interior_traversals(p, net)
    meta["traversals"] = trav_info
    log(f"  traversals: { {k: v['used_traversals'] for k, v in trav_info.items()} }")

    # ------------------------------------------------------------------ 2. Feature Construction
    log("2. Feature Construction")
    valid_tune = sample_traversals(trav["valid"], 2_000_000, rng)
    best_hist, hist_grid = tune(net, trav["train"], valid_tune, log=log)
    log(f"  chosen historical grouping: {best_hist}")
    hist = HistoricalLookup(net, best_hist["day_mode"], best_hist["interval_min"], best_hist["min_count"]).fit(trav["train"])
    meta["historical"] = {"chosen": best_hist, "grid": hist_grid, "fixed_speed_kmh": hist.fixed_speed * 3.6,
                          "class_speed_kmh": dict(zip(config.HIGHWAY_CLASSES, (hist.class_speed * 3.6).round(2).tolist()))}
    feats = SegmentFeatures(hist)
    tr = sample_traversals(trav["train"], config.TRAIN_ROWS, rng)
    X_raw, h_tr = feats.raw(tr.segment, tr.entry_ts, own_duration=tr.duration)   # leave-one-out
    feats.fit_scaler(X_raw)
    X_tr, y_tr = feats.transform(X_raw), tr.duration
    del X_raw
    va = sample_traversals(trav["valid"], config.VALID_ROWS, rng)
    X_va, h_va = feats.build(va.segment, va.entry_ts)
    y_va = va.duration
    meta["levels_train_share"] = np.bincount(X_tr[:, FEATURE_NAMES.index("fallback_level_0"):].argmax(1), minlength=4).tolist()
    log(f"  training rows {X_tr.shape}, validation rows {X_va.shape}")

    # ------------------------------------------------------------------ 3. Model Fitting
    log("3. Model Fitting")
    best_mlp, mlp_grid = M.select_mlp(X_tr, y_tr, X_va, y_va, log=log)
    log(f"  chosen mlp settings: {best_mlp}")
    mlp = M.MLPWithValidation(best_mlp["hidden"], best_mlp["learning_rate"], best_mlp["alpha"],
                              config.MLP_BATCH_SIZE, config.MLP_MAX_EPOCHS, config.MLP_PATIENCE,
                              config.RANDOM_SEED).fit(X_tr, y_tr, X_va, y_va, log=log)
    log(f"  mlp final: best epoch {mlp.best_epoch} of {len(mlp.history)}")
    meta["mlp"] = {"chosen": best_mlp, "grid": mlp_grid, "history": mlp.history, "best_epoch": mlp.best_epoch}
    linear = M.fit_linear(X_tr, y_tr)
    log("  linear fitted")
    gbm = M.fit_gbm(X_tr, y_tr)
    log(f"  gbm fitted ({gbm.n_iter_} trees)")
    del X_tr
    predictors = {
        "fixed_speed": M.FixedSpeedPredictor(feats),
        "historical": M.HistoricalPredictor(feats),
        "linear": M.LearnedPredictor("linear", feats, linear),
        "gbm": M.LearnedPredictor("gbm", feats, gbm),
        "mlp": M.LearnedPredictor("mlp", feats, mlp),
    }

    # ------------------------------------------------------------------ 4/5. Selection + Evaluation
    def evaluate(name_of_subset):
        res = {"segment": {}, "route": {}}
        t = trav[name_of_subset]
        t = sample_traversals(t, 1_000_000, np.random.default_rng(1))
        trips = sample_trips(parts[name_of_subset], config.EVAL_TRIPS, np.random.default_rng(2))
        frac = route_fractions(trips, net)
        hour = local_time_parts(trips.start_ts)[0] // 60
        per_hour = {}
        for name, p in predictors.items():
            d, bad = p.predict_segments(t.segment, t.entry_ts)
            res["segment"][name] = metrics(t.duration, d) | {"fallback_rate": float(bad.mean())}
            total, rate = predict_routes(p, trips.edge_ptr, trips.edge_id, frac, trips.start_ts)
            res["route"][name] = metrics(trips.travel_time, total) | {"fallback_rate": rate}
            ape = np.abs(total - trips.travel_time) / trips.travel_time
            per_hour[name] = [float(100 * ape[hour == h].mean()) if (hour == h).any() else None for h in range(24)]
            log(f"  {name_of_subset:5s} {name:12s} route MAE {res['route'][name]['MAE_s']:7.1f} s  "
                f"MAPE {res['route'][name]['MAPE_pct']:5.1f}%   segment MAE {res['segment'][name]['MAE_s']:6.2f} s")
        res["route_MAPE_by_hour"] = per_hour
        return res

    log("4. Model Selection (validation)")
    meta["validation"] = evaluate("valid")
    best_valid = min(meta["validation"]["route"], key=lambda n: meta["validation"]["route"][n]["MAE_s"])
    meta["best_on_validation"] = best_valid
    log(f"  best on validation (route MAE): {best_valid}; deployed: {args.deploy}")
    log("5. Evaluation (test)")
    meta["test"] = evaluate("test")

    # ------------------------------------------------------------------ Model Store
    net.save(os.path.join(out, "network.npz"))
    hist.save(os.path.join(out, "historical.npz"))
    with open(os.path.join(out, "features.json"), "w") as f:
        json.dump(feats.to_json(), f, indent=1)
    estimator = {"mlp": mlp, "gbm": gbm, "linear": linear, "historical": None}[args.deploy]
    joblib.dump({"name": args.deploy, "estimator": estimator}, os.path.join(out, "model.joblib"))
    meta["seconds"] = round(time.time() - t0)
    with open(os.path.join(out, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    plot(meta, out)
    write_notes(meta, out, store)
    if args.split == "chronological":
        with open(os.path.join(store, "LATEST"), "w") as f:
            f.write(run_id)
        log(f"saved model set {run_id} and marked it as LATEST")
    else:
        log(f"saved comparison run {run_id} (not marked LATEST: the random split is for comparison only)")


def plot(meta, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(13, 5))
    names = list(meta["test"]["route"])
    vals = [meta["test"]["route"][n]["MAE_s"] for n in names]
    ax[0].bar(names, vals, color=["#999999", "#999999", "#6a9fd4", "#6a9fd4", "#1f5fa8"])
    ax[0].set(ylabel="route MAE (s)", title=f"Test set, {meta['split']} split")
    for i, v in enumerate(vals):
        ax[0].text(i, v, f"{v:.0f}", ha="center", va="bottom")
    for n in ["fixed_speed", "historical", "mlp"]:
        ax[1].plot(range(24), meta["test"]["route_MAPE_by_hour"][n], marker="o", ms=3, label=n)
    ax[1].set(xlabel="departure hour (Beijing)", ylabel="route MAPE (%)", title="Error by hour of day")
    ax[1].legend()
    fig.tight_layout()
    fig.savefig(os.path.join(out, "evaluation.png"), dpi=120)


def _table(res):
    rows = ["| model | route MAE (s) | route RMSE (s) | route MAPE | segment MAE (s) | fallback rate |",
            "|---|---|---|---|---|---|"]
    for n, r in res["route"].items():
        s = res["segment"][n]
        rows.append(f"| {n} | {r['MAE_s']:.1f} | {r['RMSE_s']:.1f} | {r['MAPE_pct']:.1f} % | "
                    f"{s['MAE_s']:.2f} | {100 * r['fallback_rate']:.3f} % |")
    return "\n".join(rows)


def write_notes(meta, out, store):
    """Numbers and decisions for the report, generated from this run."""
    q, h, m = meta["data_quality"], meta["historical"]["chosen"], meta["mlp"]["chosen"]
    test, fs = meta["test"]["route"], meta["test"]["route"]["fixed_speed"]["MAE_s"]
    lines = [
        f"# Training run {meta['run_id']}", "",
        f"Source: `{meta['source']}`, split: **{meta['split']}**, deployed model: **{meta['deployed_model']}**.", "",
        "## Data preparation",
        f"- Trips read: {q['trips_in']}, kept: {q['trips_out']}. Removed: "
        + ", ".join(f"{k[8:]} {v}" for k, v in q.items() if k.startswith("removed_")) + ".",
        f"- Segments outside the trip's own time window (road_points continues before/after the trip) "
        f"dropped: {q['segments_outside_trip_window_dropped']}.",
        f"- Trips per subset: {meta['split_trips']}.",
        f"- Usable segment traversals (training observations): "
        f"{ {k: v['used_traversals'] for k, v in meta['traversals'].items()} }; excluded for implausible speed "
        f"(> {config.MAX_PLAUSIBLE_SPEED_MS * 3.6:.0f} km/h): "
        f"{sum(v['excluded_implausible_speed'] for v in meta['traversals'].values())}.", "",
        "## Historical features (6.3.3)",
        f"- Chosen on validation: day grouping `{h['day_mode']}`, interval {h['interval_min']} min, "
        f"min. {h['min_count']} observations (validation MAE {h['valid_MAE_s']:.2f} s per segment).",
        f"- Fixed average speed (fallback level 3 and the hypothesis baseline): {meta['historical']['fixed_speed_kmh']:.1f} km/h.",
        f"- Share of training rows per fallback level 0-3: {meta['levels_train_share']}.", "",
        "## Neural network (6.4, 6.5)",
        f"- Chosen on validation: {m['hidden']} hidden units, learning rate {m['learning_rate']}, "
        f"L2 alpha {m['alpha']}, batch size {config.MLP_BATCH_SIZE}, SGD with momentum 0.9.",
        f"- Final fit stopped after {len(meta['mlp']['history'])} epochs; best epoch {meta['mlp']['best_epoch']}.", "",
        "## Test results (route level = whole trips, the quantity shown on the website)",
        _table(meta["test"]), "",
        f"- Best model on validation: **{meta['best_on_validation']}**.",
        f"- Hypothesis (chapter 1): the neural network's route MAE is "
        f"{100 * (1 - test['mlp']['MAE_s'] / fs):.0f}% lower than the fixed-speed baseline "
        f"({test['mlp']['MAE_s']:.0f} s vs {fs:.0f} s).", "",
    ]
    other = "random" if meta["split"] == "chronological" else "chronological"
    runs = sorted(glob.glob(os.path.join(store, f"*-{other}*", "meta.json")))
    lines += ["## Chronological vs random split (reflection for 6.3.4)",
              "The ready-made DRPK files (traj_train_100 / traj_valid / traj_test) are a random split: all "
              "three cover the same days (2009-03-02 to 03-25). The report prescribes a chronological split "
              "(train 03-02..03-17, validation 03-18..03-21, test 03-22..03-25), which tests on later days "
              "only, as the deployed service is used. For comparison the same trips were also split at random "
              "with identical subset sizes, so the two runs differ only in how trips are assigned."]
    if runs:
        with open(runs[-1]) as f:
            o = json.load(f)
        a, b = (meta, o) if meta["split"] == "chronological" else (o, meta)
        def skill(run, n):  # improvement over the fixed-speed baseline on the SAME test set
            r = run["test"]["route"]
            return 100 * (1 - r[n]["MAE_s"] / r["fixed_speed"]["MAE_s"])
        lines += ["", "| model | chronological: route MAE (s) | random: route MAE (s) | chronological: better than fixed speed | random: better than fixed speed |",
                  "|---|---|---|---|---|"]
        for n in a["test"]["route"]:
            lines.append(f"| {n} | {a['test']['route'][n]['MAE_s']:.1f} | {b['test']['route'][n]['MAE_s']:.1f} | "
                         f"{skill(a, n):.1f} % | {skill(b, n):.1f} % |")
        fa, fb = a["test"]["route"]["fixed_speed"]["MAE_s"], b["test"]["route"]["fixed_speed"]["MAE_s"]
        sa, sb = skill(a, "mlp"), skill(b, "mlp")
        lines += ["",
                  f"The raw errors are not directly comparable: the two test sets contain different trips, and even the "
                  f"fixed-speed baseline, which learns nothing, scores {fa:.0f} s vs {fb:.0f} s. The fair comparison is "
                  f"the improvement over that baseline on the same test set: {sa:.1f}% (chronological) vs {sb:.1f}% (random) "
                  f"for the neural network."]
        if sb - sa > 2:
            lines.append("The random split shows a clearly larger improvement, so it overstates how well the model "
                         "will do on future days; the chronological split gives the realistic estimate.")
        else:
            lines.append("The improvement is practically the same, so with this data, testing on later days costs "
                         "little accuracy: the travel-time patterns are stable across the three weeks. The "
                         "chronological split is still the correct choice, because it is the only one that matches "
                         "how the service is used (predicting days it has not seen).")
    else:
        lines += ["", f"Run `python train.py --split {other}` to add the comparison table here."]
    with open(os.path.join(out, "report_notes.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
