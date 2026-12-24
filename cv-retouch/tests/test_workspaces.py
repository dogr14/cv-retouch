"""Exercise the real loopback router without touching an existing photo catalog."""
import base64
from contextlib import closing
import http.client
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import review_web as web
import local_agent
import task_bridge
import workspaces


class WorkspaceTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=web.Desk(Path(tmp.name))
        self.server=web.bind_server(0,False)
        self.server.desk=self.home
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever,kwargs={"poll_interval":0.02},daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.port=self.server.server_port
        self.a=self.create("棚拍")
        self.b=self.create("户外")
        self.key="f"*24
        self.params=dict.fromkeys(web.LABELS,41)

    def create(self,name):
        return local_agent.call(self.port,"projects",dict(name=name))["id"]

    def status(self,url,**headers):
        with closing(http.client.HTTPConnection("127.0.0.1",self.port,timeout=5)) as con:
            con.request("GET",url,headers=headers)
            r=con.getresponse()
            return r.status,r.read()

    def add(self,project):
        desk=self.server.open_project(project)
        recipe=desk.store/"recipe.json"
        web.write_json(recipe,dict(digest="a"*64))
        desk.items[self.key]=dict(id=self.key,name="same.png",detail=True)
        desk.paths[self.key]=(desk.store/"same.png",recipe,desk.assets)
        return desk

    def test_index_and_empty_project_after_restart(self):
        rows=local_agent.call(self.port,"projects")
        self.assertEqual([p["id"] for p in rows],["default",self.b,self.a])
        self.assertTrue(all(set(p)=={"id","name"} for p in rows))
        self.assertNotIn(str(self.home.store),json.dumps(rows))
        with web.bind_server(0,False) as restart:
            restart.desk=web.Desk(self.home.store)
            self.assertEqual(restart.open_project(self.a).state()["items"],[])
        for key in (self.a,self.b,"default"):
            state=local_agent.call(self.port,"state",project=key)
            self.assertEqual(state["project"]["id"],key)
            self.assertEqual(state["registry"]["tasks"]["path"],workspaces.prefix(key)+"/api/local/tasks")
            self.assertEqual(self.status(workspaces.prefix(key)+"/")[0],200)

    def test_invalid_scope_never_falls_back_to_default(self):
        for name in ("../other"," ","棚拍","默认工程","C:/test","a"*49):
            with self.assertRaises(ValueError):
                self.create(name)
        with self.assertRaises(ValueError):
            local_agent.call(self.port,"projects",dict(name="Test",path="/tmp"))
        for url in ("/p/invalid/api/state","/p/"+"0"*32+"/api/state","/p/"+self.a+"/../api/state",
                    "/p/"+self.a+"/scripts/review_web.py","/p/"+self.a+"/projects.json"):
            self.assertEqual(self.status(url)[0],404)
        self.assertEqual(self.status("/p/"+self.a+"/api/projects",Origin="https://invalid.example")[0],403)
        self.assertEqual(len(workspaces.listing(self.home.db)),3)

    def test_same_photo_independent_resources(self):
        first=self.add(self.a)
        self.add(self.b)
        (first.assets/"thumb.jpg").write_bytes(b"only in A")
        (first.store/"retouch.ipynb").write_bytes(b"{}")
        weights=base64.b64encode(bytes([127])*1024**2).decode()
        first.save_selection(dict(id=self.key,name="face",weights=weights,params=self.params))
        first.save_mask(dict(id=self.key,bits=base64.b64encode(bytes([1])*131072).decode()))
        run="1"*32
        out=first.store/"exports"/run
        out.mkdir(parents=True)
        (out/"recipe.json").write_bytes(b"{}")
        with closing(sqlite3.connect(first.db)) as con:
            con.execute("INSERT INTO project_exports VALUES(?,?,?,?)",(run,self.key,"a"*64,web.now()))
            con.commit()
        for project in (self.a,self.b):
            m=local_agent.call(self.port,"project/"+self.key,project=project)
            for field in ("selections","masks","notebook","exports"):
                self.assertEqual(bool(m[field]),project==self.a)
            for url in ("/image/"+self.key+"/thumb.jpg","/export/"+run+"/recipe.json",
                        "/api/project/"+self.key+"/notebook"):
                self.assertEqual(self.status(workspaces.prefix(project)+url)[0],200 if project==self.a else 404)

    def test_preset_validation_and_persistence(self):
        first=self.add(self.a)
        self.add(self.b)
        preset=dict(id=self.key,name="珠光",params=self.params)
        local_agent.call(self.port,"presets",preset,project=self.a)
        self.assertEqual(local_agent.call(self.port,"presets",project=self.b),[])
        self.assertEqual(self.home.presets(),[])
        for bad in (preset,dict(preset,params={}),dict(preset,params=dict(self.params,rose=101)),
                    dict(preset,params=dict(self.params,blush=True))):
            with self.assertRaises(ValueError):
                local_agent.call(self.port,"presets",bad,project=self.a)
        self.assertEqual(web.Desk(first.store,project=self.a).presets()[0]["params"],self.params)

    def test_agent_queue_has_no_implicit_project_switch(self):
        a=self.server.open_project(self.a)
        self.server.open_project(self.b)
        task_bridge.publish(a.db,dict(task="a"*32,name="face"))
        self.assertEqual(local_agent.task_command(["active"],self.home.db),[])
        self.assertEqual(local_agent.task_command(["active","--project",self.b],self.home.db),[])
        active=local_agent.task_command(["active","--project",self.a],self.home.db)
        self.assertEqual(active[0]["name"],"face")
        with self.assertRaises(ValueError):
            local_agent.task_command(["active","--project","../"],self.home.db)

    def test_delete_project_recycles_folder_and_removes_index(self):
        desk=self.add(self.a)
        (desk.store/"extra.bin").write_bytes(b"payload")
        recycled=self.home.store/"mock-recycle-a"
        with patch("photo_projects.recycle_folder",side_effect=lambda p:p.rename(recycled)) as recycle:
            result=local_agent.call(self.port,"projects",dict(action="delete",id=self.a))
        self.assertEqual(result["id"],self.a)
        self.assertEqual(result["name"],"棚拍")
        self.assertGreater(result["files"],0)
        self.assertGreater(result["bytes"],0)
        recycle.assert_called_once_with(desk.store)
        self.assertTrue(recycled.is_dir())
        self.assertFalse(desk.store.exists())
        self.assertTrue(desk.timeline.closed)
        self.assertNotIn(self.a,self.server.projects)
        self.assertEqual([p["id"] for p in local_agent.call(self.port,"projects")],["default",self.b])
        self.assertEqual(self.status("/p/"+self.a+"/api/state")[0],404)
        with self.assertRaisesRegex(ValueError,"未登记"):
            workspaces.lookup(self.home.db,self.a)
        self.assertEqual(local_agent.call(self.port,"projects",dict(name="棚拍"))["name"],"棚拍")

    def test_delete_current_project_and_validation(self):
        first=self.home.store/"mock-recycle-b"
        with patch("photo_projects.recycle_folder",side_effect=lambda p:p.rename(first)):
            result=local_agent.call(self.port,"projects",dict(action="delete",id=self.b),project=self.a)
        self.assertEqual(result["id"],self.b)
        second=self.home.store/"mock-recycle-a"
        with patch("photo_projects.recycle_folder",side_effect=lambda p:p.rename(second)):
            result=local_agent.call(self.port,"projects",dict(action="delete",id=self.a),project=self.a)
        self.assertEqual(result["id"],self.a)
        self.assertEqual([p["id"] for p in local_agent.call(self.port,"projects")],["default"])
        self.assertEqual(self.status("/p/"+self.a+"/api/state")[0],404)
        for bad in (dict(action="delete",id="default"),dict(action="delete",id="invalid"),
                    dict(action="delete",id=self.a,path="/tmp")):
            with self.assertRaises(ValueError):
                local_agent.call(self.port,"projects",bad)

    def test_delete_busy_and_recycle_failure(self):
        desk=self.add(self.a)
        with closing(sqlite3.connect(desk.timeline.db)) as con,con:
            con.execute("INSERT INTO runs(run,photo,live) VALUES(?,?,1)",("r"*32,self.key))
        with patch("photo_projects.recycle_folder") as recycle:
            with self.assertRaisesRegex(ValueError,"Agent|运行"):
                local_agent.call(self.port,"projects",dict(action="delete",id=self.a))
            recycle.assert_not_called()
        self.assertIn(self.a,self.server.projects)
        self.assertFalse(desk.timeline.closed)
        with closing(sqlite3.connect(desk.timeline.db)) as con,con:
            con.execute("UPDATE runs SET live=0")
        with patch("photo_projects.recycle_folder",side_effect=PermissionError("locked")) as recycle:
            with self.assertRaises(ValueError):
                local_agent.call(self.port,"projects",dict(action="delete",id=self.a))
        recycle.assert_called_once_with(desk.store)
        self.assertIn(self.a,[p["id"] for p in local_agent.call(self.port,"projects")])
        self.assertTrue(desk.store.is_dir())
        self.assertNotIn(self.a,self.server.projects)
        again=self.server.open_project(self.a)
        self.assertIsNot(again,desk)
        self.assertFalse(again.timeline.closed)
