"""
Data loading for the Beijing travel-time project.

Road network: OSMnx shapefile export (edges.shp/.dbf, nodes.shp/.dbf), WGS84.
  Edge id used everywhere in this code = the edge's `fid`.

Trajectories (DRPK csv format, no header, one trip per row):
  col 0  driver id
  col 1  trip id  "<start_ts>:<driver_id>"
  col 2  [(start_offset_m, start_ts, lon, lat), (end_offset_m, end_ts, lon, lat)]
  col 3  [[edge_fid, enter_ts, speed_m_s, duration_s], ...]  map-matched edge sequence

  offset_m = distance from the edge's start node (u) to the GPS point, along the edge.
  Timestamps are Beijing LOCAL wall-clock time stored as unix seconds (i.e. reading them as
  UTC gives Beijing local time). Verified from the data: fewest trips 01-05, slowest traffic
  07-10 and 16-18 when read this way. So no timezone shift is applied.
  Label (travel time) = end_ts - start_ts.
"""
from __future__ import annotations

import csv
import json
import os
import struct
import sys
from dataclasses import dataclass, fields

import numpy as np

csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

TS_TO_LOCAL_OFFSET_S = 0  # see module docstring
N_SLOTS = 48  # 24 hours x {weekday, weekend}

HIGHWAY_CLASSES = [
    "motorway", "trunk", "primary", "secondary", "tertiary",
    "residential", "unclassified", "service", "other",
]
N_CLASSES = len(HIGHWAY_CLASSES)


# ----------------------------------------------------------------------------
# Time helpers
# ----------------------------------------------------------------------------
def local_hour_weekday(ts):
    """Beijing local (hour 0-23, weekday Monday=0) for unix timestamps."""
    local = np.asarray(ts, dtype=np.float64) + TS_TO_LOCAL_OFFSET_S
    hour = (local // 3600) % 24
    weekday = ((local // 86400) + 3) % 7  # 1970-01-01 was a Thursday
    return hour.astype(np.int64), weekday.astype(np.int64)


def time_slot(ts):
    """Slot index 0..47: weekday hours 0-23, weekend hours 24-47."""
    hour, weekday = local_hour_weekday(ts)
    return (weekday >= 5).astype(np.int64) * 24 + hour


def highway_class(value: str) -> int:
    v = value.lower()
    for i, name in enumerate(HIGHWAY_CLASSES[:-1]):
        if name in v:  # 'trunk_link' -> trunk, "['primary', 'secondary']" -> primary
            return i
    return N_CLASSES - 1


# ----------------------------------------------------------------------------
# Shapefile readers (no geopandas needed)
# ----------------------------------------------------------------------------
def _read_dbf(path, wanted):
    with open(path, "rb") as f:
        head = f.read(32)
        n = struct.unpack("<I", head[4:8])[0]
        hlen = struct.unpack("<H", head[8:10])[0]
        rlen = struct.unpack("<H", head[10:12])[0]
        layout, pos = {}, 1
        while True:
            d = f.read(32)
            if not d or d[0] == 0x0D:
                break
            name = d[:11].split(b"\0")[0].decode("ascii")
            layout[name] = (pos, d[16])
            pos += d[16]
        f.seek(hlen)
        spans = [(w,) + layout[w] for w in wanted]
        out = {w: [] for w in wanted}
        chunk = 20000
        for start in range(0, n, chunk):
            m = min(chunk, n - start)
            buf = f.read(m * rlen)
            for i in range(m):
                base = i * rlen
                for name, p, l in spans:
                    out[name].append(buf[base + p: base + p + l].strip())
    return n, out


def _to_float(values, default=np.nan):
    res = np.empty(len(values), dtype=np.float64)
    for i, v in enumerate(values):
        try:
            res[i] = float(v)
        except ValueError:
            res[i] = default
    return res


def _lanes(values):
    res = np.full(len(values), np.nan, dtype=np.float32)
    for i, v in enumerate(values):
        s = v.decode("utf-8", "ignore").strip("[]'\" ")
        if not s:
            continue
        try:  # "['2', '3']" -> 2
            res[i] = float(s.split(",")[0].strip("'\" "))
        except ValueError:
            pass
    return res


def _read_shp_polylines(path):
    with open(path, "rb") as f:
        data = f.read()
    pos, total = 100, 0
    ptr, parts = [0], []
    while pos + 8 <= len(data):
        _, clen = struct.unpack(">ii", data[pos:pos + 8])
        pos += 8
        stype = struct.unpack("<i", data[pos:pos + 4])[0]
        npts = 0
        if stype != 0:
            nparts, npts = struct.unpack("<ii", data[pos + 36:pos + 44])
            start = pos + 44 + 4 * nparts
            parts.append(np.frombuffer(data, dtype="<f8", count=2 * npts, offset=start).reshape(npts, 2))
        total += npts
        ptr.append(total)
        pos += clen * 2
    return np.asarray(ptr, dtype=np.int64), np.vstack(parts)


# ----------------------------------------------------------------------------
# Road network
# ----------------------------------------------------------------------------
@dataclass
class RoadNetwork:
    edge_u: np.ndarray        # (E,) node index of start node
    edge_v: np.ndarray        # (E,) node index of end node
    edge_length: np.ndarray   # (E,) metres
    edge_class: np.ndarray    # (E,) index into HIGHWAY_CLASSES
    edge_lanes: np.ndarray    # (E,) float, nan if unknown
    geom_ptr: np.ndarray      # (E+1,) offsets into geom_xy
    geom_xy: np.ndarray       # (P, 2) lon, lat
    node_xy: np.ndarray       # (N, 2) lon, lat
    node_street_count: np.ndarray  # (N,)
    node_osmid: np.ndarray    # (N,)

    @property
    def n_edges(self):
        return len(self.edge_u)

    @property
    def n_nodes(self):
        return len(self.node_xy)

    def edge_geometry(self, e):
        return self.geom_xy[self.geom_ptr[e]:self.geom_ptr[e + 1]]

    def save(self, path):
        np.savez(path, **{f.name: getattr(self, f.name) for f in fields(self)})

    @classmethod
    def load(cls, path):
        z = np.load(path)
        return cls(**{f.name: z[f.name] for f in fields(cls)})


def load_network(map_dir, cache_path=None) -> RoadNetwork:
    """Read the shapefiles (a few seconds) or a cached .npz (instant)."""
    if cache_path and os.path.exists(cache_path):
        return RoadNetwork.load(cache_path)

    _, nd = _read_dbf(os.path.join(map_dir, "nodes.dbf"), ["osmid", "x", "y", "street_cou"])
    node_osmid = np.array([int(v) for v in nd["osmid"]], dtype=np.int64)
    node_xy = np.column_stack([_to_float(nd["x"]), _to_float(nd["y"])])
    street_count = np.nan_to_num(_to_float(nd["street_cou"]), nan=0).astype(np.int16)
    osm_to_idx = {o: i for i, o in enumerate(node_osmid)}

    n, ed = _read_dbf(os.path.join(map_dir, "edges.dbf"), ["u", "v", "fid", "length", "highway", "lanes"])
    fid = np.array([int(v) for v in ed["fid"]], dtype=np.int64)
    geom_ptr_rows, geom_xy_rows = _read_shp_polylines(os.path.join(map_dir, "edges.shp"))
    if len(geom_ptr_rows) - 1 != n:
        raise ValueError("edges.shp and edges.dbf have different record counts")

    E = int(fid.max()) + 1
    order = np.full(E, -1, dtype=np.int64)
    order[fid] = np.arange(n)
    if (order < 0).any():
        raise ValueError("edge fid values are not contiguous 0..E-1")

    u = np.array([osm_to_idx[int(v)] for v in ed["u"]], dtype=np.int32)[order]
    v = np.array([osm_to_idx[int(x)] for x in ed["v"]], dtype=np.int32)[order]
    length = _to_float(ed["length"])[order]
    cls = np.array([highway_class(h.decode("utf-8", "ignore")) for h in ed["highway"]], dtype=np.int8)[order]
    lanes = _lanes(ed["lanes"])[order]

    # reorder geometry by fid
    counts = np.diff(geom_ptr_rows)[order]
    geom_ptr = np.concatenate([[0], np.cumsum(counts)]).astype(np.int64)
    idx = np.concatenate([np.arange(geom_ptr_rows[r], geom_ptr_rows[r + 1]) for r in order])
    geom_xy = geom_xy_rows[idx]

    net = RoadNetwork(u, v, length, cls, lanes, geom_ptr, geom_xy, node_xy, street_count, node_osmid)
    if cache_path:
        net.save(cache_path)
    return net


# ----------------------------------------------------------------------------
# Trajectories
# ----------------------------------------------------------------------------
@dataclass
class TripBatch:
    start_ts: np.ndarray      # (T,)
    end_ts: np.ndarray        # (T,)
    start_off: np.ndarray     # (T,) metres along first edge
    end_off: np.ndarray       # (T,) metres along last edge
    start_lonlat: np.ndarray  # (T, 2)
    end_lonlat: np.ndarray    # (T, 2)
    edge_ptr: np.ndarray      # (T+1,) offsets into the flat edge arrays
    edge_id: np.ndarray       # (M,) edge fid
    edge_enter: np.ndarray    # (M,) unix ts the vehicle entered the edge
    edge_dur: np.ndarray      # (M,) seconds spent on the edge

    @property
    def n(self):
        return len(self.start_ts)

    @property
    def travel_time(self):
        return self.end_ts - self.start_ts

    @staticmethod
    def concat(batches):
        if len(batches) == 1:
            return batches[0]
        ptrs, total = [np.zeros(1, dtype=np.int64)], 0
        for b in batches:
            ptrs.append(b.edge_ptr[1:] + total)
            total += b.edge_ptr[-1]
        kw = {f.name: np.concatenate([getattr(b, f.name) for b in batches])
              for f in fields(TripBatch) if f.name != "edge_ptr"}
        return TripBatch(edge_ptr=np.concatenate(ptrs), **kw)


def _parse_rows(rows) -> TripBatch:
    n = len(rows)
    head = np.empty((n, 8), dtype=np.float64)
    seg_lists, lens = [], np.empty(n, dtype=np.int64)
    for i, row in enumerate(rows):
        (so, sts, slon, slat), (eo, ets, elon, elat) = json.loads(row[2].replace("(", "[").replace(")", "]"))
        head[i] = (so, sts, slon, slat, eo, ets, elon, elat)
        segs = json.loads(row[3])
        seg_lists.extend(segs)
        lens[i] = len(segs)
    flat = np.asarray(seg_lists, dtype=np.float64).reshape(-1, 4)
    return TripBatch(
        start_ts=head[:, 1], end_ts=head[:, 5], start_off=head[:, 0], end_off=head[:, 4],
        start_lonlat=head[:, 2:4].copy(), end_lonlat=head[:, 6:8].copy(),
        edge_ptr=np.concatenate([[0], np.cumsum(lens)]).astype(np.int64),
        edge_id=flat[:, 0].astype(np.int32), edge_enter=flat[:, 1],
        edge_dur=flat[:, 3].astype(np.float32),
    )


def iter_drpk_csv(path, chunk_size=100_000, max_trips=None):
    """Yield TripBatch chunks from a DRPK trajectory csv."""
    with open(path, newline="", encoding="utf-8") as f:
        buf, count = [], 0
        for row in csv.reader(f):
            if len(row) < 4 or row[3] in ("", "[]"):
                continue
            buf.append(row)
            count += 1
            if len(buf) >= chunk_size:
                yield _parse_rows(buf)
                buf = []
            if max_trips and count >= max_trips:
                break
        if buf:
            yield _parse_rows(buf)


def iter_matched_data(path, chunk_size=100_000, max_trips=None):
    """
    PLACEHOLDER for the map-matched data delivered by the other group.

    The format is not known yet. Implement this so it yields TripBatch objects:
      - edge_id must be the road network `fid`
      - start_off / end_off in metres from the edge start node
      - edge_enter / edge_dur per edge (only needed for interior edges)
    Everything downstream (historical profile, model, prediction) then works unchanged.
    """
    raise NotImplementedError("Map-matched data format not defined yet, see docstring.")


SOURCES = {"drpk": iter_drpk_csv, "matched": iter_matched_data}


def iter_trajectories(path, fmt="drpk", chunk_size=100_000, max_trips=None):
    for batch in SOURCES[fmt](path, chunk_size=chunk_size, max_trips=max_trips):
        yield clean_batch(batch)


def clean_batch(b: TripBatch, min_tt=30, max_tt=4 * 3600) -> TripBatch:
    """Drop trips with impossible travel times or no edges."""
    tt = b.travel_time
    keep = (tt >= min_tt) & (tt <= max_tt) & (np.diff(b.edge_ptr) > 0)
    if keep.all():
        return b
    counts = np.diff(b.edge_ptr)
    flat_keep = np.repeat(keep, counts)
    new_counts = counts[keep]
    return TripBatch(
        start_ts=b.start_ts[keep], end_ts=b.end_ts[keep], start_off=b.start_off[keep],
        end_off=b.end_off[keep], start_lonlat=b.start_lonlat[keep], end_lonlat=b.end_lonlat[keep],
        edge_ptr=np.concatenate([[0], np.cumsum(new_counts)]).astype(np.int64),
        edge_id=b.edge_id[flat_keep], edge_enter=b.edge_enter[flat_keep], edge_dur=b.edge_dur[flat_keep],
    )


def load_trajectories(path, fmt="drpk", max_trips=None, chunk_size=100_000) -> TripBatch:
    return TripBatch.concat(list(iter_trajectories(path, fmt, chunk_size, max_trips)))
