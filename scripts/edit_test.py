"""Synthetic positive and rejection cases for both writers."""
import numpy as np
from selftest import block
from model_edit import Pool, edit, metric, check


def fixture(join):
    p = [[0,0,0],[1,0,0],[0,1,0],[0,0,1]]
    if join:
        p += p[:3]+[[0,0,-1]]
        cells=[[1,2,3,4],[5,7,6,8]]
    else:
        p.append([.25]*3)
        cells=[]
        for j in range(4):
            row=[1,2,3,4]
            row[j]=5
            cells.append(row)
    keys=list(range(1,len(p)+1))
    ids=list(range(1,len(cells)+1))
    def data(g,f,v):
        return block(g,f,v,fmt="d")
    iso="_Data_Iso_General_PARAMETER_"
    gts=b"".join([block("_NODE","_KEY",keys), data("_NODE","_POSITION",sum(p,[])),
        block("_MESHCSYS","_KEY",keys),block("_MESHCSYS","_MESHKEY",keys),
        block("_MESHCSYS","_UITYPE",[0]*len(keys)),block("_MESHCSYS","_MESHCSYS",[0]*len(keys)),
        block("_ELEM","_KEY",ids),block("_ELEM","_TYPE",[8]*len(ids)),
        block("_ELEM","_PROPERTY",[1]*len(ids)),block("_ELEM","_NODE_IDS",[4]*len(ids),"SIZE"),
        block("_ELEM","_NODE_IDS",sum(cells,[])),block("_MATL","_KEY",[1]),
        data("_MATL",iso+"ElasticModulus",[1]), data("_MATL",iso+"PoissonRatio",[0]),
        data("_MATL",iso+"ShearModulus",[.5]),data("_MATL",iso+"OedometerModulus",[1]),
        block("_GCONS","_NODE",[4]),block("_GCONS","_NODE",[1],"SIZE"),
        block("_GCONS","_DOF",[0]*8,fmt="B"),block("_STAG","_AMESH",[1],"SIZE"),
        block("_STAG","_AMESH",[1]),block("_MSET","_NODE_IDS",keys),
        block("_MSET","_NODE_IDS",[len(keys)],"SIZE"),block("_MSET","_ELEM_IDS",ids),
        block("_MSET","_ELEM_IDS",[len(ids)],"SIZE")])
    text=["VER,2.0.0","PSOLID,1,,1","MISO,1,1","CONST,1,4,1"]
    text += ["NODE,"+",".join(map(str,[i]+v)) for i,v in zip(keys,p)]
    text += ["TETRA,"+",".join(map(str,[i,1]+v)) for i,v in zip(ids,cells)]
    return gts,("\n".join(text)+"\n").encode()


def main():
    for join in (False,True):
        op = dict(action="couple",pairs=[[1,5],[2,6],[3,7]]) if join else dict(action="reduce",min_q=.1,limit=1)
        op["references_reviewed"]=True
        for fmt,raw in zip([".gts",".fpn"],fixture(join)):
            plan=[dict(action="material",id=1,field="E",column=2,old=1,value=2)]
            if fmt==".gts":
                plan.append(dict(action="constraint",row=1,old=[0]*6,dof=[1]*3+[0]*3,
                                 old_nodes=[4],nodes=[1,4]))
            else:
                plan.append(dict(action="constraint",id=1,node=4,old="1",value="12"))
            out,delta=edit(raw,fmt,[op]+plan)
            check(delta==dict(nodes=-3 if join else -1,tetra=0 if join else -3),"counts")
            if fmt==".gts":
                pool=Pool(out)
                check(pool.get("_MATL","_Data_Iso_General_PARAMETER_ShearModulus","<f8")[0]==1,"G")
                check(pool.get("_GCONS","_NODE").tolist()==[1,4],"BC")
                check(pool.get("_GCONS","_DOF","u1")[:3].all(),"mask")
                check(pool.get("_STAG","_AMESH").tolist()==[1],"stage")
            else:
                check(b"MISO,1,2\n" in out and b"CONST,1,4,12\n" in out,"cards")
            for bad in [dict(plan[0],old=9),dict(action="couple",pairs=[[1,2]],references_reviewed=True)]:
                try:
                    edit(raw,fmt,[bad])
                except ValueError:
                    continue
                raise AssertionError("unexpected acceptance")
    print("PASS: both formats, parameters, constraints, reduction, coupling and rejection")


if __name__=="__main__":
    main()
