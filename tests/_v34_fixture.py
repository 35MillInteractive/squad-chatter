"""Shared v3.4 test fixture: a bridge in a temp copy with five squad sheets, a fake LLM and a captured log."""
import json, os, shutil, sys, tempfile, threading, time, types
SRC = os.environ.get("SQUADCHATTER_HOME") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv34_")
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

LOG = []
_orig_log = B.log
def _log(msg):
    LOG.append(str(msg)); _orig_log(msg)
B.log = _log

sq = os.path.join(HOME, "squad")
for fn in os.listdir(sq):
    if fn.endswith(".json") and not fn.startswith("slot"):
        os.remove(os.path.join(sq, fn))
def sheet(name, slot, talk, extra=None):
    d = {"enabled": True, "name": name, "aliases": [name.lower()], "slot": slot, "talkativeness": talk,
         "personality": "x", "voice_examples": ["hi"], "interests": []}
    d.update(extra or {})
    json.dump(d, open(os.path.join(sq, name.lower() + ".json"), "w"))
for i, (n, t) in enumerate([("Kade", 60), ("Rinonana", 55), ("Scarlet", 50), ("Raimbaud", 50), ("Nhaja", 50)], 1):
    sheet(n, i, t, {"backstory": "Raimbaud is Rinonana's old friend."} if n == "Rinonana" else None)
cfgp = os.path.join(HOME, "config.json")
cfg = json.load(open(cfgp)); cfg["require_in_party"] = True; cfg["forever_sync"]["enabled"] = False
cfg["mode"] = "ai"; cfg["chance"] = 0; cfg["chime_chance"] = 0; cfg["idle_chatter_seconds"] = 0
cfg["reply_delay_seconds"] = 0.05
json.dump(cfg, open(cfgp, "w"))

br = B.Bridge(types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=3, max_seconds=0))
CALLS = []          # (member, system, user, num_predict)
REPLY = {"fn": lambda who, user: "Aye."}
TRUNC = {"on": False}
def fake_chat(msgs, num_predict=None, quiet=False):
    import re
    who = re.search(r"Reply as (\w+):", msgs[-1]["content"]).group(1)
    CALLS.append((who, msgs[0]["content"], msgs[-1]["content"], num_predict))
    return REPLY["fn"](who, msgs[-1]["content"])
br.llm.chat = fake_chat
threading.Thread(target=br.scheduler_loop, daemon=True).start()
inbox = os.path.join(HOME, "bridge", "inbox.txt")
def lines():
    if not os.path.exists(inbox): return []
    return [l.rstrip("\n").split("\t") for l in open(inbox, encoding="utf-8") if l.strip() and not l.startswith("#")]
def flush():
    end = time.time() + 12
    while time.time() < end:
        with br.sched_cv:
            empty = not br.sched
        if empty: break
        time.sleep(0.05)
    time.sleep(0.25)
def since(n):
    flush()
    return [(p[0], p[1], p[2]) for p in lines()[n:] if p[0] in ("party", "emote")]
def chat(text, ch="party"):
    br.handle({"t": "chat", "ch": ch, "who": "Cassidy", "self": True, "text": text})
def hello(party, zone="Selbina", zid=248):
    br.handle({"t": "hello", "player": "Cassidy", "id": zid, "name": zone, "party": party})
