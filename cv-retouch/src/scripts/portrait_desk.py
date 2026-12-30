"""M6.9 portrait branch of the local editor. All requests are scoped to one Desk."""
from contextlib import closing
import json
import logging
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading

from changzhao.portrait import desk as renderer
from changzhao.portrait.recipe import validate_recipe
from changzhao.run import digest
from edit_pipeline import Revisions
from project_paths import CONFIG, PROJECTS
from retouch_core import check
from workspaces import label

GPU = threading.Lock()
TRIAL = validate_recipe(json.loads((CONFIG/'portrait_m67_trial.json').read_bytes()))


class PortraitHistory(Revisions):
    table = 'portrait_steps'

    def versions(self):
        with closing(sqlite3.connect(self.desk.db)) as con:
            rows = con.execute("""SELECT s.rev,s.label,s.created,json_type(s.payload,'$.trial'),
                (SELECT COUNT(*) FROM project_exports e JOIN portrait_deliveries d ON d.run=e.run
                 WHERE e.photo=s.photo AND e.recipe=s.recipe AND d.version=s.rev)
                FROM portrait_steps s WHERE photo=? AND recipe=? ORDER BY rev DESC""", self.scope)
            return [dict(revision=i, label=n, created=t, trial=kind=='object', exports=count)
                    for i,n,t,kind,count in rows]

    def head(self, expected):
        row = self.read()
        check(type(expected) is int and expected == (row['revision'] if row else -1),
              '试修历史已更新，请刷新后重试')
        return row

    def record(self, version):
        check(type(version) is int and version >= 0, '请选择一个试修版本')
        record = self.read(version)['steps'].get('trial')
        check(record, '请选择试修结果')
        return record


def job_path(record):
    name = record['job']
    check(name == Path(name).name and name not in ('', '.', '..'), '试修工程无效')
    job = PROJECTS/name
    check(job.resolve() == job.absolute(), '试修工程路径已变化')
    return job


def settings(data, item):
    check(set(data) == {'action','id','revision','subject','adaptive','recipe','marks'},
          '试修只接收人物、六步配方和局部减弱参数')
    subject, adaptive = data['subject'], data['adaptive']
    check(subject is None or (type(subject) is int and subject >= 1), '人物编号无效')
    check(type(adaptive) is bool and (data['recipe'] is None) == adaptive, '请选择一种配方')
    recipe = None if adaptive else validate_recipe(data['recipe'])
    renderer.check_marks(data['marks'], item['width'], item['height'])
    check(not data['marks'] or subject is not None, '局部减弱需要指定人物')
    return dict(subject=subject, adaptive=adaptive, recipe=recipe, marks=data['marks'])


class Portraits:
    def __init__(self, desk):
        self.desk = desk
        self.running = {}
        self.errors = {}
        self.closed = False
        with closing(sqlite3.connect(desk.db)) as con, con:
            con.execute('CREATE TABLE IF NOT EXISTS portrait_recipes(name TEXT PRIMARY KEY, recipe TEXT)')
            con.execute('CREATE TABLE IF NOT EXISTS portrait_deliveries(run TEXT PRIMARY KEY, version INTEGER)')

    def recipes(self):
        with closing(sqlite3.connect(self.desk.db)) as con:
            return [dict(name=n, recipe=validate_recipe(json.loads(s))) for n,s in con.execute(
                'SELECT name,recipe FROM portrait_recipes ORDER BY rowid DESC')]

    def approved(self):
        rows = []
        with closing(sqlite3.connect(self.desk.db)) as con:
            heads = con.execute("""SELECT photo,recipe,rev,payload FROM portrait_steps AS s
                WHERE rev=(SELECT MAX(rev) FROM portrait_steps WHERE photo=s.photo AND recipe=s.recipe)
                ORDER BY rowid DESC""").fetchall()
        for photo, recipe, rev, payload in heads:
            if photo not in self.desk.items or recipe != self.desk.selection_recipe(photo):
                continue
            version = json.loads(payload).get('approved')
            if version is not None:
                rows.append(dict(id=photo, name=self.desk.items[photo]['name'], version=version,
                                 revision=rev, busy=photo in self.running))
        return rows

    def state(self, history, version=None):
        key = history.key
        head = history.read()
        steps = head['steps'] if head else {}
        selected = steps.get('selected')
        if version is None:
            version = selected
        info = history.record(version)['info'] if version is not None else None
        return dict(id=key, revision=head['revision'] if head else -1, selected=selected,
                    approved=steps.get('approved'), version=version, view=info,
                    history=history.versions(), recipes=self.recipes(), trial=TRIAL,
                    progress=self.running.get(key), error=self.errors.get(key))

    def start(self, history, head, options):
        key = history.key
        source = self.desk.paths[key][0].resolve(strict=True)
        check(source.suffix.lower() in ('.png','.jpg','.jpeg'), '人像试修支持 JPEG 和 PNG')
        item = self.desk.items[key]
        check(item.get('media',{}).get('bit_depth',8) == 8, '请使用 8 位 JPEG 或 PNG 试修')
        expected = head['revision'] if head else -1
        if options and options['marks']:
            check(head and head['steps']['selected'] is not None, '请先生成试修')
            prior = history.record(head['steps']['selected'])
            check(prior['info']['subject'] == options['subject'] and prior['info']['trace'],
                  '请先对当前人物生成试修，再局部调整')
            previous = job_path(prior)
            check(digest(previous/'work/evaluation.json') == prior['evaluation'], '试修证据已变化')
            options['previous'] = previous
        self.running[key] = '等待本机图像处理'
        self.errors.pop(key, None)

        def progress(message):
            with self.desk.lock:
                self.running[key] = message

        def work():
            try:
                with GPU:
                    check(digest(source) == item['sha256'], '原片已变化')
                    record = (renderer.build(source, options, progress) if options
                              else renderer.identify(source, progress))
                with self.desk.lock:
                    check(key in self.desk.items and self.desk.paths[key][0].resolve() == source
                          and self.desk.selection_recipe(key) == history.scope[1]
                          and record['source'] == item['sha256'], '照片版本已变化')
                    history.head(expected)
                    kind = ('自适应' if options['adaptive'] else '固定配方') if options else '选人'
                    if options and options['marks']:
                        kind += ' · 局部减弱'
                    label = kind+' · '+record['info']['message']
                    history.write(head, dict(trial=record, selected=expected+1,
                                             approved=head['steps'].get('approved') if head else None), label)
            except (Exception, SystemExit):
                logging.exception('Portrait trial failed')
                with self.desk.lock:
                    self.errors[key] = '试修失败，已显示原片。请检查原片、人物编号及 DirectML 模型后重试。'
            finally:
                with self.desk.lock:
                    self.running.pop(key, None)

        try:
            threading.Thread(target=work, name='portrait-'+key, daemon=False).start()
        except RuntimeError:
            self.running.pop(key, None)
            raise

    def image(self, key, version, name):
        check(key in self.desk.items, '照片不存在')
        record = PortraitHistory(self.desk,key).record(version)
        check(record['source'] == self.desk.items[key]['sha256'], '原片不匹配')
        return renderer.artifact(job_path(record), record, name)

    def verified(self, history, version):
        record = history.record(version)
        source = self.desk.paths[history.key][0].resolve(strict=True)
        check(record['source'] == self.desk.items[history.key]['sha256'], '原片不匹配')
        path = renderer.verify_candidate(job_path(record), source, record)
        return record, path

    def export_one(self, target):
        check(isinstance(target,dict) and set(target) == {'id','version','revision'}, '导出选择无效')
        key, version = target['id'], target['version']
        check(key in self.desk.items and key not in self.running, '照片不可用或试修还在运行')
        history = PortraitHistory(self.desk, key)
        head = history.head(target['revision'])
        check(head and type(version) is int and head['steps']['approved'] == version,
              '请重新确认要导出的版本')
        record, path = self.verified(history, version)
        with tempfile.TemporaryDirectory(dir=self.desk.store) as tmp:
            stage = Path(tmp)/'delivery'
            stage.mkdir()
            output = stage/'retouched.png'
            shutil.copyfile(path, output)
            check(digest(output) == record['files']['portrait'][1], '交付像素已变化')
            info = record['info']
            receipt = dict(format='portrait-m69', photo=key, version=version, source=record['source'],
                           pixels=record['pixels'], subject=info['subject'], marks=info['marks'],
                           recipe=info['recipe'], evaluation=record['evaluation'])
            (stage/'recipe.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),'utf8')
            (stage/'profile.json').write_text(json.dumps(info['recipe'],indent=2),'utf8')
            history.head(target['revision'])
            published = self.desk.finish_export(key, stage, None, portrait_version=version)
        return dict(id=key, version=version, run=published['run'], url=published['url'])

    def export(self, targets):
        check(type(targets) is list and 0 < len(targets) <= 50, '每批请选择 1 到 50 张照片')
        check(all(isinstance(t,dict) and type(t.get('id')) is str for t in targets)
              and len({t['id'] for t in targets}) == len(targets), '照片编号无效或重复')
        results = []
        for target in targets:
            try:
                results.append(self.export_one(target))
            except Exception:
                logging.exception('Portrait export failed')
                results.append(dict(id=target['id'], error='导出失败，请核对当前确认版本、原片及试修文件'))
        return dict(results=results)

    def dispatch(self, data):
        # Called with the owning desk locked. Only worker execution releases that lock.
        check(not self.closed and isinstance(data,dict), '工程不可用')
        action = data['action']
        if action == 'approved':
            return dict(photos=self.approved())
        if action == 'export':
            return self.export(data['targets'])
        key = data['id']
        check(key in self.desk.items, '照片不存在')
        history = PortraitHistory(self.desk, key)
        if action == 'state':
            return self.state(history, data.get('version'))
        check(key not in self.running, '当前照片正在试修')
        head = history.head(data['revision'])
        if action == 'identify':
            self.start(history, head, None)
        elif action == 'start':
            self.start(history, head, settings(data, self.desk.items[key]))
        elif action == 'restore':
            version = data['version']
            check(head, '还没有历史版本')
            if version is not None:
                record = history.record(version)
                if record['info']['state'] == 'candidate':
                    self.verified(history, version)
                else:
                    renderer.artifact(job_path(record), record, 'subjects')
            name = '原片' if version is None else 'V'+str(version+1)
            history.write(head, dict(selected=version,approved=None), '回退至'+name)
            self.errors.pop(key, None)
        elif action in ('confirm','save'):
            version = data['version']
            check(head and type(version) is int and version == head['steps']['selected']
                  and key not in self.errors, '请先选中并复核当前试修版本')
            if action == 'confirm':
                self.verified(history, version)
                history.write(head, dict(selected=version,approved=version), '确认 V'+str(version+1))
            else:
                check(head['steps']['approved'] == version, '请先确认这个版本')
                recipe = validate_recipe(history.record(version)['info']['recipe'])
                with closing(sqlite3.connect(self.desk.db)) as con, con:
                    try:
                        con.execute('INSERT INTO portrait_recipes VALUES(?,?)',
                                    (label(data['name']), json.dumps(recipe)))
                    except sqlite3.IntegrityError:
                        raise ValueError('同名配方已存在，请换一个名称') from None
        else:
            raise ValueError('未知试修操作')
        return self.state(history)
