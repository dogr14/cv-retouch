"""Project scope, public resources and closed download routes."""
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

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import review_web as web


class ProjectFilesTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.desk=web.Desk(self.root)
        self.key="a"*24
        self.recipe=self.root/"recipe.json"
        web.write_json(self.recipe,dict(digest="b"*64))
        self.desk.paths[self.key]=(self.root/"photo.png",self.recipe,self.root)
        self.desk.items[self.key]=dict(id=self.key,detail=True,name="photo.png")
        self.url="/api/project/"+self.key

    def test_scoped_masks_and_steps(self):
        d=self.desk
        bits=base64.b64encode(bytes([1])*131072).decode()
        rev=d.save_mask(dict(id=self.key,bits=bits))["mask"]
        weights=base64.b64encode(bytes([127])*1024**2).decode()
        s=d.save_selection(dict(id=self.key,name="颧骨",weights=weights,params=dict.fromkeys(web.AXES,40)))
        m=d.project_files(self.key)
        self.assertEqual(m["masks"],[rev])
        self.assertEqual([x["op"] for x in m["scripts"]],["base","detail"])
        self.assertEqual(m["selections"][0]["selection"],s["selection"])
        self.assertEqual(set(m["selections"][0]),{"selection","name","created"})
        other="d"*24
        d.paths[other]=d.paths[self.key]
        d.items[other]=dict(detail=False)
        self.assertEqual([x["op"] for x in d.project_files(other)["scripts"]],["base"])
        self.assertFalse(d.project_files(other)["selections"])
        self.assertFalse(d.project_files(other)["masks"])
        web.write_json(self.recipe,dict(digest="c"*64))
        self.assertFalse(d.project_files(self.key)["masks"])
        self.assertFalse(d.project_files(self.key)["selections"])

    def connect(self):
        srv=web.bind_server(0,False)
        srv.desk=self.desk
        self.addCleanup(srv.server_close)
        Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(srv.shutdown)
        def get(url,**headers):
            with closing(http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=5)) as h:
                h.request("GET",url,headers=headers)
                response=h.getresponse()
                return response.status,response.read()
        return get

    def test_manifest_and_notebook(self):
        get=self.connect()
        (self.root/"private.py").write_bytes(b"private")
        self.assertEqual(get(self.url+"/notebook")[0],404)
        (self.root/"retouch.ipynb").write_bytes(b"{}")
        status,body=get(self.url)
        self.assertEqual(status,200)
        self.assertTrue(json.loads(body)["notebook"])
        self.assertNotIn(self.root.name.encode(),body)
        self.assertNotIn(b"private",body)
        self.assertEqual(get(self.url+"/notebook"),(200,b"{}"))
        self.assertEqual(get(self.url,Origin="http://example.invalid")[0],403)
        for path in ("/explorer.js","/explorer.css"):
            self.assertEqual(get(path)[0],200)
        for path in ("/.git/config","/scripts/review_web.py","/models/face.onnx",
                     "/api/project/"+"f"*24,self.url+"/%2e%2e/private.py",
                     self.url+"/../recipe.json",self.url+"/notebook/private.py"):
            self.assertEqual(get(path)[0],404,path)

    def test_download_requires_registration_and_current_recipe(self):
        get=self.connect()
        run="f"*32
        out=self.root/"exports"/run
        out.mkdir(parents=True)
        (out/"recipe.json").write_bytes(b"{}")
        (out/"private.py").write_bytes(b"private")
        url="/export/"+run+"/"
        self.assertEqual(get(url+"recipe.json")[0],404)
        with closing(sqlite3.connect(self.desk.db)) as con:
            con.execute("INSERT INTO project_exports VALUES(?,?,?,?)",(run,self.key,"b"*64,web.now()))
            con.commit()
        self.assertEqual(get(url+"recipe.json"),(200,b"{}"))
        self.assertEqual(get(url+"private.py")[0],404)
        self.assertEqual(json.loads(get(self.url)[1])["exports"][0]["run"],run)
        web.write_json(self.recipe,dict(digest="d"*64))
        self.assertEqual(get(url+"recipe.json")[0],404)
        self.assertFalse(json.loads(get(self.url)[1])["exports"])
