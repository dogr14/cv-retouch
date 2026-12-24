"""No user files or inference. Exercise both variants, rollback and all package boundaries."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import photo_package as pkg
import review_web as web
import test_photo_projects as fixture


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.a=web.Desk(root/"src",project="a"*32)
        self.b=web.Desk(root/"dst",project="b"*32)
        self.key,self.fine=fixture.populate(self.a)
        other,_=fixture.populate(self.a,"green")
        self.a.pipeline(self.key).write(None,dict(cv=[],layers=[],mask=""),"first")
        self.b.cache.prepare=self.prepare
        out=io.BytesIO()
        pkg.export_project(self.a,self.fine,out)
        self.raw=out.getvalue()
        self.assertNotIn(other.encode(),self.raw)

    @staticmethod
    def prepare(stage,source,prev,recipe,name,key):
        item=dict(id=key,name=name,sha256=pkg.sha(source.read_bytes()))
        web.write_json(stage/"item.json",item)
        return item

    def load(self,raw=None):
        data=self.raw if raw is None else raw
        return pkg.import_project(self.b,io.BytesIO(data),len(data))

    def test_roundtrip_both_versions_duplicate_and_trash(self):
        self.assertEqual(self.load(),self.fine)
        self.assertEqual(self.b.items[self.fine]["parent"],self.key)
        self.assertEqual(self.b.pipeline(self.key).read(),self.a.pipeline(self.key).read())
        with self.assertRaisesRegex(ValueError,"已有"):
            self.load()
        info=self.b.photos.inventory(self.key)
        self.b.photos.change(dict(action="trash",id=self.key,token=info["token"]))
        with self.assertRaisesRegex(ValueError,"回收站"):
            self.load()
        restart=web.Desk(self.b.store,project=self.b.project["id"])
        restart.boot()
        self.assertFalse(restart.items)
        restart.photos.change(dict(action="restore",id=self.key))
        self.assertIn(self.fine,restart.items)

    def test_skin_exposure_soft_mask_and_history(self):
        import numpy as np
        import local_grade
        grid=np.zeros((1024,1024),np.uint8)
        grid[:,100:600]=128
        grid[:,600:]=255
        flow=self.a.pipeline(self.key)
        state=flow.current(0)
        meta=json.dumps(dict(name="skin",mask="",params={}))
        raw=grid.tobytes()
        rev=self.a.mask_key(self.key,meta.encode()+raw)
        record=(rev,self.key,flow.scope[1],meta,raw,web.now())
        adjust=dict(exposure=12,warmth=0,saturation=0,headroom=True)
        layer=dict(selection=rev,adjust=adjust,enabled=True,name="skin",skin_receipt="c"*64)
        state["steps"]["layers"].append(layer)
        flow.write(state,state["steps"],"skin",selection=record)
        out=io.BytesIO()
        pkg.export_project(self.a,self.key,out)
        self.load(out.getvalue())
        restored=self.b.pipeline(self.key)
        self.assertEqual(restored.current(1),flow.current(1))
        def render(desk,node):
            image=np.full((32,64,3),140,np.uint8)
            image[5:10]=254
            local_grade.apply(image,desk.selection(self.key,node["selection"])[1],node["adjust"])
            return image
        expected=render(self.a,layer)
        self.assertTrue((expected[5:10]==254).all())
        self.assertEqual(len(np.unique(expected[0])),3)
        self.assertFalse(restored.mutate(dict(action="undo",revision=1))["layers"])
        node=restored.mutate(dict(action="redo",revision=2))["layers"][0]
        np.testing.assert_array_equal(render(self.b,node),expected)
        updated=restored.mutate(dict(action="edit_skin_exposure",revision=3,index=0,exposure=3))
        self.assertFalse(np.array_equal(render(self.b,updated["layers"][0]),expected))

    def alter(self,fn):
        result=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.raw)) as src,zipfile.ZipFile(result,"w") as dst:
            files={name:src.read(name) for name in src.namelist()}
            fn(files)
            for name,body in files.items():
                dst.writestr(name,body)
        return result.getvalue()

    def test_version_one_still_imports(self):
        def legacy(files):
            doc=json.loads(files["project.json"])
            doc["format"]="cvproj/1"
            del doc["files"]["source_meta.json"]
            del files["source_meta.json"]
            files["project.json"]=pkg.encode(doc)
            files["project.sha256"]=pkg.sha(files["project.json"])
        self.assertEqual(self.load(self.alter(legacy)),self.fine)

    def test_invalid_packages(self):
        def crossed(files):
            doc=json.loads(files["project.json"])
            doc["records"]["edit_steps"][0][0]="0"*24
            files["project.json"]=pkg.encode(doc)
            files["project.sha256"]=pkg.sha(files["project.json"])
        for bad in [self.raw[:-80],self.alter(lambda f:f.update({"../source.jpg":b"x"})),
                    self.alter(lambda f:f.update({"source.png":b"wrong"})),self.alter(crossed)]:
            with self.assertRaises(ValueError):
                self.load(bad)
            self.assertFalse(self.b.items)
            self.assertFalse((self.b.store/"imports"/self.key).exists())
        self.assertEqual(self.load(),self.fine)

    def test_missing_layer_reference_or_revision(self):
        for field,value in (("layers",[{"selection":"f"*64}]),("mask","f"*64)):
            def change(files):
                doc=json.loads(files["project.json"])
                row=doc["records"]["edit_steps"][0]
                row[6]=json.dumps(dict(json.loads(row[6]),**{field:value}))
                files["project.json"]=pkg.encode(doc)
                files["project.sha256"]=pkg.sha(files["project.json"])
            with self.assertRaisesRegex(ValueError,"缺少"):
                self.load(self.alter(change))
            self.assertFalse(self.b.items)

    def test_rollback_after_publish(self):
        with patch.object(self.b,"add",side_effect=OSError("busy")),self.assertRaises(OSError):
            self.load()
        self.assertFalse(self.b.paths)
        self.assertTrue(all(not p.exists() for p in pkg.destinations(self.b,[self.key,self.fine])))
        self.assertEqual(self.load(),self.fine)

    def test_interrupted_move_quarantined(self):
        ticket="f"*32
        ids=[self.key,self.fine]
        with pkg.closing(pkg.sqlite3.connect(self.b.db)) as con,con:
            con.execute("INSERT INTO package_pending VALUES(?,?)",(ticket,json.dumps(ids)))
        path=self.b.assets/self.key
        path.mkdir()
        (path/(".incoming-"+ticket)).touch()
        other=self.b.assets/self.fine
        other.mkdir()
        pkg.recover(self.b)
        self.assertFalse(path.exists())
        self.assertTrue(other.is_dir())
        self.assertTrue((self.b.store/"package-recovery"/ticket/"assets"/self.key).exists())
