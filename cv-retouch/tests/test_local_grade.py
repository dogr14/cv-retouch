import base64
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import review_web as web
import local_grade as grade
import numpy as np


class LocalTests(TestCase):
    def test_strength_and_alpha(self):
        grid=np.zeros((1024,1024),np.uint8)
        grid[:,256:512]=128
        grid[:,512:]=255
        im=np.full((2,4,4),100,np.uint8)
        im[:,:,3]=255
        im[:,3,3]=254
        raw=im.copy()
        p=dict(exposure=0,saturation=0,warmth=20)
        self.assertEqual(grade.apply(im,grid,p),4)
        np.testing.assert_array_equal(im[:,[0,3]],raw[:,[0,3]])
        self.assertEqual(im[0,1].tolist(),[105,100,95,255])
        self.assertEqual(im[0,2].tolist(),[110,100,90,255])
        self.assertEqual(grade.apply(im,grid,dict(p,warmth=0)),0)

    def test_validation(self):
        p=dict(exposure=0,saturation=0,warmth=0)
        for bad in (None,{},dict(p,x=1),dict(p,warmth=31),dict(p,saturation=-51),
                    dict(p,exposure=True),dict(p,exposure=0.1),dict(p,smooth=-1),
                    dict(p,sculpt=101),dict(p,smooth=True)):
            with self.assertRaises(ValueError):
                grade.validate(bad)

    def test_storage_and_isolation(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            recipe=root/"recipe.json"
            web.write_json(recipe,dict(digest="f"*64))
            key="a"*24
            desk=web.Desk(root)
            desk.paths={key:(None,recipe,None),"b"*24:(None,recipe,None)}
            desk.items[key]=dict(detail=True,base=web.BASE)
            weights=np.zeros((1024,1024),np.uint8)
            weights[15,41]=102
            data=dict(id=key,params=dict.fromkeys(web.AXES,30),name="左脸",weights=base64.b64encode(weights).decode())
            rev=desk.save_selection(data)["selection"]
            self.assertEqual(rev,desk.save_selection(data)["selection"])
            other=web.Desk(root)
            other.paths=desk.paths
            self.assertEqual(other.selections(key)[0]["selection"],rev)
            self.assertFalse(other.state()["events"])
            meta,saved=other.selection(key,rev)
            self.assertEqual(meta["name"],data["name"])
            np.testing.assert_array_equal(saved,weights)
            with self.assertRaises(ValueError):
                other.selection("b"*24,rev)
            for patch in (dict(name=" "),dict(weights="AAAA"),dict(weights="?!"),dict(mask="a"*64)):
                with self.assertRaises(ValueError):
                    desk.save_selection({**data,**patch})
            web.write_json(root/"other.json",dict(digest="e"*64))
            other.paths[key]=(None,root/"other.json",None)
            with self.assertRaises(ValueError):
                other.selection(key,rev)

    def test_stack_rejects_mixed_bases(self):
        from unittest.mock import Mock
        desk=Mock()
        desk.exclusion.return_value=None
        grid=np.full((1024,1024),255,np.uint8)
        p=dict(exposure=0,warmth=0,saturation=0)
        row=dict(selection="first",adjust=p)
        meta=dict(name="face",mask="",params=web.BASE)
        for different in (dict(meta,mask="other"),dict(meta,params=dict(web.BASE,smooth=40))):
            desk.selection.side_effect=[(meta,grid),(different,grid)]
            with self.assertRaises(ValueError):
                web.Desk.local_job(desk,dict(id="a",layers=[row,dict(row,selection="second")]))
        for invalid in ([],[row]*9,{},[dict(row,unknown=True)]):
            with self.assertRaises(ValueError):
                web.Desk.local_job(desk,dict(id="a",layers=invalid))

    def test_skin_and_tile_boundaries(self):
        grid=np.full((1024,1024),255,np.uint8)
        skin=grid.copy()
        skin[:,:512]=0
        image=np.full((520,32,4),100,np.uint8)
        image[:,:,3]=255
        image[::2,:,:3]=108
        image[:,24:,3]=240
        p=dict(exposure=0,warmth=0,saturation=0,smooth=100)
        result=image.copy()
        grade.apply(result,grid,p,skin)
        np.testing.assert_array_equal(result[:,:16],image[:,:16])
        np.testing.assert_array_equal(result[:,24:],image[:,24:])
        self.assertLess(result[:,18,0].std(),image[:,18,0].std())
        into=image.copy()
        into[256:,:,:3]=150
        raw=into.copy()
        grade.apply(into,grid,dict(p,smooth=0,sculpt=100))
        crop=raw[220:300].copy()
        grade.apply(crop,grid,dict(p,smooth=0,sculpt=100))
        np.testing.assert_array_equal(into[240:270],crop[20:50])
        self.assertTrue(np.any(into!=raw))

    def test_order_overlap_and_replay(self):
        a=np.full((1024,1024),255,np.uint8)
        b=a.copy()
        b[:,:512]=0
        first=(a,dict(adjust=dict(exposure=0,warmth=28,saturation=0)))
        second=(b,dict(adjust=dict(exposure=0,warmth=0,saturation=50)))
        raw=np.full((4,8,3),110,np.uint8)
        out=raw.copy()
        reverse=raw.copy()
        grade.render(reverse,[second,first],None)
        with TemporaryDirectory() as folder:
            root=Path(folder)
            info=grade.freeze(root,out,[first,second])
            self.assertEqual(info["changed"],32)
            self.assertEqual([v["changed"] for v in info["layers"]],[32,16])
            self.assertTrue(np.any(out[:,4:]!=reverse[:,4:]))
            local=grade.restore(root/"recipe.json",info)
            grade.render(raw,local,None)
            np.testing.assert_array_equal(out,raw)
            swapped=dict(info,layers=info["layers"][::-1])
            with self.assertRaises(ValueError):
                grade.restore(root/"recipe.json",swapped)

    def test_portable_selection(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            grid=np.full((1024,1024),120,np.uint8)
            raw=np.full((8,9,3),92,np.uint8)
            adjusted=raw.copy()
            info=grade.freeze(root,adjusted,(grid,dict(adjust=dict(exposure=10,saturation=3,warmth=-2))))
            saved,meta=grade.restore(root/"recipe.json",info)
            grade.apply(raw,saved,meta["adjust"])
            np.testing.assert_array_equal(raw,adjusted)
            with self.assertRaises(ValueError):
                grade.restore(root/"recipe.json",dict(info,sha256="0"*64))
