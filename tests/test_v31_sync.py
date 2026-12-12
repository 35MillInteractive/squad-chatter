"""v3.1 forever_sync tests against the real XI Forever layout (squad-chat/mates, squad-data greetings, launcher .xisquad backups, rates.json)."""
import json, os, shutil, sys, tempfile, types, time, threading
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv31s_")
GAME = os.path.join(TMP, "Game")
HOME = os.path.join(GAME, "Ashita", "addons", "squadchatter")
os.makedirs(os.path.join(GAME, "server"))
shutil.copytree(SRC, HOME)
sys.path.insert(0, HOME)
import forever_sync as F
import squadchatter_bridge as B
F.process_running = lambda needle="squad_chat.py": True   # pretend Forever's squad chat process is running
B.HOME = HOME
fails = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x)
    if not c: fails.append(n)

def mk():
    return B.Bridge(types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=2, max_seconds=0))

check("talk scale: 1.0 -> 50, 0.2 -> 10, 2.0 -> 100, 3.0 -> 100", F.map_talk(1.0) == 50 and F.map_talk(0.2) == 10 and F.map_talk(2.0) == 100 and F.map_talk(3.0) == 100)
check("tokens filled, no raw tokens left", F.fill_tokens("Yes, {master}? {zone} {job} {weird}", "Cassidy", "Selbina", "WAR") == "Yes, Cassidy? Selbina WAR")

br = mk()
check("no Forever data: graceful", "no Forever squad data" in br.fsync.status, br.fsync.status)
kade_before = json.load(open(os.path.join(HOME, "squad", "kade.json")))

# ---- build the real layout
mates = os.path.join(GAME, "squad-chat", "mates"); os.makedirs(os.path.join(mates, "mine"))
def pers(name, **kw):
    d = {"name": name, "slug": name.lower(), "race": kw.get("race", "Galka"), "job": "THF", "level": 1,  # job/level here are stale on purpose
         "personality": kw.get("personality", "Calm."), "voice": kw.get("voice", "Low."), "quirk": "Hums.", "goal": "Protect.",
         "fear": "Loss.", "backstory": "From Bastok.", "hooks": ["oath"], "relationships": {}, "chat_examples": kw.get("ex", ["Stay close."]),
         "talkativeness": kw.get("talk", 1.0)}
    return d
json.dump(pers("Kade", personality="OLD Kade text", talk=0.4), open(os.path.join(mates, "kade.json"), "w"))
json.dump(pers("Kade", personality="Saved Kade text", talk=0.7, voice="Gruff."), open(os.path.join(mates, "mine", "kade.json"), "w"))
json.dump(pers("Rinonana", race="Tarutaru", talk=1.4), open(os.path.join(mates, "rinonana.json"), "w"))
json.dump(pers("Scarlet", race="Hume"), open(os.path.join(mates, "scarlet.json"), "w"))
os.makedirs(os.path.join(GAME, "squad-data"))
json.dump({"Kade": {"spawn": ["Aye, {master}."], "levelup": ["Stronger now, {master}, here in {zone}."], "death": ["Not yet..."], "weaponskill": ["{job} power! {unknown}"]},
           "Rinonana": {"spawn": ["Yes?"], "levelup": [], "death": [], "weaponskill": []}},
          open(os.path.join(GAME, "squad-data", "squad_greetings_user.json"), "w"))
bk = os.path.join(GAME, "backups", "squads", "auto", "Cassidy"); os.makedirs(bk)
def backup(mates_rows, jobs_rows, vars_):
    return {"format": "xisquad", "version": 1, "made": "x", "character": "Cassidy", "summary": {},
            "squad": {"squad_mate": mates_rows, "squad_job": jobs_rows, "squad_equip": [], "squad_unlock": []},
            "vars": vars_, "personalities": {}, "greetings": {}}
old = os.path.join(bk, "Cassidy-squad-20261201-100000.xisquad")
json.dump(backup([[1, 1, "Kade", 8, 13, 0, 2, 1, 0]], [[1, 2, 5, 0]], {}), open(old, "w"))
new = os.path.join(bk, "Cassidy-squad-20261211-100000.xisquad")
json.dump(backup([[1, 1, "Kade", 8, 13, 0, 1, 2, 0], [2, 1, "Rinonana", 6, 3, 0, 3, 5, 0], [3, 1, "Scarlet", 2, 4, 0, 5, 3, 0]],
                 [[1, 1, 21, 1699], [1, 2, 20, 0], [2, 3, 21, 0], [2, 5, 20, 0], [3, 5, 20, 0], [3, 3, 20, 0]],
                 {"SQUAD_PROLE_1": 1, "SQUAD_PROLE_2": 5, "SQUAD_PROLE_3": 3}), open(new, "w"))
os.utime(old, (time.time() - 9000, time.time() - 9000))
json.dump({"squad_chat": True}, open(os.path.join(GAME, "rates.json"), "w"))
snap = {p: (os.path.getmtime(p), open(p, "rb").read()) for p in (old, new, os.path.join(mates, "kade.json"))}

br = mk()
M = {m.name: m for m in br.members}
check("real layout detected and synced", br.fsync.real and "synced" in br.fsync.status, br.fsync.status)
check("all source files untouched (read-only)", all((os.path.getmtime(p), open(p, "rb").read()) == v for p, v in snap.items()))
k = M["Kade"]
check("Kade job/levels from newest backup (WAR21/MNK20), stale personality job ignored", k.data["job"] == "WAR/MNK" and k.data["level"] == 21 and k.data["sub_level"] == 20, (k.data.get("job"), k.data.get("level")))
check("Kade race Galka, role tank", k.data["race"] == "Galka" and k.data["role"] == "tank", (k.data.get("race"), k.data.get("role")))
check("mine/ personality copy preferred", "Saved Kade text" in k.data["personality"] and "OLD" not in k.data["personality"])
check("voice -> speech style, chat_examples -> voice examples", k.data["speech_style"] == "Gruff." and k.data["voice_examples"] == ["Stay close."])
check("talkativeness 0.7 -> 35", k.talk == 35, k.talk)
check("greetings mapped spawn/levelup/death/weaponskill", k.data["greetings"]["called"] == ["Aye, {master}."] and k.data["greetings"]["ko"] == ["Not yet..."] and "ws" in k.data["greetings"])
check("overlay keeps Kade's own interests and callouts", len(k.interests) == len(kade_before["interests"]) and k.data["callouts"]["tone"] == "terse")
r = M.get("Rinonana")
check("Rinonana created: WHM21/RDM20 healer, Tarutaru", r is not None and r.data["job"] == "WHM/RDM" and r.data["role"] == "healer" and r.data["race"] == "Tarutaru" and r.talk == 70, r and (r.data.get("job"), r.data.get("role"), r.talk))
check("Scarlet created: RDM mage", M["Scarlet"].data["job"] == "RDM/WHM" and M["Scarlet"].data["role"] == "mage")
check("rates.json squad_chat true -> native AI chat on, ambient deferred", br.fsync.native_on and br.ambient_deferred())

# ---- SC extras survive re-sync
k.interests[0]["weight"] = 0.42; k.data["style"] = "mmo"; k.talk = 50; k.dirty = True
br.flush_dirty()
b = json.load(open(new)); b["squad"]["squad_job"][0][2] = 22
json.dump(b, open(new, "w")); os.utime(new, (time.time() + 5, time.time() + 5))
check("backup change detected", br.fsync.changed())
br.fsync.last_poll = 0; br.forever_tick()
k = {m.name: m for m in br.members}["Kade"]
check("re-sync picks up new level 22", k.data["level"] == 22, k.data.get("level"))
check("re-sync keeps interest edit + style", k.interests[0]["weight"] == 0.42 and k.data.get("style") == "mmo")
check("re-sync keeps talk nudge (35 -> 50, +15) so 50", k.talk == 50, k.talk)

# ---- live party list overrides backup level
br.handle({"t": "party", "party": ["Cassidy", "Kade"], "info": [{"name": "Kade", "level": 25, "job": "WAR", "sjob": "MNK"}]})
k = {m.name: m for m in br.members}["Kade"]
check("live party-list level overrides backup", k.data["level"] == 25 and k.data["job"] == "WAR/MNK", (k.data.get("level"), k.data.get("job")))

# ---- greetings
out = []
br.raw_emit = lambda kind, speaker, text: out.append((kind, speaker, text))
br.running = True
threading.Thread(target=br.scheduler_loop, daemon=True).start()
br.player = "Cassidy"; br.zone_name = "Selbina"; br.speech_end = 0
br.greet_last.clear()
br.fsync.native_on = False   # party greetings are ours only while Forever's squad chat is off
br.forever_greeting("level", "Kade")
time.sleep(4)
check("level greeting uses Forever line with tokens filled", any(t == "Stronger now, Cassidy, here in Selbina." for _, _, t in out), out)
out.clear(); br.greet_last.clear(); br.speech_end = 0
br.forever_greeting("ws", "Kade")
time.sleep(4)
check("ws greeting has no raw tokens", out and "{" not in out[0][2] and out[0][2].startswith("WAR power!"), out)
br.fsync.native_on = True   # swallow tests below; greetings above use a mocked raw_emit

# ---- native AI chat: ignore its party and say lines, dedupe identical line
br2 = br
seen = []
br2.native_lines = []
handled = br2.native_say_line({"ch": "say", "who": "Kade", "self": False, "text": "Hmph."})
check("native say line from a mate is swallowed", handled is True)
check("same speaker+text within window is a duplicate", br2.native_dup("Kade", "Hmph.") and not br2.native_dup("Kade", "Other."))
check("player's own say is not swallowed", br2.native_say_line({"ch": "say", "who": "Cassidy", "self": True, "text": "hi"}) is False)
check("party chat from a mate is swallowed (Forever 0.4.22 speaks in party)", br2.native_say_line({"ch": "party", "who": "Kade", "self": False, "text": "x"}) is True)
check("native answered-since detection", br2.native_answered_since(br2.native_last - 1) and not br2.native_answered_since(br2.native_last + 1))

# ---- status
sysmsgs = []; br.say_sys = lambda t: sysmsgs.append(t)
br.handle({"t": "cmd", "line": "status"})
check("/sc status shows Forever sync", any("Forever sync" in m for m in sysmsgs), sysmsgs)

# ---- overrides / character selection
cfgp = os.path.join(HOME, "config.json")
cfg = json.load(open(cfgp))
cfg["forever_sync"] = {"native_ai_chat": "off"}; json.dump(cfg, open(cfgp, "w"))
check("native_ai_chat off override -> no deferral", not mk().ambient_deferred())
json.dump({"squad_chat": False}, open(os.path.join(GAME, "rates.json"), "w"))
cfg["forever_sync"] = {}; json.dump(cfg, open(cfgp, "w"))
# The file pretends squad_chat.py is running (line above). A live sidecar still owns party chat
# even if the switch was just turned off, so the two never talk at once.
check("rates.json squad_chat false but sidecar still running => still step aside", mk().ambient_deferred())
F.process_running = lambda *a, **k: False
check("rates.json squad_chat false and sidecar stopped => pack may speak", not mk().ambient_deferred())
# other character folder
bk2 = os.path.join(GAME, "backups", "squads", "auto", "Other"); os.makedirs(bk2)
p2 = os.path.join(bk2, "Other-squad-20261211-120000.xisquad")
json.dump(backup([[9, 2, "Kade", 8, 13, 0, 2, 1, 0]], [[9, 2, 7, 0]], {}), open(p2, "w"))
cfg["forever_sync"] = {"character": "Cassidy"}; json.dump(cfg, open(cfgp, "w"))
br = mk()
check("configured character picks that character's backup", br.fsync.character == "Cassidy", br.fsync.character)
cfg["forever_sync"] = {"character": "auto"}; json.dump(cfg, open(cfgp, "w"))
br = mk()
check("auto picks the most recent backup folder", br.fsync.character == "Other", br.fsync.character)
cfg["forever_sync"] = {"enabled": False}; json.dump(cfg, open(cfgp, "w"))
check("sync disabled -> status off", mk().fsync.status in ("off", "not run yet"))
print("RESULT:", "ALL PASS" if not fails else "FAILED: %s" % fails)
sys.exit(1 if fails else 0)
