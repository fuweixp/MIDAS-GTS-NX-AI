"""Generated in memory. No input files required."""
from io import BytesIO
from struct import pack
import fpn_audit
import gts_audit
from mesh_check import require


def reject(reader, data):
    try:
        reader(BytesIO(data))
    except (ValueError, KeyError):
        return
    raise AssertionError("Expected rejection")


def block(group, name, values, kind="DATA", fmt="i"):
    label = ("DATAPOOL_COMPONENT_"+kind).encode("utf-16le").ljust(512, bytes(1))
    meta = ('"'+name+'" "'+group+'"').encode("utf-16le")
    data = pack("<"+fmt*len(values), *values)
    return label+pack("<I", len(meta))+meta+pack("<I", len(data))+data


def main():
    keys = [9, 3, 7, 5]
    points = [0,0,0, 1,0,0, 0,1,0, 0,0,1]
    raw = b"".join([
        block("_NODE", "_KEY", keys),
        block("_NODE", "_POSITION", points, fmt="d"),
        block("_ELEM", "_KEY", [2, 4]),
        block("_ELEM", "_TYPE", [8, 48]),
        block("_ELEM", "_NODE_IDS", [4, 6], "SIZE"),
        block("_ELEM", "_NODE_IDS", keys+keys[:3]*2),
        block("_STAG", "_AMESH", [1], "SIZE"),
        block("_STAG", "_AMESH", [1])])
    a = gts_audit.audit(BytesIO(raw))
    require(a["max_pair_gap_raw"] == 0 and a["stage_inventory"]["_AMESH"]["rows"] == 1)
    reject(gts_audit.audit, raw[:-1])
    reject(gts_audit.audit, raw+raw)
    text = b"VER,2.0.0\n"
    for j, k in enumerate(keys):
        text += ("NODE,%d,%d,%d,%d\n" % (k, *points[3*j:3*j+3])).encode()
    text += b"PSOLID,1,,2\nMISO,2\nCONST,1,3\nFPRES,1,2\n"
    row = b"TETRA,2,1,9,3,7,5\n"
    b = fpn_audit.audit(BytesIO(text+row))
    require(b["Q_min_p01_p05_p50"] == a["Q_min_p01_p05_p50"])
    require(abs(b["Q_min_p01_p05_p50"][0]-432**(1/3)/9) < 1e-10)
    require(b["unmatched_properties"] == b["pressure_outside_tetra"] == 0)
    require(fpn_audit.audit(BytesIO(text+row.replace(b",5", b",99")))["missing_node_cells"] == 1)
    require(fpn_audit.audit(BytesIO(text+row.replace(b"7,5", b"5,7")))["negative_raw"] == 1)
    reject(fpn_audit.audit, text+row+row)
    reject(fpn_audit.audit, text+row+b"NODE,9,0,0,0")
    reject(fpn_audit.audit, text.replace(b"2.0.0", b"?")+row)
    print("PASS: synthetic GTS and FPN checks")


if __name__ == "__main__":
    main()
