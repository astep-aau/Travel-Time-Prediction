"""
Data Access component (report 4.2.4): the only module that knows the database schema
and file formats. It only READS from the shared aSTEP database.

Sources
  db          public.trajectories (the DRPK trajectories loaded by the aSTEP Get Data job)
  db-matched  map_matching.matched_trajectories (the map-matching group's output; empty at the
              time of writing, so this source is untested against real rows)
  csv         the original DRPK csv files (for working without the database)

Formats (same in the database and the csv files)
  road_points: [[segment_fid, entry_ts, speed_m_s, duration_s], ...] in driving order
  gps_points:  [(offset_m, ts, lon, lat), ...]; the first and last point are the trip start/end.
               offset_m = distance from the segment's start node to the point, along the segment.

  python data_access.py --check          prints a few parsed rows from the database
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import struct
import sys
from dataclasses import dataclass, fields

import numpy as np

import config

csv.field_size_limit(min(sys.maxsize, 2**31 - 1))


# ============================================================================ road network
@dataclass
class RoadNetwork:
    edge_u: np.ndarray        # (E,) start node osmid
    edge_v: np.ndarray        # (E,) end node osmid
    length: np.ndarray        # (E,) metres
    road_class: np.ndarray    # (E,) index into config.HIGHWAY_CLASSES
    maxspeed: np.ndarray      # (E,) km/h, NaN when missing

    @property
    def n_edges(self):
        return len(self.edge_u)

    def save(self, path):
        np.savez_compressed(path, **{f.name: getattr(self, f.name) for f in fields(self)})

    @classmethod
    def load(cls, path):
        z = np.load(path)
        return cls(**{f.name: z[f.name] for f in fields(cls)})


def road_class_index(highway) -> int:
    """'primary_link' -> primary, "['primary', 'secondary']" -> primary, anything else -> unknown."""
    v = (highway or "").lower()
    for i, name in enumerate(config.HIGHWAY_CLASSES[:-1]):
        if name in v:
            return i
    return len(config.HIGHWAY_CLASSES) - 1


def parse_maxspeed(value) -> float:
    m = re.search(r"\d+(\.\d+)?", str(value or ""))
    if not m:
        return np.nan
    speed = float(m.group())
    return speed * 1.609 if "mph" in str(value) else speed


def _build_network(fid, u, v, length, highway, maxspeed) -> RoadNetwork:
    fid = np.asarray(fid, dtype=np.int64)
    E = int(fid.max()) + 1
    order = np.full(E, -1, dtype=np.int64)
    order[fid] = np.arange(len(fid))
    if (order < 0).any():
        raise ValueError("osm_edges.fid is not contiguous 0..E-1")
    return RoadNetwork(
        edge_u=np.asarray(u, dtype=np.int64)[order],
        edge_v=np.asarray(v, dtype=np.int64)[order],
        length=np.asarray(length, dtype=np.float64)[order],
        road_class=np.array([road_class_index(h) for h in highway], dtype=np.int8)[order],
        maxspeed=np.array([parse_maxspeed(m) for m in maxspeed], dtype=np.float32)[order],
    )


def load_network_db(conninfo=None) -> RoadNetwork:
    import psycopg
    with psycopg.connect(conninfo or config.DB_CONNINFO) as conn, conn.cursor() as cur:
        cur.execute("SELECT fid, u, v, length, highway, maxspeed FROM public.osm_edges")
        rows = cur.fetchall()
    fid, u, v, length, highway, maxspeed = zip(*rows)
    return _build_network(fid, u, v, length, highway, maxspeed)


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
            layout[d[:11].split(b"\0")[0].decode("ascii")] = (pos, d[16])
            pos += d[16]
        f.seek(hlen)
        out = {w: [] for w in wanted}
        for start in range(0, n, 20000):
            m = min(20000, n - start)
            buf = f.read(m * rlen)
            for i in range(m):
                for w in wanted:
                    p, l = layout[w]
                    out[w].append(buf[i * rlen + p: i * rlen + p + l].strip().decode("utf-8", "ignore"))
    return out


def load_network_shapefile(map_dir) -> RoadNetwork:
    """Same network from the OSMnx shapefile export (edges.dbf), for working without the database."""
    d = _read_dbf(os.path.join(map_dir, "edges.dbf"), ["fid", "u", "v", "length", "highway", "maxspeed"])
    return _build_network([int(x) for x in d["fid"]], [int(x) for x in d["u"]], [int(x) for x in d["v"]],
                          [float(x) for x in d["length"]], d["highway"], d["maxspeed"])


# ============================================================================ trajectories
DATASET_CODES = {name: i for i, name in enumerate(config.DATASETS)}


@dataclass
class TripBatch:
    dataset: np.ndarray       # (T,) index into config.DATASETS (used for the random-split comparison)
    start_ts: np.ndarray      # (T,) departure (local time as unix seconds)
    end_ts: np.ndarray        # (T,) arrival
    start_off: np.ndarray     # (T,) metres from the first segment's start node to the start point
    end_off: np.ndarray       # (T,) metres from the last segment's start node to the end point
    edge_ptr: np.ndarray      # (T+1,) offsets into the flat per-segment arrays
    edge_id: np.ndarray       # (M,) segment fid
    edge_enter: np.ndarray    # (M,) entry time
    edge_dur: np.ndarray      # (M,) duration in seconds

    @property
    def n(self):
        return len(self.start_ts)

    @property
    def travel_time(self):
        return self.end_ts - self.start_ts

    def subset(self, keep):
        keep = np.asarray(keep, dtype=bool)
        counts = np.diff(self.edge_ptr)
        flat = np.repeat(keep, counts)
        return TripBatch(
            dataset=self.dataset[keep], start_ts=self.start_ts[keep], end_ts=self.end_ts[keep],
            start_off=self.start_off[keep], end_off=self.end_off[keep],
            edge_ptr=np.concatenate([[0], np.cumsum(counts[keep])]).astype(np.int64),
            edge_id=self.edge_id[flat], edge_enter=self.edge_enter[flat], edge_dur=self.edge_dur[flat],
        )

    @staticmethod
    def concat(batches):
        batches = [b for b in batches if b.n]
        ptrs, total = [np.zeros(1, dtype=np.int64)], 0
        for b in batches:
            ptrs.append(b.edge_ptr[1:] + total)
            total += b.edge_ptr[-1]
        kw = {f.name: np.concatenate([getattr(b, f.name) for b in batches])
              for f in fields(TripBatch) if f.name != "edge_ptr"}
        return TripBatch(edge_ptr=np.concatenate(ptrs), **kw)

    def save(self, path):
        np.savez(path, **{f.name: getattr(self, f.name) for f in fields(self)})

    @classmethod
    def load(cls, path):
        z = np.load(path)
        return cls(**{f.name: z[f.name] for f in fields(cls)})


def _points(value):
    if isinstance(value, str):
        value = json.loads(value.replace("(", "[").replace(")", "]"))
    return value


def _rows_to_batch(rows) -> TripBatch:
    """rows: iterable of (dataset_name, gps_points, road_points)."""
    head, ds, segs, lens = [], [], [], []
    for name, gps, road in rows:
        gps, road = _points(gps), _points(road)
        if not gps or not road:
            continue
        (so, sts, *_), (eo, ets, *_) = gps[0], gps[-1]
        head.append((sts, ets, so, eo))
        ds.append(DATASET_CODES.get(name, -1))
        segs.extend(road)
        lens.append(len(road))
    if not head:
        return None
    head = np.asarray(head, dtype=np.float64)
    flat = np.asarray(segs, dtype=np.float64).reshape(-1, 4)
    return TripBatch(
        dataset=np.asarray(ds, dtype=np.int8), start_ts=head[:, 0], end_ts=head[:, 1],
        start_off=head[:, 2], end_off=head[:, 3],
        edge_ptr=np.concatenate([[0], np.cumsum(lens)]).astype(np.int64),
        edge_id=flat[:, 0].astype(np.int32), edge_enter=flat[:, 1], edge_dur=flat[:, 3].astype(np.float32),
    )


def _chunks(iterable, size):
    buf = []
    for x in iterable:
        buf.append(x)
        if len(buf) >= size:
            yield buf
            buf = []
    if buf:
        yield buf


def iter_trips_db(source="db", datasets=None, conninfo=None, chunk_size=50_000, max_trips=None, log=print):
    import psycopg
    datasets = datasets or config.DATASETS
    if source == "db":
        sql = ("SELECT dataset, gps_points::text, road_points::text FROM public.trajectories "
               "WHERE dataset = ANY(%s)")
    elif source == "db-matched":
        # The matched table has no start/end points, so they are taken from public.trajectories.
        sql = ("SELECT m.dataset, t.gps_points::text, m.road_points::text "
               "FROM map_matching.matched_trajectories m "
               "JOIN public.trajectories t ON t.trajectory_id = m.trajectory_id AND t.dataset = m.dataset "
               "WHERE m.dataset = ANY(%s)")
    else:
        raise ValueError(source)
    if max_trips:
        sql += f" LIMIT {int(max_trips)}"
    n = 0
    with psycopg.connect(conninfo or config.DB_CONNINFO) as conn:
        with conn.cursor(name="ttp_trips") as cur:   # server-side cursor: rows are streamed
            cur.itersize = chunk_size
            cur.execute(sql, (datasets,))
            for rows in _chunks(cur, chunk_size):
                b = _rows_to_batch(rows)
                if b is not None:
                    n += b.n
                    log(f"read {n} trips from the database")
                    yield b


def iter_trips_csv(data_dir, datasets=None, chunk_size=100_000, max_trips=None, log=print):
    for name in datasets or config.DATASETS:
        path = os.path.join(data_dir, name + ".csv")
        n = 0
        with open(path, newline="", encoding="utf-8") as f:
            reader = ((name, row[2], row[3]) for row in csv.reader(f) if len(row) >= 4)
            for rows in _chunks(reader, chunk_size):
                if max_trips:
                    rows = rows[:max(0, max_trips - n)]
                b = _rows_to_batch(rows)
                if b is not None:
                    n += b.n
                    log(f"read {n} trips from {name}.csv")
                    yield b
                if max_trips and n >= max_trips:
                    break


def load_trips(source, data_dir=None, max_trips=None, log=print, per_batch=None) -> TripBatch:
    """per_batch: optional function applied to every chunk while reading (keeps memory low)."""
    it = iter_trips_csv(data_dir, max_trips=max_trips, log=log) if source == "csv" else \
        iter_trips_db(source, max_trips=max_trips, log=log)
    return TripBatch.concat([per_batch(b) if per_batch else b for b in it])


def check(conninfo=None):
    """Print a few parsed rows so the formats can be verified before a long training run."""
    import psycopg
    with psycopg.connect(conninfo or config.DB_CONNINFO) as conn, conn.cursor() as cur:
        cur.execute("SELECT dataset, gps_points::text, road_points::text FROM public.trajectories LIMIT 3")
        rows = cur.fetchall()
        cur.execute("SELECT count(*) FROM (SELECT 1 FROM map_matching.matched_trajectories LIMIT 1) x")
        matched = cur.fetchone()[0]
    for name, gps, road in rows:
        print(name, "| gps:", gps[:120], "| road:", road[:120])
    b = _rows_to_batch(rows)
    print("parsed: start_ts", b.start_ts, "travel time", b.travel_time, "offsets", b.start_off, b.end_off)
    print("segments in first trip:", np.diff(b.edge_ptr)[0], "first:", b.edge_id[0], b.edge_enter[0], b.edge_dur[0])
    ok = (b.travel_time > 0).all() and (b.start_off >= 0).all() and (b.edge_dur > 0).any()
    print("format looks OK" if ok else "FORMAT PROBLEM: check gps_points/road_points layout")
    print("map_matching.matched_trajectories has rows:", bool(matched))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    if ap.parse_args().check:
        check()
