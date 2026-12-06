"""
Settings for the travel-time prediction component. Everything that is a modelling choice
(and therefore worth describing in the report) is collected here.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_STORE = os.environ.get("TTP_MODEL_STORE", os.path.join(HERE, "..", "models"))

# ---------------------------------------------------------------- database
# libpq connection string. The password is read by libpq from PGPASSWORD (never stored in code).
DB_CONNINFO = os.environ.get("TTP_DB", "host=localhost port=5432 dbname=data user=postgres")

# Datasets in public.trajectories that are used. traj_train_20..80 are subsets of
# traj_train_100, so only these three disjoint sets are read.
DATASETS = ["traj_train_100", "traj_valid", "traj_test"]

# ---------------------------------------------------------------- time
# Trajectory timestamps are Beijing LOCAL wall-clock time stored as unix seconds
# (reading them as UTC gives Beijing local time; verified from rush-hour patterns).
TS_TO_LOCAL_OFFSET_S = 0

# Default split: the DRPK files as named (traj_train_100 / traj_valid / traj_test).
# Optional chronological split (train.py --split chronological), on the trip's departure date.
# Data covers 2009-03-02..03-25. A trip belongs entirely to the subset of its departure time.
SPLIT_VALID_START = "2009-03-18"   # train:  2009-03-02 .. 2009-03-17  (16 days)
SPLIT_TEST_START = "2009-03-22"    # valid:  2009-03-18 .. 2009-03-21  (Wed-Sat)
                                   # test:   2009-03-22 .. 2009-03-25  (Sun-Wed)

# ---------------------------------------------------------------- data preparation (6.3.1)
MAX_PLAUSIBLE_SPEED_MS = 40.0      # 144 km/h; faster traversals are treated as implausible movement
MIN_TRIP_SECONDS = 1               # trips with non-positive travel time are removed

# ---------------------------------------------------------------- historical features (6.3.3)
# Candidate groupings, chosen on the validation data by train.py.
HIST_DAY_MODES = ["dow", "weekpart"]          # 7 weekdays, or weekday/weekend
HIST_INTERVALS_MIN = [30, 60, 120, 240]       # width of the time-of-day interval
HIST_MIN_COUNTS = [1, 3, 5, 10]               # minimum observations before a group is trusted

# ---------------------------------------------------------------- road types
HIGHWAY_CLASSES = [
    "motorway", "trunk", "primary", "secondary", "tertiary",
    "residential", "unclassified", "living_street", "unknown",
]

# ---------------------------------------------------------------- models (6.2, 6.4, 6.5)
# Feedforward network: one hidden ReLU layer, linear output, squared error, mini-batch SGD
# (momentum 0.9). Hyperparameters are chosen on the validation data (Model Selection).
MLP_GRID = {
    "hidden": [32, 64, 128],
    "learning_rate": [0.001, 0.01],
    "alpha": [1e-4, 1e-3],          # L2 regularisation strength
}
MLP_BATCH_SIZE = 512
MLP_TUNE_ROWS = 300_000             # rows used while comparing hyperparameter settings
MLP_TUNE_EPOCHS = 10
MLP_MAX_EPOCHS = 40                 # final fit
MLP_PATIENCE = 4                    # epochs without validation improvement before stopping
MLP_MIN_IMPROVEMENT = 1e-4          # relative improvement that counts

TRAIN_ROWS = 2_000_000              # segment traversals sampled for fitting the models
VALID_ROWS = 300_000                # traversals used for early stopping / selection
EVAL_TRIPS = 200_000                # trips used for route-level evaluation (per subset)
RANDOM_SEED = 42
