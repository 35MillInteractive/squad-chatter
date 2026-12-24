"""Squad Chatter v4.3.1: Forever v0.5. The Mods page offers it there, and its newer squad backup reads like the old one."""
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "squadchatter"))
import forever_sync as fs


def backup(extra):
    """extra: v0.5 adds two columns to squad_mate and more variables."""
    cols = ["id", "slot", "name", "race", "face", "nation", "mjob", "sjob", "template"]
    rows = [[7, 0, "Mira", 7, 3, 2, 3, 5, 0], [9, 1, "Tarn", 8, 1, 1, 1, 0, 0]]
    if extra:
        cols += ["call_order", "uid"]
        rows = [r + [i + 1, "%032x" % i] for i, r in enumerate(rows)]
    return {"format": "xi-squad", "version": 2 if extra else 1, "character": "Hero",
            "squad": {"squad_mate": {"cols": cols, "rows": rows},
                      "squad_job": {"cols": ["squad_id", "job", "level", "exp"], "rows": [[7, 3, 62, 10], [7, 5, 31, 0], [9, 1, 75, 0]]},
                      "squad_equip": {"cols": ["squad_id", "job", "slot", "itemid"], "rows": []}},
            "vars": [["SQUAD_PROLE_7", 5], ["SQUAD_PROLE_9", 1]] + ([["[SqM]Mode7", 1], ["[SqJ]Food7", 4]] if extra else [])}


def roster(extra):
    with tempfile.TemporaryDirectory() as root:
        d = os.path.join(root, "backups", "squads", "auto", "Hero")
        os.makedirs(d)
        with open(os.path.join(d, "a.xisquad"), "w", encoding="utf-8") as f:
            json.dump(backup(extra), f)
        return fs.read_real(root, dict(fs.DEFAULTS))


class Forever05(unittest.TestCase):
    def test_supported_versions(self):
        with open(os.path.join(REPO, "launcher", "mod.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["supports"], ["v0.4.*", "v0.5.*"])

    def test_newer_backup_reads_the_same(self):
        old, new = roster(False), roster(True)
        self.assertTrue(new["roster_found"])
        self.assertEqual(old["members"], new["members"])
        mira = new["members"][0]
        self.assertEqual((mira["name"], mira["main_job"], mira["main_level"], mira["sub_job"], mira["role"], mira["race"]),
                         ("Mira", "WHM", 62, "RDM", "healer", "Mithra"))


if __name__ == "__main__":
    unittest.main()
