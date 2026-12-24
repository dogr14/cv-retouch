"""Offline synthetic Bayer DNG made from the local test portrait. No user workspace writes."""
import time
import json
from types import SimpleNamespace
import io
import tempfile
from pathlib import Path
from unittest.mock import patch
import psutil
from test_media_io import dng,Image,np,source,raw
from project_paths import CHECKS,INPUTS
import review_web as web
import precision_io
import export_image
import photo_package


def portrait_dng(path):
    with Image.open(INPUTS/"DSC_2692.png") as im:
        im.thumbnail((1800,1800))
        a=np.rot90(np.array(im.convert("RGB")))
    h,w=a.shape[:2]
    cfa=np.empty((h-h%2,w-w%2),np.uint16)
    for i,j,k in [(0,0,0),(0,1,1),(1,0,1),(1,1,2)]:
        x=a[i:cfa.shape[0]:2,j:cfa.shape[1]:2,k]/255
        cfa[i::2,j::2]=np.rint(65535*np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4))
    dng(path,cfa)


def run():
    with tempfile.TemporaryDirectory(dir=CHECKS) as tmp,patch.object(raw,"ROOT",Path(tmp)/"cache"):
        root=Path(tmp)
        path=root/"portrait.dng"
        portrait_dng(path)
        sha=source.sha(path)
        desk=web.Desk(root/"work",project="a"*32)
        start=time.perf_counter()
        def measure(label):
            nonlocal start
            print(label,round(time.perf_counter()-start,3),"s",psutil.Process().memory_info().peak_wset//1048576,"MiB",flush=True)
            start=time.perf_counter()
        with path.open("rb") as f:
            draft=desk.import_file(f,path.stat().st_size,path.name)
        measure("draft")
        data={k:draft[k] for k in ("draft","develop")}
        desk.drafts.run("preview",data)
        measure("preview")
        raw.render(raw.decode(path,data["develop"]),data["develop"])
        measure("full develop")
        key=desk.drafts.run("commit",data)["id"]
        measure("commit")
        desk=web.Desk(root/"work",project="a"*32)
        desk.boot()
        job=dict(id=key,params=desk.items[key]["params"],mask="")
        result=desk.export(job)
        measure("restart and export")
        original=desk.paths[key][0]
        for i,(label,spec) in enumerate(export_image.PRESETS.items()):
            stage=root/str(i)
            stage.mkdir()
            for name in ("retouched.png","recipe.json"):
                (stage/name).write_bytes((desk.store/"exports"/result["run"]/name).read_bytes())
            export_image.publish(stage,original,spec)
            measure(label)
        high=desk.export(dict(job,spec=dict(version=1,format="tiff",bit_depth=16)))
        folder=desk.store/"exports"/high["run"]
        master=precision_io.read_master(folder)
        recipe=folder/"recipe.json"
        assert json.loads(recipe.read_bytes())["working_depth"]==16
        np.testing.assert_array_equal(master,source.load(folder/"export.tif",False,True))
        assert np.unique(master[:,:,1]).size>256 and np.any(master%257)
        np.testing.assert_array_equal(source.eight(master),np.asarray(Image.open(folder/"retouched.png")))
        print("native green levels",np.unique(master[:,:,1]).size)
        measure("RAW -> 16-bit TIFF")
        replay=root/"replay"
        web.m14.main(SimpleNamespace(command="replay",recipe=recipe,input=original,out=replay,full=True))
        np.testing.assert_array_equal(master,precision_io.read_master(replay))
        measure("16-bit replay")
        wide=desk.export(dict(job,spec=dict(version=1,format="tiff",bit_depth=16,
                         color=dict(working_profile="Display P3",profile="Display P3"))))
        wide_folder=desk.store/"exports"/wide["run"]
        wide_recipe=wide_folder/"recipe.json"
        wide_master=precision_io.read_master(wide_folder)
        assert json.loads(wide_recipe.read_bytes())["working_profile"]=="Display P3"
        assert not np.array_equal(wide_master,master)
        np.testing.assert_array_equal(wide_master,source.load(wide_folder/"export.tif",False,True,
                                                              working_profile="Display P3"))
        with Image.open(wide_folder/"retouched.png") as preview:
            np.testing.assert_array_equal(source.preview(wide_master,"Display P3"),np.asarray(preview))
        assert wide["gamut"]["samples"]>0 and wide["gamut"]["output_changed"]==0
        measure("RAW -> Display P3 16-bit TIFF")
        wide_replay=root/"wide_replay"
        web.m14.main(SimpleNamespace(command="replay",recipe=wide_recipe,input=original,out=wide_replay,full=True))
        np.testing.assert_array_equal(wide_master,precision_io.read_master(wide_replay))
        measure("Display P3 replay")
        stream=io.BytesIO()
        photo_package.export_project(desk,key,stream)
        other=web.Desk(root/"other",project="b"*32)
        n=stream.tell()
        stream.seek(0)
        photo_package.import_project(other,stream,n)
        np.testing.assert_array_equal(source.load(original),source.load(other.paths[key][0]))
        assert source.sha(path)==source.sha(original)==sha
        measure("package")
        other.cache.report(clear=True)
        assert not list(raw.ROOT.glob("*/*.tif"))
        np.testing.assert_array_equal(source.load(original),source.load(other.paths[key][0]))
        token=other.photos.change(dict(id=key,action="inspect"))["token"]
        other.photos.change(dict(id=key,action="trash",token=token))
        assert key not in other.items
        other.photos.change(dict(id=key,action="restore"))
        assert key in other.items
        measure("cache, trash and restore")
        old_side=original.with_name("develop.json").read_bytes()
        draft=desk.drafts.run("reopen",dict(id=key))
        d=json.loads(json.dumps(draft["develop"]))
        d["tone"].update(exposure=-.05,whites=-3,vibrance=4)
        variant=desk.drafts.run("commit",dict(draft=draft["draft"],develop=d))["id"]
        assert variant!=key and source.sha(desk.paths[variant][0])==sha
        assert original.with_name("develop.json").read_bytes()==old_side
        desk=web.Desk(root/"work",project="a"*32)
        desk.boot()
        assert {key,variant}<=desk.items.keys() and desk.published(high["run"])
        assert desk.items[key]["develop_sha256"]!=desk.items[variant]["develop_sha256"]
        stream=io.BytesIO()
        photo_package.export_project(desk,variant,stream)
        n=stream.tell()
        stream.seek(0)
        assert photo_package.import_project(other,stream,n)==variant
        token=other.photos.change(dict(id=key,action="inspect"))["token"]
        other.photos.change(dict(id=key,action="trash",token=token))
        other=web.Desk(root/"other",project="b"*32)
        other.boot()
        assert key not in other.items and variant in other.items
        other.photos.change(dict(id=key,action="restore"))
        assert {key,variant}<=other.items.keys()
        measure("independent RAW version, package, restart and restore")


if __name__=="__main__":
    run()
