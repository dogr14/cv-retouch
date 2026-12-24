"""Disposable, generated inputs. No camera files or models required."""
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src/scripts"))
from PIL import Image,TiffImagePlugin
import numpy as np
import source_io as source
import raw_develop as raw


def dng(path,cfa=None):
    tags=TiffImagePlugin.ImageFileDirectory_v2()
    for key,kind,value in [
        (271,2,"Synthetic"),(272,2,"CFA"),(50706,1,b"\1\4\0\0"),(50707,1,b"\1\1\0\0"),
        (50708,2,"Synthetic CFA"),(262,3,32803),(33421,3,(2,2)),(33422,1,b"\0\1\1\2"),
        (50717,4,65535),(50721,10,tuple(TiffImagePlugin.IFDRational(x,10000) for x in (32405,-15371,-4985,-9693,18760,415,556,-2040,10572))),
        (50728,5,(TiffImagePlugin.IFDRational(1),)*3),(50778,3,21),(274,3,6)]:
        tags.tagtype[key]=kind
        tags[key]=value
    if cfa is None:
        cfa=np.arange(192*256,dtype=np.uint16).reshape(192,256)
    Image.fromarray(cfa).save(path,"TIFF",tiffinfo=tags)


class Media(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        p=patch.object(raw,"ROOT",self.root/"cache")
        p.start()
        self.addCleanup(p.stop)

    def test_dng(self):
        path=self.root/"sample.dng"
        dng(path)
        meta,info=source.metadata(path)
        self.assertEqual((meta["width"],meta["height"]),(192,256))
        a=source.load(path,False,True)
        self.assertEqual(a.shape,(256,192,3))
        self.assertEqual(a.dtype,np.uint16)
        d=raw.defaults(meta["sha256"])
        d["tone"]["exposure"]=-1
        path.with_name("develop.json").write_bytes(raw.canonical(d))
        self.assertNotEqual(meta,source.metadata(path)[0])
        self.assertLess(source.load(path,False,True).mean(),a.mean())
        self.assertEqual(meta["sha256"],source.sha(path))


    def test_presets(self):
        import export_image as export
        a=np.random.default_rng(9).integers(0,256,(42,58,4),np.uint8)
        path=self.root/"原片.png"
        ex=Image.Exif()
        ex[271]="Test Camera"
        ex[34665]={34855:100,42033:"private"}
        Image.fromarray(a).save(path,exif=ex)
        for name,s in export.PRESETS.items():
            with self.subTest(name=name):
                folder=self.root/name
                folder.mkdir()
                Image.fromarray(a).save(folder/"retouched.png")
                (folder/"recipe.json").write_text("{}")
                report=export.publish(folder,path,s)
                self.assertEqual(report["dimensions"],(58,42))
                self.assertEqual(len(export.files(folder)),4)
                dest=folder/report["spec"]["filename"]
                out=source.extras(dest)[1]
                self.assertEqual(out.get_ifd(34665)[34855],100)
                self.assertNotIn(42033,out.get_ifd(34665))
                self.assertEqual(source.load(dest).shape[0:2],(42,58))

    def test_reject(self):
        import export_image as export
        for key,value in [("filename","../x.jpg"),("filename","CON.jpg"),("bit_depth",16),
                          ("options",{"speed":1}),("options",{"quality":True}),("bad",1)]:
            with self.assertRaises(ValueError):
                export.validate({"version":1,"format":"jpeg",key:value})

    def test_legacy_pixels(self):
        from PIL import ImageCms,ImageOps
        a=np.random.default_rng(0).integers(0,256,(800,1520,4),np.uint8)
        ex=Image.Exif()
        ex[274]=6
        for suffix in (".jpg",".png"):
            path=self.root/("sample"+suffix)
            Image.fromarray(a if suffix==".png" else a[:,:,:3]).save(path,exif=ex,icc_profile=source.SRGB.tobytes())
            for small in (True,False):
                with Image.open(path) as old:
                    if small and old.format=="JPEG":
                        old.draft("RGB",tuple(round(n*1280/1520) for n in old.size))
                    if small:
                        old.thumbnail((1280,1280),Image.Resampling.LANCZOS)
                    ImageOps.exif_transpose(old,in_place=True)
                    ImageCms.profileToProfile(old,source.profile(old.info["icc_profile"]),source.SRGB,
                                              outputMode=old.mode,inPlace=True)
                    np.testing.assert_array_equal(source.load(path,small),np.array(old))

    def test_precision(self):
        for ext in (".png",".tif"):
            a=np.random.default_rng(1).integers(0,65536,(39,73,4),np.uint16)
            p=self.root/("image"+ext)
            raw.cv2.imencode(ext,a[:,:,[2,1,0,3]])[1].tofile(p)
            np.testing.assert_array_equal(source.load(p,False,True),a)
            np.testing.assert_array_equal(source.load(p),source.eight(a))

    def test_oriented_tiff(self):
        for dtype in (np.uint8,np.uint16):
            a=np.arange(150,dtype=dtype).reshape(10,15)
            p=self.root/"oriented.tif"
            ex=Image.Exif()
            ex[274]=6
            Image.fromarray(a).save(p,exif=ex)
            meta=source.probe(p)
            self.assertEqual((meta["width"],meta["height"]),(10,15))
            self.assertEqual(source.load(p).shape,(15,10,3))

    def test_corrupt(self):
        im=Image.new("RGB",(20,20))
        path=self.root/"bad.tif"
        im.save(path,save_all=True,append_images=[im])
        with self.assertRaises(ValueError):
            source.probe(path)
        path=self.root/"bad.png"
        im.save(path,icc_profile=b"invalid")
        with self.assertRaises(ValueError):
            source.probe(path)
        path.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            source.probe(path)
        path=self.root/"bad.cr3"
        path.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            source.probe(path)

    def test_draft_cancel(self):
        import review_web as web
        desk=web.Desk(self.root/"desk",project="b"*32)
        p=self.root/"sample.dng"
        dng(p)
        with p.open("rb") as stream:
            result=desk.import_file(stream,p.stat().st_size,p.name)
        token=result["draft"]
        stage=desk.drafts.pending[token]["path"]
        self.assertFalse(desk.items)
        with self.assertRaises(ValueError):
            desk.drafts.run("commit",dict(draft=token,develop=dict(result["develop"],unknown=0)))
        desk.drafts.run("cancel",dict(draft=token))
        self.assertFalse(stage.exists())
        with self.assertRaises(ValueError):
            desk.drafts.run("cancel",dict(draft=token))

    def test_matte_resize_and_lossless(self):
        import export_image as export
        p=self.root/"retouched.png"
        Image.new("RGBA",(60,48),(30,80,150,0)).save(p)
        for fmt,options in (("jpeg",dict(quality=100)),("webp",dict(lossless=True))):
            folder=self.root/fmt
            folder.mkdir()
            (folder/p.name).write_bytes(p.read_bytes())
            export.publish(folder,p,dict(version=1,format=fmt,options=options,matte="#000000",
                resize=dict(mode="long_edge",long_edge=30)))
            out=source.load(folder/("export"+export.EXT[fmt][0]))
            self.assertEqual(out.shape[:2],(24,30))
            self.assertFalse(out.any())

    def test_cli_and_rollback(self):
        import retouch
        import json
        from types import SimpleNamespace
        p=self.root/"test.png"
        Image.new("RGB",(96,72),"orange").save(p)
        recipe=json.loads(retouch.DEFAULT.read_bytes())
        recipe["source"]=source.metadata(p)[0]
        r=self.root/"test.json"
        r.write_text(json.dumps(recipe))
        opt=SimpleNamespace(input=p,recipe=r,command="export",out=self.root/"old")
        retouch.main(opt)
        spec=self.root/"spec.json"
        spec.write_text(json.dumps(dict(version=1,format="jpeg")))
        opt.export_spec=spec
        opt.out=self.root/"new"
        with patch("export_image.verify",side_effect=ValueError("decode")):
            with self.assertRaisesRegex(ValueError,"decode"):
                retouch.main(opt)
        self.assertFalse(opt.out.exists())
        retouch.main(opt)
        self.assertEqual((self.root/"old/retouched.png").read_bytes(),(opt.out/"retouched.png").read_bytes())
        self.assertTrue((opt.out/"export.jpg").is_file())
