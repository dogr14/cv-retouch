"""M6.9 workbench behavior with synthetic pixels and disposable project histories."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from changzhao.portrait import desk_worker, desk
import review_web as web
import portrait_desk as app
from changzhao.portrait.audit import pixels
from changzhao.run import digest


class ProofTests(unittest.TestCase):
    def test_orientation_and_intermediate_steps(self):
        image = np.full((24,36,4), 128, 'uint8')
        image[...,3] = 255
        delta = np.zeros((9,18,3), 'i1')
        delta[1:7,3:17,:] = [2,-3,4]
        for turn in (0,1,-1,2):
            ref = dict(quarter_turn=turn,roi_xyxy=[3,5,21,14])
            first = np.rot90(delta,turn)
            h,w = first.shape[:2]
            report = dict(patch=[0,0,w,h],trace=[dict(stage='skin',changed=84),
                                               dict(stage='recovery',changed=0),
                                               dict(stage='finish',changed=84)])
            out = list(desk_worker.stages(image,ref,report,dict(skin=first,finish=-first),[]))
            self.assertEqual(out[0][0],(3,5,18,9))
            self.assertEqual([o[2] for o in out],[84,0,84])
            np.testing.assert_array_equal(out[1][-1][...,:3],128+delta.astype('i2'))
            np.testing.assert_array_equal(out[-1][-1],image[5:14,3:21])

    def test_reduction_cannot_change_locks_transparency_or_exterior(self):
        image = np.full((32,41,4), 152,'uint8')
        image[...,3] = 255
        image[12,11,3] = 0
        delta = np.full((26,30,3),10,'i1')
        delta[8:12,8:10] = 0
        ref = dict(quarter_turn=0,roi_xyxy=[3,4,33,30])
        report = dict(patch=[0,0,30,26],trace=[dict(stage='skin',changed=772)])
        marks = [dict(x=16,y=14,radius=8,percent=100),dict(x=18,y=13,radius=3,percent=50)]
        (_,_,_,frame), = desk_worker.stages(image,ref,report,dict(skin=delta),marks)
        yy,xx = np.indices(delta.shape[:2])
        outside = (yy-10)**2+(xx-13)**2 >= 64
        diff = frame[...,:3].astype(int)-152
        np.testing.assert_array_equal(diff[outside],delta[outside])
        self.assertTrue((diff<=delta).all() and (diff>=0).all())
        self.assertFalse(diff[10,13].any())
        self.assertFalse(diff[8,8].any())
        np.testing.assert_array_equal(frame[...,3],image[4:30,3:33,3])

    def test_reject_malformed_local_edits(self):
        mark = dict(x=4,y=2,radius=5,percent=50)
        desk.check_marks([mark],16,12)
        for patch_ in [dict(x=16),dict(y=-1),dict(radius=0),dict(percent=101),dict(percent=True),
                       dict(subject=2),dict(x=1.2)]:
            with self.assertRaises(ValueError):
                desk.check_marks([dict(mark,**patch_)],16,12)
        with self.assertRaises(ValueError):
            desk.check_marks([mark]*33,16,12)

    def test_reject_changed_artifact(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)/'work'
            work.mkdir()
            f = work/'skin.png'
            f.write_bytes(b'new')
            record = dict(job=work.parent.name,files={'skin':['skin.png',digest(f)]})
            with patch.object(desk.cz.project,'open',return_value=work.parent):
                self.assertEqual(desk.artifact(work.parent,record,'skin'),f)
                f.write_bytes(b'changed')
                with self.assertRaises(ValueError):
                    desk.artifact(work.parent,record,'skin')
                with self.assertRaises(ValueError):
                    desk.artifact(work.parent,record,'../image')


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.key = 'b'*24
        self.src = self.root/'photo.png'
        self.png = self.root/'output.png'
        self.recipe = self.root/'base.json'
        web.write_json(self.recipe,dict(digest='c'*64))
        a = np.full((6,8,3),120,'uint8')
        Image.fromarray(a).save(self.src)
        a[1,2,1] += 1
        Image.fromarray(a).save(self.png)
        self.record = dict(job='test',source=digest(self.src),evaluation='fixture',pixels=pixels(a),
                           files={'portrait':['output.png',digest(self.png)]},
                           info=dict(recipe=app.TRIAL,subject=1,marks=[dict(x=1,y=2,radius=4,percent=60)],
                                     message='候选',trace=[dict(stage='skin')],state='candidate'))
        self.open('store')
        self.start = dict(action='start',id=self.key,revision=-1,adaptive=True,recipe=None,
                          marks=[],subject=None)

    def open(self, folder):
        self.d = web.Desk(self.root/folder,project='a'*32)
        self.d.items[self.key] = dict(name='test',id=self.key,width=8,height=6,sha256=digest(self.src))
        self.d.paths[self.key] = (self.src,self.recipe,None)
        self.api = self.d.portraits
        self.history = app.PortraitHistory(self.d,self.key)

    def add(self, approved=None):
        self.history.write(None,dict(trial=self.record,selected=0,approved=approved),'test')

    def act(self, action, revision=0, **kw):
        with self.d.lock:
            return self.api.dispatch(dict(action=action,id=self.key,revision=revision,**kw))

    def wait_worker(self):
        deadline = time.monotonic()+5
        while time.monotonic()<deadline:
            with self.d.lock:
                if not self.api.running:
                    return
            time.sleep(.01)
        self.fail('background trial did not finish')

    def test_reject_approval_injection_or_mixed_modes(self):
        for change in [dict(recipe=app.TRIAL),dict(subject=True),dict(subject=0),dict(neck=True),
                       dict(approval={'ids':[1]}),dict(adaptive=False),dict(adaptive='true')]:
            with self.assertRaises(ValueError):
                app.settings(dict(self.start,**change),self.d.items[self.key])

    def test_version_isolation_and_reopen(self):
        self.add()
        self.assertIsNone(self.d.pipeline(self.key).read())
        self.open('other')
        self.assertIsNone(self.act('state')['view'])
        with self.assertRaises(ValueError):
            self.act('state',version=0)
        self.open('store')
        self.assertEqual(self.act('state')['view']['subject'],1)
        web.write_json(self.recipe,dict(digest='changed'))
        self.assertIsNone(self.act('state')['view'])

    def test_reject_stale_and_unconfirmed_versions(self):
        self.add()
        for action,revision,version in [('confirm',-1,0),('confirm',0,1),('save',0,0),
                                        ('restore',0,-1),('confirm',0,False)]:
            with self.assertRaises(ValueError):
                self.act(action,revision,version=version)
        self.assertFalse(self.api.approved())
        self.assertEqual(self.history.read()['revision'],0)

    def test_local_edit_uses_same_frozen_protection_and_person(self):
        folder = self.root/'test'/'work'
        folder.mkdir(parents=True)
        web.write_json(folder/'evaluation.json',dict(ok=True))
        self.record['evaluation'] = digest(folder/'evaluation.json')
        self.add()
        request = dict(self.start,revision=0,subject=1,marks=[dict(x=1,y=2,radius=3,percent=35)])
        with patch.object(app,'PROJECTS',self.root), \
                patch.object(app.renderer,'build',return_value=self.record) as trial:
            with self.d.lock:
                with self.assertRaises(ValueError):
                    self.api.dispatch(dict(request,subject=2))
                self.api.dispatch(request)
            self.wait_worker()
            self.assertEqual(trial.call_args.args[1]['previous'],folder.parent)
            self.assertEqual(self.act('state')['selected'],1)
            self.assertFalse(self.api.approved())

    def test_trial_uses_immutable_source_and_allows_retry(self):
        self.src.write_bytes(b'wrong original')
        with patch.object(app.renderer,'build') as trial,self.assertLogs(level='ERROR'):
            with self.d.lock:
                self.api.dispatch(self.start)
            self.wait_worker()
            trial.assert_not_called()
        self.assertTrue(self.act('state')['error'])
        self.assertIsNone(self.history.read())
        Image.fromarray(np.full((6,8,3),120,'uint8')).save(self.src)
        with patch.object(app.renderer,'build',return_value=self.record):
            with self.d.lock:
                self.api.dispatch(self.start)
            self.wait_worker()
        self.assertFalse(self.act('state')['error'])
        self.assertEqual(self.act('state')['version'],0)

    def test_confirm_save_restore_and_revoke(self):
        self.add()
        with patch.object(app.renderer,'verify_candidate',return_value=self.png):
            out = self.act('confirm',version=0)
            self.assertEqual(out['approved'],0)
            self.assertEqual(self.api.approved()[0]['version'],0)
            out = self.act('save',1,version=0,name='人像')
            self.assertEqual(out['recipes'],[dict(name='人像',recipe=app.TRIAL)])
            with self.assertRaises(ValueError):
                self.act('save',1,version=0,name='人像')
            out = self.act('restore',1,version=None)
            self.assertIsNone(out['view'])
            self.assertFalse(self.api.approved())
            out = self.act('restore',2,version=0)
            self.assertIsNone(out['approved'])
            self.assertEqual(out['selected'],0)
            self.assertEqual(len(out['history']),4)
        with closing(sqlite3.connect(self.d.db)) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM events').fetchone()[0],0)

    def test_batch_pins_exact_approved_version_and_isolates_failure(self):
        self.add(approved=0)
        target = dict(id=self.key,version=0,revision=0)
        with patch.object(app.renderer,'verify_candidate',return_value=self.png):
            with self.assertLogs(level='ERROR'):
                ok,bad = self.api.export([target,dict(target,id='0'*24)])['results']
            self.assertIn('error',bad)
            dest = self.d.store/'exports'/ok['run']
            self.assertEqual(digest(dest/'retouched.png'),digest(self.png))
            self.assertEqual(json.loads((dest/'profile.json').read_bytes()),app.TRIAL)
            self.assertTrue(self.d.published(ok['run']))
            self.assertEqual(self.act('state')['history'][0]['exports'],1)
            self.act('restore',version=None)
            with self.assertLogs(level='ERROR'):
                self.assertIn('error',self.api.export([target])['results'][0])
            self.assertEqual(len(list(dest.parent.iterdir())),1)
            with self.assertRaises(ValueError):
                self.api.export([target,target])

    def test_registration_rollback_keeps_prior_delivery_and_allows_retry(self):
        self.add(approved=0)
        target = dict(id=self.key, version=0, revision=0)
        exports = self.d.store / "exports"
        with patch.object(app.renderer, "verify_candidate", return_value=self.png):
            first = self.api.export_one(target)["run"]
            previous = {p.name: digest(p) for p in (exports / first).iterdir()}
            with closing(sqlite3.connect(self.d.db)) as con, con:
                con.execute("""CREATE TRIGGER fail_registration AFTER INSERT ON portrait_deliveries
                               BEGIN SELECT RAISE(ABORT, 'delivery interrupted'); END""")
            with self.assertRaisesRegex(sqlite3.IntegrityError, "delivery interrupted"):
                self.api.export_one(target)
            self.assertEqual([p.name for p in exports.iterdir()], [first])
            self.assertEqual({p.name: digest(p) for p in (exports / first).iterdir()}, previous)
            with closing(sqlite3.connect(self.d.db)) as con, con:
                for table in ("project_exports", "portrait_deliveries"):
                    self.assertEqual(con.execute(f"SELECT run FROM {table}").fetchall(), [(first,)])
                con.execute("DROP TRIGGER fail_registration")
            self.assertEqual(self.act("state")["approved"], 0)
            second = self.api.export_one(target)["run"]
            self.assertNotEqual(first, second)
            self.assertEqual(digest(exports / second / "retouched.png"), digest(self.png))
            self.assertEqual(self.act("state")["history"][0]["exports"], 2)

    def test_no_substitution_if_evidence_changed(self):
        self.add(approved=0)
        self.png.write_bytes(b'changed')
        target = dict(id=self.key,version=0,revision=0)
        with patch.object(app.renderer,'verify_candidate',return_value=self.png):
            with self.assertRaisesRegex(ValueError,'交付像素'):
                self.api.export_one(target)
        self.assertFalse((self.d.store/'exports').exists())

    def test_failed_trial_retains_history_and_source(self):
        self.add(approved=0)
        src_hash = digest(self.src)
        with patch.object(app.renderer,'build',side_effect=SystemExit(1)),self.assertLogs(level='ERROR'):
            with self.d.lock:
                response = self.api.dispatch(dict(self.start,revision=0))
                self.assertTrue(response['progress'])
            self.wait_worker()
        state = self.act('state')
        self.assertTrue(state['error'])
        self.assertEqual(state['revision'],0)
        self.assertEqual(digest(self.src),src_hash)
        with self.assertRaises(ValueError):
            self.act('confirm',version=0)

    def test_trial_rejects_stale_background_result_and_duplicate_work(self):
        gate = threading.Event()
        def fake(source, options, progress):
            gate.wait(3)
            return self.record
        with patch.object(app.renderer,'build',side_effect=fake),self.assertLogs(level='ERROR'):
            with self.d.lock:
                self.api.dispatch(self.start)
                with self.assertRaises(ValueError):
                    self.api.dispatch(self.start)
                self.add()
                gate.set()
            self.wait_worker()
        self.assertTrue(self.act('state')['error'])
        self.assertEqual(len(self.history.history()),1)

    def test_unchanged_and_skip_are_never_approved(self):
        for state in ('skip_selection','unchanged'):
            record = dict(self.record,info=dict(self.record['info'],state=state))
            with self.assertRaises(ValueError):
                desk.verify_candidate(self.root,self.src,record)
