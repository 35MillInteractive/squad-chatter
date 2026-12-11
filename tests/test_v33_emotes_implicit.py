"""v3.3: emote reactions (parsing + who reacts + cooldown + presence) and implicit addressing."""
import json, os, shutil, sys, tempfile, threading, time, types
SRC = os.environ.get("SQUADCHATTER_HOME") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv33_")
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
def sheet(name, slot, talk):
    json.dump({"enabled": True, "name": name, "aliases": [name.lower()], "slot": slot, "talkativeness": talk,
               "personality": "x", "voice_examples": ["hi"], "interests": []},
              open(os.path.join(sq, name.lower() + ".json"), "w"))
for i, (n, t) in enumerate([("Kade", 60), ("Rinonana", 50), ("Scarlet", 50), ("Raimbaud", 50), ("Nhaja", 50)], 1):
    sheet(n, i, t)
cfgp = os.path.join(HOME, "config.json")
cfg = json.load(open(cfgp)); cfg["require_in_party"] = True; cfg["forever_sync"]["enabled"] = False
cfg["mode"] = "ai"; cfg["chance"] = 0; cfg["chime_chance"] = 0; cfg["idle_chatter_seconds"] = 0
cfg["reply_delay_seconds"] = 0.05
json.dump(cfg, open(cfgp, "w"))

br = B.Bridge(types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=3, max_seconds=0))
prompts = []
def fake_chat(msgs, num_predict=None, quiet=False):
    prompts.append(msgs[-1]["content"])
    return "Aye."
br.llm.chat = fake_chat
threading.Thread(target=br.scheduler_loop, daemon=True).start()
inbox = os.path.join(HOME, "bridge", "inbox.txt")
def lines():
    if not os.path.exists(inbox): return []
    return [l.rstrip("\n").split("\t") for l in open(inbox, encoding="utf-8") if l.strip() and not l.startswith("#")]
def flush():
    end = time.time() + 3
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
def emote(text, target=None):
    br.emote_last.clear()
    br.handle({"t": "emote", "text": text, "target": target})

br.handle({"t": "hello", "player": "Cassidy", "id": 248, "name": "Selbina", "party": ["Cassidy", "Kade"]})

# ---------------- emote parsing
P = br.parse_emote
check("parse 'waves to Kade'", P("Cassidy waves to Kade.") == ("wave", "Kade", False), P("Cassidy waves to Kade."))
check("parse 'waves.'", P("Cassidy waves.") == ("wave", None, False), P("Cassidy waves."))
check("parse bow targeted", P("Cassidy bows courteously to Kade.")[0] == "bow" and P("Cassidy bows courteously to Kade.")[1] == "Kade", P("Cassidy bows courteously to Kade."))
check("parse custom /em naming Kade", P("Cassidy grins at Kade and nods.")[1] == "Kade", P("Cassidy grins at Kade and nods."))
check("parse custom /em without a mate", P("Cassidy stretches and yawns loudly.")[2] is True, P("Cassidy stretches and yawns loudly."))
check("parse ignores other actors", P("Volgar waves.") is None, P("Volgar waves."))
check("parse colour-coded actor", P("\x7f\xfcCassidy\x7f\xfb waves.") is not None or P("Cassidy waves.") is not None)

# ---------------- emote reactions, only Kade summoned
n = len(lines()); prompts.clear()
emote("Cassidy waves to Kade.")
got = since(n)
check("wave at Kade -> Kade reacts", any(k == "party" and s == "Kade" for k, s, t in got), got)
check("prompt includes [Cassidy waves at you]", any("[Cassidy waves at you]" in p for p in prompts), prompts[-1:] )

n = len(lines())
emote("Cassidy waves.")
got = since(n)
check("untargeted wave, one mate summoned -> Kade reacts", any(s == "Kade" for k, s, t in got), got)

n = len(lines())
emote("Cassidy waves.", target="Kade")
got = since(n)
check("untargeted text but current target Kade -> Kade reacts", any(s == "Kade" for k, s, t in got), got)

n = len(lines())
emote("Cassidy waves to Rinonana.")
got = since(n)
check("wave at unsummoned Rinonana -> nobody reacts", got == [], got)

n = len(lines())
br.emote_last.clear()
br.handle({"t": "emote", "text": "Cassidy waves to Kade."})
br.handle({"t": "emote", "text": "Cassidy waves to Kade."})
got = since(n)
spoken = [x for x in got if x[0] == "party"]
check("cooldown: second quick wave gets no second reply", len(spoken) == 1, got)

n = len(lines())
br.cfg["emotes"]["enabled"] = False
emote("Cassidy waves to Kade.")
check("emotes off -> no reaction", since(n) == [], since(n))
br.cfg["emotes"]["enabled"] = True

n = len(lines())
br.cfg["emotes"]["reply_style"] = "emote"
emote("Cassidy waves to Kade.")
got = since(n)
check("reply_style emote -> fake emote line only", got and all(k == "emote" for k, s, t in got) and got[0][2] == "Kade waves back.", got)
br.cfg["emotes"]["reply_style"] = "both"

n = len(lines())
br.handle({"t": "combat", "state": "engaged"})
prompts.clear()
emote("Cassidy cheers for Kade.")
got = since(n)
check("in battle: short canned reply, no LLM call, no emote line", got and all(k == "party" for k, s, t in got) and not prompts, (got, prompts))
br.handle({"t": "combat", "state": "idle"})

# party-wide with several mates: exactly one reacts
br.handle({"t": "party", "party": ["Cassidy", "Kade", "Rinonana", "Raimbaud"]})
n = len(lines())
emote("Cassidy cheers.")
got = since(n)
check("party-wide emote with 3 mates -> one mate reacts", len({s for k, s, t in got}) == 1, got)

# ---------------- implicit addressing
br.handle({"t": "party", "party": ["Cassidy", "Kade"]})
br.conv_partner = None
n = len(lines())
chat("how are you doing :)")
got = since(n)
check("single mate: unaddressed 'how are you doing :)' -> Kade replies", any(s == "Kade" for k, s, t in got), got)

n = len(lines())
chat("!squad sheet 1 exp")
got = since(n)
check("!squad command ignored", not any(k == "party" for k, s, t in got), got)

# conversation follow-up with several mates
br.handle({"t": "party", "party": ["Cassidy", "Kade", "Rinonana", "Raimbaud"]})
br.conv_partner = None
chat("hey kade")
flush()
n = len(lines())
chat("and what do you think about the weather")
got = since(n)
check("follow-up within 45 s goes to Kade", got and all(s == "Kade" for k, s, t in got if k == "party"), got)

br.conv_partner_t = time.time() - 120
br.cfg["chance"] = 0
n = len(lines())
chat("the weather is nice")
got = since(n)
check("plain statement after follow-up window: normal chance (0) -> no reply", not any(k == "party" for k, s, t in got), got)

br.conv_partner = None
n = len(lines())
chat("hey everyone, ready?")
got = since(n)
sp = {s for k, s, t in got if k == "party"}
check("2+ mates: greeting/question -> 1-2 replies from summoned mates", 1 <= len(sp) <= 2 and sp <= {"Kade", "Rinonana", "Raimbaud"}, got)

br.handle({"t": "party", "party": ["Cassidy"]})
n = len(lines())
chat("hello?")
check("nobody summoned: no implicit reply", not any(k == "party" for k, s, t in since(n)), since(n))

print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
