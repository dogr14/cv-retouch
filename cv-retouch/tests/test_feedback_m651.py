import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


path = Path(__file__).resolve().parents[1]/'examples/feedback_m651.py'
spec = importlib.util.spec_from_file_location('feedback_m651', path)
feedback = importlib.util.module_from_spec(spec)
spec.loader.exec_module(feedback)


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.job = Path(temp.name)
        (self.job/'work').mkdir()
        self.labels = self.job/'notes.json'
        self.rows = []
        self.notes = []
        self.version = 'M6.5.1'

    def add(self, choice=None, source=None, skip=False):
        i = len(self.rows)
        key = dict(round=f'{i:03d}-skin{i}',group='selected' if source is not None else 'baseline',
                   state='skip_pose' if skip else 'candidate',
                   input_sha256=hashlib.sha256(str(source if source is not None else i).encode()).hexdigest())
        report = dict(chosen=1, state=key['state'], version=self.version)
        if not skip:
            report['spots'] = {'points':[dict(x=1,y=2),dict(x=3,y=4)]}
        self.rows.append(dict(**key, report=report))
        proof = hashlib.sha256(json.dumps(report,sort_keys=True).encode()).hexdigest()
        note = dict(**key,chosen=1,proof=proof,preference=choice,decision=None,note='',
                    rating=dict(light=None,balanced=None,strong=None))
        if self.version == 'M6.5.1':
            note['spots'] = [] if skip else [None, None]
        self.notes.append(note)
        return note

    def result(self, with_labels=True):
        (self.job/'work/evaluation.json').write_text(json.dumps(dict(ok=True,rows=self.rows)),'utf8')
        if with_labels:
            self.labels.write_text(json.dumps(dict(version=self.version,labels=self.notes[::-1])),'utf8')
        return feedback.recommend(self.job, self.labels if with_labels else None)

    def test_missing_or_blank_feedback_never_infers_votes(self):
        self.add()
        self.add(skip=True)
        summary = self.result(False)
        self.assertEqual((summary['status'],summary['default']),('no_labels','balanced'))
        self.assertFalse(self.labels.exists())
        self.assertEqual(summary['spots']['unrated'],2)
        self.assertEqual(self.result()['status'],'no_preferences')
        self.notes[0]['rating']['strong'] = 'natural'
        self.assertEqual(self.result()['unique_sources'],0)

    def test_ratings_and_spots_are_independent_from_votes(self):
        label = self.add('light')
        label['rating'].update(light='natural',balanced='weak',strong='artifact')
        label['spots'] = ['keep','soften']
        self.add(skip=True)['decision'] = 'false_reject'
        summary = self.result()
        self.assertEqual(summary['ratings']['strong']['artifact'],1)
        self.assertEqual(summary['spots'],dict(keep=1,soften=1,uncertain=0,unrated=0))
        self.assertEqual(summary['decisions']['false_reject'],1)
        self.assertEqual(summary['votes']['light'],1)
        self.assertEqual((summary['status'],summary['default']),('insufficient','balanced'))

    def test_conservative_majority_and_duplicates(self):
        for i in range(7):
            self.add('light')
        self.add('light',source=0)
        self.assertEqual(self.result()['status'],'insufficient')
        self.add('none')
        result = self.result()
        self.assertEqual(result['unique_sources'],8)
        self.assertEqual(result['excluded']['repeated_votes'],1)
        self.assertEqual((result['status'],result['default']),('recommended','light'))
        self.add('strong',source=0)
        result = self.result()
        self.assertEqual(result['excluded']['conflicting_sources'],1)
        self.assertEqual(result['votes']['light'],6)
        self.assertEqual(result['votes']['strong'],0)
        self.assertEqual((result['status'],result['default']),('inconclusive','balanced'))

    def test_prefer_original_is_not_a_strength_vote(self):
        for i in range(8):
            self.add('original')
        summary = self.result()
        self.assertEqual(summary['votes']['original'],8)
        self.assertEqual((summary['status'],summary['default']),('inconclusive','balanced'))

    def test_prior_export_has_no_spot_array(self):
        self.version = 'M6.5'
        self.add('strong')
        self.assertEqual(self.result()['votes']['strong'],1)
        self.notes[0]['spots'] = []
        with self.assertRaises(ValueError):
            self.result()

    def test_reject_bad_labels(self):
        valid = self.add()
        for key, value in [('proof','0'*64), ('input_sha256','1'*64), ('chosen',True),
                           ('group','x'), ('spots',['keep']), ('spots',[None,'x']),
                           ('preference','natural'), ('rating',{'strong':'natural'}),
                           ('decision','uncertain'), ('note',None)]:
            self.notes[0] = dict(valid, **{key:value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.result()

    def test_reject_skip_votes_and_duplicate_rounds(self):
        self.add('strong',skip=True)
        with self.assertRaises(ValueError):
            self.result()
        self.notes[0]['preference'] = None
        self.add()
        self.notes[1] = self.notes[0]
        with self.assertRaises(ValueError):
            self.result()
        self.notes.pop()
        with self.assertRaises(ValueError):
            self.result()
