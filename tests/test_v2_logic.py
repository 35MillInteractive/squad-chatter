"""v2 logic tests: style resolution, think flag, guest weights/story flag, timeouts, sheets, scene @set_style."""
import json, os, shutil, sys, tempfile, threading, types, time
sys.path.insert(0, os.path.dirname(__file__))
import mock_ollama
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv2l_")
DST = os.path.join(TMP, "Ashita", "addons", "squadchatter")
os.makedirs(os.path.join(TMP, "server", "modules", "kingdom", "time_mage"))
open(os.path.join(TMP,"server","modules","kingdom","time_mage","shops.lua"),"w").close()
shutil.copytree(os.path.join(SRC, "..", "fixture", "pack"), os.path.join(TMP,"Ashita","squadchatter-packs","altonis"))
shutil.copytree(SRC, DST)
sys.path.insert(0, DST)
import squadchatter_bridge as B
B.HOME = DST
fails = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x)
    if not c: fails.append(n)
srv = mock_ollama.start(); url = "http://127.0.0.1:%d" % srv.server_address[1]
cfg = json.load(open(DST + "/config.json")); cfg["ollama"]["url"] = url; cfg["delay_scale"] = 0
json.dump(cfg, open(DST + "/config.json", "w"))
args = types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=3, max_seconds=0)
br = B.Bridge(args)
os.makedirs(DST + "/bridge", exist_ok=True)
threading.Thread(target=br.scheduler_loop, daemon=True).start()

check("default model is llama3.2:3b", B.DEFAULT_CONFIG["ollama"]["model"] == "llama3.2:3b")
check("default style fantasy", br.cfg["style"] == "fantasy")
kade = br.find_member("Kade")
check("style_for uses global", br.style_for(kade) == "fantasy")
kade.data["style"] = "mmo"
check("per-member override", br.style_for(kade) == "mmo")
kade.data["style"] = "bogus"
check("bad per-member style falls back to global", br.style_for(kade) == "fantasy")
kade.data.pop("style")

# think flag sent
mock_ollama.REQUESTS.clear()
br.llm.chat([{"role": "user", "content": "x"}])
check("think:false sent to Ollama by default", mock_ollama.REQUESTS[-1].get("think") is False, mock_ollama.REQUESTS[-1].keys())
br.cfg["ollama"]["think"] = True
br.llm.chat([{"role": "user", "content": "x"}])
check("think:true honoured", mock_ollama.REQUESTS[-1].get("think") is True)
br.cfg["ollama"]["think"] = False

# v1 config backward compat: no style/guests keys
v1 = {"mode": "mixed", "ollama": {"model": "llama3.2:3b"}}
merged = B.deep_merge(B.DEFAULT_CONFIG, v1)
check("v1 config gets v2 defaults", merged["style"] == "fantasy" and merged["guests"]["enabled"] is True and merged["native_squad_ignore"] == [])

# guest sheets
names = sorted(os.path.basename(s.path) for s in br.guest_sheets)
check("guest sheets loaded", {"moogli.json", "nomadi.json", "_generic.json", "townsfolk.json"} <= set(names), names)
g = br.add_guest("Moogli", how="talk", idx=1)
check("Moogli matched its sheet (special)", g is not None and g.special and not g.generic)
g2 = br.add_guest("Some Random Guy", how="talk")
check("unknown NPC -> generic guest", g2 is not None and g2.generic)
br.player = "Cassidy"  # fixture name; the shipped config leaves player_name empty until the game reports it
check("party/squad names never guests", br.add_guest("Kade") is None and br.add_guest("Cassidy") is None)

# weights
w, canon = br.guest_weight(g, True)
check("guest w/ player, story:false -> low non-canon", w <= 0.35 and canon is False, (w, canon))
w, canon = br.guest_weight(g, False)
check("guest without player -> low", w <= 0.2 and canon is False)
g.story = True
w, canon = br.guest_weight(g, True)
check("story:true + player involved -> canon weight", canon is True and w >= 0.8)
w, canon = br.guest_weight(g, False)
check("story:true but no player -> still low", canon is False)
g.story = False

# guest reply lines logged low weight
before = len(br.mem.entries)
br.guest_say(g, "hi", True)
ents = list(br.mem.entries)[before:]
check("guest reply logged as non-player low weight", ents and all((not e.player) and e.weight <= 0.35 for e in ents), [(e.weight, e.player) for e in ents])

# generic disabled
br.cfg["guests"]["generic_enabled"] = False
check("generic disabled -> unknown NPC not added", br.add_guest("Nobody Here") is None)
br.cfg["guests"]["generic_enabled"] = True

# range / timeout
g.dist = 3.0
br.on_guestdist({"list": ["Moogli|40.0"]})
check("guest dropped when out of range", "moogli" not in br.guests)
g2.dist = None; g2.last_touch = time.time() - 1000
br.guest_timeout_tick()
check("untracked guest dropped after timeout", "some random guy" not in br.guests)

# manual guest survives range until far
gm = br.add_guest("Nomadi", how="manual", manual=True); gm.manual = True; gm.dist = 3
br.on_guestdist({"list": ["Nomadi|20.0"]})
check("manual guest stays within 2x range", "nomadi" in br.guests)
br.drop_all_guests("test")

# scene action @set_style
br.run_action(["set_style", "mmo"])
check("@set_style global", br.cfg["style"] == "mmo" and json.load(open(DST + "/config.json"))["style"] == "mmo")
br.run_action(["set_style", "Kade", "mixed"])
check("@set_style member persisted", json.load(open(DST + "/squad/kade.json")).get("style") == "mixed")

# native ignore regex
br.cfg["native_squad_ignore"] = ["^\\(Kade\\) Following"]
check("ignore matches full line", br.ignored_native({"who": "Kade", "text": "Following you"}))
check("ignore leaves others", not br.ignored_native({"who": "Kade", "text": "hello"}))
br.cfg["native_squad_ignore"] = ["(unclosed"]
check("bad regex doesn't crash", br.ignored_native({"who": "Kade", "text": "x"}) is False)
print("RESULT:", "ALL PASS" if not fails else "FAILS: %s" % fails)
