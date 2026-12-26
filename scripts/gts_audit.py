"""Known uncompressed component layout only."""
from struct import unpack_from
import numpy as np
from mesh_check import inspect, require, run


def audit(stream):
    raw = stream.read()
    marker = "DATAPOOL_COMPONENT_".encode("utf-16le")
    records = {}
    pos = 0
    while True:
        i = raw.find(marker, pos)
        if i < 0:
            break
        require(i+516 <= len(raw))
        length = unpack_from("<I", raw, i+512)[0]
        end = i + 516 + length
        require(length % 2 == 0 and end+4 <= len(raw))
        meta = raw[i+516:end].decode("utf-16le").split('"')
        kind = raw[i+38:i+46].decode("utf-16le")
        pos = end + 4 + unpack_from("<I", raw, end)[0]
        require(pos <= len(raw) and len(meta) >= 5)
        if meta[3] in {"_NODE", "_ELEM", "_MSET", "_STAG", "_GCONS", "_GPRES"}:
            key = meta[3], meta[1], kind
            require(key not in records)
            records[key] = memoryview(raw)[end+4:pos]

    def get(group, field, kind="DATA", dtype="<i4"):
        return np.frombuffer(records[group, field, kind], dtype=dtype)

    def packed(group, field):
        sizes = get(group, field, "SIZE")
        ids = get(group, field)
        require(np.all(sizes >= 0) and sizes.sum(dtype=np.int64) == len(ids))
        return sizes, ids

    nodes = get("_NODE", "_KEY")
    xyz = get("_NODE", "_POSITION", dtype="<f8").reshape(-1, 3)
    elems = get("_ELEM", "_KEY")
    types = get("_ELEM", "_TYPE")
    sizes, ids = packed("_ELEM", "_NODE_IDS")
    require(len(types) == len(sizes) == len(elems))
    require(np.all(((types == 8) & (sizes == 4)) | ((types == 48) & (sizes == 6))))
    offsets = sizes.cumsum(dtype=np.int64)-sizes

    def subset(width):
        return ids[offsets[sizes == width, None] + np.arange(width)]

    result = inspect(nodes, xyz, elems, subset(4), subset(6))
    for group, field, target, label in [
        ("_MSET", "_NODE_IDS", nodes, "group_nodes"),
        ("_MSET", "_ELEM_IDS", elems, "group_elements"),
        ("_GCONS", "_NODE", nodes, "constraints"),
        ("_GPRES", "_ELEMSIDE_ELEMITR", elems, "pressure")]:
        if (group, field, "DATA") in records:
            refs = packed(group, field)[1] if group == "_MSET" else get(group, field)
            result[label+"_unmatched_positive"] = int((~np.isin(refs[refs > 0], target)).sum())
    stage = {}
    for field in ("_AMESH", "_ABSET", "_ALSET", "_DBSET"):
        if any(k[:2] == ("_STAG", field) for k in records):
            sizes, values = packed("_STAG", field)
            stage[field] = dict(rows=len(sizes), entries=len(values))
    result["stage_inventory"] = stage
    return result


if __name__ == "__main__":
    run(audit)
