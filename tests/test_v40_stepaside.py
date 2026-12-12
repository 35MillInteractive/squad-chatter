"""v4.0: when Forever 0.4.22 squad chat is on, this pack does not speak in party.

Forever's switch is rates.json squad_chat (default true). squad_chat_written true is still
Forever's chat (canned lines). The sidecar process is squad_chat.py. Mate lines show up in
party chat, not say. Guests, narration, and the linkshell are not that channel.
"""
import json, os, shutil, sys, tempfile, types
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv40_")
GAME = os.path.join(TMP, "Game")
HOME = os.path.join(GAME, "Ashita", "addons", "squadchatter")
os.makedirs(os.path.join(GAME, "server"))
shutil.copytree(SRC, HOME)
sys.path.insert(0, HOME)
import squadchatter_bridge as B
import forever_sync as F
F.process_running = lambda *a, **k: False   # this test decides the sidecar itself
B.HOME = HOME
fails = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x)
    if not c: fails.append(n)

# The keys Forever 0.4.22 writes (launcher_core.RATE_DEFAULTS / launcher_settings).
check("reader sees squad_chat and squad_chat_written",
      F.read_squad_rates.__doc__ and "squad_chat_written" in F.read_squad_rates.__doc__)
rates = os.path.join(GAME, "rates.json")
json.dump({"squad_chat": True, "squad_chat_written": False}, open(rates, "w"))
got = F.read_squad_rates(GAME, "rates.json")
check("rates.json squad_chat true, written false", got == {"squad_chat": True, "squad_chat_written": False}, got)
json.dump({"squad_chat": True, "squad_chat_written": True}, open(rates, "w"))
check("written lines still report squad_chat on", F.read_squad_rates(GAME, "rates.json")["squad_chat"] is True
      and F.read_squad_rates(GAME, "rates.json")["squad_chat_written"] is True)

mates = os.path.join(GAME, "squad-chat", "mates")
os.makedirs(mates)
json.dump({"name": "Kade", "talkativeness": 1.0, "personality": "Steady.", "voice": "Low.",
           "chat_examples": ["Stay close."]}, open(os.path.join(mates, "kade.json"), "w"))
os.makedirs(os.path.join(GAME, "squad-data"))
json.dump({}, open(os.path.join(GAME, "squad-data", "squad_greetings_user.json"), "w"))

args = types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=1, max_seconds=0)
def bridge():
    return B.Bridge(args)

def inbox(br):
    p = os.path.join(HOME, "bridge", "inbox.txt")
    try:
        return open(p, encoding="utf-8").read()
    except OSError:
        return ""

def reset_inbox():
    p = os.path.join(HOME, "bridge", "inbox.txt")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").close()

br = bridge()
br.party = ["Hero", "Kade"]
br.party_seen = True
br.player = "Hero"
check("squad_chat true => Forever owns party", br.party_step_aside() and br.fsync.owns_party(), br.fsync.summary())
check("written flag recorded", br.fsync.native_written is True, br.fsync.native_why)
reset_inbox()
br.raw_emit("party", "Kade", "Stay behind me.")
br.raw_emit("emote", "Kade", "Kade waves back.")
br.raw_emit("say", "Moogli", "Kupo!")
br.raw_emit("narr", "", "Gulls wheel overhead.")
br.raw_emit("ls14", "Tarry", "<Tarry> Anyone for a camp?")
box = inbox(br)
check("mate party line not sent", "(step aside" in box or "Kade" not in box.split("say\t")[0], box)
check("no party row in the inbox", "\nparty\t" not in ("\n" + box) and not box.startswith("party\t"), box)
check("no emote row in the inbox", "\nemote\t" not in ("\n" + box) and not box.startswith("emote\t"), box)
check("guest say still sent", "say\tMoogli\tKupo!" in box, box)
check("narration still sent", "narr\t\tGulls wheel overhead." in box, box)
check("linkshell still sent", "ls14\tTarry\t" in box, box)

reset_inbox()
br.handle({"t": "chat", "ch": "party", "who": "Hero", "self": True, "text": "hey how are yall doing today"})
box = inbox(br)
check("player party line does not make a mate answer", "party\t" not in box, box)

reset_inbox()
br.handle({"t": "chat", "ch": "party", "who": "Kade", "self": False, "text": "We're good."})
check("Forever's party line is not treated as the player", br.native_say_line({"ch": "party", "who": "Kade", "self": False, "text": "We're good."}) is True)
check("that line did not make us speak", "party\t" not in inbox(br))

reset_inbox()
br.handle({"t": "emote", "text": "Hero waves to Kade.", "target": "Kade"})
check("emote reaction is not sent while Forever owns party", "emote\t" not in inbox(br) and "party\t" not in inbox(br), inbox(br))

# Switch off: the pack may speak in party again. Process is not running.
json.dump({"squad_chat": False, "squad_chat_written": False}, open(rates, "w"))
br2 = bridge()
br2.party = ["Hero", "Kade"]
br2.party_seen = True
br2.player = "Hero"
check("squad_chat false and sidecar not running => pack may speak", not br2.party_step_aside(), br2.fsync.summary())
reset_inbox()
br2.raw_emit("party", "Kade", "Stay behind me.")
check("party line is sent when Forever chat is off", "party\tKade\tStay behind me." in inbox(br2), inbox(br2))

# A running sidecar owns party even if the switch says off.
br2.fsync.process_state = lambda: True
br2.fsync._apply_native(False)
check("running squad_chat.py owns party even if the switch is off", br2.fsync.owns_party() and "running" in br2.fsync.native_why, br2.fsync.native_why)

# Explicit override, the test hatch.
json.dump({"squad_chat": True, "squad_chat_written": False}, open(rates, "w"))
cfgp = os.path.join(HOME, "config.json")
cfg = json.load(open(cfgp))
cfg.setdefault("forever_sync", {})["native_ai_chat"] = "off"
json.dump(cfg, open(cfgp, "w"))
br3 = bridge()
check("native_ai_chat off override => pack may speak", not br3.party_step_aside(), br3.fsync.summary())

print("RESULT:", "ALL PASS" if not fails else "FAILED: %s" % fails)
sys.exit(1 if fails else 0)
