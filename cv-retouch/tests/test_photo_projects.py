"""Disposable photo projects. No model, user catalog or real image is needed."""
import base64
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import review_web as web
import test_workspaces


def populate(desk,color="red"):
    buf=io.BytesIO()
    Image.new("RGB",(256,256),color).save(buf,format="PNG")
    raw=buf.getvalue()
    sha=hashlib.sha256(raw).hexdigest()
    root=sha[:24]
    fine=hashlib.sha256((sha+web.portrait_masks.VERSION).encode()).hexdigest()[:24]
    folder=desk.store/"imports"/root
    folder.mkdir(parents=True)
    (folder/"source.png").write_bytes(raw)
    web.write_json(folder/"info.json",dict(name="same.png",file="source.png"))
    for key,path in [(root,folder),(fine,desk.refined_dir(root))]:
        (path/"base").mkdir(parents=True)
        if key==fine:
            web.write_json(path/"base/report.json",dict(inference=dict(segmentation=web.portrait_masks.VERSION)))
        (path/"detail").mkdir()
        web.write_json(path/"detail/recipe.json",dict(digest="a"*64,base={}))
        cache=desk.assets/key/("a"*16)
        cache.mkdir(parents=True)
        web.write_json(cache/"item.json",dict(name="same.png",id=key,sha256=sha,detail=True))
    desk.boot()
    return root,fine


class PhotoTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=Path(tmp.name)
        self.desk=web.Desk(self.store,project="f"*32)
        self.key,self.fine=populate(self.desk)

    def change(self,action,**kwargs):
        return self.desk.photos.change(dict(action=action,id=self.fine,**kwargs))

    def restart(self):
        self.desk=web.Desk(self.store,project="f"*32)
        self.desk.boot()

    def restore(self):
        return self.desk.photos.change(dict(action="restore",id=self.key))

    def test_windows_recycle_and_restore(self):
        self.change("trash",token=self.change("inspect")["token"])
        entry=self.desk.state()["trash"][0]
        request=dict(action="recycle",id=self.key,removed=entry["removed"])
        archive=self.store/"photo-trash"/self.key
        recycled=self.store/"mock-recycle"
        with patch("photo_projects.recycle_folder",side_effect=lambda p:p.rename(recycled)) as move:
            with self.assertRaises(Exception):
                self.desk.photos.change(dict(request,removed="old"))
            move.assert_not_called()
            self.desk.photos.change(request)
            move.assert_called_once_with(archive)
        self.restart()
        self.assertFalse(self.desk.state()["trash"])
        self.assertNotIn(self.key,self.desk.items)
        recycled.rename(archive)
        self.assertEqual(self.desk.state()["trash"],[entry])
        self.restore()
        self.assertIn(self.fine,self.desk.items)

    def test_reversible_group_and_export(self):
        desk=self.desk
        other,_=populate(desk,"blue")
        key=self.key
        source=desk.paths[key][0]
        raw=source.read_bytes()
        mask=desk.save_mask(dict(id=self.fine,bits=base64.b64encode(b"x"*131072)))["mask"]
        run="c"*32
        notebook=self.store/"run-notebooks"/self.fine/(run+".ipynb")
        notebook.parent.mkdir(parents=True)
        notebook.write_bytes(b"notebook")
        export=self.store/"exports"/run/"retouched.png"
        export.parent.mkdir(parents=True)
        export.write_bytes(b"published")
        with closing(sqlite3.connect(desk.db)) as con,con:
            con.execute("INSERT INTO project_exports VALUES(?,?,?,?)",(run,self.fine,"a"*64,"today"))
        before=self.change("inspect")
        self.assertEqual(before["records"]["masks"],1)
        self.assertEqual(before["managed"]["files"],3)
        self.assertEqual(before["published"]["bytes"],9)
        result=self.change("trash",token=before["token"])
        self.assertEqual(result["ids"],[key,self.fine])
        self.assertTrue(desk.published(run))
        self.assertFalse(notebook.exists())
        self.assertFalse((desk.assets/key).exists())
        self.assertEqual(source.read_bytes(),raw)
        self.assertEqual(export.read_bytes(),b"published")
        self.restart()
        self.assertEqual(len(self.desk.state()["trash"]),1)
        self.assertIn(other,self.desk.items)
        self.assertNotIn(key,self.desk.items)
        self.assertNotIn(self.fine,self.desk.paths)
        with self.assertRaisesRegex(ValueError,"回收站"):
            self.desk.import_file(io.BytesIO(raw),len(raw),"new.png")
        self.restore()
        self.assertEqual(notebook.read_bytes(),b"notebook")
        self.assertEqual(self.desk.items[self.fine]["parent"],key)
        self.assertIsNotNone(self.desk.exclusion(dict(id=self.fine,mask=mask)))
        self.assertEqual(self.change("inspect")["managed"],before["managed"])
        self.restart()
        self.assertIn(self.fine,self.desk.items)
        self.assertEqual(self.desk.state()["trash"],[])

    def test_stale_token_busy_and_destination_conflict(self):
        token=self.change("inspect")["token"]
        (self.desk.assets/self.fine/"new.png").write_bytes(b"test")
        with self.assertRaisesRegex(ValueError,"变化"):
            self.change("trash",token=token)
        with closing(sqlite3.connect(self.desk.timeline.db)) as con,con:
            con.execute("INSERT INTO runs(run,photo,live) VALUES('run',?,1)",(self.key,))
        with self.assertRaisesRegex(ValueError,"运行"):
            self.change("trash",token=token)
        with closing(sqlite3.connect(self.desk.timeline.db)) as con,con:
            con.execute("UPDATE runs SET live=0")
        self.change("trash",token=self.change("inspect")["token"])
        (self.desk.assets/self.fine).mkdir()
        with self.assertRaisesRegex(ValueError,"已存在"):
            self.restore()
        self.assertIn(self.key,self.desk.photos.bin)

    def test_rollback_and_crash_recovery(self):
        entry=self.change("inspect")
        rename=Path.rename
        def fail_second(path,destination):
            if path==self.desk.assets/self.fine:
                raise PermissionError()
            return rename(path,destination)
        with patch.object(Path,"rename",fail_second),self.assertRaises(PermissionError):
            self.change("trash",token=entry["token"])
        self.assertEqual(self.change("inspect")["token"],entry["token"])
        self.desk.photos.record(entry,"moving")
        self.desk.photos.move(entry,True)
        self.restart()
        self.assertIn(self.fine,self.desk.paths)
        self.assertEqual(self.desk.state()["trash"],[])
        self.change("trash",token=entry["token"])
        entry=self.desk.photos.bin[self.key]
        self.desk.photos.record(entry,"restoring")
        self.desk.photos.move(entry,False)
        self.restart()
        self.assertIn(self.key,self.desk.photos.bin)
        self.restore()

    def test_changed_original_rejected(self):
        source=self.desk.paths[self.key][0]
        self.change("trash",token=self.change("inspect")["token"])
        Image.new("RGB",(256,256),"green").save(source)
        with self.assertRaisesRegex(ValueError,"原片"):
            self.restore()
        self.assertIn(self.key,self.desk.photos.bin)
        self.assertFalse(self.desk.items)


class PhotoApiTests(TestCase):
    def test_recycle_through_http(self):
        case=test_workspaces.WorkspaceTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        key,fine=populate(case.server.open_project(case.a))
        desk=case.server.open_project(case.a)
        info=test_workspaces.local_agent.call(case.port,"photos",dict(id=key,action="inspect"),project=case.a)
        test_workspaces.local_agent.call(case.port,"photos",
            dict(id=key,action="trash",token=info["token"]),project=case.a)
        entry=test_workspaces.local_agent.call(case.port,"photos",project=case.a)["trash"][0]
        archive=desk.store/"photo-trash"/key
        recycled=case.home.store/"mock-recycle-http"
        with patch("photo_projects.recycle_folder",side_effect=lambda p:p.rename(recycled)) as move:
            result=test_workspaces.local_agent.call(case.port,"photos",
                dict(action="recycle",id=key,removed=entry["removed"]),project=case.a)
            move.assert_called_once_with(archive)
        self.assertEqual(result["ids"],[key,fine])
        self.assertTrue(recycled.is_dir())
        self.assertEqual(test_workspaces.local_agent.call(case.port,"photos",project=case.a)["trash"],[])

    def test_workspace_isolation(self):
        case=test_workspaces.WorkspaceTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        key,fine=populate(case.server.open_project(case.a))
        populate(case.server.open_project(case.b))
        def call(project,action,**data):
            return test_workspaces.local_agent.call(case.port,"photos",dict(id=key,action=action,**data),project=project)
        args=["--port",str(case.port),"--project",case.a]
        cli=test_workspaces.local_agent.photos_command
        self.assertEqual(cli(["list",*args])["photos"][0]["ids"],[key,fine])
        info=call(case.a,"inspect")
        self.assertEqual(info,cli(["inspect","--id",fine,*args]))
        self.assertNotIn(str(case.home.store),json.dumps(info))
        with self.assertRaises(ValueError):
            call(case.b,"trash",token=info["token"])
        with self.assertRaises(ValueError):
            call(case.a,"trash",token=info["token"],path="../")
        self.assertEqual(cli(["trash","--id",fine,"--token",info["token"],*args])["ids"],[key,fine])
        self.assertFalse(cli(["list",*args])["photos"])
        self.assertIn(fine,case.server.open_project(case.b).items)
        self.assertEqual(len(call(case.a,"restore")["state"]["items"]),2)
