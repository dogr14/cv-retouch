"""RGB delivery proof tests with native synthetic pixels and a real frozen recipe."""
import base64
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import delivery_proof as proof
import export_image as export
import local_agent
import precision_io as precision
import retouch
import review_web as web
import source_io as source
import working_color as work


def decode(data):
    with Image.open(BytesIO(base64.b64decode(data,validate=True))) as im:
        return np.array(im),im.info


class ProofTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.src=self.root/"photo.png"
        self.p3=work.profile("Display P3")
        self.srgb=work.profile("sRGB")
        self.a=np.full((48,96,4),[30000,30000,30000,65535],np.uint16)
        self.a[:,:48,:3]=[64000,0,0]
        self.a[0,:,3]=0
        precision.png(self.src,self.a,self.p3)
        self.spec=dict(version=1,format="tiff",bit_depth=16,
                       color=dict(working_profile="Display P3",profile="sRGB"))

    def staged(self,spec):
        folder=self.root/(spec["format"]+str(spec.get("bit_depth",8)))
        folder.mkdir()
        if spec.get("bit_depth",8)>8:
            precision.write_master(folder,self.a,self.p3)
        Image.fromarray(source.preview(self.a,"Display P3")).save(folder/"retouched.png",icc_profile=self.srgb)
        return folder,export.publish(folder,self.src,spec)

    def test_mask_positions_display_profile_and_decoded_output(self):
        folder,manifest=self.staged(self.spec)
        result=proof.inspect(folder,manifest,display="Display P3",images=True)
        self.assertEqual(result["gamut"],dict(samples=47*96,threshold=257,
                                               display_changed=0,output_changed=47*48))
        self.assertEqual(result["gamut"]["output_changed"],manifest["gamut"]["output_changed"])
        self.assertIsNone(result["images"]["display_mask"])
        overlay,_=decode(result["images"]["output_mask"])
        np.testing.assert_array_equal(overlay[:,:,3]>0,(self.a[:,:,3]>0)&(self.a[:,:,0]>60000))
        master,info=decode(result["images"]["master"])
        self.assertEqual(info["icc_profile"],self.p3)
        np.testing.assert_array_equal(master[1:],source.eight(self.a[1:]))
        self.assertFalse(master[0].any())
        output,info=decode(result["images"]["output"])
        self.assertEqual(info["icc_profile"],self.p3)
        expected=source.eight(source.convert16(source.tiff_samples(folder/"export.tif"),self.srgb,self.p3))
        np.testing.assert_array_equal(output[1:],expected[1:])
        self.assertFalse(output[0].any())
        self.assertFalse(np.array_equal(master,output))
        srgb=proof.inspect(folder,manifest,display="sRGB",images=True)
        self.assertEqual(srgb["images"]["display_mask"],srgb["images"]["output_mask"])
        self.assertEqual(srgb["gamut"]["display_changed"],47*48)
        self.assertEqual(srgb["bytes"],(folder/"export.tif").stat().st_size)

    def test_native_formats_and_scaled_output(self):
        for fmt,bits in export.DEPTHS.items():
            for depth in bits:
                with self.subTest(fmt=fmt,depth=depth):
                    spec=dict(version=1,format=fmt,bit_depth=depth,resize=dict(mode="percent",percent=50))
                    if depth>8:
                        spec["color"]=dict(working_profile="Display P3",profile="Display P3")
                    if fmt in ("psd","psb"):
                        spec["options"]=dict(layered=True)
                    folder,manifest=self.staged(spec)
                    result=proof.inspect(folder,manifest,display="sRGB",images=True)
                    a,info=decode(result["images"]["output"])
                    self.assertEqual(a.shape[:2],(24,48))
                    self.assertEqual(info["icc_profile"],self.srgb)
                    self.assertFalse(info.get("exif"))
                    self.assertFalse(info.get("xmp"))
                    self.assertEqual(result["master_dimensions"],(96,48))
                    self.assertEqual(result["dimensions"],(48,24))
                    self.assertIsNone(result["images"]["output_mask"])

    def test_jpeg_matte_and_quantization_come_from_file(self):
        spec=dict(version=1,format="jpeg",matte="#0012aa",options=dict(quality=25))
        folder,manifest=self.staged(spec)
        result=proof.inspect(folder,manifest,display="sRGB",images=True)
        output,_=decode(result["images"]["output"])
        with Image.open(folder/manifest["spec"]["filename"]) as im:
            np.testing.assert_array_equal(output,np.asarray(im))
        self.assertEqual(output.shape,(48,96,3))
        self.assertFalse(np.array_equal(output,decode(result["images"]["master"])[0][:,:,:3]))

    def test_empty_sampling_grid_and_proxy_bound(self):
        a=np.zeros((1500,200,4),np.uint16)
        stats=export.gamut_check(a,self.p3,self.srgb,1,True)
        self.assertEqual(stats,dict(samples=0,threshold=257,srgb_changed=0,output_changed=0))
        a[:]=[50000,5000,3000,65535]
        stats=export.gamut_check(a,self.p3,self.srgb,1,True)
        self.assertLessEqual(stats["samples"],512**2)
        small,info=decode(proof.proxy(a,self.p3,self.srgb))
        self.assertEqual(max(small.shape),proof.LONG_EDGE)
        self.assertEqual(info["icc_profile"],self.srgb)

    def test_in_gamut_primaries_and_legacy_replay(self):
        primaries=(np.eye(3,dtype=np.uint16)*65535)[None,:,:]
        for name in work.BUILTINS:
            profile=work.profile(name)
            counts=export.gamut_check(primaries,self.srgb,profile,1,True)
            self.assertEqual(counts["output_changed"],0,name)
        path=self.root/"base.json"
        recipe=json.loads(retouch.DEFAULT.read_bytes())
        recipe.update(source=source.metadata(self.src)[0],working_depth=16)
        retouch.write_json(path,recipe)
        job=SimpleNamespace(input=self.src,recipe=path,command="export",
                            out=self.root/"legacy",export_spec=None)
        retouch.main(job)
        old=precision.read_master(job.out)
        np.testing.assert_array_equal(old,source.convert16(self.a,self.p3,self.srgb,legacy=True))
        self.assertNotIn("icc_transform",json.loads((job.out/"recipe.json").read_bytes()))
        recipe["icc_transform"]="direct"
        retouch.write_json(path,recipe)
        job.out=self.root/"new"
        retouch.main(job)
        np.testing.assert_array_equal(precision.read_master(job.out),source.convert16(self.a,self.p3,self.srgb))
        self.assertEqual(json.loads((job.out/"recipe.json").read_bytes())["icc_transform"],"direct")
        with self.assertRaises(ValueError):
            work.recipe_space(dict(working_depth=16,icc_transform="invalid"))

    def test_legacy_layered_export_uses_same_input_transform(self):
        recipe=json.loads(retouch.DEFAULT.read_bytes())
        recipe.update(source=source.metadata(self.src)[0],working_depth=16)
        path=self.root/"legacy.json"
        retouch.write_json(path,recipe)
        spec=self.root/"spec.json"
        retouch.write_json(spec,dict(version=1,format="psd",bit_depth=16,options=dict(layered=True)))
        job=SimpleNamespace(input=self.src,recipe=path,command="export",out=self.root/"old",export_spec=spec)
        with patch.object(export.psd_flat,"write",wraps=export.psd_flat.write) as save:
            retouch.main(job)
        original=save.call_args.args[-1]
        np.testing.assert_array_equal(original,precision.read_master(job.out))
        self.assertEqual(json.loads((job.out/"report.json").read_bytes())["icc_transform"],"legacy")

    def desk(self):
        desk=web.Desk(self.root/"desk")
        self.addCleanup(desk.timeline.close)
        key=source.sha(self.src)[:24]
        recipe_path=self.root/"recipe.json"
        grid=np.zeros((1024,1024),np.uint8)
        profile=dict(engine=web.m14.VERSION,parameters=web.m14.ZERO,base=web.BASE)
        recipe=dict(source=source.metadata(self.src)[0],profile=profile,base=web.BASE,mode="locked",
                    landmarks=[],maps=web.m14.save_maps(self.root,(grid,grid)),layers={},crop=None)
        recipe["digest"]=web.m14.digest(recipe)
        web.write_json(recipe_path,recipe)
        desk.paths[key]=(self.src,recipe_path,None)
        params={**web.BASE,**web.m14.ZERO}
        desk.items[key]=dict(id=key,name="photo.png",detail=True,params=web.m14.ZERO)
        desk.process_steps(dict(action="open",id=key,params=params))
        return desk,dict(id=key,action="proof",revision=0,spec=self.spec)

    def test_desk_proof_is_read_only_and_obeys_layers_and_protection(self):
        desk,job=self.desk()
        key=job["id"]
        flow=desk.pipeline(key)
        state=flow.read()
        grid=np.full((1024,1024),255,np.uint8)
        params=flow.view(state)["params"]
        selection=desk.save_selection(dict(id=key,name="all",params=params,
                                     weights=base64.b64encode(grid).decode()))
        grid[:,:768]=0
        state["steps"]["mask"]=desk.save_mask(dict(id=key,bits=base64.b64encode(np.packbits(grid>0)).decode()))["mask"]
        state["steps"]["layers"].append(dict(**selection,enabled=True,name="dark",
                                             adjust=dict(exposure=-30,warmth=0,saturation=0)))
        job["revision"]=flow.write(state,state["steps"],"local")["revision"]
        original=source.sha(self.src)
        entries=set(desk.store.iterdir())
        history=flow.history()
        result=desk.process_steps(job)
        self.assertEqual(history,flow.history())
        self.assertEqual(entries,set(desk.store.iterdir()))
        self.assertEqual(source.sha(self.src),original)
        self.assertFalse(desk.project_files(key)["exports"])
        self.assertNotIn("run",result)
        self.assertNotIn("outputs",result)
        self.assertEqual(result["revision"],1)
        pixels,_=decode(result["images"]["master"])
        self.assertLess(pixels[10,60,0],pixels[10,90,0])
        final=desk.process_steps(dict(job,action="export"))
        path=desk.store/"exports"/final["run"]
        with Image.open(path/"retouched.png") as im:
            np.testing.assert_array_equal(pixels[1:],np.array(im)[1:])
        self.assertEqual(result["gamut"]["output_changed"],final["gamut"]["output_changed"])
        self.assertEqual(len(desk.project_files(key)["exports"]),1)

    def test_validation_and_rollback(self):
        desk,job=self.desk()
        entries=set(desk.store.iterdir())
        for delta in [dict(revision=1),dict(display_profile="custom.icc"),dict(images=1),
                      dict(images="false"),dict(spec=None),dict(path="secret"),dict(spec=dict(self.spec,filename="../x.tif"))]:
            with self.assertRaises(ValueError):
                desk.process_steps(dict(job,**delta))
        with patch.object(proof,"proxy",side_effect=ValueError("bad proxy")):
            with self.assertRaisesRegex(ValueError,"bad proxy"):
                desk.process_steps(job)
        self.assertEqual(entries,set(desk.store.iterdir()))
        self.assertFalse(desk.project_files(job["id"])["exports"])
        self.assertEqual(len(desk.pipeline(job["id"]).history()),1)

    def test_agent_summary_contains_no_images(self):
        desk,job=self.desk()
        path=self.root/"spec.json"
        web.write_json(path,self.spec)
        def send(port,route,data=None,**opts):
            return desk.registry() if route=="registry" else desk.process_steps(data)
        with patch.object(local_agent,"call",side_effect=send),patch.object(proof,"proxy",side_effect=AssertionError):
            result=local_agent.pipeline_command(["--id",job["id"],"--revision","0",
                    "--proof-spec",str(path),"--proof-display","Display P3"])
        self.assertNotIn("images",result)
        self.assertEqual(result["display_profile"],"Display P3")
        self.assertEqual(result["gamut"]["output_changed"],47*48)
        self.assertEqual(result["gamut"]["display_changed"],0)
        self.assertFalse((desk.store/"exports").exists())


if __name__=="__main__":
    unittest.main()
