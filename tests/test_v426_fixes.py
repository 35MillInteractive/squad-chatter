"""Unit tests for Squad Chatter v4.2.6 fixes (plus earlier regression checks)."""
import heapq
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "squadchatter"
sys.path.insert(0, str(ADDON))

import squadchatter_bridge as bridge
import narration
import sc_engine
import forever_sync


class TestV422Fixes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for key, v in [("HOME", tmp.name), ("log", Mock()), ("PACKS", None)]:
            guard = patch.object(bridge, key, v)
            guard.start()
            self.addCleanup(guard.stop)
        (self.tmp / "bridge").mkdir()
        (self.tmp / "squad").mkdir()
        (self.tmp / "config.json").write_text(json.dumps({"narration": {}, "emotes": {}, "callouts": {}}), encoding="utf-8")
        self.inbox = self.tmp / "bridge" / "inbox.txt"
        self.kade = SimpleNamespace(
            name="Kade",
            aliases=[],
            talk=60,
            enabled=True,
            save=Mock(),
            data={
                "name": "Kade",
                "race": "Galka",
                "job": "WAR/MNK",
                "level": 22,
                "pronouns": "he/him",
                "voice_examples": [
                    "Eat first. Fight after.",
                    "Hmph. That one hits harder than it looks. Good.",
                    "I've carried heavier than this. Keep moving.",
                ],
                "callouts": {},
            },
            describe_interests=lambda: "Interests: smithing.",
        )
        b = self.b = bridge.Bridge.__new__(bridge.Bridge)
        b.cfg = json.loads(json.dumps(bridge.DEFAULT_CONFIG))
        b.cfg.update(narration={}, max_reply_lines=2, max_reply_chars=146, delay_scale=0)
        b._tl = threading.local()
        b.absent_vocative_patterns = lambda: []
        b.members = [self.kade]
        b.guests = {}
        b.guest_sheets = [SimpleNamespace(name="_generic", generic=True, enabled=True, story=False, special=False, talk=50, matches=lambda n: False, data={"name": "_generic", "talkativeness": 50, "voice_examples": []}, describe_interests=lambda: "")]
        b.speech_end = b.scene_end = b.sched_seq = 0
        b.sched = []
        b.sched_cv = threading.Condition()
        b.inbox_lock = threading.RLock()
        b.player = "Cassidy"
        b.player_info = "Hume adventurer"
        b.player_level = 22
        b.zone_name = "Bastok Markets"
        b.weather_id = 0
        b.vtime = ""
        b.party = ["Cassidy", "Kade"]
        b.party_times = []
        b.in_fight = False
        b.enabled = True
        b.emote_last = {}
        b.emote_last_text = {}
        b.conv_partner = None
        b.conv_partner_t = 0
        b.presence_required = lambda: True
        b.party_step_aside = lambda: False
        b.native_dup = lambda *_: False
        b.is_template = lambda m: False
        b.is_present = lambda m: True
        b.summoned_mates = lambda: [self.kade]
        b.active_members = lambda: [self.kade]
        b.find_member = lambda name, include_disabled=False: self.kade if str(name).lower() == "kade" else None
        b.style_for = lambda m: "fantasy"
        b.mode = lambda: "ai"
        b.ai_allowed = lambda: True
        b.touch_player = lambda: None
        b.write_track = lambda: None
        b.rng = bridge.random.Random(1)
        b.state = {}
        b.director = None
        b.packs = None
        b.fsync = None
        b.mem = SimpleNamespace(entries=[], add=lambda who, text, weight, pf, kind: b.mem.entries.append(SimpleNamespace(who=who, text=text, weight=weight, player_flag=pf, kind=kind)), context=lambda fn: ([], []), recap_text=lambda: "", notes_text=lambda: "")
        b.w = lambda _: 1.0
        b.llm = Mock()
        b.llm.was_truncated.return_value = False
        b.engine = sc_engine.Engine(b)

    def flush(self):
        while self.b.sched:
            heapq.heappop(self.b.sched)[-1]()
        if not self.inbox.exists():
            return []
        return [tuple(line.split("\t")) for line in self.inbox.read_text(encoding="utf-8").splitlines()]

    # --- Fix 1: narration.py ---
    def test_narration_arbitrary_first_person_verbs(self):
        out = self.b.clean_reply(self.kade, "*I wrap my arm around Cassidy's shoulders.* Got you.")
        self.assertEqual(out, ["Kade wraps his arm around Cassidy's shoulders.", "Got you."])
        out2 = self.b.clean_reply(self.kade, "*I give a small, gruff smile.* Ready.")
        self.assertEqual(out2, ["Kade gives a small, gruff smile.", "Ready."])
        out3 = self.b.clean_reply(self.kade, "*I gesture toward the forge.* Come on.")
        self.assertEqual(out3, ["Kade gestures toward the forge.", "Come on."])

    def test_narration_verb_first_and_unasterisked_fragment_merge(self):
        out = self.b.clean_reply(self.kade, "*Watches Cassidy for a beat*, a small, gruff smile on his face.")
        self.assertEqual(len(out), 1)
        self.assertIsInstance(out[0], narration.Action)
        self.assertEqual(out[0], "Kade watches Cassidy for a beat, a small, gruff smile on his face.")

    def test_narration_verb_first_smirks_and_two_actions(self):
        out = self.b.clean_reply(self.kade, "*smirks and gently tugs Cassidy's sleeve.* *motions to his own gear.*")
        self.assertEqual(len(out), 2)
        self.assertTrue(all(isinstance(x, narration.Action) for x in out))
        self.assertTrue(out[0].startswith("Kade smirks"))
        self.assertTrue(out[1].startswith("Kade motions"))

    def test_narration_standalone_third_person_fragment_dropped(self):
        out = self.b.clean_reply(self.kade, "a small, gruff smile on his face.")
        self.assertEqual(out, [])

    # --- Fix 2: default other_mode=7 & /sc narration window party|log ---
    def test_narration_window_command_and_default(self):
        opts = narration.options(self.b.cfg)
        self.assertEqual(opts["other_mode"], 7)
        self.assertEqual(opts["max_per_reply"], 2)
        self.b.cmd_narration("window log")
        self.assertEqual(self.b.cfg["narration"]["other_mode"], 121)
        saved = json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["narration"]["other_mode"], 121)
        self.b.cmd_narration("window party")
        self.assertEqual(self.b.cfg["narration"]["other_mode"], 7)
        saved2 = json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved2["narration"]["other_mode"], 7)

    # --- Fix 3: verbatim example parroting & repeat rejection ---
    def test_parroted_voice_example_rejected_and_retried(self):
        self.b.llm.chat.side_effect = ["Eat first. Fight after.", "Good to see you back, Cassidy."]
        lines = self.b.gen_lines(self.kade, "Cassidy waves to you.")
        self.assertEqual(lines, ["Good to see you back, Cassidy."])
        self.assertEqual(self.b.llm.chat.call_count, 2)

    def test_parroted_style_example_rejected(self):
        self.b.llm.chat.side_effect = ["Stay close, the road ahead is unkind.", "Keep your shield up."]
        lines = self.b.gen_lines(self.kade, "Cassidy asks about the road.")
        self.assertEqual(lines, ["Keep your shield up."])
        self.assertEqual(self.b.llm.chat.call_count, 2)

    def test_empty_after_filter_retries_plain_speech(self):
        self.b.llm.chat.side_effect = ["*He shakes his head.*", "Not today, Cassidy."]
        lines = self.b.gen_lines(self.kade, "Cassidy hugs you.")
        self.assertEqual(lines, ["Not today, Cassidy."])
        self.assertEqual(self.b.llm.chat.call_count, 2)

    # --- Fix 4 & 5: emotes cooldown 3s, solo-mate fallback, target guest auto-add ---
    def test_emote_default_cooldown_is_3_and_solo_mate_fallback(self):
        self.assertEqual(bridge.DEFAULT_CONFIG["emotes"]["cooldown_seconds"], 3)
        self.b.llm.chat.return_value = "Hey there, Cassidy."
        self.b.on_emote({"t": "emote", "text": "Cassidy waves.", "target": None})
        sent = self.flush()
        self.assertTrue(any(k == "party" and sp == "Kade" for k, sp, _ in sent))

    def test_emote_auto_adds_valid_npc_target_as_guest(self):
        self.b.llm.chat.return_value = "Welcome to Bastok, traveller!"
        self.b.on_emote({
            "t": "emote",
            "text": "Cassidy waves to Cid.",
            "target": "Cid",
            "target_idx": 42,
            "target_guest_ok": True,
        })
        self.assertIn("cid", self.b.guests)
        sent = self.flush()
        self.assertTrue(any(k == "say" and sp == "Cid" for k, sp, _ in sent))

    def test_emote_does_not_auto_add_monster(self):
        self.b.on_emote({
            "t": "emote",
            "text": "Cassidy waves to Wild Rabbit.",
            "target": "Wild Rabbit",
            "target_idx": 99,
            "target_guest_ok": False,
        })
        self.assertNotIn("wild rabbit", self.b.guests)

    def test_guest_add_uses_current_target_when_no_name_given(self):
        self.b.llm.chat.return_value = "Need something?"
        self.b.handle({"t": "cmd", "line": "guest add", "target": "Iron Eater", "target_idx": 77, "target_guest_ok": True})
        self.assertIn("iron eater", self.b.guests)

    # --- Fix 6: real equipped weapon, observed WS lock, no blind guessed WS, /sc sc weapon ---
    def test_forever_sync_reads_equipped_weapon(self):
        root = self.tmp / "forever"
        (root / "server" / "sql").mkdir(parents=True)
        (root / "backups" / "squads" / "auto" / "Cassidy").mkdir(parents=True)
        (root / "server" / "sql" / "item_weapon.sql").write_text(
            "INSERT INTO item_weapon VALUES (21608,'onion_sword_ii',3,0,0,0,0,2,1,240,1,0);\n",
            encoding="utf-8",
        )
        backup = {
            "squad": {
                "squad_mate": {"cols": ["id", "slot", "name", "race", "face", "nation", "mjob", "sjob", "template"],
                               "rows": [[1, 1, "Kade", 8, 13, 0, 1, 2, 0]]},
                "squad_job": {"cols": ["squad_id", "job", "level", "exp"], "rows": [[1, 1, 22, 0]]},
                "squad_equip": {"cols": ["squad_id", "job", "slot", "itemid"], "rows": [[1, 1, 0, 21608]]},
            }
        }
        (root / "backups" / "squads" / "auto" / "Cassidy" / "Cassidy-squad.xisquad").write_text(json.dumps(backup), encoding="utf-8")
        info = forever_sync.read_real(str(root), {})
        self.assertEqual(info["members"][0]["weapon"], "sword")

    def test_sc_no_blind_guessed_ws_on_tp_and_observed_ws_locks_weapon(self):
        # Kade is WAR with no confirmed weapon yet -> tp_ready_fire must NOT say Gale Axe
        self.b.engine.tp["kade"] = 1000
        self.b.engine.tp_announced["kade"] = True
        self.b.engine.tp_ready_fire(self.kade)
        sent = self.flush()
        self.assertTrue(sent, "Should still emit generic tp_ready")
        for _, _, txt in sent:
            self.assertNotIn("Axe", txt)

        # Now Kade uses Fast Blade (Sword WS) -> observed_weapon locks to sword!
        fb = self.b.engine.data.find("Fast Blade")
        self.b.engine.on_ws("Kade", fb, None)
        self.assertEqual(self.b.engine.confirmed_weapon("Kade"), "sword")
        pool_names = [w["name"] for w in self.b.engine.pool("Kade", allow_guess=False)]
        self.assertIn("Fast Blade", pool_names)
        self.assertFalse(any("Axe" in n for n in pool_names))

    def test_cmd_sc_weapon_sets_and_resets(self):
        self.b.cmd_sc("weapon Kade sword")
        self.assertEqual(self.kade.data["callouts"]["weapon"], "sword")
        self.assertTrue(self.kade.data["callouts"]["weapon_manual"])
        self.b.cmd_sc("weapon Kade auto")
        self.assertNotIn("weapon", self.kade.data["callouts"])


class TestV423Fixes(TestV422Fixes):
    def prompt(self):
        msgs = self.b.build_messages(self.kade, 'Cassidy says to the party: "hey there kade"')
        return msgs[0]["content"] + "\n" + msgs[1]["content"]

    def test_prompt_has_no_literal_examples(self):
        pr = self.prompt()
        for ex in self.kade.data["voice_examples"] + [e for v in bridge.STYLE_EXAMPLES.values() for e in v]:
            self.assertNotIn(ex, pr, ex)
        self.assertNotIn("road ahead is unkind", pr)
        self.assertIn("Answer what Cassidy actually said", pr)
        self.assertEqual(self.kade.data["voice_examples"][0], "Eat first. Fight after.")

    def test_partial_example_overlap_rejected(self):
        self.assertEqual(self.b._is_parroted_reply(self.kade, ["Hmph. That one hits harder than it looks."]), "example")
        self.assertEqual(self.b._is_parroted_reply(self.kade, ["I've carried heavier than this."]), "example")
        self.assertEqual(self.b._is_parroted_reply(self.kade, ["Eat first. Fight after."]), "example")
        self.assertEqual(self.b._is_parroted_reply(self.kade, ["Stay close, the road ahead is unkind."]), "example")
        self.assertIsNone(self.b._is_parroted_reply(self.kade, ["Doing fine, Cassidy. Ready when you are."]))
        self.assertIsNone(self.b._is_parroted_reply(self.kade, ["Hey, Cassidy."]))

    def test_partial_parrot_triggers_retry_in_gen_lines(self):
        self.b.llm.chat.side_effect = ["Hmph. That one hits harder than it looks.", "Pretty good today, Cassidy."]
        self.assertEqual(self.b.gen_lines(self.kade, "so how are you doing ?"), ["Pretty good today, Cassidy."])
        self.assertEqual(self.b.llm.chat.call_count, 2)

    def test_action_only_reply_to_direct_speech_retries_for_words(self):
        self.b.llm.chat.side_effect = ["*Kade adjusts the sword at his side.*", "Yeah, it has been a long day."]
        lines = self.b.gen_lines(self.kade, 'Cassidy says to the party: "oh yeah tell me about it"', needs_speech=True)
        self.assertIn("Yeah, it has been a long day.", lines)
        self.assertEqual(self.b.llm.chat.call_count, 2)
        self.assertIn("SPOKEN", self.b.llm.chat.call_args_list[1][0][0][1]["content"])

    def test_action_only_after_parrot_retry_is_retried_or_dropped(self):
        self.b.llm.chat.side_effect = ["Eat first. Fight after.", "*Kade adjusts the sword at his side.*"]
        lines = self.b.gen_lines(self.kade, 'Cassidy says to the party: "oh yeah tell me about it"', needs_speech=True)
        self.assertFalse(lines and all(isinstance(l, narration.Action) for l in lines))

    def test_emote_reaction_may_stay_action_only(self):
        self.b.llm.chat.side_effect = ["*Kade nods.*"]
        lines = self.b.gen_lines(self.kade, "Cassidy waves at you.")
        self.assertTrue(lines and all(isinstance(l, narration.Action) for l in lines))
        self.assertEqual(self.b.llm.chat.call_count, 1)


class FakeRng:
    def __init__(self, roll=0.0):
        self.roll = roll
    def random(self):
        return self.roll
    def uniform(self, a, b):
        return a
    def choice(self, seq):
        return seq[0]


class TestV424Fixes(TestV422Fixes):
    def setUp(self):
        super().setUp()
        b = self.b
        b.cs_active = False
        b.cs_lines, b.cs_progress = [], []
        b.cs_token = 0
        b.cs_last_fire = 0.0
        b.is_squad_speaker = lambda s: self.kade if str(s).lower() == "kade" else None
        b.party_step_aside = lambda: False
        b.native_dup = lambda *_: False
        b.scene_end = 0
        b.enabled = True
        b.cfg["delay_scale"] = 1.0
        b.cfg["cutscene_banter"] = dict(bridge.Bridge.CS_DEFAULTS)
        b.rng = FakeRng(0.0)
        b.said = []
        b.ai_reply = lambda m, sit, *a, **k: b.said.append((m.name, sit)) or ["ok"]

    def due(self):
        out = []
        while self.b.sched:
            out.append(heapq.heappop(self.b.sched))
        return out

    def fire_all(self):
        for item in self.due():
            item[-1]()

    # ---- quote split
    def test_quote_split_exact_case(self):
        out = self.b.clean_reply(self.kade, 'Kade nods, his eyes still scanning the crowd, "Yeah, that\'s why we\'re here.\nAnd with you by my side, I think we can handle whatever comes our way, compass or not.')
        self.assertEqual(out[0], "Kade nods, his eyes still scanning the crowd.")
        self.assertIsInstance(out[0], narration.Action)
        spoken = " ".join(x for x in out[1:])
        self.assertTrue(spoken.startswith("Yeah, that's why we're here."), out)
        self.assertIn("compass or not.", spoken)
        self.assertFalse(any('"' in x for x in out))

    def test_quote_split_asterisked(self):
        out = self.b.clean_reply(self.kade, '*Kade nods, his eyes still scanning the crowd,* "Yeah, that\'s why we\'re here."')
        self.assertEqual(out[0], "Kade nods, his eyes still scanning the crowd.")
        self.assertEqual(out[1], "Yeah, that's why we're here.")

    def test_actions_without_quotes_unchanged(self):
        out = self.b.clean_reply(self.kade, "*Kade nods.* Ready when you are.")
        self.assertEqual(out, ["Kade nods.", "Ready when you are."])

    # ---- cutscene banter
    def test_cutscene_end_schedules_delayed_banter_with_context(self):
        self.b.handle({"t": "cutscene", "state": "start"})
        self.b.handle({"t": "npcsay", "who": "President Karst", "text": "You have done well for Bastok."})
        self.b.handle({"t": "sysline", "text": "Mission accepted: The President\'s Office."}) if False else None
        self.b.cs_note_progress("Mission accepted: A New Journey")
        self.b.handle({"t": "cutscene", "state": "end"})
        pending = self.due()
        self.assertEqual(len(pending), 1)
        delay = pending[0][0] - bridge.now()
        self.assertTrue(5.0 <= delay <= 9.5, delay)
        pending[0][-1]()
        self.assertEqual(len(self.b.said), 1)
        self.assertEqual(self.b.said[0][0], "Kade")
        self.assertIn("President Karst: You have done well for Bastok.", self.b.said[0][1])
        self.assertIn("Mission accepted: A New Journey", self.b.said[0][1])
        self.assertIn("Bastok Markets", self.b.said[0][1])

    def test_second_cutscene_cancels_pending_banter(self):
        self.b.handle({"t": "cutscene", "state": "start"})
        self.b.handle({"t": "cutscene", "state": "end"})
        first = self.due()
        self.assertEqual(len(first), 1)
        self.b.handle({"t": "cutscene", "state": "start"})
        first[0][-1]()
        self.assertEqual(self.b.said, [])
        self.b.handle({"t": "cutscene", "state": "end"})
        self.fire_all()
        self.assertEqual(len(self.b.said), 1)

    def test_mission_progress_uses_higher_chance_and_bypasses_cooldown(self):
        self.b.rng = FakeRng(0.6)          # above ordinary 0.35, below mission 0.85
        self.b.cs_last_fire = bridge.now()  # ordinary cooldown active
        self.b.handle({"t": "cutscene", "state": "start"})
        self.b.handle({"t": "cutscene", "state": "end"})
        self.fire_all()
        self.assertEqual(self.b.said, [])
        self.b.cs_note_progress("Mission completed: The Zeruhn Report")
        self.fire_all()
        self.assertEqual(len(self.b.said), 1)

    def test_ordinary_cutscene_respects_chance_and_cooldown(self):
        self.b.rng = FakeRng(0.6)
        self.b.handle({"t": "cutscene", "state": "start"})
        self.b.handle({"t": "cutscene", "state": "end"})
        self.fire_all()
        self.assertEqual(self.b.said, [])
        self.b.rng = FakeRng(0.1)
        self.b.cs_last_fire = bridge.now()
        self.b.handle({"t": "cutscene", "state": "start"})
        self.b.handle({"t": "cutscene", "state": "end"})
        self.fire_all()
        self.assertEqual(self.b.said, [])

    def test_no_banter_without_summoned_mate_or_in_combat(self):
        self.b.summoned_mates = lambda: []
        self.b.handle({"t": "cutscene", "state": "start"})
        self.b.handle({"t": "cutscene", "state": "end"})
        self.fire_all()
        self.assertEqual(self.b.said, [])
        self.b.summoned_mates = lambda: [self.kade]
        self.b.in_fight = True
        self.b.cs_note_progress("Quest completed: Test")
        self.fire_all()
        self.assertEqual(self.b.said, [])

    def test_squad_quiet_during_cutscene(self):
        self.b.handle({"t": "cutscene", "state": "start"})
        for kind in ("party", "say", "emote", "act_other", "ls14", "narr"):
            self.b.raw_emit(kind, "7" if kind == "act_other" else "Kade", "Hello there.")
        self.assertEqual(self.flush(), [])
        self.b.raw_emit("sys", "", "Squad Chatter status")
        self.assertTrue(any(k == "sys" for k, _, _ in self.flush()))
        self.b.handle({"t": "npcsay", "who": "Karst", "text": "Welcome."})
        self.assertEqual(self.b.cs_lines, ["Karst: Welcome."])
        self.b.handle({"t": "cutscene", "state": "end"})
        self.b.raw_emit("party", "Kade", "Back outside.")
        self.assertTrue(any(k == "party" for k, _, _ in self.flush()))


class TestV425Fixes(TestV424Fixes):
    def setUp(self):
        super().setUp()
        self.b.cfg["delay_scale"] = 1.0
        self.b.cfg["max_reply_chars"] = 100
        self.b.cfg["max_reply_lines"] = 2

    def test_default_temperature_is_065(self):
        self.assertEqual(bridge.DEFAULT_CONFIG["ollama"]["temperature"], 0.65)
        shipped = json.loads((ADDON / "config.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(shipped["ollama"]["temperature"], 0.65)

    def test_single_sentence_with_commas_stays_on_one_line(self):
        a = "I'm good, been thinking about our next lift in the Zeruhn Mines, got a few reps under my belt already."
        b = "You're not the only one who's spent the day in the mines, I've been checking everyone's gear for the next pull."
        self.assertEqual(self.b.clean_reply(self.kade, a), [a])
        self.assertEqual(self.b.clean_reply(self.kade, b), [b])
        self.assertEqual(self.b.clean_reply(self.kade, "*Kade grins.* " + a)[-1], a)

    def test_overlong_sentence_still_splits_and_sentences_split_at_boundaries(self):
        long = ("We should head down into the Zeruhn Mines before the lamps burn out, check the lift chains, "
                "see if the goblins have come back to the lower tunnels, and then meet the others at the gate.")
        self.assertGreater(len(long), 120)
        out = bridge.finalize_reply(long, 100, 4, False, bridge.sentence_limit(100, self.b.cfg))
        self.assertGreater(len(out), 1)
        self.assertTrue(all(len(x) <= 120 for x in out), out)
        self.assertEqual(" ".join(out), long)
        two = ("The mines were quiet today, and the lift ran smooth. I checked the chains and the lamps, "
               "and everything held up fine for the next pull.")
        out2 = bridge.finalize_reply(two, 100, 3, False, bridge.sentence_limit(100, self.b.cfg))
        self.assertEqual(out2, ["The mines were quiet today, and the lift ran smooth.",
                                "I checked the chains and the lamps, and everything held up fine for the next pull."])

    def _gaps(self, lines):
        self.b.gen_lines = lambda *a, **k: list(lines)
        self.b.ai_reply = lambda *a, **k: bridge.Bridge.ai_reply(self.b, *a, **k)
        self.b.speech_end = 0
        self.b.sched = []
        t0 = bridge.now()
        self.b.ai_reply(self.kade, "hi", 1.0, True)
        times = sorted(item[0] for item in self.b.sched)
        return [round(t - t0, 2) for t in times]

    def test_action_follows_paired_speech_quickly(self):
        act = narration.Action("Kade watches Cassidy's approach, nodding slightly as they approach, his gaze never leaving theirs.", "act_other")
        gaps = self._gaps(["Don't need to, actually.", act])
        self.assertEqual(len(gaps), 2)
        self.assertLessEqual(gaps[1] - gaps[0], 1.5, gaps)
        self.assertGreaterEqual(gaps[1] - gaps[0], 0.4, gaps)
        gaps2 = self._gaps([act, "Don't need to, actually."])
        self.assertLessEqual(gaps2[1] - gaps2[0], 1.5, gaps2)

    def test_two_spoken_lines_keep_normal_pacing(self):
        gaps = self._gaps(["First spoken line here, and it keeps going for a while longer.", "Second spoken line here, also running on for a good while."])
        self.assertGreater(gaps[1] - gaps[0], 1.5, gaps)

    def test_repeated_opening_phrase_is_retried(self):
        self.b.mem.entries.append(SimpleNamespace(who="Kade", text="Don't need to look for you, just you, Cassidy.",
                                                  weight=0.8, player_flag=True, kind="squad"))
        self.b.llm.chat.side_effect = ["Don't need to, actually.", "Glad you made it, Cassidy."]
        lines = self.b.gen_lines(self.kade, "Cassidy says: hey there kade", needs_speech=True)
        self.assertEqual(lines, ["Glad you made it, Cassidy."])
        self.b.mem.entries.append(SimpleNamespace(who="Kade", text="Glad you made it, Cassidy.",
                                                  weight=0.8, player_flag=True, kind="squad"))
        self.b.llm.chat.side_effect = ["The mines are quiet tonight."]
        self.assertEqual(self.b.gen_lines(self.kade, "x"), ["The mines are quiet tonight."])


class TestV426Fixes(TestV425Fixes):
    def setUp(self):
        super().setUp()
        import talekeeper
        self.tk = talekeeper
        b = self.b
        b.story_log = talekeeper.StoryLog(str(ADDON / "data" / "story_names.json"), str(self.tmp / "story" / "progress.json"))
        b.player_race = None
        b.cfg["player_pronouns"] = ""
        b.zone_id = 235
        b.zone_name = "Bastok Markets"
        b.packs = None
        b.sys_lines = []
        b.say_sys = lambda t: b.sys_lines.append(t)
        b.mem.summary_context = b.summary_context
        (self.tmp / "story").mkdir(exist_ok=True)

    # ---- live mission / quest tracking
    def test_objective_line_from_progress_and_prompt_injection(self):
        sl = self.b.story_log
        sl.nation = "bastok"
        sl.cur_m = {"bastok": 10}
        sl.cur_q = {"bastok": {84}}
        line = self.b.objective_line()
        self.assertTrue(line.startswith("Active mission / objective: "), line)
        self.assertIn("The Four Musketeers", line)
        qn = sl.qname("bastok", 84)
        if qn:
            self.assertIn(qn, line)
        self.b.build_messages = bridge.Bridge.build_messages.__get__(self.b)
        msgs = self.b.build_messages(self.kade, "hello")
        joined = msgs[0]["content"] + "\n" + msgs[1]["content"]
        self.assertIn("Active mission / objective:", joined)
        self.assertIn("The Four Musketeers", joined)

    def test_chat_progress_supplement_and_progress_json_compat(self):
        self.b.handle({"t": "sysline", "text": "Mission accepted: The President\'s Office."}) if False else None
        self.b.handle({"t": "sysline", "text": "You obtain the key item: Boarding Permit."})
        self.assertTrue(self.b.boarding_permit())
        saved = json.loads((self.tmp / "story" / "progress.json").read_text(encoding="utf-8"))
        self.assertTrue(saved["boarding_permit"])
        self.assertIn("nation", saved)
        self.assertIn("cur_m", saved)
        # reloading keeps the extra facts and the old schema
        again = self.tk.StoryLog(str(ADDON / "data" / "story_names.json"), str(self.tmp / "story" / "progress.json"))
        self.assertTrue(again.extra.get("boarding_permit"))
        self.b.handle({"t": "progress", "boarding_permit": False})
        self.assertFalse(self.b.boarding_permit())

    # ---- Altonis gating
    WORLD = ("## Kingdom of Altonis\n- Port Altonis: a harbor town west of Selbina on the coast.\n"
             "- The ship Celcius sails from Port Altonis. Pirates sometimes raid the crossings.\n- Moogli keeps a little shop in Selbina.\n")

    def test_altonis_hidden_before_boarding_pass_outside_harbors(self):
        self.b.zone_id, self.b.zone_name = 235, "Bastok Markets"
        out = self.b.filter_altonis_world(self.WORLD)
        self.assertNotIn("Port Altonis", out)
        self.assertNotIn("Celcius", out)
        self.assertIn("Moogli", out)
        g = self.b.altonis_guidance()
        self.assertIn("do not suggest", g)
        self.assertIn("Do not bring up the ship Celcius", g)

    def test_altonis_celcius_casual_in_selbina_without_pass(self):
        self.b.zone_id, self.b.zone_name = 248, "Selbina"
        out = self.b.filter_altonis_world(self.WORLD)
        self.assertNotIn("Port Altonis", out)
        self.assertIn("Celcius", out)
        g = self.b.altonis_guidance()
        self.assertIn("do not suggest", g)
        self.assertNotIn("Do not bring up the ship Celcius", g)

    def test_altonis_enabled_with_pass_or_when_there(self):
        self.b.note_boarding_permit(True)
        self.b.zone_id, self.b.zone_name = 235, "Bastok Markets"
        out = self.b.filter_altonis_world(self.WORLD)
        self.assertIn("Port Altonis", out)
        self.assertNotIn("Celcius", out)          # Celcius only near the harbors
        self.assertNotIn("do not suggest", self.b.altonis_guidance())
        self.b.note_boarding_permit(False)
        self.b.zone_id, self.b.zone_name = 214, "Port Altonis"
        self.assertIn("Port Altonis", self.b.filter_altonis_world(self.WORLD))
        self.assertIn("Celcius", self.b.filter_altonis_world(self.WORLD))

    def test_default_recap_template_is_neutral(self):
        txt = (ADDON / "story" / "recap.md").read_text(encoding="utf-8").lower()
        self.assertNotIn("altonis", txt)
        self.assertNotIn("celcius", txt)

    # ---- pronouns
    def test_pronouns_auto_from_race(self):
        expect = {1: "he/him", 2: "she/her", 3: "he/him", 4: "she/her", 5: "he/him", 6: "she/her", 7: "she/her", 8: "he/him"}
        for race, p in expect.items():
            self.b.player_race = race
            self.assertEqual(self.b.player_pronouns(), p, race)

    def test_pronouns_explicit_override_and_command(self):
        self.b.player_race = 2
        self.b.cfg["player_pronouns"] = "he/him"
        self.assertEqual(self.b.player_pronouns(), "he/him")
        self.b.on_command("pronouns they", {})
        self.assertEqual(self.b.player_pronouns(), "they/them")
        self.b.on_command("pronouns auto", {})
        self.assertEqual(self.b.player_pronouns(), "she/her")
        saved = json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved.get("player_pronouns"), "")

    def test_pronoun_line_in_dialogue_and_summarizer_prompts(self):
        self.b.player = "Cassidy"
        self.b.cfg["player_pronouns"] = "he/him"
        line = self.b.pronoun_line()
        self.assertIn("Player: Cassidy (he/him", line)
        self.assertIn("never she/her", line)
        msgs = self.b.build_messages(self.kade, "hello")
        self.assertIn("Player: Cassidy (he/him", msgs[0]["content"] + msgs[1]["content"])
        seen = {}
        def fake_chat(messages, **k):
            seen["p"] = messages[1]["content"]
            return "Cassidy and Kade headed to Beadeaux."
        self.b.llm.chat = fake_chat
        self.b.llm.available_hint = lambda: True
        self.b.mem.cfg_get = lambda: dict(self.b.cfg, mode="mixed")
        high = [("t", 0.8, True, "Cassidy: let\'s go"), ("t", 0.8, True, "Kade: ready")]
        mem = bridge.Memory(lambda: dict(self.b.cfg, mode="mixed"), {}, self.b.llm)
        mem.summary_context = self.b.summary_context
        mem.llm_summary(high, [])
        self.assertIn("Player: Cassidy (he/him", seen["p"])
        self.assertIn("Do not describe moods, demeanor or personality", seen["p"])
        self.assertIn("concrete events", seen["p"])

    # ---- narration polish
    def _parts(self, text, speaker="Rinonana"):
        m = SimpleNamespace(name=speaker, data={"pronouns": "she/her"})
        return self.b.clean_reply(m, text)

    def test_unasterisked_first_person_look_becomes_action(self):
        out = self._parts("I shoot him a look, as if to stop with the grinning, Kade.")
        self.assertEqual(len(out), 1, out)
        self.assertIsInstance(out[0], narration.Action)
        self.assertTrue(out[0].startswith("Rinonana shoots him a look"), out)

    def test_stray_mid_sentence_quote_removed(self):
        out = self._parts('Seriously, though, we can\'t forget our mission. "We need to get moving, then.')
        self.assertFalse(any('"' in x for x in out), out)
        self.assertIn("We need to get moving, then.", " ".join(out))
        out2 = self._parts('He said "go" and left.')
        self.assertIn('"go"', " ".join(out2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
