"""Aggregate checks only. No source identifiers are exported."""
import argparse
import json
from pathlib import Path
import numpy as np


def require(condition):
    if not condition:
        raise ValueError("Invalid or unsupported layout")


def inspect(keys, positions, elements, cells, pairs=None):
    require(len(keys) and len(cells) and len(keys) == len(positions))
    order = keys.argsort()
    keys = keys[order]
    positions = positions[order]
    require(np.isfinite(positions).all() and np.all(keys[1:] != keys[:-1]))
    require(len(np.unique(elements)) == len(elements))

    def locate(ids):
        ix = np.searchsorted(keys, ids).clip(0, len(keys)-1)
        ok = (keys[ix] == ids).all(axis=1)
        return positions[ix[ok]], int((~ok).sum())

    result = dict(nodes=len(keys), elements_checked=len(elements), tetra=len(cells))
    missing = negative = zero = 0
    scores = []
    for start in range(0, len(cells), 32768):
        points, absent = locate(cells[start:start+32768])
        missing += absent
        a, b, c = (points[:, 1:] - points[:, :1]).transpose(1, 0, 2)
        det = (a * np.cross(b, c)).sum(axis=1)
        negative += int((det < 0).sum())
        zero += int((det == 0).sum())
        edges = sum(((points[:, i]-points[:, j])**2).sum(axis=1)
                    for i in range(4) for j in range(i))
        scores.append(np.cbrt(432*det**2) / np.where(edges > 0, edges, 1))
    q = np.concatenate(scores)
    result.update(missing_node_cells=missing, negative_raw=negative, zero_raw=zero,
                  Q_min_p01_p05_p50=np.percentile(q, [0, 1, 5, 50]).tolist() if q.size else None)
    if pairs is not None:
        gap = absent = 0
        for start in range(0, len(pairs), 32768):
            x, lost = locate(pairs[start:start+32768])
            absent += lost
            if len(x):
                gap = max(gap, float(np.linalg.norm(x[:, :3]-x[:, 3:], axis=2).max()))
        result.update(interface_count=len(pairs), missing_interface_cells=absent,
                      max_pair_gap_raw=gap if len(pairs) > absent else None)
    return result


def run(reader):
    parser = argparse.ArgumentParser(description="Read-only subset audit. Keep results private.")
    parser.add_argument("model", type=Path)
    parser.add_argument("-o", type=Path, help="New local JSON report")
    args = parser.parse_args()
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            with args.model.open("rb") as stream:
                data = json.dumps(reader(stream), indent=2, allow_nan=False)
        if args.o:
            require(args.o.suffix.lower() == ".json")
            with args.o.open("x", encoding="utf-8") as target:
                target.write(data)
        else:
            print(data)
    except Exception as err:
        parser.exit(2, "Audit stopped (" + type(err).__name__ +
                    "). Check input layout, memory and output availability.\n")
