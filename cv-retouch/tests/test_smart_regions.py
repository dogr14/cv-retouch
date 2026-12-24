"""Deterministic tests for automatic and interactive draft masks, with no device required."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import smart_regions as sr
from smart_regions import np
import review_web as web
import local_agent


class RegionTests(TestCase):
    def setUp(self):
        self.frame=sr.Frame.__new__(sr.Frame)
        self.frame.ids=np.zeros((1024,1024),np.uint8)
        self.frame.opaque=None
        self.frame.landmarks=[]
        self.frame.last=self.frame.features=None

    def test_point_validation(self):
        for spec in (dict(part="unknown"),dict(part="point"),dict(part="brows",point=[]),
                     dict(part="eyes",candidate=1),dict(part="point",point=[[True,0]]),
                     dict(part="point",point=[[0,0]]*17),dict(part="point",point=[[.1,.2]],candidate=3),
                     dict(part="point",point=[[float("nan"),1]]),dict(part="point",point=[[.5,.6]],negative=[[2,.6]])):
            with self.assertRaises(ValueError):
                sr.validate(spec)
        sr.validate(dict(part="point",point=[[0,1]],negative=[[.2,.7]],candidate=0))

    def test_exclusions_and_alpha(self):
        f=self.frame
        f.ids[100:300,100:300]=1
        f.opaque=np.ones_like(f.ids,dtype=bool)
        f.opaque[100:150]=False
        protect=np.zeros_like(f.opaque)
        protect[180:200]=True
        weights,info=f.propose(dict(part="hair"),protect)
        self.assertEqual(info["pixels"],130*200)
        self.assertEqual(weights[160,120],255)
        self.assertFalse(weights[protect|~f.opaque].any())
        self.assertEqual((f.ids==1).sum(),40000)
        with self.assertRaises(ValueError):
            f.propose(dict(part="hair"),np.ones_like(protect))

    def test_agent_inherits_only_same_photo_parameters_and_protection(self):
        args=SimpleNamespace(id="a"*24,port=1,part="lips",mask=None,from_selection="b"*64,
                             point=None,negative=None,candidate=None,save_as="lips",
                             selection=None,layers=None,export=False,**dict.fromkeys(local_agent.CONTROLS,0))
        parent=dict(selection=args.from_selection,mask="c"*64,params={"smooth":45})
        with patch.object(local_agent,"call",side_effect=[[parent],dict(info={},weights="data"),
                                                         dict(selection="d"*64)]) as call:
            self.assertEqual(local_agent.run(args)["selection"],"d"*64)
            self.assertEqual(call.call_args_list[1].args[2]["mask"],parent["mask"])
            self.assertEqual(call.call_args.args[2]["params"],parent["params"])
            self.assertEqual(call.call_args.args[2]["mask"],parent["mask"])
        with patch.object(local_agent,"call",return_value=[]):
            with self.assertRaises(ValueError):
                local_agent.run(args)
        args.mask="e"*64
        with self.assertRaises(ValueError):
            local_agent.run(args)

    def test_anatomical_prior_rejects_bad_candidates(self):
        f=self.frame
        prior=f.ids==1
        prior[25:40,40:60]=True
        good=prior.astype(np.uint8)*255
        f.prompt=Mock(side_effect=[(f.ids,{}),(good,{"candidate":1}),(255-f.ids,{})])
        grid,info=f.matched([],[],prior)
        self.assertEqual(info["candidate"],1)
        self.assertTrue(np.array_equal(grid,good))
        f.prompt=Mock(return_value=(f.ids,{}))
        with self.assertRaises(ValueError):
            f.matched([],[],prior)

    def test_point_conflicts(self):
        f=self.frame
        def point_mask(*args,**kwargs):
            grid=f.ids.copy()
            grid[100:300,100:300]=255
            return grid,{}
        f.prompt=point_mask
        f.propose(dict(part="point",point=[[.2,.2]],negative=[[1,1]]))
        for spec in (dict(point=[[.1,.1]],negative=[[.2,.2]]),dict(point=[[.7,.8]])):
            with self.assertRaises(ValueError):
                f.propose(dict(part="point",**spec))

    def test_cache_and_prompt_invalidation(self):
        f=self.frame
        encode=Mock(return_value=1)
        decode=Mock(return_value=2)
        for pt in (1,1,2):
            f.run("embedding","region",encode)
            f.run("sam",["region",pt],decode)
        self.assertEqual(encode.call_count,1)
        self.assertEqual(decode.call_count,2)
        f.run("embedding","face",encode)
        self.assertEqual(encode.call_count,2)

    def test_missing_landmarks_and_unseen_legs(self):
        with self.assertRaises(ValueError):
            self.frame.propose(dict(part="eyes"))
        pose=np.zeros((133,2)),np.zeros(133)
        with self.assertRaises(ValueError):
            sr.limbs(self.frame.ids,"legs",pose,np.array([500,700]))

    def test_pose_skin_intersection(self):
        xy=np.zeros((133,2))
        scores=np.zeros(133)
        scores[[5,7]]=1
        xy[5],xy[7]=[30,30],[30,70]
        ids=self.frame.ids
        ids[400:600,200:400]=2
        weights=sr.limbs(ids,"arms",(xy,scores),np.array([100,100]))
        self.assertTrue(weights.any())
        self.assertFalse(weights[ids!=2].any())

    def test_draft_binding_and_no_implicit_save(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            desk=web.Desk(root)
            for name in ("source","recipe","labels.png","weight.png"):
                (root/name).touch()
            for key in ("a"*24,"b"*24):
                desk.paths[key]=(root/"source",root/"recipe",None)
            self.frame.ids[:]=1
            with patch.object(sr,"Frame",return_value=self.frame) as frame:
                for key in ("a"*24,"a"*24,"b"*24):
                    response=desk.region(dict(id=key,part="hair"))
                    self.assertEqual(response["info"]["pixels"],1024**2)
                self.assertEqual(frame.call_count,2)
                with self.assertRaises(ValueError):
                    desk.region(dict(id=key,part="hair",mask="bad"))
            with web.closing(web.sqlite3.connect(desk.db)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM selections").fetchone()[0],0)
