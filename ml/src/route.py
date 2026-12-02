"""
Route prediction (report 6.6.2).

The first segment is entered at the departure time; each later entry time is the previous
entry time plus the predicted (driven part of the) duration:

    tau_1 = tau_0,   t_i = f(x(e_i, tau_i)) * driven_fraction_i,   tau_{i+1} = tau_i + t_i
    total = sum_i t_i

The route itself stays fixed. Many routes are predicted together: step k handles the k-th
segment of every route that is long enough.
"""
from __future__ import annotations

import numpy as np


def predict_routes(predictor, edge_ptr, edge_id, fraction, departure_ts, return_segments=False):
    edge_ptr = np.asarray(edge_ptr, dtype=np.int64)
    edge_id = np.asarray(edge_id, dtype=np.int64)
    fraction = np.asarray(fraction, dtype=np.float64)
    counts = np.diff(edge_ptr)
    tau = np.asarray(departure_ts, dtype=np.float64).copy()
    total = np.zeros(len(counts))
    seg_time = np.zeros(len(edge_id))
    replaced = 0
    for k in range(int(counts.max()) if len(counts) else 0):
        active = np.nonzero(counts > k)[0]
        idx = edge_ptr[active] + k
        d, bad = predictor.predict_segments(edge_id[idx], tau[active])
        t = d * fraction[idx]
        seg_time[idx] = t
        tau[active] += t
        total[active] += t
        replaced += int(bad.sum())
    rate = replaced / max(len(edge_id), 1)
    return (total, rate, seg_time) if return_segments else (total, rate)
