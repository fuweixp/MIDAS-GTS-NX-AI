from pathlib import Path
import tempfile
from tms import *


def test():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        terrain=dict(kind="terrain",bounds=[0,0,4,4],count=[9,9],contours=[
            dict(xy=[[0,0],[4,0]],z=0,step=1),dict(xy=[[0,4],[4,4]],z=1,step=1)])
        (root/"points.csv").write_text("0,0,0\n1,0,0\n0,1,1\n1,1,1\n")
        extended=build(dict(kind="terrain",bounds=[-1,-1,2,2],count=[7,7],csv="points.csv",extend="nearest"),root)
        stats(extended)
        upper=build(terrain,root)
        target=root/"a.tms"
        info=write(upper,target)
        require(np.isclose(info["area_m2"],4*np.sqrt(17)),"Gradient or units")
        a=read(target)
        sampled=build(dict(kind="terrain",source="a.tms",bounds=[1,1,3,3],count=[5,5],
                           range=[-1,2],offset=-1),root)
        require(np.isclose(stats(sampled)["centroid_m"][2],-.5),"Sampled surface")
        poly=[[1,1],[3,1],[3,3],[1,3]]
        b=build(dict(kind="plane",polygon=poly,z=.5),root)
        require(np.isclose(write(b,root/"b.tms")["area_m2"],4),"Plane area")
        require(np.isclose(stats(boolean(b,b))["area_m2"],4),"Overlap")
        require(list(parts(BRepAlgoAPI_Section(a,b).Shape(),TopAbs_EDGE)),"Intersection")
        cut=clip(a,poly,-1,2)
        require(np.isclose(write(cut,root/"cut.tms")["area_m2"],np.sqrt(17)),"Clip area")
        lower=build(dict(terrain,offset=-2),root)
        require(not list(parts(BRepAlgoAPI_Section(a,lower).Shape(),TopAbs_EDGE)),"Layers")
        road=dict(kind="road",xy=[[0,0],[4,4]],width=1,blend=1,z=1)
        pad=dict(kind="pad",box=[1,1,2,2],blend=1,z=1)
        slope=dict(pad,kind="slope",gx=.1)
        changed=build(dict(terrain,edits=[road,pad,slope],sigma=.5),root)
        write(changed,root/"changed.tms")
        preview([changed,b],root/"view.html",.02,True)
        require((root/"view.html").stat().st_size>0,"HTML")
        try:
            write(b,target)
        except FileExistsError:
            pass
        else:
            raise ValueError("Overwrite")
        print("PASS: synthetic STEP surface workflow")


if __name__=="__main__":
    test()
