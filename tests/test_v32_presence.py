"""v3.2 presence gating: only squad mates actually in the party list may speak."""
import json, os, shutil, sys, tempfile, types
SRC = os.environ.get("SQUADCHATTER_HOME") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv32p_")
GAME = os.path.join(TMP, "Game")
HOME = os.path.join(GAME, "Ashita", "addons", "squadchatter")
os.makedirs(os.path.join(GAME, "server"))
shutil.copytree(SRC, HOME)
sys.path.insert(0, HOME)
import squadchatter_bridge as B
B.HOME = HOME
fails = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x)
    if not c: fails.append(n)

sq = os.path.join(HOME, "squad")
for fn in os.listdir(sq):
    if fn.endswith(".json") and not fn.startswith("slot"):
        os.remove(os.path.join(sq, fn))
def sheet(name, slot, **kw):
    d = {"enabled": True, "name": name, "aliases": [name.lower()], "slot": slot, "talkativeness": 60,
         "personality": "x", "voice_examples": ["hi"], "interests": [],
         "greetings": {"called": ["Right here, {master}."], "ko": ["Down."]}}
    d.update(kw)
    json.dump(d, open(os.path.join(sq, name.lower() + ".json"), "w"))
for i, n in enumerate(["Kade", "Rinonana", "Scarlet", "Raimbaud", "Nhaja"], 1):
    sheet(n, i)
sheet("Oldmate", 6, source=None)          # a stale sheet from an older setup, enabled
cfgp = os.path.join(HOME, "config.json")
cfg = json.load(open(cfgp)); cfg["require_in_party"] = True; cfg["forever_sync"]["enabled"] = False
cfg["mode"] = "ai"; cfg["chance"] = 100; cfg["chime_chance"] = 100; cfg["idle_chatter_seconds"] = 1
json.dump(cfg, open(cfgp, "w"))

br = B.Bridge(types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=3, max_seconds=0))
br.llm.chat = lambda msgs, num_predict=None, quiet=False: "Aye, ready when you are."
import threading
threading.Thread(target=br.scheduler_loop, daemon=True).start()
inbox = os.path.join(HOME, "bridge", "inbox.txt")
def lines():
    if not os.path.exists(inbox): return []
    return [l.rstrip("\n").split("\t") for l in open(inbox, encoding="utf-8") if l.strip() and not l.startswith("#")]
def speakers_since(n):
    return [p[1] for p in lines()[n:] if p[0] == "party"]
def flush():
    import time
    end = time.time() + 3
    while time.time() < end:
        with br.sched_cv:
            empty = not br.sched
        if empty: break
        time.sleep(0.05)
    time.sleep(0.3)

names = lambda: sorted(m.name for m in br.active_members())
check("before any party report nobody is present", names() == [], names())

br.handle({"t": "hello", "player": "Cassidy", "id": 248, "name": "Selbina", "party": ["Cassidy", "Kade"]}) if hasattr(br, "handle") else None
if not hasattr(br, "handle"):
    print("no handle()"); sys.exit(2)
check("party Cassidy+Kade: only Kade active", names() == ["Kade"], names())

n = len(lines())
br.handle({"t": "chat", "ch": "party", "who": "Cassidy", "self": True, "text": "hey kade"})
br.handle({"t": "chat", "ch": "party", "who": "Cassidy", "self": True, "text": "raimbaud, you there?"})
br.player_says("rinonana how are you?", broadcast=True)
br.player_says("everyone ready?", broadcast=True)
flush()
sp = speakers_since(n)
check("replies only from Kade", sp and set(sp) <= {"Kade"}, sp)

n = len(lines())
for _ in range(6):
    br.on_event("defeat", "The party defeats a Goblin.", "Goblin", True)
    br.last_ambient = 0
br.last_idle = 0; br.last_player_t = __import__("time").time()
for _ in range(4):
    br.idle_tick(); br.last_idle = 0
flush()
sp = speakers_since(n)
check("event/idle lines only from Kade", set(sp) <= {"Kade"}, sp)

n = len(lines())
br.forever_greeting("ko", "Rinonana")
br.forever_greeting("called", "Raimbaud")
br.forever_greeting("called", "Kade")
flush()
sp = speakers_since(n)
check("greetings: absent mates silent, Kade may greet", set(sp) <= {"Kade"}, sp)

n = len(lines())
br.raw_emit("party", "Raimbaud", "Well fought. Rest a moment before we press on.")
br.raw_emit("party", "Rinonana", "A minute of rest is a minute of healing.")
br.raw_emit("party", "Slot2Name", "template")
br.raw_emit("party", "Kade", "Stay close.")
sp = speakers_since(n)
check("emit gate drops absent/template speakers", sp == ["Kade"], sp)

# decorated in-game names
br.handle({"t": "party", "party": ["Cassidy", "\x7f\xfcKade\x7f\xfb", "RINONANA"]})
check("colour bytes / case tolerated", names() == ["Kade", "Rinonana"], names())

br.handle({"t": "party", "party": ["Cassidy", "Kade", "Rinonana", "Scarlet", "Raimbaud", "Nhaja"]})
check("full party: all five present (Oldmate still not in party)", names() == ["Kade", "Nhaja", "Raimbaud", "Rinonana", "Scarlet"], names())
br.handle({"t": "party", "party": ["Cassidy"]})
check("nobody summoned: nobody active", names() == [], names())

# old behaviour switch
br.cfg["require_in_party"] = False
check("require_in_party false restores old behaviour (templates still never)", "Raimbaud" in names() and "Slot2Name" not in names(), names())

print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
