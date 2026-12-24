"""Inspect saved M1.4 masks against the new parser on the same three photographs."""
import argparse
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from retouch import load, display, write_json, metadata, check
from studio import read
from style_m11 import restore_maps
from pearl_core import local_maps, geometry
import portrait_masks as pm
from project_paths import INPUTS, PROCESSED

ROOT=Path(__file__).resolve().parents[2]


def measure(rgb,opaque,ids):
    skin=(ids==2)|(ids==3)
    edge=aligned=0
    for axis in (0,1):
        gradient=np.abs(np.diff(rgb.astype(np.int16),axis=axis)).max(axis=2)
        left,right=np.moveaxis(opaque,axis,0)[:-1],np.moveaxis(opaque,axis,0)[1:]
        valid=np.diff(skin,axis=axis)&np.moveaxis(left&right,0,axis)
        edge+=int(valid.sum())
        aligned+=int((valid&(gradient>=15)).sum())
    return dict(skin_pixels=int(skin.sum()),opaque_transitions=edge,
                aligned=aligned,aligned_percent=round(100*aligned/max(edge,1),2),
                face_pixels=int((ids==3).sum()),hair_pixels=int((ids==1).sum()))


def overlay(image,box,ids,side=480):
    l,t,r,b=box
    crop=np.array(display(cv2.resize(image[t:b,l:r],(side,side),interpolation=cv2.INTER_AREA)))
    x=((l+(np.arange(side)+.5)*(r-l)/side)*1024/image.shape[1]).astype(int)
    y=((t+(np.arange(side)+.5)*(b-t)/side)*1024/image.shape[0]).astype(int)
    labels=ids[np.ix_(y,x)]
    for k,color in [(2,(255,185,24)),(3,(0,255,179))]:
        contours,_=cv2.findContours((labels==k).astype(np.uint8),cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(crop,contours,-1,color,1,cv2.LINE_AA)
    return crop


def study(folder,gpu):
    folder.mkdir(parents=True,exist_ok=False)
    rows=[]
    bodies=[]
    report={}
    for n in ("2692","2709","2718"):
        source=INPUTS/f"DSC_{n}.png"
        path=PROCESSED/f"m14-study-02/{n}/recipe.json"
        rec=read(path)
        check(metadata(source)[0]==rec["source"],"source differs from frozen recipe")
        img=load(source,False)
        old,_=restore_maps(path,rec["maps"])
        face=np.asarray(rec["landmarks"])
        score=read(PROCESSED/f"m13-study-02/{n}/report.json")["inference"]["landmark_score"]
        (ids,wt),info=pm.segment(img,gpu,face,score)
        mode=geometry(face,score,ids)
        _,weights=local_maps(ids,wt,face,mode)
        small=cv2.resize(img,(1024,1024),interpolation=cv2.INTER_AREA)
        rgb=np.asarray(display(small))
        opaque=small[:,:,3]==255 if small.shape[2]==4 else np.ones(ids.shape,bool)
        report[n]=dict(old=measure(rgb,opaque,old),fine=measure(rgb,opaque,ids),mode=mode,
                       old_mode=rec["mode"],head=info["head_used"],active=int((weights>0).sum()))
        print(n,report[n],flush=True)
        rows.append(np.hstack([overlay(img,rec["crop"],labels) for labels in (old,ids)]))
        full=np.array(display(cv2.resize(img,(384,576),interpolation=cv2.INTER_AREA)))
        active=cv2.resize(weights,(384,576),interpolation=cv2.INTER_AREA)[:,:,None]/510.
        bodies.append(np.rint(full*(1-active)+np.array([0,255,185])*active).astype(np.uint8))
        del img
    Image.fromarray(np.vstack(rows)).save(folder/"boundaries.jpg",quality=96,subsampling=0)
    Image.fromarray(np.hstack(bodies)).save(folder/"skin.jpg",quality=96,subsampling=0)
    write_json(folder/"metrics.json",report)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--gpu",default="RTX 2060")
    args=p.parse_args()
    study(args.out,args.gpu)
