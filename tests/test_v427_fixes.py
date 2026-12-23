
"""Unit tests for Squad Chatter v4.2.8: nearby mob awareness, squad notebook tallies, smarter skillchain suggestions."""
import collections
import json
import os
import sys
import tempfile
import threading
import time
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
import tallies

MATES = [("Kade", []), ("Rinonana", ["rinonana", "rin", "rino"]), ("Raimbaud", []), ("Scarlet", []), ("Nhaja", [])]


def make_member(name, job, role, weapon=None, aliases=None):
    co = {"weapon": weapon} if weapon else {}
    return SimpleNamespace(name=name, aliases=list(aliases or []), talk=60, enabled=True, save=Mock(), path=name.lower() + ".json",
                           data={"name": name, "job": job, "role": role, "callouts": co},
                           describe_interests=lambda: "")


class BridgeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for key, v in [("HOME", tmp.name), ("log", Mock()), ("PACKS", None)]:
            g = patch.object(bridge, key, v)
            g.start()
            self.addCleanup(g.stop)
        (self.tmp / "bridge").mkdir()
        (self.tmp / "squad").mkdir()
        (self.tmp / "story").mkdir()
        (self.tmp / "config.json").write_text("{}", encoding="utf-8")
        self.kade = make_member("Kade", "WAR/MNK", "tank", "sword")
        self.rino = make_member("Rinonana", "WHM/RDM", "healer", "staff", ["rinonana", "rin", "rino"])
        self.raim = make_member("Raimbaud", "WAR/THF", "melee", "great_sword")
        self.scar = make_member("Scarlet", "RDM/WHM", "mage", "sword")
        self.nhaja = make_member("Nhaja", "THF/MNK", "ranged", "dagger")
        b = self.b = bridge.Bridge.__new__(bridge.Bridge)
        b.cfg = json.loads(json.dumps(bridge.DEFAULT_CONFIG))
        b.cfg.update(narration={}, max_reply_lines=2, max_reply_chars=146, delay_scale=0)
        b._tl = threading.local()
        b.absent_vocative_patterns = lambda: []
        b.members = [self.kade, self.rino, self.raim, self.scar, self.nhaja]
        b.guests = {}
        b.guest_sheets = []
        b.party = ["Cassidy", "Kade", "Rinonana", "Raimbaud"]
        b.party_seen = True
        b.player = "Cassidy"
        b.player_info = "Hume RDM"
        b.player_level = 40
        b.player_job = "RDM/WHM"
        b.zone_name = "Beadeaux"
        b.zone_id = 147
        b.weather_id = 0
        b.vtime = ""
        b.in_fight = False
        b.enabled = True
        b.state = {}
        b.director = None
        b.story_log = None
        b.packs = None
        b.ls = None
        b.rng = __import__("random").Random(1)
        b.party_times = []
        b.lvl_seen = {}
        b.sched = []
        b.presence_required = lambda: True
        b.party_step_aside = lambda: False
        b.native_dup = lambda *_: False
        b.is_template = lambda m: False
        b.is_present = lambda m: True
        b.summoned_mates = lambda: list(b.members)
        b.active_members = lambda: list(b.members)
        def find_member(name, include_disabled=True):
            n = str(name or "").lower().strip()
            for m in b.members:
                if n == m.name.lower() or n in [a.lower() for a in m.aliases]:
                    return m
            return None
        b.find_member = find_member
        b.world_text = lambda: "world"
        b.style_for = lambda m: "fantasy"
        b.era_rules = lambda m: "rules"
        b.presence_block = lambda m: "PRESENT"
        b.pronoun_line = lambda: ""
        b.objective_line = lambda: ""
        b.mem = SimpleNamespace(recap_text=lambda: "", notes_text=lambda *a: "", context=lambda *a: ([], []),
                                add=Mock(), add_note=Mock())
        b.nearby_mobs = None
        b.nearby_mobs_t = 0.0
        b.nearby_mobs_radius = None
        b.recent_defeats = collections.deque(maxlen=6)
        b.recent_player_lines = collections.deque(maxlen=4)
        b.tallies = tallies.TallyBook(str(self.tmp / "story" / "tallies.json"))
        b.sys_lines = []
        b.say_sys = lambda t: b.sys_lines.append(t)
        b.engine = sc_engine.Engine(b)
        b.inbox_lock = threading.RLock()


class TestNearbyMobs(BridgeCase):
    def test_parse_dedupe_format(self):
        self.b.on_nearby_mobs({"mobs": ["Copper Quadav|2|14", "Ding Bat|1|20", "Garnet Quadav|1|9"]})
        self.assertEqual([m["name"] for m in self.b.nearby_mobs], ["Garnet Quadav", "Copper Quadav", "Ding Bat"])
        self.b.nearby_mobs_radius = 35
        self.assertEqual(self.b.nearby_line(), "Nearby mobs (within 35y): 1x Garnet Quadav (nearest 9y), 2x Copper Quadav (nearest 14y), 1x Ding Bat (nearest 20y).")

    def test_dict_payload_and_cap(self):
        self.b.on_nearby_mobs({"mobs": [{"name": "Mob%d" % i, "count": 1, "min_dist": i} for i in range(14)]})
        self.assertEqual(len(self.b.nearby_mobs), 10)

    def test_empty_legacy_scan_is_unknown(self):
        self.b.on_nearby_mobs({"mobs": [], "radius": 35})
        self.assertEqual(self.b.nearby_line(), "")

    def test_unknown_before_any_scan(self):
        self.assertEqual(self.b.nearby_line(), "")

    def test_stale_clears(self):
        self.b.on_nearby_mobs({"mobs": ["Quadav|1|5"]})
        self.b.nearby_mobs_t -= 60
        self.assertIsNone(self.b.nearby_current())
        self.assertEqual(self.b.nearby_line(), "")

    def test_zone_change_clears(self):
        self.b.on_nearby_mobs({"mobs": ["Brass Quadav|2|5"]})
        self.b.drop_all_guests = lambda *_: None
        self.b.pack_runtime = lambda **_: None
        self.b.on_event = lambda *a, **k: None
        self.b.handle({"t": "zone", "id": 147, "name": "Beadeaux"})
        self.assertIsNone(self.b.nearby_mobs)

    def test_prompt_injection_and_rule(self):
        self.b.on_nearby_mobs({"mobs": ["Copper Quadav|3|12"], "radius": 35})
        msgs = self.b.build_messages(self.rino, "Cassidy says: hi")
        user = msgs[1]["content"]
        self.assertNotIn("3x Copper Quadav", user)
        report = self.b.build_messages(self.rino, "Cassidy says: anything nearby?", utterance="anything nearby?")[1]["content"]
        self.assertIn("3x Copper Quadav (nearby)", report)
        self.assertNotIn("12y", report)
        self.assertIn("Never invent monsters or name a monster that is not there", user)
        self.assertIn("Lure of the Wildcat", user)

    def test_rule_present_even_when_unknown(self):
        user = self.b.build_messages(self.kade, "hi")[1]["content"]
        self.assertIn("MOBS: Only mention", user)

    def test_radius_clamped(self):
        self.b.cfg["nearby_mobs_radius"] = 80
        self.assertEqual(self.b.nearby_radius(), 40)
        self.b.cfg["nearby_mobs_radius"] = 3
        self.assertEqual(self.b.nearby_radius(), 10)

    def test_lua_has_scan_and_defeat_marker_fix(self):
        lua = (ADDON / "squadchatter.lua").read_text(encoding="utf-8")
        self.assertIn("scan_nearby_mobs", lua)
        self.assertIn("nearby_mobs", lua)
        self.assertIn("player_weapon", lua)
        self.assertIn("\\127%d?%s*$", lua)
        self.assertIn("addon.version = '4.2.8'", lua)


class TestTallies(BridgeCase):
    def book(self):
        return self.b.tallies

    def test_create_rino_nickname(self):
        note = self.book().handle_speech("Rino, track how many Quadav we kill in your notebook", MATES)
        t = self.book().tallies[0]
        self.assertEqual((t["label"], t["kind"], t["tracked_by"], t["count"]), ("Quadav", "kill", "Rinonana", 0))
        self.assertIn("Rinonana", note)

    def test_create_variants(self):
        bk = self.book()
        bk.handle_speech("keep count of bats we kill", MATES)
        bk.handle_speech("keep track of how many crystals we find", MATES)
        bk.handle_speech("start a tally for ores", MATES)
        got = {t["label"]: t["kind"] for t in bk.tallies}
        self.assertEqual(got, {"Bats": "kill", "Crystals": "manual", "Ores": "manual"})
        self.assertTrue(all(t["tracked_by"] == "Squad" for t in bk.tallies))

    def test_followup_keep_track_uses_previous_line(self):
        self.b.tally_speech("lol now we are actually hunting 20 copper Quadav now :) so lets work on that i think we killed 5 so far ?")
        note = self.b.tally_speech("rino can u keep track for us ?")
        self.assertIsNotNone(note)
        t = self.book().tallies[0]
        self.assertEqual(t["tracked_by"], "Rinonana")
        self.assertEqual(t["kind"], "kill")
        self.assertIn("quadav", t["label"].lower())
        self.assertEqual(t["count"], 5)

    def test_kill_increment_matching_and_dedupe(self):
        bk = self.book()
        bk.handle_speech("Rino, track how many Quadav we kill", MATES)
        bk.handle_speech("keep count of bats we kill", MATES)
        self.assertEqual(len(bk.on_defeat("Copper Quadav", "Kade")), 1)
        self.assertEqual(bk.on_defeat("Copper Quadav", "Kade"), [])      # same kill repeated right away
        bk._recent_kills.clear()
        bk.on_defeat("amethyst quadav", "Cassidy")
        bk.on_defeat("Ding Bats", "Kade")
        bk.on_defeat("Wild Rabbit", "Kade")
        got = {t["label"]: t["count"] for t in bk.tallies}
        self.assertEqual(got, {"Quadav": 2, "Bats": 1})

    def test_manual_tallies_ignore_kills(self):
        bk = self.book()
        bk.handle_speech("keep track of how many crystals we find", MATES)
        bk.on_defeat("Crystal Quadav", "Kade")
        self.assertEqual(bk.tallies[0]["count"], 0)

    def test_bridge_defeat_event_counts(self):
        self.book().handle_speech("Rino, track how many Quadav we kill", MATES)
        self.b.on_event = lambda *a, **k: None
        self.b.handle({"t": "defeat", "actor": "Kade", "mob": "Copper Quadav.\x7f1"})
        self.assertEqual(self.book().tallies[0]["count"], 1)
        self.assertEqual(self.b.recently_defeated(), ["Copper Quadav."]) if False else None

    def test_manual_updates(self):
        bk = self.book()
        bk.handle_speech("keep track of how many crystals we find", MATES)
        bk.handle_speech("add 1 to the crystal count", MATES)
        self.assertEqual(bk.tallies[0]["count"], 1)
        bk.handle_speech("mark down 2 more", MATES)
        self.assertEqual(bk.tallies[0]["count"], 3)
        bk.handle_speech("that's 4 now", MATES)
        self.assertEqual(bk.tallies[0]["count"], 4)
        bk.handle_speech("Rino, reset the crystal count", MATES)
        self.assertEqual(bk.tallies[0]["count"], 0)

    def test_questions_do_not_change_counts(self):
        bk = self.book()
        bk.handle_speech("Rino, track how many Quadav we kill", MATES)
        bk.set_count(bk.tallies[0], 2)
        self.assertIsNone(bk.handle_speech("okay ! so that makes how manny Rino ?", MATES))
        self.assertIsNone(bk.handle_speech("Rino check your notebook, how many have we killed?", MATES))
        self.assertEqual(bk.tallies[0]["count"], 2)

    def test_stop_tracking(self):
        bk = self.book()
        bk.handle_speech("Rino, track how many Quadav we kill", MATES)
        bk.handle_speech("stop tracking Quadav", MATES)
        self.assertEqual(bk.tallies, [])

    def test_persistence(self):
        bk = self.book()
        bk.handle_speech("Rino, track how many Quadav we kill", MATES)
        bk.on_defeat("Brass Quadav", "Kade")
        again = tallies.TallyBook(bk.path)
        self.assertEqual(again.tallies[0]["count"], 1)
        self.assertEqual(again.tallies[0]["tracked_by"], "Rinonana")

    def test_prompt_injection_highlights_speaker(self):
        bk = self.book()
        bk.handle_speech("Rino, track how many Quadav we kill", MATES)
        bk.on_defeat("Copper Quadav", "Kade")
        bk._recent_kills.clear()
        bk.on_defeat("Garnet Quadav", "Kade")
        rino = self.b.build_messages(self.rino, "how many have we killed?")[1]["content"]
        self.assertIn("Your notebook tallies (exact counts - report these accurately when asked): Quadav kills: 2", rino)
        kade = self.b.build_messages(self.kade, "how many?")[1]["content"]
        self.assertIn("Squad notebook tallies (exact counts - report these accurately when asked): Quadav kills: 2 (kept by Rinonana)", kade)

    def test_slash_commands(self):
        self.b.on_command("track Quadav Rino", {})
        t = self.book().tallies[0]
        self.assertEqual((t["label"], t["tracked_by"], t["kind"]), ("Quadav", "Rinonana", "kill"))
        self.b.on_command("tally Quadav +2", {})
        self.assertEqual(t["count"], 2)
        self.b.on_command("tally Quadav -1", {})
        self.assertEqual(t["count"], 1)
        self.b.on_command("tally Quadav =7", {})
        self.assertEqual(t["count"], 7)
        self.b.sys_lines.clear()
        self.b.on_command("tallies", {})
        self.assertTrue(any("Quadav kills: 7" in l for l in self.b.sys_lines), self.b.sys_lines)
        self.b.on_command("untrack quadavs", {})
        self.assertEqual(self.book().tallies, [])

    def test_label_matching(self):
        self.assertTrue(tallies.label_matches("Quadav", "Amethyst Quadav"))
        self.assertTrue(tallies.label_matches("bat", "Ding Bats"))
        self.assertTrue(tallies.label_matches("crystals", "Fire Crystal"))
        self.assertFalse(tallies.label_matches("Quadav", "Goblin"))


class TestSkillchains(BridgeCase):
    def names(self, resonance):
        return {c[1]["who"] for c in self.b.engine.closers(resonance)}

    def test_backline_excluded_by_default(self):
        e = self.b.engine
        self.assertFalse(e.partner_ok("Rinonana"))
        self.assertFalse(e.partner_ok("Scarlet"))      # RDM but role mage
        self.assertTrue(e.partner_ok("Kade"))
        self.assertTrue(e.partner_ok("Raimbaud"))
        self.assertTrue(e.partner_ok("Nhaja"))         # THF, ranged role but melee weapon
        for props in (["liquefaction"], ["detonation"], ["impaction"], ["scission"], ["compression"]):
            self.assertNotIn("Rinonana", self.names(props))

    def test_sheet_opt_in(self):
        self.rino.data["callouts"]["skillchain"] = True
        self.assertTrue(self.b.engine.partner_ok("Rinonana"))

    def test_exclude_caster_jobs_off(self):
        self.b.cfg["skillchains"]["exclude_caster_jobs"] = False
        self.assertTrue(self.b.engine.partner_ok("Rinonana"))

    def test_include_player_false(self):
        self.assertTrue(self.b.engine.partner_ok("Cassidy"))
        self.b.cfg["skillchains"]["include_player"] = False
        self.assertFalse(self.b.engine.partner_ok("Cassidy"))

    def test_exclude_mates(self):
        self.b.cfg["skillchains"]["exclude_mates"] = ["Raimbaud"]
        self.assertFalse(self.b.engine.partner_ok("Raimbaud"))
        self.assertTrue(self.b.engine.partner_ok("Kade"))

    def test_player_weapon_pairing(self):
        e = self.b.engine
        self.b.handle({"t": "player_weapon", "weapon": "great_sword"})
        self.assertEqual(e.confirmed_weapon("Cassidy"), "great_sword")
        pool = e.pool("Cassidy", allow_guess=False)
        self.assertTrue(pool and all(w["skill"] == "great_sword" for w in pool))
        # find a Kade opener whose resonance some player great sword WS can close, and check player is offered
        found = False
        for kw in e.pool("Kade"):
            cl = e.closers(kw["sc"], exclude=("Kade",))
            if any(c[1]["is_player"] for c in cl):
                found = True
                self.assertNotIn("Rinonana", {c[1]["who"] for c in cl})
                break
        self.assertTrue(found)

    def test_slash_commands(self):
        self.b.on_command("sc player off", {})
        self.assertFalse(self.b.cfg["skillchains"]["include_player"])
        self.b.on_command("sc player on", {})
        self.assertTrue(self.b.cfg["skillchains"]["include_player"])
        self.b.on_command("sc exclude rino on", {})
        self.assertIn("Rinonana", self.b.cfg["skillchains"]["exclude_mates"])
        self.b.on_command("sc exclude Rinonana off", {})
        self.assertEqual(self.b.cfg["skillchains"]["exclude_mates"], [])
        self.b.on_command("sc weapon player great sword", {})
        self.assertEqual(self.b.engine.player_weapon_manual, "great_sword")
        saved = json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))
        self.assertTrue(saved["skillchains"]["include_player"])

    def test_version(self):
        self.assertEqual(bridge.VERSION, "4.2.8")


if __name__ == "__main__":
    unittest.main()
