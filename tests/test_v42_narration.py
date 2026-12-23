"""Regression tests using the staged 4.2 bridge and Lua add-on, no real player files."""
import sys
import os
import tempfile
import heapq
from types import SimpleNamespace
from pathlib import Path
import threading
import unittest
from unittest.mock import patch, Mock

ROOT=Path(__file__).resolve().parents[1]
ADDON=ROOT/'squadchatter'
sys.path.insert(0,str(ADDON))
import squadchatter_bridge as bridge
import narration


class NamedReplies(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        for key,v in [('HOME',tmp.name),('log',Mock()),('PACKS',None)]:
            guard=patch.object(bridge,key,v)
            guard.start()
            self.addCleanup(guard.stop)
        (self.tmp/'bridge').mkdir()
        self.inbox=self.tmp/'bridge/inbox.txt'
        self.m=SimpleNamespace(name='Lio',aliases=[],data={'pronouns':'he/him'})
        b=self.b=bridge.Bridge.__new__(bridge.Bridge)
        b.cfg=bridge.DEFAULT_CONFIG.copy()
        b.cfg.update(narration={},max_reply_lines=2,max_reply_chars=146,delay_scale=0)
        b._tl=threading.local()
        b.absent_vocative_patterns=lambda:[]
        b.members=[self.m]
        b.guests={}
        b.speech_end=b.scene_end=b.sched_seq=0
        b.sched=[]
        b.sched_cv=threading.Condition()
        b.inbox_lock=threading.RLock()
        b.player='Rin'
        b.party_times=[]
        b.presence_required=b.party_step_aside=lambda:False
        b.native_dup=lambda *_:False
        b.mem=Mock()
        b.director=None
        b.active_members=lambda:b.members
        b.w=lambda _:1
    def reply(self,s):
        return self.b.clean_reply(self.m,s)
    def sent(self):
        while self.b.sched:
            heapq.heappop(self.b.sched)[-1]()
        return [tuple(i.split('\t')) for i in self.inbox.read_text().splitlines()]
    def test_named(self):
        self.assertEqual(self.reply("I nod slightly, and my hand brushes against yours, a gentle gesture of reassurance."),
                         ["Lio nods slightly, and his hand brushes against Rin's, a gentle gesture of reassurance."])
        self.assertEqual(self.reply("You're quiet for a moment, then smile softly, your eyes meeting Rin's."),
                         ["Rin is quiet for a moment, then smiles softly."])
        self.assertEqual(self.reply("My hand moves."),["Lio's hand moves."])
        self.assertIn("rewrote",str(bridge.log.call_args))
    def test_order(self):
        result=self.reply("Rin laughs, and I smile, my eyes squinting a little as I watch her smile back.")
        self.assertEqual(result,['Rin laughs.','Lio smiles, his eyes squinting a little as he watches her smile back.'])
        self.assertEqual([l.kind for l in result],['act_you','act_other'])
    def test_lead_in(self):
        for line in ['I take a step forward, my movements economical, and say, Eat first.',
                     'Lio takes a step forward, his movements economical, and says, "Eat first."']:
            self.assertEqual(self.reply(line),['Lio takes a step forward, his movements economical.','Eat first.'])
        self.assertEqual(self.reply("I take a big bite of the meal, savoring the flavors, before responding with,\nI've carried heavier than this."),
                         ['Lio takes a big bite of the meal, savoring the flavors.',"I've carried heavier than this."])
    def test_speech(self):
        for s in ["I look forward to that.", "I take care of my friends.", "Take care.", "I think so. Ready?", "You're doing fine.", "You look great.", "Hello.", "The gate is open!", "Can we stop here?", "I'm here."]:
            self.assertEqual(self.reply(s),bridge.finalize_reply(s,146,2),s)
    def test_settings(self):
        self.assertEqual(self.reply("*Lio smiles.* *Lio nods.* Wait."),['Lio smiles.','Lio nods.','Wait.'])
        self.b.cfg['narration']['max_per_reply']=1
        self.assertEqual(self.reply("*Lio smiles.* *Lio nods.* Wait."),['Lio smiles.','Wait.'])
        self.b.cfg['narration']['max_per_reply']=2
        self.assertEqual(self.reply("*Lio smiles.* *You nod.*"),['Lio smiles.','Rin nods.'])
        self.assertEqual(self.reply("*He shakes his head.*"), ["Lio shakes his head."])
        for s in ["She smiles.","*They grin.*","*You*","*My*"]:
            self.assertEqual(self.reply(s),[],s)
        self.assertIn('dropped',str(bridge.log.call_args))
        self.b.cfg['narration']['enabled']=False
        self.assertEqual(self.reply("*Lio smiles.* I nod. Wait."),['Wait.'])
        self.assertEqual(self.reply("I nod, and say, Wait."),['Wait.'])
    def test_guest_squad(self):
        self.b.cfg['narration'].update(other_mode=123,you_mode=15)
        for item in self.reply("Hello. *Lio smiles.* Eat first."):
            self.b.speak("Lio",item)
        for item in self.reply("You nod. Welcome."):
            self.b.speak("Mia",item,is_member=False)
        self.assertEqual(self.sent(),[('party','Lio','Hello.'),('act_other','123','Lio smiles.'),('party','Lio','Eat first.'),('act_you','15','Rin nods.'),('say','Mia','Welcome.')])
    def test_scene(self):
        scripts=self.tmp/'story/scripts'
        scripts.mkdir(parents=True)
        (scripts/'test.txt').write_text('== Camp ==\nnarrate: Day breaks.\nact: Rin nods.\nact: Lio smiles.\nact: He nods.\nLio: Hello.\n')
        self.b.play_scene(bridge.parse_scripts()['camp'])
        self.assertEqual(self.sent(),[('narr','','Day breaks.'),('act_you','7','Rin nods.'),('act_other','7','Lio smiles.'),('party','Lio','Hello.')])
    def test_lua(self):
        from lupa.luajit21 import LuaRuntime
        lua=LuaRuntime(unpack_returned_tuples=True)
        source=(ROOT/'tests/test_v33_lua_emotes.py').read_text()
        lua.execute(source.split('lua.execute(r"""',1)[1].split('""")',1)[0])
        result=[]
        g=lua.globals()
        g.SQUADCHATTER_CLOCK=lambda:10
        g.setup(str(self.tmp),lambda mode,msg:result.append((mode,msg)),lambda m:None)
        addon=(ADDON/'squadchatter.lua').read_text()
        lua.execute(addon+'\nreturn true')
        g.fire('load',None)
        g.fire('command',lua.table(command='/sc colors',blocked=False))
        self.assertIsNone(g.FIRE_ERR)
        self.assertTrue({7,15,121} <= {e[0] for e in result},result)
        lua.execute(addon+'\nsc.recent={};_inject=inject;_recent=sc.recent;_handle=handle_text;_sc=sc')
        for kind,mode,msg in [('act_you',15,'Rin nods.'),('act_other',123,'Lio smiles.')]:
            g._inject(kind,str(mode),msg)
            self.assertEqual(result[-1],(mode,msg))
            self.assertIsNotNone(g._recent[msg])
            before=len(g._sc.out_buf)
            g._handle(lua.table(message=msg,mode=mode,blocked=False,injected=False))
            self.assertEqual(len(g._sc.out_buf),before)


if __name__=='__main__':
    unittest.main(verbosity=2)
