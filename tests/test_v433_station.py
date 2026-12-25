"""Squad Chatter v4.3.3: a mate's own words at the Mog Tent station they work, written ahead and handed to the tent."""
import re, unittest
import threading
from test_v430_camp import CampCase, NAMES, STATIONS, bridge, camp


class TestShelf(CampCase):
    def setUp(self):
        super().setUp()
        self.dir = self.tmp / "bridge"
        self.dir.mkdir(exist_ok=True)
        old = bridge.P
        bridge.P = lambda *a: str(self.tmp.joinpath(*a))
        self.addCleanup(lambda: setattr(bridge, "P", old))
        self.b.shelf = camp.Shelf()
        self.b._tl = threading.local()
        self.b.cfg["idle_chatter_seconds"] = 0
        self.words = iter("".join(chr(97 + n // 26 ** k % 26) for k in range(4)) for n in range(1000, 90000, 331))
        self.b.gen_lines = lambda m, sit, *a, **k: self.asked.append((m.name, sit, getattr(self.b._tl, "at_station", False))) or [
            "Come closer and show me %s %s." % (next(self.words), next(self.words))]

    def rows(self):
        return [l.split("|") for l in self.lines().splitlines() if l.count("|") == 4]

    def lines(self):
        p = self.dir / "mogtent-lines.txt"
        return p.read_text(encoding="ascii") if p.exists() else ""

    def test_stocks_every_station_and_remembers_nothing(self):
        before = len(self.b.mem.items) if hasattr(self.b.mem, "items") else None
        self.run_for(170, said=[])
        rows = self.rows()
        self.assertEqual({(r[1], r[2]) for r in rows}, {(s, k) for s in STATIONS for k in ("hello", "done")})
        self.assertEqual(len(rows), 3 * len(STATIONS))
        self.assertEqual({r[1]: r[3] for r in rows}, dict(zip(STATIONS, NAMES)))
        self.assertEqual(len({r[0] for r in rows}), len(rows))
        self.assertTrue(all(a[2] for a in self.asked), "every request must know it is for a station")
        self.assertEqual(self.said, [], "the tent shows these, never the add-on")
        if before is not None:
            self.assertEqual(len(self.b.mem.items), before)
        n = len(self.asked)
        self.run_for(60, said=[])
        self.assertEqual(len(self.asked), n, "a stocked shelf asks the model for nothing")
        head = re.match(r"SC-STATION 1 (\d+) Cassidy\n", self.lines())
        self.assertLessEqual(self.t - int(head[1]), 11)
        self.assertTrue(self.lines().endswith("\nend\n"))

    def test_a_spoken_line_is_replaced_and_not_said_twice(self):
        self.run_for(170, said=[])
        gone = self.rows()[0]
        self.run_for(30, said=[int(gone[0])])
        self.assertNotIn(gone[0], [r[0] for r in self.rows()])
        self.assertEqual(len(self.rows()), 3 * len(STATIONS))
        self.assertIn(gone[4], self.b.camp_said)

    def test_one_stubborn_station_does_not_hold_up_the_rest(self):
        good = self.b.gen_lines
        self.b.gen_lines = lambda m, *a, **k: ["Only 5 points!"] if m.name == NAMES[0] else good(m, *a, **k)
        self.run_for(170, said=[])
        self.assertEqual(len(self.rows()), 3 * (len(STATIONS) - 1))
        self.assertLess(sum(a[0] == NAMES[0] for a in self.asked), 9)

    def test_an_older_tent_gets_nothing(self):
        self.run_for(60)
        self.assertEqual((self.asked, self.lines()), ([], ""))

    def test_quiet_outside_in_trouble_in_a_fight_and_without_a_model(self):
        self.run_for(20, said=[], owner_inside=False)
        self.run_for(20, said=[], trouble=True)
        self.b.in_fight = True
        self.run_for(20, said=[])
        self.b.in_fight = False
        self.b.mode = lambda: "script"
        self.run_for(20, said=[])
        self.assertEqual((self.asked, self.lines()), ([], ""))

    def test_prices_and_promises_never_pass(self):
        for bad in ("That is 5 points.", "For you it is free!", "Take two of them.", "I will cost you gil.", "Cassidy is always hungry.", "a|b here", "Hm", "x" * 130):
            self.assertEqual(camp.work_line([bad], "Cassidy"), "", bad)
        self.assertEqual(camp.work_line(["Rest well. And may the night grant you strength for the morrow,"], "Cassidy"), "Rest well.")
        self.assertEqual(camp.work_line(["May the night grant you strength for the morrow,"], "Cassidy"), "")
        self.assertEqual(camp.work_line(["Enjoy your sparkly new ring!"], "Cassidy", "done"), "")
        self.assertEqual(camp.work_line(["Need a ring polished?"], "Cassidy"), "Need a ring polished?")
        self.assertEqual(camp.work_line(["Evening, Kade."], "Cassidy", "hello", NAMES), "")
        self.assertEqual(camp.work_line(["Alright. , now it's all yours."], "Cassidy", "hello", NAMES), "")
        self.assertEqual(camp.work_line(["Evening, Cassidy."], "Cassidy", "hello", NAMES), "Evening, Cassidy.")
        self.assertEqual(camp.work_line(["Back again, Cassidy?", "Show me that blade."], "Cassidy"), "Back again, Cassidy? Show me that blade.")

    def test_facts_know_the_station_works(self):
        self.write(said=[])
        s = self.b.camp_state()
        self.assertIn("You work the anvil", camp.work_facts(s, "Cassidy", NAMES[STATIONS.index("blacksmith")]))
        self.assertIn("spend Camp Points", camp.facts(s, "Cassidy", NAMES[0], NAMES))
        self.write()
        self.assertIn("nobody is cooking", camp.facts(self.b.camp_state(), "Cassidy", NAMES[0], NAMES))


del CampCase         # its own tests run from its own file

if __name__ == "__main__":
    unittest.main()
