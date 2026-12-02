"""
Training step 3: Model Fitting.

All models predict the duration (s) of ONE segment traversal and share the same interface,
so they can be compared on equal terms:

  fixed_speed   segment length / fixed average speed        (the hypothesis baseline, chapter 1)
  historical    historical duration with fallback (6.3.3)  (no learning)
  linear        ridge regression on the features
  gbm           gradient-boosted trees on the features
  mlp           feedforward neural network (6.2, 6.4, 6.5)  <- the report's model

Learned models: a non-finite or non-positive prediction is replaced by the historical value
(report 6.4) and the replacement frequency is reported.
"""
from __future__ import annotations

import copy
import itertools
import time

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor

import config


# ============================================================================ estimators
class MLPWithValidation:
    """
    MLPRegressor trained epoch by epoch with mini-batch SGD. After every epoch the squared
    error on the validation rows is measured; training stops after `patience` epochs without
    improvement, and the parameters with the best validation error are kept (report 6.5.2).
    The target is divided by its training standard deviation, which keeps SGD stable; the loss
    is still the squared error in seconds up to a constant factor.
    """

    def __init__(self, hidden=64, learning_rate=0.01, alpha=1e-4, batch_size=512,
                 max_epochs=40, patience=4, seed=42):
        self.params = dict(hidden=hidden, learning_rate=learning_rate, alpha=alpha,
                           batch_size=batch_size, max_epochs=max_epochs, patience=patience)
        self.net = MLPRegressor(hidden_layer_sizes=(hidden,), activation="relu", solver="sgd",
                                learning_rate="constant", learning_rate_init=learning_rate,
                                alpha=alpha, batch_size=batch_size, momentum=0.9,
                                nesterovs_momentum=True, shuffle=True, random_state=seed)
        self.y_scale = 1.0
        self.history = []

    def fit(self, X, y, Xv, yv, log=None):
        self.y_scale = float(np.std(y)) or 1.0
        best, best_state, bad = np.inf, None, 0
        for epoch in range(1, self.params["max_epochs"] + 1):
            t = time.time()
            self.net.partial_fit(X, y / self.y_scale)
            val = float(np.mean((self.net.predict(Xv) * self.y_scale - yv) ** 2))
            self.history.append({"epoch": epoch, "train_loss": float(self.net.loss_), "valid_mse": val})
            if log:
                log(f"    epoch {epoch:2d}  valid RMSE {np.sqrt(val):7.2f} s  ({time.time() - t:.0f}s)")
            if not np.isfinite(val):
                break
            if val < best * (1 - config.MLP_MIN_IMPROVEMENT):
                best, best_state, bad = val, (copy.deepcopy(self.net.coefs_), copy.deepcopy(self.net.intercepts_)), 0
            else:
                bad += 1
                if bad >= self.params["patience"]:
                    break
        if best_state is not None:
            self.net.coefs_, self.net.intercepts_ = best_state
        self.best_epoch = int(np.argmin([h["valid_mse"] if np.isfinite(h["valid_mse"]) else np.inf
                                         for h in self.history])) + 1
        self.valid_mse = best
        return self

    def predict(self, X):
        return self.net.predict(X) * self.y_scale


def select_mlp(X, y, Xv, yv, log=print):
    """Model Selection: try the hyperparameter grid on a subsample, return the best settings."""
    rng = np.random.default_rng(config.RANDOM_SEED)
    i = rng.choice(len(y), size=min(config.MLP_TUNE_ROWS, len(y)), replace=False)
    results = []
    g = config.MLP_GRID
    for hidden, lr, alpha in itertools.product(g["hidden"], g["learning_rate"], g["alpha"]):
        m = MLPWithValidation(hidden, lr, alpha, config.MLP_BATCH_SIZE, config.MLP_TUNE_EPOCHS,
                              config.MLP_PATIENCE, config.RANDOM_SEED).fit(X[i], y[i], Xv, yv)
        rmse = float(np.sqrt(m.valid_mse))
        results.append({"hidden": hidden, "learning_rate": lr, "alpha": alpha, "valid_RMSE_s": rmse,
                        "epochs": len(m.history)})
        log(f"  mlp hidden {hidden:3d}  lr {lr:<6}  alpha {alpha:<6}: valid RMSE {rmse:7.2f} s")
    best = min(results, key=lambda r: r["valid_RMSE_s"] if np.isfinite(r["valid_RMSE_s"]) else np.inf)
    return best, results


def fit_linear(X, y):
    return Ridge(alpha=1.0).fit(X, y)


def fit_gbm(X, y):
    return HistGradientBoostingRegressor(loss="squared_error", learning_rate=0.1, max_iter=300,
                                         max_leaf_nodes=63, early_stopping=True, validation_fraction=0.1,
                                         n_iter_no_change=20, random_state=config.RANDOM_SEED).fit(X, y)


# ============================================================================ segment predictors
class FixedSpeedPredictor:
    name = "fixed_speed"

    def __init__(self, features):
        self.net, self.speed = features.net, features.hist.fixed_speed

    def predict_segments(self, seg, ts):
        d = self.net.length[seg] / self.speed
        return d, np.zeros(len(d), dtype=bool)


class HistoricalPredictor:
    name = "historical"

    def __init__(self, features):
        self.features = features

    def predict_segments(self, seg, ts):
        d, *_ = self.features.hist.lookup(seg, ts)
        return d, np.zeros(len(d), dtype=bool)


class LearnedPredictor:
    def __init__(self, name, features, estimator):
        self.name, self.features, self.estimator = name, features, estimator

    def predict_segments(self, seg, ts):
        X, hval = self.features.build(seg, ts)
        d = self.estimator.predict(X)
        bad = ~np.isfinite(d) | (d <= 0)
        return np.where(bad, hval, d), bad
