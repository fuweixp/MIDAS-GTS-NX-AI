"""Local STEP surface utility. Public coordinates and tolerances are metres."""
import argparse
import json
import tempfile
from pathlib import Path
import numpy as np
from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator
from scipy.ndimage import gaussian_filter
from OCP.collections import Array2_double
from OCP.GeomAPI import GeomAPI_PointsToBSplineSurface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Section
from OCP.gp import gp_Pnt, gp_Vec
from OCP.TopoDS import TopoDS, TopoDS_Shell
from OCP.TopAbs import TopAbs_FACE, TopAbs_WIRE, TopAbs_SOLID, TopAbs_EDGE, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.BRep import BRep_Tool, BRep_Builder
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs
from OCP.Interface import Interface_Static
from OCP.IFSelect import IFSelect_RetDone
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopLoc import TopLoc_Location

MM = 1000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parts(shape, kind):
    it = TopExp_Explorer(shape, kind)
    while it.More():
        yield it.Current()
        it.Next()


def stats(shape):
    require(not shape.IsNull() and BRepCheck_Analyzer(shape).IsValid(), "Invalid geometry")
    require(not list(parts(shape, TopAbs_SOLID)), "Expected surface, found solid")
    faces = list(parts(shape, TopAbs_FACE))
    wires = list(parts(shape, TopAbs_WIRE))
    require(faces and wires and all(BRep_Tool.IsClosed_s(w) for w in wires), "Missing or open wire")
    prop = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, prop)
    require(prop.Mass() > 0, "Zero area")
    return dict(faces=len(faces), loops=len(wires), area_m2=prop.Mass()/MM**2,
                centroid_m=[v/MM for v in prop.CentreOfMass().Coord()])


def read(path):
    reader = STEPControl_Reader()
    Interface_Static.SetCVal_s("xstep.cascade.unit","MM")
    require(reader.ReadFile(str(path))==IFSelect_RetDone and reader.TransferRoots()>0,"STEP read failed")
    shape = reader.OneShape()
    stats(shape)
    return shape


def write(shape, target):
    require(target.suffix.lower() in (".tms",".stp",".step"), "Output extension")
    before = stats(shape)
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("xstep.cascade.unit","MM")
    Interface_Static.SetCVal_s("write.step.unit","M")
    require(writer.Transfer(shape,STEPControl_AsIs)==IFSelect_RetDone,"Transfer failed")
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        path = Path(folder)/"surface.tms"
        require(writer.Write(str(path))==IFSelect_RetDone,"STEP write failed")
        after = stats(read(path))
        for k in before:
            require(np.allclose(before[k],after[k],rtol=1e-6,atol=1e-7),"Round trip changed "+k)
        with target.open("xb") as stream:
            stream.write(path.read_bytes())
    return after


def plane(points, z):
    xy = np.asarray(points,float)
    require(xy.ndim==2 and xy.shape[1]==2 and len(xy)>=3 and np.isfinite(xy).all(),"Polygon")
    if np.array_equal(xy[0],xy[-1]):
        xy = xy[:-1]
    require(len(np.unique(xy,axis=0))==len(xy)>=3,"Repeated vertex")
    x,y = xy.T
    if x @ np.roll(y,-1)-y @ np.roll(x,-1)<0:
        xy=xy[::-1]
    polygon=BRepBuilderAPI_MakePolygon()
    for a,b in xy:
        polygon.Add(gp_Pnt(a*MM,b*MM,z*MM))
    polygon.Close()
    face=BRepBuilderAPI_MakeFace(polygon.Wire(),True).Face()
    stats(face)
    return face


def clip(shape, polygon, low, high):
    require(high>low,"Clip elevation range")
    prism=BRepPrimAPI_MakePrism(plane(polygon,low),gp_Vec(0,0,(high-low)*MM)).Shape()
    return boolean(shape,prism)


def boolean(a,b):
    job=BRepAlgoAPI_Common(a,b)
    require(job.IsDone(),"Boolean failed")
    result=job.Shape()
    stats(result)
    return result


def distances(x,y,line):
    distance=np.full(x.shape,np.inf)
    for a,b in zip(line,line[1:]):
        dx,dy=b-a
        require(dx*dx+dy*dy>0,"Repeated station")
        t=np.clip(((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy),0,1)
        distance=np.minimum(distance,np.hypot(x-a[0]-t*dx,y-a[1]-t*dy))
    return distance


def build(spec, root):
    if spec["kind"]=="plane":
        face=plane(spec["polygon"],float(spec["z"]))
    else:
        require(spec["kind"]=="terrain","Unknown surface")
        x0,y0,x1,y1=spec["bounds"]
        nx,ny=spec["count"]
        require(x1>x0 and y1>y0 and min(nx,ny)>=4,"Invalid grid")
        x,y=np.meshgrid(np.linspace(x0,x1,nx),np.linspace(y0,y1,ny),indexing="ij")
        if "source" in spec:
            from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
            from OCP.gp import gp_Lin, gp_Dir
            model=read(root/spec["source"])
            scan=IntCurvesFace_ShapeIntersector()
            scan.Load(model,1e-6)
            low,high=spec["range"]
            require(high>low and not any(k in spec for k in ("points","contours","csv","extend")),
                    "Use one single-valued source and a vertical range")
            z=np.empty_like(x)
            for i,j in np.ndindex(x.shape):
                ray=gp_Lin(gp_Pnt(x[i,j]*MM,y[i,j]*MM,0),gp_Dir(0,0,1))
                scan.Perform(ray,low*MM,high*MM)
                require(scan.IsDone() and scan.NbPnt()>0,"Grid crosses a hole or source boundary")
                heights=[scan.Pnt(k+1).Z()/MM for k in range(scan.NbPnt())]
                require(np.ptp(heights)<1e-8,"Multiple elevations at same XY")
                z[i,j]=heights[0]
        else:
            samples = np.loadtxt(root/spec["csv"],delimiter=",",ndmin=2).tolist() if "csv" in spec else list(spec.get("points",[]))
            for line in spec.get("contours",[]):
                for a,b in zip(line["xy"],line["xy"][1:]):
                    step=float(line["step"])
                    require(step>0,"Contour step")
                    count=int(np.ceil(np.linalg.norm(np.subtract(a,b))/step))+1
                    samples.extend([u,v,line["z"]] for u,v in np.linspace(a,b,count))
            pts=np.unique(np.array(samples,float),axis=0)
            require(pts.ndim==2 and pts.shape[1]==3 and np.isfinite(pts).all(),"XYZ required")
            require(len(np.unique(pts[:,:2],axis=0))==len(pts),"Conflicting heights")
            z=LinearNDInterpolator(pts[:,:2],pts[:,2])(x,y)
            outside=np.isnan(z)
            if outside.any():
                require(spec.get("extend")=="nearest","Grid outside sample hull")
                z[outside]=NearestNDInterpolator(pts[:,:2],pts[:,2])(x[outside],y[outside])
        if "sigma" in spec:
            z=gaussian_filter(z,spec["sigma"],mode="nearest")
        z+=float(spec.get("offset",0))
        for op in spec.get("edits",[]):
            kind=op["kind"]
            require(kind in ("road","pad","slope"),"Unknown edit")
            if kind=="road":
                line=np.array(op["xy"],float)
                require(len(line)>=2 and op["width"]>0,"Road")
                dist=distances(x,y,line)-op["width"]/2
            else:
                left,bottom,right,top=op["box"]
                require(left<right and bottom<top,"Box")
                dist=np.hypot(np.maximum(0,np.maximum(left-x,x-right)),
                              np.maximum(0,np.maximum(bottom-y,y-top)))
            target=op["z"]+op.get("gx",0)*(x-x0)+op.get("gy",0)*(y-y0)
            require(op["blend"]>0,"Blend distance")
            t=np.clip(dist/op["blend"],0,1)
            z+=(target-z)*(1-t*t*(3-2*t))
        require(np.isfinite(z).all(),"Invalid heights")
        h=Array2_double(1,nx,1,ny)
        for i,j in np.ndindex(z.shape):
            h.SetValue(i+1,j+1,float(z[i,j]*MM))
        fit=GeomAPI_PointsToBSplineSurface()
        fit.Interpolate(h,x0*MM,(x1-x0)*MM/(nx-1),y0*MM,(y1-y0)*MM/(ny-1))
        require(fit.IsDone(),"Spline interpolation")
        face=BRepBuilderAPI_MakeFace(fit.Surface(),1e-6).Face()
    shell=TopoDS_Shell()
    builder=BRep_Builder()
    builder.MakeShell(shell)
    builder.Add(shell,face)
    return shell


def preview(shapes, path, tol, simplify=False):
    import plotly.graph_objects as go
    require(tol>0 and path.suffix.lower()==".html","Tolerance or extension")
    fig=go.Figure()
    for index,shape in enumerate(shapes):
        def tessellate(tol):
            from OCP.BRepTools import BRepTools
            BRepTools.Clean_s(shape)
            rows=[]
            mesh=BRepMesh_IncrementalMesh(shape,tol*MM,False,0.35,False)
            require(mesh.IsDone(),"Triangulation")
            for part in parts(shape,TopAbs_FACE):
                loc=TopLoc_Location()
                tri=BRep_Tool.Triangulation_s(TopoDS.Face(part),loc)
                v=np.array([tri.Node(j+1).Transformed(loc.Transformation()).Coord()
                            for j in range(tri.NbNodes())])/MM
                ids=np.array([tri.Triangle(j+1).Get() for j in range(tri.NbTriangles())])-1
                a,b,c=v[ids].transpose(1,0,2)
                q=2*np.sqrt(3)*np.linalg.norm(np.cross(b-a,c-a),axis=1)/np.maximum(
                    ((a-b)**2+(b-c)**2+(c-a)**2).sum(axis=1),np.finfo(float).tiny)
                rows.append((v,ids,q))
            return rows
        selected=tessellate(tol/4 if simplify else tol)
        if simplify:
            def grade(rows):
                values=np.concatenate([r[2] for r in rows])
                return len(values),values.min(),np.percentile(values,5)
            for candidate in (tol/2,tol):
                attempt=tessellate(candidate)
                n,m,p=grade(selected)
                nn,mm,pp=grade(attempt)
                if nn<n and mm>=m-1e-10 and pp>=p-1e-10:
                    selected=attempt
        for v,ids,q in selected:
            print("preview triangles, minimum Q",len(q),float(q.min()))
            fig.add_trace(go.Mesh3d(x=v[:,0],y=v[:,1],z=v[:,2],i=ids[:,0],j=ids[:,1],k=ids[:,2],
                name="Surface "+str(index+1),showlegend=True,opacity=.85,
                intensity=q,intensitymode="cell",colorscale="Viridis",cmin=0,cmax=1))
    fig.update_layout(scene_aspectmode="data",title="Surface preview | triangle quality")
    with path.open("x",encoding="utf-8") as f:
        f.write(fig.to_html(include_plotlyjs=True))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["build","clip","check","overlap","section","view"])
    parser.add_argument("files",type=Path,nargs="+")
    parser.add_argument("-o",type=Path)
    parser.add_argument("--tol",type=float,default=.01)
    parser.add_argument("--simplify",action="store_true")
    args=parser.parse_args()
    files=args.files
    act=args.action
    need={"build":1,"clip":2,"check":1,"overlap":2,"section":2}
    require(act=="view" or len(files)==need[act],"Check input count")
    require(bool(args.o)==(act in ("build","clip","view")),"Check -o option")
    if act in ("build","clip"):
        spec=json.loads(files[-1].read_text(encoding="utf-8-sig"))
        shape=build(spec,files[0].parent) if act=="build" else clip(read(files[0]),**spec)
        print(write(shape,args.o))
    elif act=="view":
        preview([read(f) for f in files],args.o,args.tol,args.simplify)
    elif act=="check":
        print(stats(read(files[0])))
    else:
        a,b=map(read,files)
        if act=="overlap":
            print(stats(boolean(a,b)))
        else:
            job=BRepAlgoAPI_Section(a,b)
            require(job.IsDone(),"Section failed")
            print(dict(edges=len(list(parts(job.Shape(),TopAbs_EDGE))),
                       vertices=len(list(parts(job.Shape(),TopAbs_VERTEX)))))


if __name__=="__main__":
    main()
