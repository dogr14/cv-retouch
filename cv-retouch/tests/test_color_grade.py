"""Color/2 tool invariants on synthetic sRGB samples and native crops."""
from pathlib import Path
import json
import unittest

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
import changzhao  # noqa: F401 - Initialize legacy script imports.
import color_grade as grade
import color_ops as ops
import color_metrics as metrics
import local_grade


def recipe(*steps,version=ops.VERSION):
    return dict(color=version,steps=list(steps))


class GradingTests(unittest.TestCase):
    def setUp(self):
        self.g=np.full((1024,1024),255,np.uint8)
        self.rng=np.random.default_rng(267)
        self.src=self.rng.integers(0,256,(131,317,3),dtype=np.uint8)

    def render(self,a,*steps,version=ops.VERSION):
        out=a.copy()
        local_grade.apply(out,self.g,recipe(*steps,version=version))
        return out

    def test_identity_and_legacy(self):
        for op in grade.NUMERIC:
            p=dict(op=op)
            if op=="gradient_map":
                p.update(opacity=0,stops=[[0,[0,0,0]],[255,[255,255,255]]])
            if op=="selective_color":
                p.update(group="reds")
            np.testing.assert_array_equal(self.render(self.src,p),self.src)
            with self.assertRaises(ValueError):
                self.render(self.src,p,version=ops.LEGACY)
        steps=json.loads((ROOT/"config/agent_color_m25.json").read_text())["steps"]
        np.testing.assert_array_equal(self.render(self.src,*steps),self.render(self.src,*steps,version=ops.LEGACY))
        with self.assertRaises(ValueError):
            self.render(self.src,dict(steps[0],luma={"low":110}),version=ops.LEGACY)

    def test_mixer_rows_offsets_and_clamp(self):
        src=np.array([[[20,75,110],[255,21,4]]],np.uint8)
        result=self.render(src,dict(op="channel_mixer",matrix=[[0,0,100],[0,-100,0],[120,0,0]],bias=[10,50,0]))
        np.testing.assert_array_equal(result,[[[120,0,24],[14,29,255]]])

    def test_gradient_stops_and_interpolation(self):
        src=np.repeat(np.array([[0,50,100,255]],np.uint8)[...,None],3,axis=2)
        result=self.render(src,dict(op="gradient_map",stops=[[0,[10,20,30]],[100,[90,60,50]],[255,[214,219,235]]]))
        np.testing.assert_array_equal(result,[[[10,20,30],[50,40,40],[90,60,50],[214,219,235]]])

    def test_selective_groups_and_relative(self):
        colors=np.array([[[255,0,0],[0,255,0],[0,0,255],[0,255,255],[255,0,255],
                          [255,255,0],[255,255,255],[127,127,127],[0,0,0]]],np.uint8)
        for i,name in enumerate(grade.GROUPS):
            p=dict(op="selective_color",group=name,black=-30 if name=="blacks" else 30)
            delta=np.abs(self.render(colors,p).astype(int)-colors).max(axis=2)[0]
            self.assertEqual(int(delta.argmax()),i)
            self.assertLessEqual(np.delete(delta,i).max(),1)
        x=np.array([[[128,0,0]]],np.uint8)
        p=dict(op="selective_color",group="reds",cyan=50)
        self.assertLess(self.render(x,p)[0,0,0],self.render(x,dict(p,mode="relative"))[0,0,0])

    def test_balance_and_split_tone(self):
        ramp=np.tile(np.arange(256,dtype=np.uint8)[None,:,None],(2,1,3))
        balance=dict(op="color_balance",shadows=[30,0,0],midtones=[0,25,0],highlights=[0,0,30])
        a=self.render(ramp,balance)
        self.assertEqual([int(a[0,i].argmax()) for i in [20,128,230]],[0,1,2])
        split=dict(op="split_tone",shadow_hue=240,highlight_hue=0,shadow_strength=30,highlight_strength=30)
        b=self.render(ramp,split)
        self.assertGreater(b[0,60,2],b[0,60,0])
        self.assertGreater(b[0,195,0],b[0,195,2])
        np.testing.assert_array_equal(b,self.render(ramp,dict(split,highlight_hue=360)))
        for out in [a,b]:
            np.testing.assert_array_equal(out[:,[0,255]],ramp[:,[0,255]])
            self.assertLessEqual(np.abs((out.astype(float)-ramp)@grade.Y).max(),.51)
        no_lock=self.render(ramp,dict(balance,preserve_luma=False))
        self.assertEqual(no_lock[0,0,0],30)

    def test_luma_is_frozen_and_feathered(self):
        src=np.repeat(np.array([[80,90,100,110,120,130]],np.uint8)[...,None],3,axis=2)
        mask=dict(low=100,high=110,feather=20)
        first=dict(op="channel_mixer",bias=[60,60,60],luma=mask)
        second=dict(op="channel_mixer",bias=[-20,-20,-20],luma=mask)
        out=self.render(src,first,second)
        np.testing.assert_array_equal(out[0,:,0],[80,110,140,150,140,130])
        p=dict(op="curves",channel="b",points=[[0,255],[255,0]],luma=dict(low=110,high=110))
        cut=self.render(src,p)
        self.assertEqual(np.count_nonzero(src!=cut),1)

    def test_luma_evidence_and_outside_gate(self):
        p=dict(op="hsl",center=120,width=180,hue=90,luma=dict(low=145,high=210))
        steps=ops.validate(recipe(p))
        out=self.render(self.src,p)
        y=grade.luma8(self.src).reshape(self.src.shape[:2])
        mask=(y>=145)&(y<=210)
        np.testing.assert_array_equal(out[~mask],self.src[~mask])
        report=metrics.measure(self.src,out,self.g,self.g==0,self.g,{},steps)
        self.assertEqual(report["luma_eligible_pixels"],[int(mask.sum())])
        self.assertEqual(sum(report["before"]["luma_bins_16"]),mask.size)
        self.assertTrue(report["passed"])
        i,j=np.argwhere(~mask)[0]
        out[i,j,0]^=1
        self.assertFalse(metrics.measure(self.src,out,self.g,self.g==0,self.g,{},steps)["checks"]["luma"])

    def test_masked_native_crop(self):
        p=json.loads((ROOT/"config/agent_color_m26.json").read_text())["steps"]
        src=np.dstack([self.src,np.full(self.src.shape[:2],255,np.uint8)])
        src[:10,:,3]=128
        self.g[:,:420]=0
        self.g[510:,420:]=120
        result=self.render(src,*p)
        np.testing.assert_array_equal(src[:10],result[:10])
        np.testing.assert_array_equal(src[:,:110],result[:,:110])
        np.testing.assert_array_equal(src[:,:,3],result[:,:,3])
        crop=src[6:127,89:300].copy()
        local_grade.apply(crop,self.g,recipe(*p),window=(*src.shape[:2],6,89))
        np.testing.assert_array_equal(crop,result[6:127,89:300])

    def test_invalid_specs(self):
        for p in [dict(op="color_balance",preserve_luma=1),dict(op="color_balance",highlights=[0,1]),
                  dict(op="selective_color",group="violet"),dict(op="split_tone",balance=101),
                  dict(op="gradient_map",stops=[[0,[0,0,0]],[254,[255,255,255]]]),
                  dict(op="gradient_map",stops=[[0,[0,0,0]],[255,[0,0,256]]]),
                  dict(op="channel_mixer",matrix=[[10,0,0]]*2),dict(op="channel_mixer",bias=[0,True,0]),
                  dict(op="channel_mixer",luma=dict(low=200,high=100)),
                  dict(op="channel_mixer",luma=dict(low=0,feather=-1))]:
            with self.subTest(p=p),self.assertRaises(ValueError):
                ops.validate(recipe(p))
