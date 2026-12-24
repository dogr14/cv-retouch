"""Fine parsing tests. No GPU or original photos required."""
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import portrait_masks as pm
from portrait_masks import np
from review_segmentation import measure


class PortraitMaskTests(TestCase):
    def test_guidance_follows_color_edge(self):
        guide=np.zeros((48,64,3),np.uint8)
        guide[:,:32]=[177,76,54]
        guide[:,32:]=[50,104,240]
        p=np.broadcast_to(np.clip((np.arange(64)-24)/16,0,1),(48,64))
        planes=np.stack([p,1-p],axis=2).astype(np.float32)
        out=pm.guided(guide,planes)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreater(out[24,32,0]-out[24,31,0],.25)
        np.testing.assert_allclose(out.sum(axis=2),1,atol=1e-4)

    def test_guard_zoom_and_blend(self):
        face=np.full((68,2),.5)
        face[16,0]=.62
        self.assertIsNotNone(pm.head_box(face,.7))
        for f in ([],face[:50],face+1,face*np.nan,np.zeros_like(face)):
            self.assertIsNone(pm.head_box(f,.9))
        self.assertIsNone(pm.head_box(face,.01))
        region=(0,0,64,64)
        full=np.zeros((64,64,6),np.float32)
        full[:,:,3]=1
        local=np.zeros_like(full)
        local[:,:,1]=1
        self.assertFalse(pm.merge_head(full,local,region))
        self.assertEqual(full[:,:,3].min(),1)
        local[20:40,20:40]=full[20:40,20:40]
        self.assertTrue(pm.merge_head(full,local,region))
        self.assertEqual(full[0,32,3],1)
        self.assertAlmostEqual(full[16,16,1],.68,places=5)
        np.testing.assert_allclose(full.sum(axis=2),1)

    def test_uncertain_skin_and_alpha(self):
        image=np.full((128,128,4),255,np.uint8)
        image[:,:10,3]=0
        image[:,10:15,3]=180
        probs=np.zeros((64,64,6),np.float32)
        probs[:,:32,2]=1
        probs[:,32:,2]=.51
        probs[:,32:,4]=.49
        with patch.object(pm,"SIZE",128),patch.object(pm,"predict",return_value=(probs,{})) as predict:
            (ids,weights),info=pm.segment(image,"gpu",[],0.)
        self.assertEqual(predict.call_count,1)
        self.assertFalse(info["head_used"])
        self.assertFalse(ids[:,:10].any())
        self.assertFalse(weights[:,:15].any())
        self.assertEqual(weights[64,32],255)
        self.assertTrue(0<weights[64,96]<150)
        self.assertEqual(sum(info["class_pixels"].values()),128**2)

    def test_metric_ignores_silhouette_and_skin_to_skin(self):
        rgb=np.array([[[0]*3,[100]*3,[150]*3,[210]*3,[216]*3]],np.uint8)
        ids=np.array([[0,2,3,1,2]],np.uint8)
        info=measure(rgb,np.array([[False,True,True,True,True]]),ids)
        self.assertEqual(info["opaque_transitions"],2)
        self.assertEqual(info["aligned_percent"],50)
