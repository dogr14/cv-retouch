"""Local command, draft, transport and pixel-boundary regression tests."""
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
from agent_commands import next_values
import agent_tasks
import local_agent
import review_web as web
from retouch_core import np

ZERO=dict.fromkeys(web.local_grade.RANGES,0)


class AgentTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=web.Desk(Path(tmp.name))
        self.key="a"*24
        self.d.items[self.key]=dict(name="test.png",detail=True)
        self.d.selection_recipe=Mock(return_value="recipe")
        self.frame=np.full((160,128,4),130,np.uint8)
        self.frame[:,:,3]=255
        self.frame[:10,:,3]=40
        self.grid=np.zeros((1024,1024),np.uint8)
        self.grid[:,:512]=255
        self.skin=self.grid.copy()
        self.d.local_frame=Mock(return_value=(self.frame,self.skin))
        self.params=dict(web.BASE,**dict.fromkeys(web.AXES,20))
        meta=dict(name="左手",mask="",params=self.params)
        self.d.selection=Mock(side_effect=lambda *_:(meta,self.grid.copy()))
        self.create=dict(id=self.key,layers=[dict(adjust=ZERO,selection="b"*64)],mask="",params=self.params)
        self.api=self.d.tasks.dispatch

    def start(self):
        state=self.api(None,"create",self.create)
        self.task=state["task"]
        self.owner=state["owner"]
        self.req=dict(expected_revision=0,request_id="abc",text="只把这里提亮0.1 EV，稍微冷一点，别磨皮")
        return state

    def test_continuation_and_replay(self):
        self.start()
        state=self.api(self.task,"preview",self.req)
        self.assertEqual(state["adjust"],dict(ZERO,exposure=10,warmth=-2))
        self.assertEqual(state["changed"],150*64)
        self.assertEqual(state,self.api(self.task,"preview",self.req))
        self.assertNotIn("owner",self.api(None,"active",{})[0])
        self.assertEqual(self.d.local_frame.call_count,1)
        with self.assertRaises(ValueError):
            self.api(self.task,"preview",dict(self.req,request_id="stale"))
        with self.assertRaises(ValueError):
            self.api(self.task,"preview",dict(self.req,text="压暗一点"))
        new=self.api(self.task,"preview",dict(expected_revision=1,request_id="def",text="把刚才的提亮减半"))
        self.assertEqual(new["adjust"],dict(ZERO,exposure=5,warmth=-2))
        self.assertTrue(np.all(self.frame[:,:,:3]==130))
        undone=self.api(self.task,"resolve",dict(owner=self.owner,expected_revision=2,request_id="ghi",action="undo"))
        self.assertEqual(undone["adjust"],state["adjust"])
        self.assertEqual(self.d.local_frame.call_count,1)
        self.api(self.task,"resolve",dict(owner=self.owner,expected_revision=3,action="apply"))
        self.assertFalse(self.api(None,"active",{}))

    def test_invalid_or_ambiguous_commands(self):
        for text in ("提亮一点，去掉衣服上的字","别磨皮，磨皮加5","提亮0.001 EV","曝光加60","再减半","磨皮加3，磨皮加4"):
            with self.assertRaises(ValueError,msg=text):
                next_values(dict(text=text),[ZERO])
        history=[ZERO,dict(ZERO,exposure=10,warmth=2)]
        with self.assertRaises(ValueError):
            next_values(dict(text="减半"),history)
        self.assertEqual(next_values(dict(text="冷暖恢复原样"),history),dict(ZERO,exposure=10))
        self.assertEqual(next_values(dict(text="饱和度减5"),history)["saturation"],-5)

    def test_lock_protection_expiry(self):
        self.skin[:]=0
        self.start()
        for action,data in (("resolve",dict(action="apply")),("poll",{}),
                            ("preview",dict(self.req,text="磨皮加10")),
                            ("preview",dict(self.req,selection="other"))):
            with self.assertRaises(ValueError):
                self.api(self.task,action,data)
        self.assertEqual(self.api(None,"active",{})[0]["revision"],0)
        self.d.tasks.live[self.task].seen=0-time.monotonic()
        self.assertEqual(self.api(None,"active",{}),[])
        self.assertEqual(local_agent.task_bridge.active(self.d.db),[])

    def test_pixel_checks(self):
        for y,x,c in ((1,20,0),(25,90,0),(25,20,3)):
            broken=self.frame.copy()
            broken[y,x,c]=1
            with self.assertRaises(ValueError):
                agent_tasks.compare(self.frame,broken,self.grid)

    def test_follow_up_and_lock(self):
        before=dict(ZERO,exposure=8,smooth=30)
        after=next_values(dict(text="提亮0.1EV，磨皮降低一点"),[before])
        self.assertEqual(after,dict(ZERO,exposure=18,smooth=20))
        self.assertEqual(next_values(dict(text="亮度加得太多，把刚才的提亮减半"),[before,after]),
                         dict(ZERO,exposure=13,smooth=20))
        with self.assertRaises(ValueError):
            next_values(dict(text="曝光加10，无法识别的动作"),[before])

    def test_two_windows_and_independent_cancel(self):
        a=self.start()
        b=self.start()
        self.assertEqual(len(local_agent.task_bridge.active(self.d.db)),2)
        self.api(b["task"],"preview",self.req)
        with self.assertRaises(ValueError):
            self.api(a["task"],"resolve",dict(owner=b["owner"],action="cancel"))
        self.api(b["task"],"resolve",dict(owner=b["owner"],action="cancel"))
        remaining,=self.api(None,"active",{})
        self.assertEqual(remaining["revision"],0)
        self.assertEqual(remaining["task"],a["task"])

    def test_protection_and_stale_apply(self):
        p=np.zeros_like(self.grid,dtype=bool)
        p[:,:256]=True
        self.d.exclusion=Mock(return_value=p)
        self.start()
        row=self.api(self.task,"preview",self.req)
        self.assertEqual(row["changed"],150*32)
        with self.assertRaises(ValueError):
            self.api(self.task,"resolve",dict(owner=self.owner,action="apply",expected_revision=0))
        self.d.selection_recipe.return_value="changed"
        with self.assertRaises(ValueError):
            self.api(self.task,"resolve",dict(owner=self.owner,action="apply",expected_revision=1))

    def test_transport(self):
        self.start()
        self.assertEqual(local_agent.task_command(["active"],self.d.db)[0]["task"],self.task)
        result=[]
        def send():
            result.append(local_agent.task_command(["adjust","--task",self.task,"--revision","0",
                                                    "--exposure","6","--warmth","-1"],self.d.db))
        t=threading.Thread(target=send,daemon=True)
        t.start()
        for _ in range(80):
            state=self.api(self.task,"poll",dict(owner=self.owner,since=0))
            if "image" in state:
                break
            time.sleep(.025)
        t.join(3)
        self.assertIn("image",state)
        self.assertEqual(result[0]["adjust"],dict(ZERO,exposure=6,warmth=-1))
        self.assertNotIn("image",self.api(self.task,"poll",dict(owner=self.owner,since=1)))
        self.api(self.task,"resolve",dict(owner=self.owner,action="cancel"))
        self.assertFalse(local_agent.task_command(["active"],self.d.db))

    def test_http(self):
        with web.bind_server(0,False) as srv:
            srv.desk=self.d
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                port=srv.server_port
                row=local_agent.call(port,"local/tasks",self.create)
                task=row["task"]
                result=local_agent.task_command(["adjust","--task",task,"--revision","0",
                                                  "--text","冷一点","--port",str(port)])
                self.assertEqual(result["adjust"]["warmth"],-2)
                self.assertNotIn("owner",result)
                self.assertNotIn("image",result)
                with self.assertRaises(ValueError):
                    local_agent.call(port,"local/tasks/"+task+"/resolve",dict(action="apply"))
            finally:
                srv.shutdown()
