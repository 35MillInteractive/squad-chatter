"""v4.3.5: a real linkshell line never reaches the squad: no reply, no message, no memory, no command. Party and say still do."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "test_v3_ls.py"), encoding="utf-8").read()
cut = src.index("# ---------------------------------------------------------------- v2 config / sheets backward compat")
__file__ = os.path.join(HERE, "test_v3_ls.py")
exec(compile(src[:cut], "test_v3_ls.py", "exec"))      # its bridge, helpers and mock model
del fails[:]
spoken, notes, msgs = [], [], []
real_says, real_note = br.player_says, br.notebook_chat
br.player_says = lambda *a, **k: spoken.append((a, k))
br.notebook_chat = lambda t: notes.append(t) or False
br.say_sys = lambda t, *a, **k: msgs.append(t)
n = len(br.mem.entries); out.clear()
for me in (True, False):
    for text in ("so i was not aware Xiris gets updates lol", "Kade, follow me everyone", "!command", ""):
        br.on_chat({"ch": "ls", "self": me, "who": "Cassidy" if me else "Lennart", "text": text})
check("v435 linkshell: squad hears nothing", not spoken and not notes, (spoken, notes))
check("v435 linkshell: nothing said, nothing remembered", not msgs and not out and len(br.mem.entries) == n, (msgs, out))
for ch in ("party", "say"):
    br.on_chat({"ch": ch, "self": True, "who": "Cassidy", "text": "hello squad"})
check("v435 party and say still reach the squad", len(spoken) == 2 and len(notes) == 2, (spoken, notes))
br.player_says, br.notebook_chat = real_says, real_note
br.active_members = lambda *a, **k: []
br.cfg["mode"] = "mixed"; br.mode = lambda *a, **k: "mixed"; br.party_step_aside = lambda *a, **k: False; br.scene_end = 0
br.on_chat({"ch": "ls", "self": True, "who": "Cassidy", "text": "its worth it and pretty easy :)"})
check("v435 no squad on: the linkshell brings no warning", not any("No enabled squad" in m for m in msgs), msgs)
br.on_chat({"ch": "party", "self": True, "who": "Cassidy", "text": "hey everyone"})
check("v435 no squad on: party chat still explains it", any("No enabled squad" in m for m in msgs), msgs)
print("RESULT v435:", "ALL PASS" if not fails else "FAILED: %s" % fails)
sys.exit(1 if fails else 0)
