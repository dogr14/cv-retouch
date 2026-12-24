"""Agent-only project history, stale writes and composition regression tests."""
import base64
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import review_web as web
import local_agent
import search_agent


class EditTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.key="a"*24
        self.recipe=self.root/"recipe.json"
        web.write_json(self.recipe,dict(digest="b"*64))
        self.params=dict(web.BASE,**dict.fromkeys(web.AXES,20))
        self.d=web.Desk(self.root)
        self.d.paths[self.key]=(None,self.recipe,None)
        self.d.items[self.key]=dict(id=self.key,name="same.jpg",detail=True)
        self.flow=self.d.pipeline(self.key)
        self.blank=dict.fromkeys(web.local_grade.RANGES,0)
        self.grid=web.np.zeros((1024,1024),web.np.uint8)
        self.grid[:,:512]=255
        rev=self.d.save_selection(dict(id=self.key,name="脸颊",params=self.params,
             weights=base64.b64encode(self.grid).decode()))
        self.row=dict(selection=rev["selection"],adjust=self.blank)
        self.d.local_frame=Mock(side_effect=lambda *_:(web.np.full((64,64,3),120,web.np.uint8),self.grid))
        self.api=self.d.tasks.dispatch
        self.state=self.run_step("open",params=self.params)

    def run_step(self,action,**opts):
        args=dict(id=self.key,action=action,revision=getattr(self,"state",{}).get("revision"))
        args.update(opts)
        result=self.d.process_steps(args)
        if "revision" in result:
            self.state=result
        return result

    def preview(self):
        data=dict(id=self.key,params=self.state["params"],mask=self.state["mask"],
                  layers=self.flow.enabled(self.state)+[self.row],pipeline_revision=self.state["revision"])
        task=self.api(None,"create",data)
        self.api(task["task"],"preview",dict(expected_revision=0,request_id="one",text="提亮一点"))
        return task

    def approve(self,task):
        result=self.api(task["task"],"resolve",dict(owner=task["owner"],action="apply",expected_revision=1))
        self.state=result["pipeline"]

    def test_repeated_selection_and_reopen(self):
        self.approve(self.preview())
        self.approve(self.preview())
        self.assertEqual(len(self.state["layers"]),2)
        self.assertTrue(self.run_step("compose")["image"])
        self.run_step("toggle",kind="layers",index=0)
        self.assertEqual(len(self.flow.enabled(self.state)),1)
        self.run_step("remove",kind="layers",index=1)
        self.assertIsNone(self.run_step("compose")["image"])
        reopened=web.Desk(self.root)
        reopened.paths=self.d.paths
        self.assertEqual(reopened.pipeline(self.key).read()["revision"],4)
        self.run_step("restore",target=2)
        self.assertEqual(len(self.flow.enabled(self.state)),2)
        self.assertEqual(len(self.flow.history()),6)

    def test_reject_outdated_agent_and_export(self):
        task=self.preview()
        self.run_step("toggle",kind="cv",index=0)
        with self.assertRaises(ValueError):
            self.approve(task)
        self.assertFalse(self.state["layers"])
        with self.assertRaises(ValueError):
            self.run_step("export",revision=0)
        with self.assertRaises(ValueError):
            self.run_step("toggle",kind="cv",index=1,revision=True)
        self.assertEqual(self.flow.read()["revision"],1)

    def test_undo_redo_and_branch(self):
        self.assertFalse(self.state["undo"])
        self.run_step("toggle",kind="cv",index=0)
        self.run_step("toggle",kind="cv",index=1)
        self.assertEqual(set(self.state["params"].values()),{0})
        self.run_step("undo")
        self.run_step("undo")
        self.assertFalse(self.state["undo"])
        self.assertEqual(self.params,self.state["params"])
        self.run_step("redo")
        self.run_step("redo")
        self.assertFalse(self.state["redo"])
        self.run_step("undo")
        self.run_step("profile",params=self.params)
        with self.assertRaises(ValueError):
            self.run_step("redo")
        self.assertEqual(self.flow.read(2)["steps"]["cv"][1]["enabled"],False)

    def test_replay_protection_and_visible_export(self):
        self.approve(self.preview())
        mask=self.d.save_mask(dict(id=self.key,bits=base64.b64encode(web.np.packbits(self.grid>0)).decode()))["mask"]
        self.run_step("protect",mask=mask)
        self.d.export=Mock(return_value={"ok":True})
        self.run_step("export")
        job,rows=self.d.export.call_args.args
        self.assertEqual(job["mask"],mask)
        self.assertFalse(rows[0][0].any())
        self.run_step("undo")
        self.run_step("export")
        self.assertTrue(self.d.export.call_args.args[1][0][0].any())
        self.run_step("toggle",kind="layers",index=0)
        self.run_step("export")
        self.assertIsNone(self.d.export.call_args.args[1])

    def test_recipe_boundaries(self):
        self.approve(self.preview())
        web.write_json(self.recipe,dict(digest="c"*64))
        self.assertIsNone(self.d.pipeline(self.key).read())
        with self.assertRaises(ValueError):
            self.run_step("open",legacy=[self.row],params=self.params)
        self.run_step("open",params=self.params)
        self.assertFalse(self.state["layers"])

    def test_agent_preset_and_search(self):
        srv=web.bind_server(0,False)
        srv.desk=self.d
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever,kwargs={"poll_interval":0.02},daemon=True).start()
        self.addCleanup(srv.shutdown)
        args=["--id",self.key,"--port",str(srv.server_port)]
        local_agent.pipeline_command(args+["--save-as","测试"])
        self.d.search=Mock(return_value=dict(params=dict(self.params,blush=39)))
        request=SimpleNamespace(port=srv.server_port,id=self.key,style="common",radius=10,
                                mask="",profile=None,export=False,commit_revision=0)
        self.assertEqual(search_agent.run(request)["pipeline"]["params"]["blush"],39)
        with self.assertRaises(ValueError):
            search_agent.run(request)
        saved=local_agent.pipeline_command(args+["--preset","测试","--revision","1"])
        self.assertEqual(saved["params"],self.params)
        self.assertEqual(len(local_agent.pipeline_command(args+["--history"])),3)

    def test_tool_stack_and_replay(self):
        adjust=dict(tool="invert",blend="normal",strength=50,opacity=100,feather=0)
        def add(p):
            self.run_step("add_tool",selection=self.row["selection"],adjust=p)
        add(adjust)
        add(dict(adjust,tool="dodge",strength=100))
        self.assertTrue(self.run_step("compose")["image"])
        self.d.export=Mock(side_effect=lambda job,local:dict(stack=local))
        def render():
            frame=self.d.local_frame()[0]
            web.local_grade.render(frame,self.run_step("export")["stack"],None)
            return frame
        self.assertEqual(render()[0,0,0],255)
        self.run_step("move",kind="layers",index=1,target=0)
        self.assertEqual(render()[0,0,0],15)
        self.run_step("undo")
        self.assertEqual(render()[0,0,0],255)
        self.run_step("redo")
        self.run_step("edit_tool",index=1,adjust=dict(adjust,opacity=0))
        self.assertEqual(render()[0,0,0],240)
        self.approve(self.preview())
        frame=self.d.local_frame()[0]
        record=web.local_grade.freeze(self.root,frame,self.run_step("export")["stack"],self.grid)
        replay=self.d.local_frame()[0]
        web.local_grade.render(replay,web.local_grade.restore(self.recipe,record),self.grid)
        web.np.testing.assert_array_equal(frame,replay)
        self.assertTrue((frame[:,32:]==120).all())

    def test_tool_masks_and_validation(self):
        p=dict(tool="invert",opacity=100,feather=32,strength=20,blend="normal")
        for bad in (dict(p,opacity=101),dict(p,blend="invalid"),dict(p,tool="invalid")):
            with self.assertRaises(ValueError):
                self.run_step("add_tool",selection=self.row["selection"],adjust=bad)
        self.assertEqual(self.flow.read()["revision"],self.state["revision"])
        frame=web.np.full((64,64,4),120,web.np.uint8)
        frame[...,3]=255
        frame[0,:,3]=0
        for op in web.local_grade.TOOLS:
            out=frame.copy()
            web.local_grade.apply(out,self.grid,dict(p,tool=op))
            web.np.testing.assert_array_equal(out[0],frame[0])
            web.np.testing.assert_array_equal(out[:,32:],frame[:,32:])
            if op=="invert":
                self.assertTrue(120<out[1,31,0]<out[1,0,0])

    def test_readonly_tool_preview(self):
        self.d.layer_stamp=Mock(return_value=1)
        p=dict(tool="invert",strength=20,opacity=80,blend="normal",feather=0)
        data=dict(id=self.key,revision=self.state["revision"],adjust=p,
                  weights=base64.b64encode(self.grid).decode())
        def preview(payload):
            return web.layer_preview.preview(self.d,payload,web.proxy)
        first=preview(data)
        self.assertNotEqual(first["image"],first["before"])
        del data["weights"]
        data.update(token=first["token"],adjust=dict(p,opacity=0))
        self.assertEqual(first["before"],preview(data)["image"])
        self.assertEqual(self.d.local_frame.call_count,1)
        self.assertEqual(len(self.flow.history()),1)
        self.assertEqual(len(self.d.selections(self.key)),1)
        self.d.layer_stamp.return_value=2
        self.assertTrue(preview(data)["expired"])
        self.run_step("add_tool",selection=self.row["selection"],adjust=p)
        with self.assertRaises(ValueError):
            preview(data)

    def test_native_crop_with_neighbours(self):
        np=web.np
        rng=np.random.default_rng(927)
        img=rng.integers(0,256,(991,1321,4),dtype=np.uint8)
        img[...,3]=255
        img[430:450,:,3]=128
        self.d.local_frame=Mock(side_effect=lambda *_:(img.copy(),self.grid))
        self.d.layer_stamp=Mock(return_value=42)
        grid=np.zeros_like(self.grid)
        grid[70:910,200:920]=210
        sel=self.d.save_selection(dict(id=self.key,name="centre",params=self.params,
             weights=base64.b64encode(grid).decode()))
        p=dict(tool="unsharp",opacity=70,strength=45,blend="normal",feather=3)
        for op in ("blur","dodge","high_pass"):
            self.run_step("add_tool",**sel,adjust=dict(p,tool=op))
        old=self.flow.read()
        steps=old["steps"]
        steps["layers"].append(dict(**sel,adjust=dict(self.blank,smooth=55,sculpt=40),enabled=True,name="agent"))
        self.state=self.flow.view(self.flow.write(old,steps,"test"))
        data=dict(id=self.key,revision=self.state["revision"],index=1,adjust=p)
        web.layer_preview.preview(self.d,data,web.proxy)
        window=self.d.tool_window
        l,t,r,b=window.box
        self.assertEqual((r-l,b-t),(512,512))
        expected=img.copy()
        for i,row in enumerate(self.state["layers"]):
            web.local_grade.apply(expected,grid,p if i==1 else row["adjust"],self.grid)
        np.testing.assert_array_equal(window.render(p),expected[t:b,l:r])

    def test_tool_tiles_match_single_pass(self):
        from unittest.mock import patch
        np=web.np
        rng=np.random.default_rng(21)
        src=rng.integers(0,256,(179,201,4),dtype=np.uint8)
        src[...,3]=255
        src[12:70,24:92,3]=0
        grid=rng.integers(0,256,(1024,1024),dtype=np.uint8)
        for op in web.local_grade.TOOLS:
            with self.subTest(tool=op):
                p=dict(tool=op,strength=100,blend="soft_light",feather=0,opacity=80)
                actual,expected=src.copy(),src.copy()
                count=web.local_grade.apply(expected,grid,p)
                with patch.object(web.local_grade,"TOOL_TILE",61):
                    self.assertEqual(web.local_grade.apply(actual,grid,p),count)
                np.testing.assert_array_equal(actual,expected)
