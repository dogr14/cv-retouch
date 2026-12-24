"""Local M1.5 HTTP interface with a disposable photo catalog and database."""
import http.client
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import review_web as web


class ReviewTests(TestCase):
    def setUp(self):
        self.scratch=TemporaryDirectory()
        self.root=Path(self.scratch.name)
        self.desk=web.Desk(self.root)
        self.key="a"*24
        self.desk.items[self.key]=dict(id=self.key,detail=True,name="test.png",sha256="a"*64)
        self.event=dict(id=self.key,choice="B",A=dict.fromkeys(web.AXES,20),B=dict.fromkeys(web.AXES,70))

    def tearDown(self):
        self.scratch.cleanup()

    def test_separate_fine_revision_reused_after_restart(self):
        item=self.desk.items[self.key]
        item["fine"]=False
        src=self.root/"original.png"
        self.desk.paths[self.key]=(src,None,None)
        def process(source,folder):
            self.assertEqual(source,src)
            (folder/"base").mkdir()
            (folder/"detail").mkdir()
            web.write_json(folder/"base/report.json",dict(inference=dict(segmentation=web.portrait_masks.VERSION)))
            web.write_json(folder/"detail/recipe.json",dict(digest="b"*64,base=web.BASE))
        def prepare(folder,source,prev,recipe,name,key):
            web.write_json(folder/"item.json",dict(id=key,name=name,sha256=item["sha256"]))
        with patch.object(web,"metadata",return_value=(item,{})),patch.object(web,"prepare",prepare), \
             patch.object(self.desk,"process",side_effect=process) as run:
            key=self.desk.refine(self.key)
            self.assertNotEqual(key,self.key)
            self.assertEqual(self.desk.refine(self.key),key)
            self.assertEqual(self.desk.refine(key),key)
            self.assertEqual(run.call_count,1)
            self.assertFalse(item["fine"])
            restarted=web.Desk(self.root)
            restarted.items[self.key]=item
            restarted.paths[self.key]=(src,None,None)
            with patch.object(web,"ROOT",self.root):
                restarted.boot()
            self.assertEqual(restarted.items[key]["parent"],self.key)
            self.assertTrue(restarted.items[key]["fine"])
            self.assertEqual(restarted.paths[key][0],src)

    def test_failed_refinement_leaves_no_revision(self):
        item=self.desk.items[self.key]
        item["fine"]=False
        self.desk.paths[self.key]=(self.root/"original.png",None,None)
        with patch.object(web,"metadata",return_value=(item,{})), \
             patch.object(self.desk,"process",side_effect=ValueError("invalid")):
            with self.assertRaisesRegex(ValueError,"invalid"):
                self.desk.refine(self.key)
        self.assertFalse(self.desk.refined_dir(self.key).exists())
        self.assertEqual(list(self.desk.items),[self.key])

    def test_quick_reuse_and_invalidation(self):
        src=self.root/"source.png"
        recipe=self.root/"recipe.json"
        for p in (src,recipe,self.root/"labels.png",self.root/"weight.png"):
            p.touch()
        self.desk.paths[self.key]=(src,recipe,None)
        rec=dict(source=dict(width=1200,height=600),crop=[100,100,350,350],landmarks=[],mode="locked")
        raw=web.np.full((600,1200,3),120,web.np.uint8)
        maps=tuple(web.np.zeros((1024,1024),web.np.uint8) for _ in range(2))
        request=dict(id=self.key,base=web.BASE)
        with patch.object(web,"metadata",return_value=({},{})),patch.object(web,"load",return_value=raw) as load, \
             patch.object(web.m14,"frozen",return_value=(rec,maps)) as frozen:
            self.assertTrue(self.desk.quick(dict(id=self.key))["ready"])
            result=self.desk.quick(request)
            self.assertEqual(set(result),{"delta","full"})
            with web.Image.open(web.BytesIO(web.base64.b64decode(result["full"]))) as im:
                self.assertEqual(im.size,(1152,576))
            with web.Image.open(web.BytesIO(web.base64.b64decode(result["delta"]))) as im:
                self.assertTrue((web.np.asarray(im)==128).all())
            self.assertEqual(frozen.call_count,1)
            self.assertEqual(load.call_count,1)
            import os
            os.utime(src,(10000,10000))
            self.desk.quick(request)
            self.assertEqual(load.call_count,2)
            with self.assertRaises(ValueError):
                self.desk.quick(dict(request,base=dict(web.BASE,smooth=101)))
            with self.assertRaises(ValueError):
                self.desk.quick(dict(request,mask="bad"))
            self.assertFalse(self.desk.state()["events"])

    def test_explicit_votes_only(self):
        self.assertFalse(self.desk.state()["events"])
        self.desk.vote(self.event)
        self.desk.vote({**self.event,"choice":"A"})
        state=web.Desk(self.root).state()
        self.assertEqual(len(state["events"]),2)
        self.assertEqual(state["preference"]["samples"],1)
        self.desk.vote({**self.event,"choice":"undo"})
        self.assertEqual(self.desk.state()["preference"]["samples"],0)

    def test_reject_invalid(self):
        for bad in ({"choice":"bad"},{"A":self.event["B"]},
                    {"B":dict(self.event["B"],depth=125)},{"A":{"blush":0}}):
            with self.assertRaises(ValueError):
                self.desk.vote({**self.event,**bad})
        self.desk.items[self.key]["detail"]=False
        with self.assertRaises(ValueError):
            self.desk.vote(self.event)
        self.assertFalse(self.desk.state()["events"])

    def test_ranges(self):
        rows=[dict(self.event,sha256=str(i),A=dict(self.event["A"],depth=70)) for i in range(3)]
        self.assertEqual(web.preference(rows[:2])["ranges"]["blush"],[0,100])
        self.assertEqual(web.preference(rows)["ranges"]["blush"],[58,82])
        self.assertEqual(web.preference(rows)["ranges"]["depth"],[0,100])

    def test_http_boundaries(self):
        with web.ThreadingHTTPServer(("127.0.0.1",0),web.Handler) as server:
            server.desk=self.desk
            Thread(target=server.serve_forever,daemon=True).start()
            def request(path,method="GET",headers=None,data=None):
                conn=http.client.HTTPConnection(*server.server_address,timeout=5)
                payload=json.dumps(self.event if data is None else data) if method=="POST" else None
                conn.request(method,path,payload,headers or {})
                res=conn.getresponse()
                res.read()
                conn.close()
                return res.status
            try:
                self.assertEqual(web.self_check(server.server_port),1)
                self.assertEqual(request("/api/registry"),200)
                self.assertEqual(request("/api/preview","POST"),403)
                self.assertEqual(request("/"),200)
                self.assertEqual(request("/api/state"),200)
                self.assertEqual(request("/api/state",headers={"Host":"example.invalid"}),403)
                self.assertEqual(request("/api/vote","POST"),403)
                self.assertEqual(request("/api/vote","POST",{"X-Desk":"1","Origin":"https://example.invalid"}),403)
                self.assertEqual(request("/api/vote","POST",{"X-Desk":"1"}),200)
                with patch.object(self.desk.timeline,"delete",return_value=dict(run="b"*32,deleted=True)) as delete:
                    self.assertEqual(request("/api/runs","POST",{"X-Desk":"1"},dict(action="delete",id=self.key,run="b"*32)),200)
                    delete.assert_called_once_with(self.key,"b"*32)
                self.assertEqual(request("/image/"+self.key+"/../recipe.json"),404)
                self.assertEqual(request("/export/../../README.md"),404)
            finally:
                server.shutdown()

    def test_port_fallback(self):
        with web.bind_server(0,False) as first:
            with web.bind_server(first.server_port,True) as other:
                self.assertNotEqual(first.server_port,other.server_port)
                self.assertEqual(other.server_address[0],"127.0.0.1")

    def test_mask_revisions(self):
        recipe=self.root/"recipe.json"
        web.write_json(recipe,dict(digest="d"*64))
        self.desk.paths[self.key]=(None,recipe,None)
        bits=bytearray(1024*128)
        def save():
            return self.desk.save_mask(dict(id=self.key,bits=web.base64.b64encode(bits).decode()))["mask"]
        self.assertEqual(save(),"")
        bits[0]=128
        first=save()
        self.assertEqual(first,save())
        bits[-1]=1
        second=save()
        self.assertNotEqual(first,second)
        desk=web.Desk(self.root)
        desk.paths=self.desk.paths
        a=desk.exclusion(dict(id=self.key,mask=first))
        b=desk.exclusion(dict(id=self.key,mask=second))
        self.assertTrue(a[0,0] and not a[-1,-1] and b[-1,-1])
        self.assertEqual(int(b.sum()),2)
        self.assertFalse(desk.state()["events"])
        with self.assertRaises(ValueError):
            desk.exclusion(dict(id="b"*24,mask=first))
        with self.assertRaises(ValueError):
            desk.save_mask(dict(id=self.key,bits="AA=="))
        with self.assertRaises(ValueError):
            desk.exclusion(dict(id=self.key,mask="../mask"))
        recipe.write_text(json.dumps(dict(digest="c"*64)))
        with self.assertRaises(ValueError):
            desk.exclusion(dict(id=self.key,mask=first))

    def test_protect_native_detail_and_base(self):
        np=web.np
        excluded=np.zeros((1024,1024),bool)
        excluded[:,512:]=True
        labels=np.full(excluded.shape,3,np.uint8)
        weight=np.full(excluded.shape,200,np.uint8)
        weight[0,0]=0
        ids,updated=web.m14.protect_maps((labels,weight),excluded)
        self.assertTrue(np.array_equal(ids,labels))
        self.assertFalse(updated[0,0])
        self.assertTrue((updated[:,512:]==0).all())
        self.assertEqual(weight[-1,-1],200)
        layers=np.full((3,6,5),214,np.uint8)
        web.m14.protect_details(layers,excluded,(3,1,9,4),10,5)
        self.assertTrue((layers[:,:2]==214).all())
        self.assertTrue((layers[:,2:]==0).all())

    def test_base_settings(self):
        item=self.desk.items[self.key]
        self.assertEqual(set(web.LABELS),set(web.BASE)|set(web.AXES))
        self.assertEqual(len(web.REGISTRY["controls"]),10)
        a=web.settings(item,self.event["A"])
        b=dict(a,body=32)
        self.assertEqual(a["body"],72)
        for bad in (dict(a,body=True),dict(a,smooth=101),dict(self.event["A"],body=3)):
            with self.assertRaises(ValueError):
                web.settings(item,bad)
        state=self.desk.vote(dict(self.event,A=a,B=b))
        self.assertEqual(state["events"][0]["B"],b)
        rows=[dict(state["events"][0],sha256=str(i)) for i in range(3)]
        rows.append(dict(self.event,sha256="legacy"))
        self.assertEqual(web.preference(rows)["ranges"]["body"],[20,44])
        item.update(detail=False,params=self.event["A"])
        self.assertEqual(web.settings(item,b),b)
        with self.assertRaises(ValueError):
            web.settings(item,dict(b,blush=21))

    def test_preview_cache_isolation(self):
        from unittest.mock import Mock
        import numpy as np
        web.local_base.cache_clear()
        self.addCleanup(web.local_base.cache_clear)
        self.desk.layer_stamp=Mock(return_value=(1,))
        self.desk.paths[self.key]=(self.root/"img",self.root/"recipe",None)
        params=dict(web.BASE,**dict.fromkeys(web.AXES,10))
        job=dict(id=self.key,params=params)
        pixels=np.zeros((20,30,3),np.uint8)
        maps=(np.zeros((1024,1024),np.uint8),np.full((1024,1024),255,np.uint8))
        rec=dict(layers={},landmarks=[],mode="locked")
        with patch.object(web,"load",return_value=pixels),patch.object(web,"metadata",return_value=({},{})), \
             patch.object(web.m14,"frozen",return_value=(rec,maps)), \
             patch.object(web.m14.base,"render",side_effect=lambda *_:(pixels.copy(),None)) as render:
            frame,skin=self.desk.local_frame(job,None)
            frame.fill(30)
            skin.fill(0)
            frame,skin=self.desk.local_frame(job,None)
            self.assertFalse(frame.any())
            self.assertTrue(skin.all())
            self.assertEqual(render.call_count,1)
            params["smooth"]=1
            self.desk.local_frame(job,None)
            self.desk.local_frame(job,maps[0].astype(bool))
            self.desk.layer_stamp.return_value=(2,)
            self.desk.local_frame(job,maps[0].astype(bool))
            self.assertEqual(render.call_count,4)
