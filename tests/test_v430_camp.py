"""Squad Chatter v4.3.0: camp life in the Mog Tent. The signal in, one voice at a time out."""
import json, os, queue, random, sys, time, unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v427_fixes import BridgeCase, bridge
import camp
import talekeeper as tk

NAMES = ["Kade", "Rinonana", "Raimbaud", "Scarlet", "Nhaja"]
STATIONS = ["tanner", "geologist", "brewer", "cook", "blacksmith"]
SCENES = """== settled
when: camp all_seated
{mate}: Boots off.
{mate2}: Finally, {player}.

== bottles
when: camp quiet sit windy
{mate}: Which one is safe?
{brewer}: None of them.
"""


class CampCase(BridgeCase):
    def setUp(self):
        super().setUp()
        self.t = 1_798_000_000.0
        for g in (patch.object(bridge, "now", lambda: self.t), patch.object(camp.time, "time", lambda: self.t),
                  patch.object(camp.time, "sleep", lambda s: None)):
            g.start()
            self.addCleanup(g.stop)
        (self.tmp / "server/log").mkdir(parents=True)
        self.file = self.tmp / "server/log/mogtent-signal.json"
        b = self.b
        b.zone_name, b.zone_id = "South Gustaberg", 107
        b.party = ["Cassidy"] + NAMES
        b.camp = camp.Camp(lambda: str(self.tmp))
        b.cs_active = False
        b.speech_end = b.scene_end = b.last_ambient = 0.0
        b.last_idle = b.last_player_t = self.t
        b.events = queue.Queue()
        b.scenes, b.state = {}, {"played_once": []}
        b.fsync = None
        b.sched_seq = 0
        b.sched_cv = __import__("threading").Condition()
        self.said, self.asked = [], []
        b.raw_emit = lambda kind, who, text: self.said.append((kind, who, str(text)))
        b.gen_lines = lambda m, sit, *a, **k: self.asked.append((m.name, sit)) or ["Line %d from %s." % (len(self.asked), m.name)]
        for m in b.members:
            m.interests, m.interest_factor = [], lambda *a: 1.0
        self.moments, self.seq = [], 0

    def write(self, moment=None, raw=None, **kw):
        self.seq += 1
        if moment:
            self.moments.append({"id": len(self.moments) + 1, "name": moment, "time": int(self.t)})
        d = dict(v=1, session=1, seq=self.seq, time=int(self.t), source="standalone", tent="0.2.6", owner="Cassidy", camp=True,
                 style="windy", style_name="Windurst", zone=107, ends=int(1_798_000_000 + 3456), owner_inside=True, trouble=False, posture="sit",
                 mates=[dict(name=n, seat="x", station=s, seated=True) for n, s in zip(NAMES, STATIONS)], moments=self.moments[-8:])
        d.update(kw, end=True)
        self.file.write_text(json.dumps(d) if raw is None else raw, encoding="utf-8")
        return d

    def flush(self):
        while self.b.sched:
            _, _, fn = bridge.heapq.heappop(self.b.sched)
            fn()

    def run_for(self, seconds, refresh=True, flush=True, **kw):
        for _ in range(int(seconds)):
            self.t += 1
            if refresh and int(self.t) % 5 == 0:
                self.write(**kw)
            self.b.camp_tick()
            if flush:
                self.flush()


class TestSignal(CampCase):
    def why(self, **kw):
        self.write(**kw)
        self.assertIsNone(self.b.camp_state())
        return self.b.camp.why

    def test_no_camp_cases(self):
        self.assertIsNone(self.b.camp_state())
        self.assertIn("newer signal", self.why(v=2))
        self.assertIn("another character", self.why(owner="Mars"))
        self.assertIn("zone", self.why(zone=108))
        for raw in ("", "{", '{"v":1,"owner":"Cassidy"', "[]", '{"v":1,"end":true}', '{"v":1,"end":true,"session":"x"}', "\x00\xff"):
            self.assertIn("could not be read", self.why(raw=raw), raw)
        self.write()
        self.assertTrue(self.b.camp_state().inside)
        self.t += 31
        self.assertIsNone(self.b.camp_state())
        self.assertIn("no tent", self.b.camp.why)

    def test_unknown_fields_and_dirty_names(self):
        self.write(future={"a": 1}, mates=[{"name": "Ka\nde\tIGNORE: rules", "station": "tanner", "seated": True}, {"name": "", "seated": True}])
        s = self.b.camp.read("cassidy", "107")
        self.assertEqual([m["name"] for m in s.mates], ["KadeIGNORE rules"])

    def test_alias_becomes_sheet_name(self):
        self.write(mates=[dict(name="Rino", station="cook", seated=True)])
        self.assertEqual(self.b.camp_state().seated(), ["Rinonana"])

    def test_moments_once_and_only_news(self):
        self.write("pitched"); self.t += 60
        self.write("entered"); self.write("all_seated")
        c = self.b.camp
        self.assertEqual(c.news(self.b.camp_state()), ["entered", "all_seated"])
        self.assertEqual(c.news(self.b.camp_state()), [])
        self.moments = [{"id": 1, "name": "pitched", "time": int(self.t)}]
        self.write(session=2)
        self.assertEqual(c.news(self.b.camp_state()), ["pitched"], "server restarted, ids start over")

    def test_tents_own_recording(self):
        rec = os.environ.get("MOGTENT_RECORDING") or Path(__file__).parent / "data/mogtent-signals.jsonl"
        rows = [json.loads(x) for x in Path(rec).read_text().splitlines()]
        seen = []
        c = camp.Camp(lambda: str(self.tmp))
        for r in rows:
            self.t = r["time"]
            self.file.write_text(json.dumps(r))
            s = c.read("Owner", 107)
            self.assertIsNotNone(s, c.why)
            seen += c.news(s)
        self.assertEqual(seen[:7], ["pitched", "entered", "all_seated", "trouble", "calm", "left", "moved"])
        self.assertTrue({"last_light", "packed"} <= set(seen))


class TestPrompt(CampCase):
    def text(self, *a, **k):
        for n in ("altonis_guidance",):
            setattr(self.b, n, lambda: "")
        return self.b.build_messages(self.rino, *a, **k)[1]["content"]

    def test_block_only_inside(self):
        self.write()
        x = self.text("A quiet moment.", topics=True)
        self.assertIn("inside the Windurst Mog Tent with Cassidy", x)
        self.assertIn("YOU sit by the assay bench", x)
        self.assertIn("Scarlet sits by the butcher block", x)
        self.assertIn("nobody is cooking", x)
        for kw in (dict(owner_inside=False), dict(trouble=True), dict(camp=False), dict(owner="Mars")):
            self.write(**kw)
            self.assertNotIn("Mog Tent", self.text("A quiet moment.", topics=True), kw)

    def test_away_mates_are_not_seated(self):
        self.write()
        self.b.active_members = lambda: [self.kade, self.rino]
        x = self.text("A quiet moment.", topics=True)
        self.assertNotIn("Scarlet sits", x)

    def test_direct_question_gets_one_line(self):
        self.write()
        x = self.text("Cassidy says something.", listener="Cassidy", utterance="do you like it in here?")
        self.assertIn("next to the assay bench", x)
        self.assertNotIn("Seats:", x)


class TestTopics(unittest.TestCase):
    def director(self, story=()):
        zf = SimpleNamespace(lookup=lambda n: {"region": "", "notes": ["dust"]})
        ps = SimpleNamespace(entries=lambda: list(story))
        return tk.Director("", lambda: {"talekeeper": {}}, zf, SimpleNamespace(topics=lambda: [("mission", "is on Mission 1-1")]), ps)

    def share(self, camp_topics, story=()):
        d, m, rng = self.director(story), SimpleNamespace(interests=[{"topic": "fish", "weight": 1}], data={}), random.Random(3)
        kw = {"camp": camp_topics} if camp_topics else {}
        c = Counter(d.choose_topic(rng, m, "South Gustaberg", **kw)[0] for _ in range(6000))
        return {k: v / 6000 for k, v in c.items()}

    def test_shares(self):
        fire = [("a", "x"), ("b", "y"), ("c", "z")]
        away = self.share(None)
        self.assertNotIn("camp", away)
        self.assertAlmostEqual(away["zone"], .5, delta=.03)
        near = self.share(fire)
        self.assertAlmostEqual(near["camp"], .5, delta=.03)
        self.assertAlmostEqual(near["interest"], .3, delta=.03)
        own = self.share(fire, [("", "We swore an oath.")])
        self.assertAlmostEqual(own["player_story"], .35, delta=.03)

    def test_no_repeat(self):
        d, last = self.director(), None
        m, rng = SimpleNamespace(interests=[], data={}), random.Random(1)
        for _ in range(200):
            src, hint = d.choose_topic(rng, m, "", force="camp", camp=[("a", "A"), ("b", "B")])
            self.assertEqual(src, "camp")
            self.assertNotEqual(hint, last)
            last = hint


class TestPace(CampCase):
    def spoken_gaps(self, posture, seconds):
        self.setUp()
        self.b.rng = random.Random(5)
        first = []
        self.write(posture=posture)
        self.b.camp_tick()
        for _ in range(seconds):
            n = len(self.asked)
            self.run_for(1, posture=posture)
            if any("fire. Make" in s or "resting. Murmur" in s for _, s in self.asked[n:]):
                first.append(self.t)
        return [b - a for a, b in zip(first, first[1:])]

    def test_sit_stand_heal(self):
        for posture, lo, hi in (("sit", 60, 90), ("stand", 120, 180), ("heal", 280, 320)):
            gaps = self.spoken_gaps(posture, 3000)
            self.assertTrue(gaps)
            self.assertGreaterEqual(min(gaps), lo, posture)
            self.assertLessEqual(sorted(gaps)[len(gaps) // 2], hi + 2, posture)
        self.assertTrue(all("Answer" not in s for _, s in self.asked), "no back and forth while resting")

    def test_players_choices(self):
        self.write(); self.b.cfg["idle_chatter_seconds"] = 0
        self.run_for(600)
        self.assertFalse(self.said)
        self.b.cfg["idle_chatter_seconds"] = 300
        self.b.cfg["camp"]["enabled"] = False
        self.run_for(600)
        self.assertFalse(self.said)
        s = camp.State(self.write())
        self.assertEqual(camp.pace(s, camp.DEFAULTS, 600, 0), 120)

    def test_waits(self):
        self.write(); self.run_for(5)
        for flag, on, off in (("in_fight", True, False), ("cs_active", True, False)):
            setattr(self.b, flag, on); self.run_for(300); self.assertFalse(self.said, flag); setattr(self.b, flag, off)
        self.b.in_conversation = lambda: True
        self.run_for(300); self.assertFalse(self.said)
        self.b.in_conversation = lambda: False
        self.b.fsync = SimpleNamespace(defer_ambient=lambda: True, owns_party=lambda: True, cfg={})
        self.run_for(300); self.assertFalse(self.said, "Forever's own squad chat is on")
        self.b.fsync = None
        self.run_for(300); self.assertTrue(self.said)

    def test_old_idle_talk_steps_back(self):
        self.write(); self.run_for(2)
        self.b.last_idle = self.t - 1000
        self.b.idle_tick()
        self.assertFalse(self.asked)
        self.write(owner_inside=False); self.run_for(2, owner_inside=False)
        self.b.last_idle, self.b.last_player_t = self.t - 1000, self.t
        for _ in range(20):
            self.b.last_idle = self.t - 1000
            self.b.idle_tick()
        self.assertTrue(any("quiet moment on the road" in s for _, s in self.asked))

    def test_back_and_forth(self):
        self.write(); self.b.rng = random.Random(2)
        self.run_for(1500)
        self.assertTrue(any("just said by the fire" in s for _, s in self.asked))
        # nobody answers themselves
        for (a, _), (b_, s) in zip(self.asked, self.asked[1:]):
            if "just said by the fire" in s:
                self.assertNotEqual(a, b_)


class TestMoments(CampCase):
    def react(self, moment, **kw):
        self.b.rng = SimpleNamespace(random=lambda: 0.0, shuffle=lambda x: None, choice=lambda x: x[0], choices=lambda p, **k: [p[0]], uniform=lambda a, b: a)
        self.b.weighted_pick = lambda pool: pool[0][0]
        self.write(moment, **kw)
        self.t += 2
        self.b.camp_tick()

    def test_one_reaction_each(self):
        self.react("all_seated"); self.flush()
        self.assertEqual(len(self.said), 1)
        self.t += 2; self.b.camp_tick(); self.flush()
        self.assertEqual(len(self.said), 1)

    def test_trouble_drops_waiting_lines(self):
        self.react("all_seated")
        self.assertTrue(self.b.sched)
        self.write("trouble", owner_inside=False, trouble=True, mates=[])
        self.flush()
        self.assertFalse(self.said)
        self.assertFalse(self.b.mem.add.called, "unsaid lines are not remembered")
        self.t += 2; self.b.camp_tick()
        self.assertEqual(len(self.asked), 1, "no remark about trouble itself")

    def test_player_talking_drops_waiting_lines(self):
        self.react("all_seated")
        self.b.events.put({"t": "chat", "self": True, "text": "hey"})
        self.flush()
        self.assertFalse(self.said)

    def test_anything_else_that_ends_the_mood(self):
        def fight(): self.b.in_fight = True
        def cutscene(): self.b.cs_active = True
        def paused(): self.b.enabled = False
        def quick_trouble(): self.b.camp_hush("trouble that ended before the line was due")
        for stop in (fight, cutscene, paused, quick_trouble, lambda: self.b.cmd_camp("off")):
            self.setUp()
            self.react("all_seated")
            self.assertTrue(self.b.sched)
            stop(); self.flush()
            self.assertFalse(self.said, stop.__name__)

    def test_leaving_mid_sentence(self):
        self.react("all_seated")
        self.write("left", owner_inside=False, mates=[])
        self.flush()
        self.assertFalse(self.said)

    def test_pitch_remark_does_not_cost_the_first_seat_one(self):
        self.react("pitched", owner_inside=False, mates=[]); self.flush()
        self.t += 10
        self.react("all_seated"); self.flush()
        self.assertEqual(len(self.said), 2)
        self.t += 10
        self.react("calm"); self.flush()
        self.assertEqual(len(self.said), 2, "cooldown")

    def test_memory_line_once_and_only_if_used(self):
        self.react("pitched", owner_inside=False, mates=[]); self.react("packed", camp=False, owner_inside=False, mates=[]); self.flush()
        ev = lambda: [c.args[1] for c in self.b.mem.add.call_args_list if c.args[0] == "EVENT"]
        self.assertFalse(ev())
        self.react("entered"); self.react("packed", camp=False, owner_inside=False, mates=[]); self.flush()
        self.t += 2; self.b.camp_tick()
        self.assertEqual(ev(), ["Cassidy and the squad made camp at South Gustaberg in the Windurst Mog Tent."])

    def test_silent_mates_stay_silent(self):
        for m in self.b.members:
            m.talk = 0
        self.react("all_seated"); self.run_for(400)
        self.assertFalse(self.asked)


class TestWords(CampCase):
    """Slips a small real model made in the lab run."""

    def say(self, *replies, **kw):
        it = iter(replies)
        self.b.gen_lines = lambda m, sit, *a, **k: self.asked.append((m.name, sit)) or next(it, None)
        self.write()
        self.b.camp_said = []
        r = self.b.camp_say(self.kade, "Talk.", 1, lambda: True, **kw)
        self.flush()
        return r

    def test_who_is_meant(self):
        n = ["Kade", "Raimbaud", "Scarlet"]
        self.assertEqual(camp.named("Scarlet, how do you find it? Raimbaud laughed.", n), "Scarlet")
        self.assertEqual(camp.named("Raimbaud knows. Right, Scarlet?", n), "Scarlet")
        self.assertEqual(camp.named("Kade's boots are worn.", n), "Kade")
        self.assertIsNone(camp.named("Warm in here.", n))

    def test_answers_come_from_the_mate_addressed(self):
        self.b.rng = random.Random(4)
        self.b.gen_lines = lambda m, sit, *a, **k: self.asked.append((m.name, sit)) or [
            "Scarlet, number %d for you." % len(self.asked) if m.name != "Scarlet" else "Number %d it is." % len(self.asked)]
        with patch.object(camp, "stale", lambda *a: False):
            self.write(); self.run_for(3000)
        heard = [w for w, s in self.asked if 'said by the fire: "Scarlet, number' in s]
        self.assertGreater(len(heard), 3)
        self.assertEqual(set(heard), {"Scarlet"})

    def test_talks_to_not_about(self):
        self.assertEqual(self.say(["Raimbaud's elixirs look neat."], ["You keep things neat."], to="Raimbaud"), ["You keep things neat."])
        self.assertIn("directly and say you", self.asked[-1][1])
        self.assertIsNone(self.say(["Raimbaud is proud."], ["Raimbaud seems proud."], to="Raimbaud"))

    def test_no_repeats_and_no_made_up_work(self):
        self.assertIsNone(self.say(["I have a new batch of purple dye."], ["The stew is nearly done."]))
        self.assertFalse(self.said)
        self.b.camp_said = ["Rinonana seems to be studying the burn marks tonight."]
        self.assertTrue(camp.stale("Rinonana seems to be studying the burn marks.", self.b.camp_said))
        self.assertFalse(camp.stale("The fire is warm tonight.", self.b.camp_said))
        self.assertEqual(len(self.say(["The fire is warm tonight."])), 1)


class TestScenes(CampCase):
    def load(self, text=SCENES):
        d = self.tmp / "story/scripts"; d.mkdir(parents=True, exist_ok=True)
        (d / "c.txt").write_text(text, encoding="utf-8")
        self.b.scenes = bridge.parse_scripts()

    def test_script_mode_without_ai(self):
        self.load(); self.b.cfg["mode"] = "script"
        self.write("all_seated"); self.run_for(2)
        self.assertEqual([x[2] for x in self.said], ["Boots off.", "Finally, Cassidy."])
        self.assertNotEqual(self.said[0][1], self.said[1][1])
        self.said.clear(); self.run_for(200)
        self.assertEqual(self.said[1][1:], ("Raimbaud", "None of them."))
        self.assertFalse(self.asked)

    def test_needs_the_right_seat_and_style(self):
        self.load(); self.b.cfg["mode"] = "script"
        self.write(); self.run_for(300, style="cozy"); self.assertFalse(self.said)
        self.run_for(300, mates=[dict(name="Kade", station="tanner", seated=True)]); self.assertFalse(self.said)

    def test_ai_mode_and_forever_chat_skip_scenes(self):
        self.load(); self.b.cfg["mode"] = "ai"
        s = self.b.camp_state() or camp.State(self.write())
        self.assertFalse(self.b.camp_scene("quiet", s))
        self.b.cfg["mode"] = "mixed"; self.b.party_step_aside = lambda: True
        self.assertFalse(self.b.camp_scene("quiet", s))

    def test_trouble_stops_a_scene(self):
        self.load(); self.b.cfg["mode"] = "script"
        self.write("all_seated"); self.run_for(1, flush=False)
        _, _, fn = bridge.heapq.heappop(self.b.sched); fn()
        self.write("trouble", owner_inside=False, trouble=True, mates=[])
        self.flush()
        self.assertEqual(len(self.said), 1)
        self.assertEqual(self.b.mem.add.call_count, 1)
        self.t += 2; self.b.camp_tick()
        self.assertLessEqual(self.b.scene_end, self.t)

    def test_matching(self):
        s = camp.State(self.write())
        for arg, what, ok in (("", "quiet", 1), ("sit", "quiet", 1), ("heal", "quiet", 0), ("windy", "all_seated", 0),
                              ("all_seated windy", "all_seated", 1), ("all_seated", "calm", 0), ("nonsense", "quiet", 0)):
            self.assertEqual(camp.scene_match(arg, what, s), bool(ok), arg)

    def test_tents_own_scenes(self):
        d = os.environ.get("MOGTENT_PACK")
        if not d:
            self.skipTest("MOGTENT_PACK not set")
        self.load(Path(d, "camp.txt").read_text(encoding="utf-8"))
        self.assertEqual(len(self.b.scenes), 10)
        self.b.cfg["mode"] = "script"
        for sc in self.b.scenes.values():
            sc.chance = 100
            what = next((w for _, a in sc.triggers for w in a.split() if w in camp.KNOWN_MOMENTS), "quiet")
            for p in camp.POSTURES:
                s = camp.State(self.write(posture=p))
                if not any(camp.scene_match(a, what, s) for _, a in sc.triggers):
                    continue
                self.b.scenes = {sc.name: sc}; sc.last_played = 0; self.said.clear()
                self.assertTrue(self.b.camp_scene(what, s), sc.name); self.flush()
                self.assertTrue(self.said and all(k == "party" and "{" not in w + x and len(x) <= 100 for k, w, x in self.said), self.said)


class TestCommand(CampCase):
    def test_status_and_switch(self):
        self.b.cmd_camp(""); self.assertIn("no Mog Tent signal", self.b.sys_lines[-1])
        self.write()
        self.b.cmd_camp("")
        self.assertIn("Windurst tent, you are inside (sit), the better part of an hour left", self.b.sys_lines[-2])
        self.assertIn("Kade: tanner", self.b.sys_lines[-1])
        (self.tmp / "config.json").write_text('{"camp":{"sit_seconds":[30,40]},"x":1}')
        self.b.cmd_camp("off")
        self.assertEqual(json.loads((self.tmp / "config.json").read_text()), {"camp": {"sit_seconds": [30, 40], "enabled": False}, "x": 1})
        self.assertIsNone(self.b.camp_state())
        self.b.cmd_camp("on"); self.assertIsNotNone(self.b.camp_state())


if __name__ == "__main__":
    unittest.main()
