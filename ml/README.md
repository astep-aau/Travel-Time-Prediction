# ML: travel-time prediction (Beijing)

This part trains the model and predicts how long a given route takes. Finding the route is handled by another part of the project; it hands a route to `predict_edges()`.

## Files

| file | what it does |
|---|---|
| `src/preprocessing.py` | Reads the road network shapefiles and the trajectory CSVs. Contains the **placeholder `iter_matched_data()`** for the other group's map-matched data. |
| `src/historical.py` | Builds the historical profile: mean pace (s/m) per road edge for each hour, weekdays and weekends separately. Sparse edges are smoothed towards their road type. |
| `src/features.py` | Turns a route into 26 numbers (historical time, length, road-type shares, intersections, hour, weekday, ...). |
| `src/train.py` | Builds the profile, trains a `HistGradientBoostingRegressor`, evaluates on valid/test, saves `models/`. |
| `src/predict.py` | `TravelTimePredictor.predict_edges(route, ...)` returns the predicted travel time. `edge_times(departure)` returns the expected time of every edge, which the routing algorithm can use as weights. |

## Setup and training

```bash
cd ml
python -m venv .venv && .venv\Scripts\activate      # Windows
pip install -r requirements.txt
cd src
python train.py --data-dir "C:/.../DRPK_data/bj_data" --train-file traj_train_100.csv
```

The map folder defaults to `<data-dir>/map` (or set `--map-dir`). Outputs go to `ml/models/`: `network.npz`, `profile.npz`, `model.joblib`, `meta.json` and `evaluation.png`. Add `ml/models/` to `.gitignore` because the files total about 60 MB. Training with `traj_train_100` takes about 3 min.

## Prediction

The route is given as:
* `edge_ids`: road edge ids (`fid` in `edges.dbf`) in driving order
* `start_off`: metres from the start node of the first edge to where the trip starts
* `end_off`: metres from the start node of the last edge to where the trip ends (default: end of the edge)

```python
from predict import TravelTimePredictor
p = TravelTimePredictor()
p.predict_edges([90593, 92133, 69829], start_off=50, end_off=20, departure="2026-12-01T08:30")
# {'predicted_travel_time_s': ..., 'historical_baseline_s': ..., 'distance_m': ..., 'departure_beijing': ...}
```

```bash
python predict.py --edges 90593,92133,69829,69831,140810 --start-off 50 --end-off 20 --departure 2026-12-01T08:30
```

A departure time without a timezone is treated as Beijing time. If you leave it out, the current Beijing time is used.

## Model

1. **Historical baseline:** the expected time of each edge in the departure hour, summed along the route. The first and last edges count only for the part actually driven.
2. **ML correction:** a gradient-boosted tree model predicts `log(actual) − log(baseline)` from the route features, so it learns where the simple sum is systematically wrong.
3. **No leakage:** the training trips also build the historical profile. Each training trip's features are therefore computed with its own observations removed (leave-one-out). Train and test errors match, which confirms this works.

### Results (test set, 200k trips)

| training data | method | MAE | MAPE | median APE |
|---|---|---|---|---|
| traj_train_20 | historical baseline | 140 s | 31.0 % | 24.7 % |
| traj_train_20 | **model** | **99 s** | **21.8 %** | **16.3 %** |
| traj_train_100 | historical baseline | 135 s | 29.7 % | 24.0 % |
| traj_train_100 | **model** | **96 s** | **21.2 %** | **15.7 %** |

## Data facts (useful for the report)

* **The DRPK trajectories are already map-matched.** Column 3 is a sequence of `[edge_fid, enter_ts, speed_m_s, duration_s]`. The edge id is the `fid` in `edges.dbf`, and speed × duration = edge length (median ratio 1.0000).
* Column 2 holds the start and end GPS points as `(offset_m, ts, lon, lat)`, where `offset_m` is the distance from the edge's start node. The label is `end_ts − start_ts` (median 390 s, range 60–3665 s).
* **The timestamps are Beijing local time**, not UTC. Read that way, the fewest trips fall at 01–05 and the slowest traffic at 07–10 and 16–18.
* The network is an OSMnx export with 311,769 directed edges and 125,558 nodes (WGS84).

## Plugging in the other group's map-matched data

Implement `iter_matched_data()` in `preprocessing.py` so it yields `TripBatch` objects: edge ids = `fid`, offsets in metres from the edge start, and per-edge enter time and duration. Then train with `--format matched`.

## Known limitations

* One time slot (the departure hour) is used for the whole trip.
* The training data is taxi trips from 2009, so predictions show typical patterns by hour and weekday, not live traffic.
