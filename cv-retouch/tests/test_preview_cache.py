"""M4.1 uses the real project router and disposable deterministic previews."""
from contextlib import closing
import hashlib
import sqlite3
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import local_agent
import portrait_pipeline
import preview_cache
import review_web
import test_photo_projects
import test_workspaces


def build(folder,source,previous,recipe,name,key):
    for n in ("base.jpg","mask1.png"):
        (folder/n).write_bytes(bytes.fromhex(key))
    return dict(id=key,sha256=preview_cache.digest(source))


def fill(desk,color):
    key,fine=test_photo_projects.populate(desk,color)
    desk.cache.prepare=build
    src,recipe,folder=desk.paths[key]
    build(folder,src,None,recipe,"",key)
    return key,folder


class CacheTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=review_web.Desk(Path(tmp.name),project="e"*32)
        self.key,self.folder=fill(self.d,"red")
        self.cache=self.d.cache

    def test_clear_rebuild_and_preserve_unmanaged(self):
        files=["thumb.jpg","item.json","other.png","raw.json"]
        for name in files:
            if name!="item.json":
                (self.folder/name).write_bytes(b"keep")
        original={n:(self.folder/n).read_bytes() for n in files}
        expected=(self.folder/"base.jpg").read_bytes()
        data=self.cache.report(clear=True)
        self.assertEqual(data["removed_bytes"],24)
        self.assertEqual(data["files"],0)
        self.assertEqual(original,{n:(self.folder/n).read_bytes() for n in files})
        self.assertEqual(self.cache.read(self.key,"base.jpg"),expected)
        self.assertEqual(self.cache.report()["preview_bytes"],24)
        with self.assertRaises(ValueError):
            self.cache.read(self.key,"../item.json")

    def test_history_is_measured_but_never_evicted(self):
        archive=self.d.store/"run-notebooks"/self.key/"published.ipynb"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"history")
        with closing(sqlite3.connect(self.d.timeline.db)) as con,con:
            con.execute("INSERT INTO evidence VALUES(?,?,?)",("a","b",b"frozen"))
        result=self.cache.report(clear=True)
        self.assertEqual(result["evidence_bytes"],6)
        self.assertEqual(result["archive_bytes"],7)
        self.assertEqual(archive.read_bytes(),b"history")
        with patch.object(preview_cache.os,"link",side_effect=PermissionError()),self.assertLogs(level="WARNING"):
            self.assertEqual(self.cache.read(self.key,"base.jpg"),bytes.fromhex(self.key))
        self.assertFalse((self.folder/"base.jpg").exists())

    def test_access_survives_restart_and_expiry(self):
        other,path=fill(self.d,"blue")
        self.cache.used.clear()
        with patch.object(preview_cache.time,"time",return_value=100):
            self.cache.read(other,"base.jpg")
        with patch.object(preview_cache.time,"time",return_value=200):
            self.cache.read(self.key,"base.jpg")
        restarted=review_web.Desk(self.d.store,project=self.d.project["id"])
        restarted.cache.prepare=build
        restarted.cache.limit=24
        with patch.object(preview_cache.time,"time",return_value=210):
            restarted.boot()
        self.assertFalse((path/"base.jpg").exists())
        self.assertTrue((self.folder/"base.jpg").exists())
        with patch.object(preview_cache.time,"time",return_value=200+8*86400):
            restarted.cache.maintain()
        self.assertEqual(restarted.cache.report()["files"],0)

    def test_mismatch_or_missing_input_retained(self):
        path=self.folder/"mask1.png"
        path.write_bytes(b"manual")
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.cache.report(clear=True)["skipped"],[self.key])
        self.assertEqual(path.read_bytes(),b"manual")
        self.assertTrue((self.folder/"base.jpg").exists())
        self.d.paths[self.key][0].unlink()
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.cache.report(clear=True)["removed_bytes"],0)

    def test_zero_budget_and_trash(self):
        self.cache.limit=0
        self.cache.maintain()
        self.assertEqual(self.cache.read(self.key,"mask1.png"),bytes.fromhex(self.key))
        self.assertEqual(self.cache.report()["files"],0)
        self.cache.limit=1024
        self.cache.read(self.key,"mask1.png")
        info=self.d.photos.inventory(self.key)
        self.d.photos.change(dict(action="trash",id=self.key,token=info["token"]))
        self.assertEqual(self.cache.report(clear=True)["removed_bytes"],0)
        self.d.photos.change(dict(action="restore",id=self.key))
        self.assertEqual(self.cache.report()["preview_bytes"],24)

    def test_native_lru_parent_group_and_byte_limit(self):
        native=portrait_pipeline.NativeCache()
        native.per_photo=2
        fine=next(k for k,it in self.d.items.items() if it.get("parent")==self.key)
        base=np.zeros((64,64,3),np.uint8)
        frame=base+20
        s=SimpleNamespace(desk=self.d,key=self.key,base=base,frame=frame,grids=["grid"],
                          pixel_sha=hashlib.sha256(frame).hexdigest(),alpha_mask=None)
        native.save("a",s)
        native.save("b",s)
        s.frame=base
        native.restore("a",s,dict(steps=[1]))
        np.testing.assert_array_equal(s.frame,frame)
        s.key=fine
        native.save("c",s)
        self.assertEqual(list(native.items),["a","c"])
        native.limit=native.size//2
        native.save("d",s)
        self.assertEqual(list(native.items),["d"])
        native.clear(self.key)
        self.assertEqual(native.size,0)


class CacheApiTests(TestCase):
    def test_project_scope(self):
        case=test_workspaces.WorkspaceTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        a=case.server.open_project(case.a)
        b=case.server.open_project(case.b)
        key,_=fill(a,"green")
        fill(b,"green")
        args=["--port",str(case.port),"--project",case.a]
        self.assertEqual(local_agent.cache_command(["status",*args])["preview_bytes"],24)
        with self.assertRaises(ValueError):
            local_agent.call(case.port,"cache",dict(action="clear",path="../"),project=case.a)
        self.assertEqual(local_agent.cache_command(["clear",*args])["removed_bytes"],24)
        self.assertEqual(b.cache.report()["preview_bytes"],24)
        status,body=case.status("/p/"+case.a+"/image/"+key+"/base.jpg")
        self.assertEqual((status,body),(200,bytes.fromhex(key)))
