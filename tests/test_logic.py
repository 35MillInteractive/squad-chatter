"""Unit-level tests of the bridge logic: weights, decay, summaries, nudges, scenes, Ollama-down behaviour."""
import json, os, shutil, sys, tempfile, time, threading, types
sys.path.insert(0, os.path.dirname(__file__))
import mock_ollama

SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="sclogic_")
DST = os.path.join(TMP, "Ashita", "addons", "squadchatter")
os.makedirs(os.path.join(TMP, "server", "modules", "kingdom", "time_mage"))
open(os.path.join(TMP,"server","modules","kingdom","time_mage","shops.lua"),"w").close()
shutil.copytree(os.path.join(SRC, "..", "fixture", "pack"), os.path.join(TMP,"Ashita","squadchatter-packs","altonis"))
shutil.copytree(SRC, DST)
sys.path.insert(0, DST)
import squadchatter_bridge as B
B.HOME = DST
fails = []
def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, ("" if cond else extra)); 
    if not cond: fails.append(name)

srv = mock_ollama.start(); url = "http://127.0.0.1:%d" % srv.server_address[1]
cfg = json.load(open(DST + "/config.json")); cfg["ollama"]["url"] = url; cfg["delay_scale"] = 0
json.dump(cfg, open(DST + "/config.json", "w"))
args = types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=3, max_seconds=0)
br = B.Bridge(args)
br.party = ["Cassidy", "Kade", "Rinne"]   # v3.2: mates only speak while summoned
os.makedirs(DST + "/bridge", exist_ok=True)
for t in (br.scheduler_loop,):
    threading.Thread(target=t, daemon=True).start()

# --- weights ---
m = br.mem
e1 = m.add("Cassidy", "I will hunt the goblin chief", 1.0, True)
e2 = m.add("Kade", "Nice weather for a walk", 0.2, False)
e2.ts -= 3600   # an hour old ambient line
check("player line keeps full weight", abs(m.eff_weight(e1) - 1.0) < 1e-9)
check("old ambient line decays hard", m.eff_weight(e2) < 0.01, m.eff_weight(e2))
e3 = m.add("Kade", "Fresh ambient joke", 0.2, False)
e4 = m.add("Kade", "Chime reply to reply", 0.48, False)
imp, ban = m.context()
check("old ambient banter dropped from context", not any("Nice weather" in x for x in imp + ban), (imp, ban))
check("high-weight player line in important context", any("goblin chief" in x for x in imp))
check("0.48 chime lands in banter section, not important", any("Chime reply" in x for x in ban) and not any("Chime reply" in x for x in imp), (imp, ban))

# --- session ratio / summaries ---
log_path = DST + "/story/session_log.md"
open(log_path, "w").write("# x\n")
br.state["summarized_offset"] = 0
m.session_started = False
for i in range(10): m.add("Kade", "idle banter %d" % i, 0.2, False)
m.add("Cassidy", "hi", 1.0, True)
msg = m.summarize()
check("low-interaction session -> quiet stretch, no LLM call", "quiet" in msg, msg)
check("quiet summary does not carry banter into canon", "banter" not in open(DST + "/story/recap_auto.md").read())
n_req = len(mock_ollama.REQUESTS)
for i in range(4): m.add("Cassidy", "We should rescue the moogle %d" % i, 1.0, True)
for i in range(3): m.add("Kade", "Aye, we should %d" % i, 0.8, True)
m.add("Kade", "unrelated banter about a dragon named Zorg", 0.2, False)
msg = m.summarize()
req = mock_ollama.REQUESTS[-1]["messages"][-1]["content"]
check("summary used LLM once", len(mock_ollama.REQUESTS) == n_req + 1, msg)
check("summary excludes ambient completely", "Zorg" not in req and "Use ONLY the KEY EVENTS" in req and "KEY EVENTS" in req)
key_part = req.split("KEY EVENTS:")[1].split("FLAVOR")[0]
check("ambient line NOT in key events", "Zorg" not in key_part)
check("recap_auto has weighted entry", "(weight" in open(DST + "/story/recap_auto.md").read())
check("summarized offset advanced", br.state["summarized_offset"] > 0)
check("nothing new afterwards", "Nothing new" in m.summarize())

# --- nudges only from player-involved >= threshold ---
kade = br.find_member("kade")
w0 = [i["weight"] for i in kade.interests if i["topic"].startswith("fighting")][0]
br.nudge("a strong boss fight", 0.2)      # ambient weight -> ignored
check("ambient weight does not nudge", [i["weight"] for i in kade.interests if i["topic"].startswith("fighting")][0] == w0)
br.nudge("a strong boss fight", 1.0)
w1 = [i["weight"] for i in kade.interests if i["topic"].startswith("fighting")][0]
check("player-involved nudges up", w1 > w0)
for _ in range(100): br.nudge("a strong boss fight", 1.0)
w2 = [i["weight"] for i in kade.interests if i["topic"].startswith("fighting")][0]
check("nudge bounded by max_drift (base+0.25, cap 1.0)", w2 <= 1.0 + 1e-9 and w2 <= 0.9 + 0.25 + 1e-9, w2)
it = kade.find_interest("shopping and gil")
for _ in range(100): br.nudge("shop gil price", 1.0)
check("low-interest drifts at most +0.25 from base", it["weight"] <= it["base"] + 0.25 + 1e-9, it)

# --- talkativeness / interests math ---
kade.set_interest("shopping and gil", 0.2)
kade.talk = 50
p_fight = br.ambient_p(kade, "a dragon boss fight")
p_shop = br.ambient_p(kade, "buy at the shop for gil")
p_none = br.ambient_p(kade, "nice day")
check("interest raises chance, boredom lowers it", p_fight > p_none > p_shop, (p_fight, p_none, p_shop))
kade.talk = 0
check("silent => zero ambient chance", br.ambient_p(kade, "dragon boss fight") == 0.0)
check("talk parse presets", B.parse_level("chatty") == 80 and B.parse_level("quiet") == 25 and B.parse_level("55") == 55 and B.parse_level("nope") is None)

# --- addressed detection ---
kade.enabled = True
check("addressed by alias word boundary", br.addressed("hey big guy, ready?") == [kade])
check("not addressed by substring", br.addressed("Kadeshi is a town") == [])

# --- scenes ---
sc = br.scenes
check("scenes parsed", {"arrive_selbina", "moogli_hello", "arrive_port_altonis", "celcius_pirates"} <= set(sc), list(sc))
check("zone trigger finds scene", br.find_scenes("zone", "Selbina") and br.find_scenes("zone", "selbina"))
check("say trigger case-insens", br.find_scenes("say", "Pirates ahead!"))
# scene actions: set_talkativeness / add_interest / set_interest_weight
br.run_action(["set_talkativeness", "Kade", "chatty"]); 
check("script set_talkativeness", br.find_member("Kade").talk == 80)
br.run_action(["add_interest", "Kade", "moogles", "0.8", "moogle,kupo"])
check("script add_interest", br.find_member("Kade").find_interest("moogles")["weight"] == 0.8)
br.run_action(["set_interest_weight", "Kade", "moogles", "0.3"])
check("script set_interest_weight", abs(br.find_member("Kade").find_interest("moogles")["weight"] - 0.3) < 1e-9)
saved = json.load(open(DST + "/squad/kade.json"))
check("script changes persisted to sheet", saved["talkativeness"] == 80 and any(i["topic"] == "moogles" for i in saved["interests"]))

# --- Ollama down => hint once, no crash ---
br.cfg["ollama"]["url"] = "http://127.0.0.1:9"      # nothing listens
sysmsgs = []
br.say_sys = lambda t: sysmsgs.append(t)
br.llm.say_sys = br.say_sys
r1 = br.llm.chat([{"role": "user", "content": "x"}]); r2 = br.llm.chat([{"role": "user", "content": "x"}])
check("ollama down returns None, hint only once", r1 is None and r2 is None and len(sysmsgs) == 1, sysmsgs)
check("hint mentions Ollama", "Ollama" in sysmsgs[0])

# --- chimes + weight inheritance (two members) ---
br.cfg["ollama"]["url"] = url
s2 = br.find_member("slot2name"); s2.enabled = True; s2.talk = 80; s2.name = "Rinne"; s2.aliases.append("rinne")
br.cfg["chime_chance"] = 100; br.cfg["max_chimes"] = 1
kade.talk = 80
before = len(m.entries)
br.chimes(kade, "Stay behind me.", 0.8, "boss fight")
ents = list(m.entries)[before:]
check("chime logged as squad-only with decayed weight", ents and not ents[-1].player and abs(ents[-1].weight - 0.48) < 1e-6, [(e.who, e.weight, e.player) for e in ents])

# --- 404 model message ---
class H404(mock_ollama.H):
    def do_POST(self):
        self._send(404, {"error": "model 'zzz' not found"})
import http.server
s404 = http.server.HTTPServer(("127.0.0.1", 0), H404); threading.Thread(target=s404.serve_forever, daemon=True).start()
br.cfg["ollama"]["url"] = "http://127.0.0.1:%d" % s404.server_address[1]; br.llm.last_hint = 0; sysmsgs.clear()
br.llm.chat([{"role": "user", "content": "x"}])
check("missing model hint says ollama pull", sysmsgs and "ollama pull" in sysmsgs[0], sysmsgs)

print("RESULT:", "ALL PASS" if not fails else "FAILS: %s" % fails)
