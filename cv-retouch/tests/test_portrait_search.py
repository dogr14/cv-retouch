"""M1.7 checks use synthetic pixels and disposable storage."""
import json
from pathlib import Path
import sqlite3
import sys
from contextlib import closing
from tempfile import TemporaryDirectory
from unittest import TestCase

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import portrait_search as agent
import review_web as web

P={**web.BASE,**dict.fromkeys(web.AXES,50)}
REC=dict(mode="locked",landmarks=[],crop=None)


class SearchTests(TestCase):
    def setUp(self):
        self.image=np.full((517,779,4),[198,154,140,255],np.uint8)
        self.image[::3,:,:3]-=7
        self.image[:50,:,3]=128
        self.maps=(np.full((1024,1024),agent.base.BODY,np.uint8),
                   np.full((1024,1024),255,np.uint8))
        self.maps[1][:,:512]=0

    def test_probe_matches_render_including_zero_body_start(self):
        y,x,terms,masks=agent.prepare(self.image,self.maps,REC,dict(P,body=0),None)
        self.assertTrue(np.all(y>=50) and np.all(x>=389))
        self.assertGreater(y.max(),512)
        self.assertGreater(x.max(),768)
        for strength in (0,45,100):
            params=dict(P,body=strength)
            frame,_=agent.base.render(self.image,self.maps,[],"locked",agent.profile(params)["base"])
            np.testing.assert_array_equal(agent.evaluate_pixels(terms,masks,params),frame[y,x,:3])

    def test_reject_invalid_or_empty(self):
        self.maps[1].fill(0)
        with self.assertRaises(ValueError):
            agent.prepare(self.image,self.maps,REC,P,None)
        for radius in (0,-1,True,41,1.2):
            with self.assertRaises(ValueError):
                agent.optimize([],[],P,{},radius)
        with self.assertRaises(ValueError):
            agent.run(None,None,None,P,"",None,"../ref",10)

    def test_repeatable_bounded_search(self):
        _,_,terms,masks=agent.prepare(self.image,self.maps,REC,P,None)
        feat=agent.features(terms[0].astype(np.uint8))
        pooled={"body_skin":dict(median=dict(feat,b50=feat["b50"]-5),iqr=dict.fromkeys(feat,0))}
        first=agent.optimize(terms,masks,P,pooled,12)
        second=agent.optimize(terms,masks,P,pooled,12)
        self.assertEqual(first,second)
        _,trials,best=first
        self.assertFalse(best["guards"])
        self.assertLessEqual(best["cost"],trials[0]["cost"])
        self.assertGreater(len(trials),1)
        for trial in trials:
            for k,v in trial["params"].items():
                self.assertLessEqual(abs(v-P[k]),12 if k in ("rose","pearl","body","sculpt") else 0)
        with self.assertRaises(ValueError):
            agent.optimize(terms,masks,P,{},20)

    def test_explicit_correction_is_bound_to_search(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            desk=web.Desk(root)
            key="a"*24
            run="1"*32
            desk.items[key]=dict(detail=True,sha256="a"*64,base=web.BASE)
            recipe=root/"recipe.json"
            web.write_json(recipe,dict(digest="b"*64))
            desk.paths[key]=(None,recipe,None)
            folder=root/"search"/run
            folder.mkdir(parents=True)
            web.write_json(folder/"report.json",dict(source=dict(sha256="a"*64),
                recipe_digest="b"*64,mask="",params=P,style="common",style_digest="c"*64))
            data=dict(id=key,run=run,params=dict(P,blush=47))
            for bad in (dict(data,mask="mismatch"),dict(data,run="../"),dict(data,params=dict(P,body=-1))):
                with self.assertRaises(ValueError):
                    desk.save_correction(bad)
            with closing(sqlite3.connect(desk.db)) as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM corrections").fetchone()[0],0)
                desk.save_correction(data)
                desk.save_correction(data)
                rows=con.execute("SELECT payload FROM corrections").fetchall()
                self.assertEqual(len(rows),1)
                self.assertEqual(json.loads(rows[0][0])["delta"]["blush"],-3)
            self.assertFalse(desk.state()["events"])
