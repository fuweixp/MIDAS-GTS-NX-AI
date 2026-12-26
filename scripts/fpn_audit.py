"""Comma separated linear tetrahedron subset, raw coordinates."""
from array import array
import numpy as np
from mesh_check import inspect, require, run


def audit(stream):
    nodes, xyz, cells = array("q"), array("d"), array("q")
    props, materials = {}, set()
    constraints, loads = array("q"), array("q")
    version = units = skipped = continuation = 0
    systems = set()
    for number, line in enumerate(stream):
        if number == 0:
            line = line.removeprefix(bytes.fromhex("efbbbf"))
        line = line.strip()
        if not line or line.startswith(b"$$"):
            continue
        a = [v.strip() for v in line.split(b",")]
        key = a[0].upper()
        if key == b"VER":
            require([x for x in a[1:] if x] == [b"2.0.0"])
            version += 1
        elif key == b"UNIT":
            units += 1
        elif key == b"NODE":
            nodes.append(int(a[1]))
            xyz.extend(float(v.upper().replace(b"D", b"E")) for v in (a[2], a[3], a[4]))
            systems.add(a[5] if len(a) > 5 else b"")
        elif key == b"TETRA":
            require(len(a) >= 7 and not any(a[7:]))
            cells.extend(map(int, a[1:7]))
        elif key == b"PSOLID":
            require(int(a[1]) not in props)
            props[int(a[1])] = int(a[3])
        elif key == b"MISO":
            materials.add(int(a[1]))
        elif key == b"CONST":
            constraints.append(int(a[2]))
        elif key == b"FPRES":
            loads.append(int(a[2]))
        elif not key:
            continuation += 1
        else:
            skipped += 1
    require(version == 1)
    keys = np.asarray(nodes)
    t = np.asarray(cells).reshape(-1, 6)
    result = inspect(keys, np.asarray(xyz).reshape(-1, 3), t[:, 0], t[:, 2:])
    result.update(unit_cards=units, node_system_variants=len(systems),
                  unparsed_cards=skipped, unparsed_continuations=continuation,
                  unmatched_properties=len(set(np.unique(t[:, 1]))-props.keys()),
                  materials_outside_miso=len(set(props.values())-materials),
                  unmatched_constraint_nodes=len(np.setdiff1d(constraints, keys)),
                  pressure_outside_tetra=len(np.setdiff1d(loads, t[:, 0])))
    return result


if __name__ == "__main__":
    run(audit)
