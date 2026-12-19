"""v4.2.1 regression tests: narration toggle, structured sheets, num_ctx, hooks in choose_topic,
group-chain self-answer prevention, clean_reply self-Q&A, FFXI colour stripping, and recap cleanup."""
import json
import os
import random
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

import forever_sync as fsync_mod
import narration
import squadchatter_bridge as bridge
import talekeeper as tk_mod


class TestV421Fixes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        (self.tmp / "bridge").mkdir()
        (self.tmp / "story").mkdir()
        (self.tmp / "squad").mkdir()
        (self.tmp / "config.json").write_text(json.dumps({
            "narration": {"enabled": True, "max_per_reply": 1, "you_mode": 7, "other_mode": 121},
            "mode": "mixed",
            "ollama": {"url": "http://localhost:11434", "model": "llama3.2:3b", "keep_alive": "30m",
                       "num_predict": 120, "num_ctx": 8192, "temperature": 0.8, "timeout_seconds": 60},
        }, indent=2), encoding="utf-8")
        for key, val in [("HOME", str(self.tmp)), ("log", Mock()), ("PACKS", None)]:
            p = patch.object(bridge, key, val)
            p.start()
            self.addCleanup(p.stop)

        b = self.b = bridge.Bridge.__new__(bridge.Bridge)
        b.cfg = json.loads(json.dumps(bridge.DEFAULT_CONFIG))
        b.cfg["delay_scale"] = 0
        b.cfg["reply_delay_seconds"] = 0
        b.cfg["group_chain"]["gap_min_seconds"] = 0
        b.cfg["group_chain"]["gap_max_seconds"] = 0
        b._tl = threading.local()
        b.rng = random.Random(7)
        b.player = "Cassidy"
        b.player_info = "Hume WAR"
        b.zone_name = "Selbina"
        b.weather_id = None
        b.vtime = None
        b.in_fight = False
        b.conv_partner = None
        b.members = []
        b.guests = {}
        b.director = None
        b.mem = Mock()
        b.mem.recap_text.return_value = ""
        b.mem.notes_text.return_value = ""
        b.mem.context.return_value = ([], [])
        b.world_text = lambda: "Vana'diel."
        b.who_label = lambda s: s
        b.presence_block = lambda m: "PRESENT: Cassidy, Kade."
        b.absent_vocative_patterns = lambda: []
        b.active_members = lambda: list(b.members)
        b.presence_required = lambda: False
        b.party_step_aside = lambda: False
        b.native_answered_since = lambda t: False
        b.w = lambda k: 0.8
        b.sys_msgs = []
        b.say_sys = lambda msg: b.sys_msgs.append(msg)
        b.spoken = []
        b.speak = lambda name, text, gap=None, is_member=True: b.spoken.append((name, text))

    def _make_member(self, name, data=None, talk=50, interests=None):
        d = dict(data or {})
        d.setdefault("name", name)
        d.setdefault("race", "Galka")
        d.setdefault("job", "WAR/MNK")
        d.setdefault("role", "tank")
        m = SimpleNamespace(
            name=name,
            aliases=[name.lower()],
            talk=talk,
            enabled=True,
            data=d,
            interests=list(interests or []),
            describe_interests=lambda: "Interests: fighting.",
            interest_factor=lambda txt, cfg: 1.0,
        )
        return m

    # ---- 1. Narration toggle & era_rules
    def test_era_rules_respects_narration_enabled(self):
        m = self._make_member("Kade")
        guest = SimpleNamespace(name="Moogli", is_guest=True, data={})

        self.b.cfg["narration"]["enabled"] = True
        self.assertIn("*asterisks*", self.b.era_rules(m))
        self.assertIn("*asterisks*", self.b.era_rules(guest))

        self.b.cfg["narration"]["enabled"] = False
        r_m = self.b.era_rules(m)
        r_g = self.b.era_rules(guest)
        self.assertIn("Spoken dialogue only", r_m)
        self.assertNotIn("*asterisks*", r_m)
        self.assertIn("Spoken dialogue only", r_g)
        self.assertNotIn("*asterisks*", r_g)

    def test_cmd_narration_toggle_persists(self):
        self.b.cmd_narration("off")
        self.assertFalse(self.b.cfg["narration"]["enabled"])
        saved = json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))
        self.assertFalse(saved["narration"]["enabled"])
        self.assertEqual(saved["narration"]["you_mode"], 7)
        self.assertIn("OFF", self.b.sys_msgs[-1])

        self.b.cmd_narration("on")
        self.assertTrue(self.b.cfg["narration"]["enabled"])
        saved = json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))
        self.assertTrue(saved["narration"]["enabled"])
        self.assertIn("ON", self.b.sys_msgs[-1])

        self.b.cmd_narration("")
        self.assertIn("Action narration: ON", self.b.sys_msgs[-1])

    # ---- 2. Structured mate sheets, {player} replacement, and num_ctx
    def test_forever_sync_structured_sheet_and_build_messages(self):
        fs = fsync_mod.ForeverSync(self.b, dict(fsync_mod.DEFAULTS), lambda: "", Mock())
        raw = {
            "name": "Kade",
            "race": "Galka",
            "main_job": "WAR",
            "sub_job": "MNK",
            "main_level": 25,
            "sub_level": 12,
            "role": "tank",
            "_personality": {
                "personality": "Steady frontline protector.",
                "quirk": "Counts his steps before every pull.",
                "goal": "Become a Paladin worthy of {player}.",
                "fear": "Losing {player} in an ambush.",
                "backstory": "Born in Bastok mines, trained with heavy axes.",
                "hooks": ["Sworn to guard {player}", "Searching for a lost shield"],
                "relationships": {"Scarlet": "Respects her grit.", "Leader": "Loyal to {player}."},
                "voice": "Low and brief.",
                "chat_examples": ["Stay behind me, {player}."],
            },
        }
        sheet = fs.build_sheet_real(raw, {})
        self.assertEqual(sheet["personality"], "Steady frontline protector.")
        self.assertEqual(sheet["quirk"], "Counts his steps before every pull.")
        self.assertEqual(sheet["goal"], "Become a Paladin worthy of {player}.")
        self.assertEqual(sheet["fear"], "Losing {player} in an ambush.")
        self.assertEqual(sheet["backstory"], "Born in Bastok mines, trained with heavy axes.")
        self.assertEqual(sheet["story_hooks"], ["Sworn to guard {player}", "Searching for a lost shield"])
        self.assertTrue(any("Scarlet" in r for r in sheet["relationships"]))

        m = self._make_member("Kade", data=sheet)
        msgs = self.b.build_messages(m, "Hello.")
        sys_prompt = msgs[0]["content"]
        for label in ("PERSONALITY:", "QUIRK:", "GOAL:", "FEAR:", "BACKSTORY:", "HOOKS:", "RELATIONSHIPS:"):
            self.assertIn(label, sys_prompt)
        self.assertNotIn("{player}", sys_prompt)
        self.assertIn("worthy of Cassidy", sys_prompt)
        self.assertIn("Loyal to Cassidy", sys_prompt)
        # v4.2.3: literal voice examples are kept on the sheet but no longer put in the prompt.
        self.assertEqual(sheet.get("voice_examples"), ["Stay behind me, {player}."])
        self.assertNotIn("Stay behind me, Cassidy.", sys_prompt)

    def test_legacy_unstructured_sheet_parsed_into_labels(self):
        legacy = {
            "personality": "Gruff veteran. Quirk: Taps his axe. Goal: Protect {player}. Backstory: Fought at Gustaberg. Relationships: Trusts {player}.",
            "speech_style": "Brief.",
        }
        m = self._make_member("Kade", data=legacy)
        sys_prompt = self.b.build_messages(m, "Hi.")[0]["content"]
        self.assertIn("PERSONALITY: Gruff veteran.", sys_prompt)
        self.assertIn("QUIRK: Taps his axe.", sys_prompt)
        self.assertIn("GOAL: Protect Cassidy.", sys_prompt)
        self.assertIn("BACKSTORY: Fought at Gustaberg.", sys_prompt)
        self.assertIn("RELATIONSHIPS: Trusts Cassidy.", sys_prompt)
        self.assertNotIn("{player}", sys_prompt)

    def test_llm_chat_passes_num_ctx_default_8192(self):
        captured = {}
        llm = bridge.LLM(lambda: self.b.cfg, lambda s: None)
        def fake_post(path, payload, timeout):
            captured["payload"] = payload
            return {"message": {"content": "Ready."}, "done_reason": "stop"}
        llm._post = fake_post
        out = llm.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(out, "Ready.")
        self.assertEqual(captured["payload"]["options"]["num_ctx"], 8192)

        # Also works when config omits num_ctx (falls back to 8192)
        self.b.cfg["ollama"].pop("num_ctx", None)
        llm.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(captured["payload"]["options"]["num_ctx"], 8192)

    # ---- 3. choose_topic samples mate hooks and relationships
    def test_choose_topic_samples_hooks_and_relationships(self):
        zf = tk_mod.ZoneFlavor(str(ADDON / "data" / "zone_flavor.json"))
        ps = tk_mod.PlayerStory(str(self.tmp / "story"))
        director = tk_mod.Director(str(self.tmp / "bridge"), lambda: self.b.cfg, zf, None, ps)
        m = self._make_member("Kade", data={
            "story_hooks": ["Looking for his father's old shield in Bastok"],
            "relationships": ["Sworn to guard {player} on every road"],
            "backstory": "Once carried ore from the Zeruhn Mines for ten winters.",
        }, interests=[])  # synced Forever mates have empty interests!

        src, hint = director.choose_topic(random.Random(3), m, "Selbina", force="interest", player="Cassidy")
        self.assertEqual(src, "interest")
        self.assertTrue(any(k in hint for k in ("shield", "Cassidy", "Zeruhn")), hint)
        self.assertNotIn("{player}", hint)

    # ---- 4. run_group_chain: no same mate twice in a row & skip extra on player question
    def test_group_chain_never_same_mate_twice_when_middle_fails(self):
        kade = self._make_member("Kade")
        rino = self._make_member("Rinonana")
        self.b.members = [kade, rino]
        self.b.cfg["group_chain"]["extra_chance"] = 100

        def fake_gen(m, sit, **kw):
            if m.name == "Rinonana":
                return []  # middle mate fails / returns empty
            return ["Ready when you are."]

        self.b.gen_lines = fake_gen
        with patch.object(tk_mod, "plan_chain", return_value=([kade, rino], True)):
            self.b.run_group_chain("you two ready?")
        self.assertEqual([n for n, _ in self.b.spoken], ["Kade"])

    def test_group_chain_skips_extra_when_last_line_asks_player(self):
        kade = self._make_member("Kade")
        rino = self._make_member("Rinonana")
        self.b.members = [kade, rino]
        self.b.cfg["group_chain"]["extra_chance"] = 100

        def fake_gen(m, sit, **kw):
            if m.name == "Kade":
                return ["I am ready."]
            return ["What do you think, Cassidy?"]

        self.b.gen_lines = fake_gen
        with patch.object(tk_mod, "plan_chain", return_value=([kade, rino], True)):
            self.b.run_group_chain("everyone ready?")
        # Extra exchange back to Kade should be skipped because Rinonana asked Cassidy a question.
        self.assertEqual([n for n, _ in self.b.spoken], ["Kade", "Rinonana"])

    def test_group_chain_allows_extra_when_asking_another_mate(self):
        kade = self._make_member("Kade")
        rino = self._make_member("Rinonana")
        self.b.members = [kade, rino]
        self.b.cfg["group_chain"]["extra_chance"] = 100

        def fake_gen(m, sit, **kw):
            if m.name == "Kade" and "Earlier:" not in sit:
                return ["I am ready."]
            if m.name == "Rinonana":
                return ["Are you sure your axe is sharp, Kade?"]
            return ["Sharp enough."]

        self.b.gen_lines = fake_gen
        with patch.object(tk_mod, "plan_chain", return_value=([kade, rino], True)):
            self.b.run_group_chain("everyone ready?")
        self.assertEqual([n for n, _ in self.b.spoken], ["Kade", "Rinonana", "Kade"])

    # ---- 5. clean_reply catches self-Q&A and multi-speaker bleed
    def test_clean_reply_trims_self_qa_and_second_speaker(self):
        kade = self._make_member("Kade")
        self.b.cfg["narration"]["enabled"] = False

        self.assertEqual(
            self.b.clean_reply(kade, "Should we camp here? Yes, let's build a fire."),
            ["Should we camp here?"],
        )
        self.assertEqual(
            self.b.clean_reply(kade, "Ready to move?\nRinonana: Let's go!"),
            ["Ready to move?"],
        )
        # Normal 2-sentence replies must stay intact
        self.assertEqual(
            self.b.clean_reply(kade, "I think so. Ready?"),
            ["I think so. Ready?"],
        )
        self.assertEqual(
            self.b.clean_reply(kade, "Are you hurt? Stay behind me."),
            ["Are you hurt? Stay behind me."],
        )

    # ---- 6. FFXI colour code stripping in on_chat
    def test_strip_ffxi_codes_in_on_chat(self):
        kade = self._make_member("Kade")
        self.b.members = [kade]
        self.b.ignored_native = lambda ev: False
        self.b.native_say_line = lambda ev: False
        self.b.find_member = lambda who, enabled_only=True: kade if who.lower() == "kade" else None
        self.b.ls = None

        self.b.on_chat({"self": False, "who": "\x7f\xfcKade\x7f\xfb", "text": "\x1f\x01Stay close.\x1f\x02"})
        self.b.mem.add.assert_called_once()
        args = self.b.mem.add.call_args[0]
        self.assertEqual(args[0], "Kade")
        self.assertEqual(args[1], "Stay close.")
        self.assertEqual(args[4], "squad_server")

    # ---- 7. clean_recap boilerplate stripping
    def test_clean_recap(self):
        raw = "Here's a short recap:\nOption 1: The party crossed Valkurm Dunes and reached Selbina.\nOption 2: Alternate version."
        self.assertEqual(bridge.clean_recap(raw), "The party crossed Valkurm Dunes and reached Selbina.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
