"""Offline editor for explicitly supported record layouts."""
import argparse
from io import BytesIO
from itertools import combinations
import json
from pathlib import Path
import struct
import numpy as np
import gts_audit
import fpn_audit


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


class Pool:
    def __init__(self, raw):
        self.raw, self.data, self.offsets = raw, {}, {}
        pos = 0
        while True:
            i = raw.find("DATAPOOL_COMPONENT_".encode("utf-16le"), pos)
            if i < 0:
                break
            start = i+516
            end = start+struct.unpack_from("<I", raw, start-4)[0]
            parts = raw[start:end].decode("utf-16le").split('"')
            kind = raw[i+38:i+46].decode("utf-16le")
            pos = end+4+struct.unpack_from("<I", raw, end)[0]
            check(pos <= len(raw) and len(parts) >= 5, "record boundary")
            key = parts[3], parts[1], kind
            check(key not in self.data, "ambiguous component")
            self.offsets[key] = end, pos
            self.data[key] = raw[end+4:pos]

    def get(self, group, name, dtype="<i4", kind="DATA"):
        return np.frombuffer(self.data[group,name,kind], dtype).copy()

    def put(self, group, name, value, dtype="<i4", kind="DATA"):
        key = group,name,kind
        check(key in self.data, "missing target")
        self.data[key] = np.asarray(value, dtype=dtype).tobytes()

    def build(self):
        out = bytearray()
        pos = 0
        for key, (end, after) in self.offsets.items():
            payload = self.data[key]
            out.extend(self.raw[pos:end])
            out.extend(struct.pack("<I", len(payload)))
            out.extend(payload)
            pos = after
        out.extend(self.raw[pos:])
        result = bytes(out)
        check(Pool(result).data == self.data, "round trip")
        return result


def number(value):
    v = float(value)
    check(np.isfinite(v), "nonfinite number")
    return v


def material(pool, op):
    key = pool.get("_MATL", "_KEY")
    idx, = np.flatnonzero(key == op["id"])
    iso = "_Data_Iso_General_PARAMETER_"
    contact = "_Data_tIntf_General_Interface_StructParam_"
    fields = {"E":iso+"ElasticModulus", "nu":iso+"PoissonRatio",
              "G":iso+"ShearModulus", "M":iso+"OedometerModulus",
              "Kn":contact+"NormalModulus", "Kt":contact+"ShearModulus"}
    name = op["field"]

    def read(label):
        a = pool.get("_MATL", fields[label], "<f8")
        check(len(a) == len(key), "material alignment")
        return a

    def write(label, val):
        a = read(label)
        check(np.isfinite(val), "material range")
        a[idx] = val
        pool.put("_MATL", fields[label], a, "<f8")

    check(name in ("E","nu","Kn","Kt"), "unsupported parameter")
    check(read(name)[idx] == number(op["old"]), "unexpected old value")
    v = number(op["value"])
    if name in ("Kn","Kt"):
        check(v > 0, "interface modulus")
        write(name, v)
        return
    e, nu = read("E")[idx], read("nu")[idx]

    def derived(e, nu):
        check(e > 0 and -1 < nu < .5, "elastic range")
        return e/(2*(1+nu)), e*(1-nu)/((1+nu)*(1-2*nu))

    check(np.allclose(derived(e,nu), [read("G")[idx],read("M")[idx]], atol=0, rtol=1e-7),
          "not consistent isotropic data")
    write(name, v)
    g, m = derived(read("E")[idx],read("nu")[idx])
    write("G", g)
    write("M", m)


def constraint(pool, op):
    g = "_GCONS"
    sizes = pool.get(g,"_NODE",kind="SIZE")
    ids = pool.get(g,"_NODE")
    flags = pool.get(g,"_DOF","u1").reshape(-1,8)
    i = int(op["row"])-1
    check(0 <= i < len(sizes) == len(flags) and sizes.min() >= 0 and sizes.sum()==len(ids),
          "constraint layout")
    check(flags[i,:6].tolist()==op["old"] and len(op["dof"])==6 and
          set(op["dof"]) <= {0,1}, "constraint mask")
    flags[i,:6] = op["dof"]
    pool.put(g,"_DOF",flags,"u1")
    if "nodes" in op:
        new = op["nodes"]
        check(new and all(type(j) is int for j in new) and len(set(new))==len(new) and set(new)<=set(pool.get("_NODE","_KEY")),
              "constraint nodes")
        a = int(sizes[:i].sum())
        check(ids[a:a+sizes[i]].tolist()==op["old_nodes"], "constraint membership")
        pool.put(g,"_NODE", np.concatenate([ids[:a],new,ids[a+sizes[i]:]]))
        sizes[i] = len(new)
        pool.put(g,"_NODE",sizes,kind="SIZE")


def metric(p):
    x,y,z = p[1:]-p[0]
    det = float(x @ np.cross(y,z))
    total = sum(float((p[i]-p[j]) @ (p[i]-p[j])) for i,j in combinations(range(4),2))
    return det, np.cbrt(432*det**2)/total if total else 0


def mutate(nodes, xyz, elems, cells, tags, locked, loaded, op):
    # Dense row indices internally, original keys on output.
    order = nodes.argsort()
    ix = order[np.searchsorted(nodes[order], cells)]
    check(np.array_equal(nodes[ix],cells), "missing node")
    nk = np.ones(len(nodes),bool)
    ek = np.ones(len(elems),bool)
    if op["action"]=="couple":
        touched = set()
        locked.update(cells[np.isin(elems,list(loaded))].ravel())
        for keep, drop in op["pairs"]:
            check(keep!=drop and not touched.intersection([keep,drop]) and
                  not {keep,drop}.intersection(locked), "protected or repeated pair")
            touched.update([keep,drop])
            a, = np.flatnonzero(nodes==keep)
            b, = np.flatnonzero(nodes==drop)
            check(np.array_equal(xyz[a],xyz[b]) and (ix==a).any() and (ix==b).any(),
                  "pair must coincide and be connected")
            ix[ix==b] = a
            nk[b] = False
        check(touched and np.all(np.diff(np.sort(ix,axis=1),axis=1)>0), "degenerate merge")
        check(len(np.unique(np.sort(ix,axis=1),axis=0))==len(ix), "duplicate cell")
        faces = np.concatenate([np.sort(ix[:,j],axis=1) for j in combinations(range(4),3)])
        check(np.unique(faces,axis=0,return_counts=True)[1].max()<=2, "nonmanifold face")
    else:
        floor = number(op["min_q"])
        check(0 < floor <= 1 and int(op["limit"])>0, "quality or limit")
        flat = ix.ravel()
        counts = np.bincount(flat,minlength=len(nodes))
        offsets = counts.cumsum()-counts
        owners = flat.argsort()//4
        done = 0
        busy = set()
        for center in np.flatnonzero(counts==4):
            if nodes[center] in locked or center in busy:
                continue
            if "box" in op:
                lo,hi = np.asarray(op["box"],float).reshape(2,3)
                if not np.all((xyz[center]>=lo)&(xyz[center]<=hi)):
                    continue
            star = owners[offsets[center]:offsets[center]+4]
            if len(np.unique(star))!=4 or not ek[star].all() or any(e in loaded for e in elems[star]):
                continue
            if not np.all(tags[star]==tags[star[0]]):
                continue
            old = ix[star]
            ring = np.setdiff1d(old,center)
            if len(ring)!=4 or len(np.unique(np.sort(old,axis=1),axis=0))!=4:
                continue
            det,q = metric(xyz[ring])
            if det < 0:
                ring[[0,1]]=ring[[1,0]]
            before = [metric(xyz[row]) for row in old]
            if min(d for d,_ in before)<=0 or not np.isclose(sum(d for d,_ in before),abs(det),rtol=1e-10,atol=0):
                continue
            if q < max(floor,min(v for _,v in before)):
                continue
            ix[star[0]]=ring
            ek[star[1:]]=False
            nk[center]=False
            busy.update(ring)
            done+=1
            if done>=int(op["limit"]):
                break
        check(done, "no eligible four-cell interior star")
    return nk, ek, nodes[ix]

def topology(pool, op):
    n,e = "_NODE","_ELEM"
    allowed = {n:{"_KEY","_FLAGS","_POSITION"},
               e:{"_KEY","_FLAGS","_TYPE","_OVERLAP","_PROPERTY","_NODE_IDS"}}
    for g,f,k in pool.data:
        check((g not in allowed or f in allowed[g]), "unsupported mesh column")
    nodes,elems = pool.get(n,"_KEY"),pool.get(e,"_KEY")
    xyz = pool.get(n,"_POSITION","<f8").reshape(-1,3)
    sizes = pool.get(e,"_NODE_IDS",kind="SIZE")
    raw = pool.get(e,"_NODE_IDS")
    offsets = sizes.cumsum(dtype=np.int64)-sizes
    tetra = sizes==4
    sub = offsets[tetra,None]+np.arange(4)
    locked = set(raw[np.repeat(~tetra,sizes)])
    loaded = set()
    for g,f,target in [("_GCONS","_NODE",locked),("_GPRES","_ELEMSIDE_ELEMITR",loaded)]:
        if (g,f,"DATA") in pool.data:
            target.update(pool.get(g,f))
    tags = [pool.get(e,"_PROPERTY")]
    for name in ["_FLAGS","_OVERLAP"]:
        if (e,name,"DATA") in pool.data:
            tags.append(pool.get(e,name))
    groups = {}
    for name,keys in [("_NODE_IDS",nodes),("_ELEM_IDS",elems)]:
        if ("_MSET",name,"DATA") not in pool.data:
            continue
        sz = pool.get("_MSET",name,kind="SIZE")
        ids = pool.get("_MSET",name)
        check(sz.sum()==len(ids) and np.all(sz>=0) and np.isin(ids,keys).all(),"group reference")
        groups[name] = np.split(ids,sz.cumsum()[:-1]) if len(sz) else []
        if name=="_ELEM_IDS":
            for group in groups[name]:
                tags.append(np.isin(keys,group))
    check(op.get("references_reviewed") is True, "review external references and independent sets")
    nk, keep, cells = mutate(nodes,xyz,elems[tetra],raw[sub],np.column_stack(tags)[tetra],
                              locked,loaded,op)
    cs = "_MESHCSYS"
    columns = {f for g,f,k in pool.data if g==cs}
    if columns:
        check(columns == {"_KEY","_MESHKEY","_UITYPE","_MESHCSYS"} and
              all(k=="DATA" for g,f,k in pool.data if g==cs), "unknown mesh system layout")
        linked = pool.get(cs,"_MESHKEY")
        check(np.array_equal(linked,nodes) and np.array_equal(pool.get(cs,"_KEY"),nodes),
              "mesh coordinate rows not aligned to node keys")
        for field in columns:
            values = pool.get(cs,field)
            check(len(values)==len(nodes), "mesh system stride")
            if field not in ("_KEY","_MESHKEY"):
                for a,b in op.get("pairs",[]):
                    check(values[nodes==a].item()==values[nodes==b].item(),"incompatible node systems")
            pool.put(cs,field,values[nk])
    ek = np.ones(len(elems),bool)
    ek[tetra] = keep
    raw[sub]=cells
    pool.put(e,"_NODE_IDS",raw[np.repeat(ek,sizes)])
    pool.put(e,"_NODE_IDS",sizes[ek],kind="SIZE")
    pool.put(n,"_POSITION",xyz[nk],"<f8")
    for g,mask in [(n,nk),(e,ek)]:
        for f in allowed[g]-{"_POSITION","_NODE_IDS"}:
            if (g,f,"DATA") in pool.data:
                pool.put(g,f,pool.get(g,f)[mask])
    for name,rows in groups.items():
        if not rows:
            continue
        if name=="_NODE_IDS" and op["action"]=="couple":
            for row in rows:
                for a,b in op["pairs"]:
                    row[row==b]=a
        valid = nodes[nk] if name=="_NODE_IDS" else elems[ek]
        rows = [row[np.isin(row,valid)] for row in rows]
        rows = [row[np.sort(np.unique(row,return_index=True)[1])] for row in rows]
        pool.put("_MSET",name,[len(row) for row in rows],kind="SIZE")
        pool.put("_MSET",name,np.concatenate(rows))


def text_edit(raw, op):
    bom = bytes.fromhex("efbbbf")
    lines = raw.removeprefix(bom).splitlines(keepends=True)
    action = op["action"]
    nodes, cells, locks, loads = [],[],set(),set()
    hits = 0
    for i,line in enumerate(lines):
        if not line.strip() or line.strip().startswith(b"$$"):
            continue
        body = line.rstrip(b"\r\n")
        a = body.split(b",")
        k = a[0].strip().upper()
        if action in ("material","constraint"):
            if k != (b"MISO" if action=="material" else b"CONST"):
                continue
            if int(a[1])!=op["id"] or (k==b"CONST" and int(a[2])!=op["node"]):
                continue
            j = 3 if k==b"CONST" else int(op["column"])
            check(j>=2 and b'"' not in body and a[j].strip().decode("ascii")==str(op["old"]),
                  "column or old value")
            v = str(op["value"])
            if k==b"CONST":
                check(v.isascii() and v.isdigit(), "direction code")
            else:
                number(v)
                check(all(c in "0123456789+-.Ee" for c in v), "numeric field")
            a[j]=v.encode("ascii")
            lines[i]=b",".join(a)+line[len(body):]
            hits+=1
            continue
        check(k in (b"VER",b"UNIT",b"NODE",b"TETRA",b"CONST",b"FPRES",b"PSOLID",b"MISO",b"END"),
              "unsupported FPN topology card")
        if k==b"NODE":
            check(not any(x.strip() for x in a[5:]), "node system or extra fields")
            nodes.append((i,int(a[1]),[number(x.upper().replace(b"D",b"E")) for x in a[2:5]]))
        elif k==b"TETRA":
            cells.append((i,*map(int,a[1:7])))
        elif k==b"CONST":
            locks.add(int(a[2]))
        elif k==b"FPRES":
            loads.add(int(a[2]))
    if action in ("material","constraint"):
        check(hits==1,"ambiguous or missing card")
    else:
        t = np.asarray(cells,dtype=np.int64)
        nk,ek,new = mutate(np.array([r[1] for r in nodes]), np.array([r[2] for r in nodes]),
                           t[:,1],t[:,3:],t[:,2:3],locks,loads,op)
        for keep,(i,_,_) in zip(nk,nodes):
            if not keep:
                lines[i]=b""
        for j,i in enumerate(t[:,0]):
            if not ek[j]:
                lines[i]=b""
            elif not np.array_equal(t[j,3:],new[j]):
                body=lines[i].rstrip(b"\r\n")
                a=body.split(b",")
                a[3:7]=[str(x).encode() for x in new[j]]
                lines[i]=b",".join(a)+lines[i][len(body):]
    return (bom if raw.startswith(bom) else b"")+b"".join(lines)


def edit(raw, fmt, plan):
    check(fmt in (".gts",".fpn"),"file extension")
    reader = gts_audit.audit if fmt==".gts" else fpn_audit.audit
    def audit(data):
        result = reader(BytesIO(data))
        for key,v in result.items():
            if key.startswith(("missing_","unmatched_")) or "unmatched_positive" in key or key in (
                    "negative_raw","zero_raw","pressure_outside_tetra"):
                check(not v, "audit failed: "+key)
        return result
    before = audit(raw)
    output = raw
    for op in plan:
        action = op["action"]
        check(action in ("material","constraint","couple","reduce"),"action")
        if fmt==".gts":
            pool = Pool(output)
            {"material":material,"constraint":constraint}.get(action,topology)(pool,op)
            updated = pool.build()
        else:
            updated = text_edit(output,op)
        check(updated!=output,"no change")
        after = audit(updated)
        output = updated
    check(output!=raw,"empty or cancelled plan")
    return output, {k:after[k]-before[k] for k in ("nodes","tetra")}


def main():
    parser=argparse.ArgumentParser(description="Apply a local JSON plan to a new model copy")
    parser.add_argument("model",type=Path)
    parser.add_argument("plan",type=Path)
    parser.add_argument("-o",type=Path,help="new model path, omit for preview")
    args=parser.parse_args()
    try:
        fmt=args.model.suffix.lower()
        with np.errstate(over="raise",invalid="raise",divide="raise"):
            data,delta=edit(args.model.read_bytes(),fmt,json.loads(args.plan.read_text(encoding="utf-8-sig")))
        if args.o:
            check(args.o.suffix.lower()==fmt,"output extension")
            with args.o.open("xb") as f:
                f.write(data)
            check(args.o.read_bytes()==data,"disk readback")
        print("Written" if args.o else "Preview",delta)
    except Exception as exc:
        reason = str(exc) if type(exc) is ValueError and len(str(exc))<80 else type(exc).__name__
        parser.exit(2,"Stopped: "+reason+"\n")


if __name__=="__main__":
    main()
