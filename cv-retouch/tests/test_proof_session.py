"""M4.7 retained proofs. Synthetic files only, no models or external services."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import export_image
import raw_develop
import test_media_io
import proof_session
import review_web as web
import test_delivery_proof as fixture


class ReuseTests(unittest.TestCase):
    def setUp(self):
        fx=fixture.ProofTest()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.desk,self.job=fx.desk()
        self.fx=fx
        self.addCleanup(self.desk.proofs.close)
        self.key=self.job["id"]

    def retain(self,**override):
        data=dict(self.job,retain=True,images=False)
        data.update(override)
        return self.desk.process_steps(data)

    def publish(self,token,**override):
        data=dict(self.job,action="export",proof_token=token)
        data.update(override)
        return self.desk.process_steps(data)

    def discard(self,token):
        return self.desk.process_steps(dict(id=self.key,action="discard_proof",proof_token=token))

    def exports(self):
        return self.desk.project_files(self.key)["exports"]

    def test_no_second_render_and_identical_bytes(self):
        for spec in (self.fx.spec,dict(version=1,format="jpeg",options=dict(quality=67)),
                     dict(version=1,format="psd",bit_depth=16,options=dict(layered=True))):
            with self.subTest(fmt=spec["format"]):
                summary=self.retain(spec=spec)
                token=summary["proof_token"]
                entry=self.desk.proofs.pending
                stage=entry.stage
                original=proof_session.files(stage)
                self.assertEqual(summary["delivery_sha256"],original[summary["spec"]["filename"]])
                self.assertTrue(0<summary["expires_in"]<=proof_session.TTL)
                self.assertNotIn("images",summary)
                with patch.object(web.m14,"main",side_effect=AssertionError("second render")), \
                     patch.object(export_image,"publish",side_effect=AssertionError("second encode")):
                    refreshed=self.desk.process_steps(dict(self.job,spec=spec,proof_token=token,display_profile="Display P3"))
                    self.assertEqual(refreshed["proof_token"],token)
                    self.assertTrue(refreshed["reused_proof"])
                    self.assertIn("images",refreshed)
                    output=self.publish(token,spec=spec)
                dest=self.desk.store/"exports"/output["run"]
                self.assertEqual(proof_session.files(dest),original)
                self.assertTrue(output["reused_proof"])
                self.assertEqual(output["delivery_sha256"],summary["delivery_sha256"])
                self.assertFalse(stage.parent.exists())
                self.assertIsNone(self.desk.proofs.pending)
                with self.assertRaises(ValueError):
                    self.publish(token,spec=spec)
        self.assertEqual(len(self.exports()),3)
        self.assertEqual(len(self.desk.pipeline(self.key).history()),1)

    def test_reusable_spec_preserves_implicit_working_space(self):
        _,path,_=self.desk.paths[self.key]
        recipe=web.read(path)
        del recipe["digest"]
        recipe["working_depth"]=16
        recipe["digest"]=web.m14.digest(recipe)
        web.write_json(path,recipe)
        self.desk.process_steps(dict(action="open",id=self.key,params={**web.BASE,**web.m14.ZERO}))
        summary=self.retain(spec=dict(version=1,format="tiff",bit_depth=16))
        token=summary["proof_token"]
        self.assertEqual(summary["working_profile"],"sRGB")
        self.assertNotIn("working_profile",summary["spec"]["color"])
        explicit=dict(summary["spec"],color=dict(summary["spec"]["color"],working_profile="sRGB"))
        with self.assertRaisesRegex(ValueError,"规格"):
            self.publish(token,spec=explicit)
        refreshed=self.desk.process_steps(dict(self.job,spec=summary["spec"],proof_token=token,images=False))
        result=self.publish(token,spec=refreshed["spec"])
        self.assertEqual(result["delivery_sha256"],summary["delivery_sha256"])
        report=web.read(self.desk.store/"exports"/result["run"]/"report.json")
        self.assertEqual(report["icc_transform"],"legacy")

    def test_invalid_requests_cannot_fall_back_to_export(self):
        token=self.retain()["proof_token"]
        for changed in (dict(filename="new.tif"),dict(bit_depth=8,color=dict(profile="sRGB")),
                        dict(metadata=dict(exif="none")),dict(options=dict(compression="none")),
                        dict(color=dict(profile="Display P3",working_profile="Display P3")),
                        dict(resize=dict(mode="percent",percent=50))):
            with self.assertRaisesRegex(ValueError,"规格"):
                self.publish(token,spec=dict(self.fx.spec,**changed))
        for invalid in (None,"",True,"../result","0"*32):
            with self.assertRaises(ValueError):
                self.publish(invalid)
        with self.assertRaises(ValueError):
            self.publish(token,revision=2)
        with self.assertRaises(ValueError):
            self.publish(token,extra=True)
        with self.assertRaises(ValueError):
            self.retain(retain=1)
        with self.assertRaises(ValueError):
            self.retain(proof_token=token)
        self.assertFalse(self.exports())
        self.assertTrue(self.discard(token)["discarded"])
        self.assertFalse(self.discard(token)["discarded"])

    def test_project_and_photo_isolation(self):
        token=self.retain()["proof_token"]
        other=web.Desk(self.fx.root/"other",project="c"*32)
        self.addCleanup(other.timeline.close)
        other.paths=self.desk.paths.copy()
        other.items=self.desk.items.copy()
        other.pipeline(self.key).write(None,self.desk.pipeline(self.key).read()["steps"],"start")
        with self.assertRaises(ValueError):
            other.process_steps(dict(self.job,action="export",proof_token=token))
        self.assertFalse(other.proofs.discard(self.key,token)["discarded"])
        self.assertFalse(self.desk.proofs.discard("f"*24,token)["discarded"])
        self.assertTrue(self.discard(token)["discarded"])
        self.assertFalse(self.exports())

    def test_replace_expire_and_cancel(self):
        first=self.retain()["proof_token"]
        path=self.desk.proofs.pending.stage
        second=self.retain()["proof_token"]
        self.assertNotEqual(first,second)
        self.assertFalse(path.exists())
        self.desk.proofs.expire(self.key,first)
        self.assertFalse(self.discard(first)["discarded"])
        pending=self.desk.proofs.pending
        self.assertEqual(second,pending.token)
        pending.deadline=0
        with self.assertRaisesRegex(ValueError,"失效"):
            self.publish(second)
        self.assertFalse(pending.stage.parent.exists())
        self.assertIsNone(self.desk.proofs.pending)
        third=self.retain()["proof_token"]
        self.desk.proofs.expire(self.key,third)
        self.assertFalse(list(self.desk.store.glob(".proof-*")))
        self.assertFalse(self.exports())

    def test_reject_modified_files_and_unexpected_entries(self):
        for name in ("export.tif","retouched16.png","recipe.json","weight.png","export.json","unexpected.txt"):
            with self.subTest(file=name):
                token=self.retain()["proof_token"]
                path=self.desk.proofs.pending.stage
                with (path/name).open("ab") as fp:
                    fp.write(b"changed")
                with self.assertRaisesRegex(ValueError,"暂存"):
                    self.publish(token)
                self.assertFalse(path.exists())
        self.assertFalse(self.exports())

    def test_reject_changed_source_or_frozen_recipe(self):
        for path in [self.fx.src,self.fx.root/"weight.png",self.fx.root/"recipe.json"]:
            token=self.retain()["proof_token"]
            if path.name=="recipe.json":
                recipe=web.read(path)
                recipe["profile"]["parameters"]["blush"]=9
                web.write_json(path,recipe)
            else:
                with path.open("ab") as f:
                    f.write(b"changed")
            with self.assertRaises(ValueError):
                self.publish(token)
            self.assertIsNone(self.desk.proofs.pending)
            if path.name!="recipe.json":
                path.write_bytes(path.read_bytes()[:-7])
        self.assertFalse(self.exports())

    def test_raw_sidecar_change_invalidates_proof(self):
        dng=self.fx.root/"camera.dng"
        test_media_io.dng(dng)
        _,path,_=self.desk.paths[self.key]
        record=web.read(path)
        del record["digest"]
        record["source"]=web.metadata(dng)[0]
        record["digest"]=web.m14.digest(record)
        web.write_json(path,record)
        self.desk.paths[self.key]=(dng,path,None)
        self.desk.process_steps(dict(action="open",id=self.key,params={**web.BASE,**web.m14.ZERO}))
        with patch.object(raw_develop,"ROOT",self.fx.root/"cache"):
            token=self.retain()["proof_token"]
            d=raw_develop.recipe(dng,record["source"]["sha256"])
            d["tone"]["exposure"]=-1
            web.write_json(dng.with_name("develop.json"),d)
            with self.assertRaisesRegex(ValueError,"原片"):
                self.publish(token)
        self.assertIsNone(self.desk.proofs.pending)
        self.assertFalse(self.exports())

    def test_server_close_clears_drafts(self):
        with web.bind_server(0,False) as server:
            server.desk=self.desk
            self.retain()
            folder=self.desk.proofs.pending.stage.parent
            self.assertTrue(folder.exists())
        self.assertIsNone(self.desk.proofs.pending)
        self.assertFalse(folder.exists())

    def test_custom_icc_with_same_name(self):
        path=self.fx.root/"custom.icc"
        path.write_bytes(self.fx.p3)
        spec=dict(self.fx.spec,color=dict(working_profile="Display P3",profile=path.name))
        with patch.object(export_image,"profiles",return_value={path.name:path}):
            token=self.retain(spec=spec)["proof_token"]
            path.write_bytes(self.fx.srgb)
            with self.assertRaisesRegex(ValueError,"ICC"):
                self.publish(token,spec=spec)
        self.assertIsNone(self.desk.proofs.pending)
        self.assertFalse(self.exports())

    def test_release_on_revision_or_photo_removal(self):
        token=self.retain()["proof_token"]
        self.desk.process_steps(dict(action="toggle",id=self.key,kind="cv",index=0,revision=0))
        self.assertIsNone(self.desk.proofs.pending)
        with self.assertRaises(ValueError):
            self.publish(token,revision=1)
        self.retain(revision=1)
        self.desk.photos.hide(dict(id=self.key,ids=[self.key]))
        self.assertIsNone(self.desk.proofs.pending)
        self.assertFalse(list(self.desk.store.glob(".proof-*")))

    def test_failed_registration_rolls_back_and_allows_retry(self):
        token=self.retain()["proof_token"]
        stage=self.desk.proofs.pending.stage
        with closing(sqlite3.connect(self.desk.db)) as con,con:
            con.execute("""CREATE TRIGGER fail_publish BEFORE INSERT ON project_exports
                         BEGIN SELECT RAISE(ABORT,'blocked'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.publish(token)
        self.assertFalse(self.exports())
        self.assertFalse(list((self.desk.store/"exports").iterdir()))
        self.assertTrue(stage.is_dir())
        with closing(sqlite3.connect(self.desk.db)) as con,con:
            con.execute("DROP TRIGGER fail_publish")
        result=self.publish(token)
        self.assertTrue(result["reused_proof"])
        self.assertEqual(len(self.exports()),1)
        self.assertFalse(stage.exists())

    def test_concurrent_publish_is_single_use(self):
        token=self.retain()["proof_token"]
        def once(_):
            with self.desk.lock:
                try:
                    return self.publish(token)["run"]
                except ValueError:
                    return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            runs=list(pool.map(once,range(2)))
        self.assertEqual(runs.count(None),1)
        self.assertEqual(len(self.exports()),1)


if __name__=="__main__":
    unittest.main()
