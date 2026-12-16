"""
End-to-end test on the box:
  LuaJIT (via lupa) runs the real squadchatter.lua against a mocked Ashita API,
  the real Python bridge runs as a subprocess against a mock Ollama.
"""
import json, os, shutil, subprocess, sys, time, tempfile
sys.path.insert(0, os.path.dirname(__file__))
import mock_ollama
from lupa.luajit21 import LuaRuntime

SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="sctest_")
DST = os.path.join(TMP, "squadchatter")
shutil.copytree(SRC, DST)
srv = mock_ollama.start()
port = srv.server_address[1]

cfgp = os.path.join(DST, "config.json")
cfg = json.load(open(cfgp)); cfg["ollama"]["url"] = "http://127.0.0.1:%d" % port
cfg["chance"] = 100; cfg["ambient_cooldown_seconds"] = 0; cfg["idle_chatter_seconds"] = 0; cfg["chime_chance"] = 0
cfg["scene_line_gap_seconds"] = 0.3; cfg["reply_delay_seconds"] = 0.05
json.dump(cfg, open(cfgp, "w"), indent=2)

lua = LuaRuntime(unpack_returned_tuples=True)
printed, injected = [], []
lua.execute("""
function setup(path, cb_inject, cb_print)
  addon = { path = path }
  print = cb_print
  local handlers = {}
  ashita = { events = { register = function(ev, name, fn) handlers[ev] = fn end },
             fs = { exists = function(p) return true end, create_dir = function(p) end } }
  _handlers = handlers
  local state = { zone = 0, lvl = 20 }
  _state = state
  AshitaCore = {
    GetChatManager = function() return { AddChatMessage = function(self, mode, ind, msg) cb_inject(mode, msg) end } end,
    GetResourceManager = function() return { GetString = function(self, t, id) return nil end } end,
    GetMemoryManager = function() return {
      GetParty = function() return {
        GetMemberName = function(self, i) if i == 0 then return 'Cassidy' elseif i == 1 then return 'Kade' end return '' end,
        GetMemberIsActive = function(self, i) return (i <= 1) and 1 or 0 end,
        GetMemberZone = function(self, i) return state.zone end,
      } end,
      GetPlayer = function() return { GetMainJob = function() return 5 end, GetMainJobLevel = function() return state.lvl end,
                                      GetSubJob = function() return 1 end, GetSubJobLevel = function() return 10 end } end,
    } end,
  }
end
function fire(ev, e) return _handlers[ev](e) end
function set_zone(z) _state.zone = z end
function set_lvl(l) _state.lvl = l end
""")
lua.globals().setup(DST, lambda mode, msg: injected.append((mode, msg)), lambda m: printed.append(str(m)))
lua.globals().SQUADCHATTER_CLOCK = lambda: time.time()
lua.execute("dofile(...)", os.path.join(DST, "squadchatter.lua"))
G = lua.globals()
fire = G.fire
fire("load", None)

def text(mode, msg, injected_flag=False):
    e = lua.table(mode=mode, message=msg, injected=injected_flag, blocked=False, indent=False)
    fire("text_in", e)

def tick(n=1, wait=0.3):
    for _ in range(n):
        time.sleep(wait)
        fire("d3d_present", None)

def cmd(c):
    e = lua.table(command=c, blocked=False, mode=1, injected=False)
    fire("command", e)
    return e.blocked

env = dict(os.environ)
bridge = subprocess.Popen([sys.executable, os.path.join(DST, "squadchatter_bridge.py"), "--home", DST, "--seed", "1"],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
import threading
blog = []
threading.Thread(target=lambda: [blog.append(l.rstrip()) for l in bridge.stdout], daemon=True).start()
time.sleep(1.5)
fails = []
def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, extra if not cond else "")
    if not cond: fails.append(name)

for __ in range(25):
    tick(1,0.4)
    if any('Tale keeper connected' in p for p in printed):
        break
check("hello / tale keeper connected sys line", any("Tale keeper connected" in p for p in printed), printed)

# 1. loop guard: injected text must not be re-captured
text(13, "(Kade) test line", True)
text(13, "(Kade) other line")   # not injected, but a squad-server line
# 2. player talks to Kade by name in party chat (mode 5 = outgoing party)
text(5, "(Cassidy) Kade, ready to fight the goblins?")
tick(8)
check("Kade replied in party style", any(m == 13 and msg.startswith("(Kade) ") for m, msg in injected), injected)
check("reply cleaned (no leading '(Kade)' duplicate)", all(not msg.startswith("(Kade) (Kade)") for m, msg in injected), injected)

# 3. mode switch + scripted scene via zone change
n0 = len(injected)
cmd("/sc mode script"); tick(4)
check("mode persisted to config.json", json.load(open(cfgp))["mode"] == "script")
G.set_zone(230); tick(3)   # first poll sets zone silently
G.set_zone(248); tick(16, 0.3)
joined = " | ".join(m for _, m in injected[n0:])
check("Selbina scene played (script mode)", "Selbina. Smells like salt" in joined, joined)
check("narration line injected", any(mode == 206 for mode, _ in injected))
# 4. NPC say-style line from scene via /sc play + keyword
n1 = len(injected)
text(5, "(Cassidy) I wonder if moogli is around")
tick(25, 0.3)
check("keyword scene: NPC line in say style", any(m == 9 and msg.startswith("Moogli : ") for m, msg in injected[n1:]), injected[n1:])

# 5. commands
cmd("/sc talk Kade chatty"); tick(4)
kade = json.load(open(os.path.join(DST, "squad", "kade.json")))
check("/sc talk persisted to sheet (chatty=80)", kade["talkativeness"] == 80, kade["talkativeness"])
cmd('/sc interest Kade "ships and the sea" 0.9 ship,sea'); tick(4)
kade = json.load(open(os.path.join(DST, "squad", "kade.json")))
check("/sc interest persisted", any(i["topic"] == "ships and the sea" and abs(i["weight"] - 0.9) < 1e-6 for i in kade["interests"]))
cmd("/sc mood Kade quiet"); tick(3)
kade = json.load(open(os.path.join(DST, "squad", "kade.json")))
check("/sc mood quiet => 25", kade["talkativeness"] == 25)
cmd("/sc note Cassidy promised to guard the Elder Moogle."); tick(3)
check("note saved", "Elder Moogle" in open(os.path.join(DST, "story", "notes.md")).read())
cmd("/sc mode ai"); tick(2)
n2 = len(injected)
cmd("/sc say hello everyone"); tick(10)
check("/sc say gets an AI reply from Kade (mode ai)", any(msg.startswith("(Kade)") for _, msg in injected[n2:]), injected[n2:])
cmd("/sc recap"); tick(6)
check("/sc recap prints", any("Previously" in p for p in printed) or any(m == 206 for m, _ in injected[n2:]))
cmd("/sc status"); tick(5)
check("/sc status answered by bridge", any("Mode ai" in p for p in printed), printed[-5:])
cmd("/sc who"); tick(4)
check("/sc who lists Kade", any(p.find("Kade -") >= 0 for p in printed))
# 6. event pipeline
text(0, "Cassidy defeats the Goblin Digger.")
text(0, "Cassidy attains level 21.")
tick(8)
# 7. silent member: only when addressed
cmd("/sc talk Kade silent"); tick(3)
n3 = len(injected)
text(5, "(Cassidy) what a lovely day for a walk"); tick(6)
check("silent Kade does not chime in uninvited", not any(msg.startswith("(Kade)") for _, msg in injected[n3:]))
text(5, "(Cassidy) Kade what do you think?"); tick(8)
check("silent Kade answers when addressed by name", any(msg.startswith("(Kade)") for _, msg in injected[n3:]), injected[n3:])

fire("unload", None)
time.sleep(0.5)
bridge.terminate(); time.sleep(0.5)
print("\n--- bridge log tail ---"); print("\n".join(blog[-25:]))
print("\n--- outbox sample ---")
ob = open(os.path.join(DST, "bridge", "outbox.jsonl")).read().splitlines()
for l in ob[:6]: print(l)
print("--- session_log.md ---"); print(open(os.path.join(DST, "story", "session_log.md")).read()[-900:])
print("--- nudge_log.md ---"); print(open(os.path.join(DST, "story", "nudge_log.md")).read() if os.path.exists(os.path.join(DST, "story", "nudge_log.md")) else "(none)")
print("ollama requests:", len(mock_ollama.REQUESTS))
print("RESULT:", "ALL PASS" if not fails else "FAILS: %s" % fails)
print("tmp:", TMP)
