"""v3.3 Lua: the real addon forwards emote chat lines (modes 7/15) with the current target, and prints fake emote lines."""
import time
import json, os, shutil, sys, tempfile
from lupa.luajit21 import LuaRuntime
SRC = os.environ.get("SQUADCHATTER_HOME") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv33lua_")
DST = os.path.join(TMP, "squadchatter")
shutil.copytree(SRC, DST)
fails = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x)
    if not c: fails.append(n)
lua = LuaRuntime(unpack_returned_tuples=True)
printed, injected = [], []
lua.execute(r"""
bit = require('bit')
ENTS = {}
function GetEntity(i) return ENTS[i] end
function setup(path, cb_inject, cb_print)
  addon = { path = path }
  print = cb_print
  local handlers = {}
  ashita = { events = { register = function(ev, name, fn) handlers[ev] = fn end },
             fs = { exists = function(p) return true end, create_dir = function(p) end } }
  _handlers = handlers
  _state = { target = 0 }
  AshitaCore = {
    GetChatManager = function() return { AddChatMessage = function(self, mode, ind, msg) cb_inject(mode, msg) end } end,
    GetResourceManager = function() return { GetString = function(self, t, id) return nil end } end,
    GetMemoryManager = function() return {
      GetParty = function() return {
        GetMemberName = function(self, i) if i == 0 then return 'Cassidy' elseif i == 1 then return 'Kade' end return '' end,
        GetMemberIsActive = function(self, i) return (i <= 1) and 1 or 0 end,
        GetMemberZone = function(self, i) return 248 end,
        GetMemberServerId = function(self, i) return 100 + i end,
        GetMemberTP = function(self, i) return 0 end,
      } end,
      GetTarget = function() return {
        GetIsSubTargetActive = function(self) return 0 end,
        GetTargetIndex = function(self, slot) return _state.target end,
      } end,
      GetPlayer = function() return { GetMainJob = function() return 5 end, GetMainJobLevel = function() return 20 end,
                                      GetSubJob = function() return 1 end, GetSubJobLevel = function() return 10 end } end,
    } end,
  }
end
function fire(ev, e) local ok, err = pcall(_handlers[ev], e); if not ok then FIRE_ERR = tostring(err) end end
function set_target(i) _state.target = i end
""")
lua.globals().SQUADCHATTER_CLOCK = lambda: time.time()
lua.globals().setup(DST, lambda mode, msg: injected.append((mode, msg)), lambda m: printed.append(str(m)))
lua.execute("dofile(...)", os.path.join(DST, "squadchatter.lua"))
G = lua.globals()
G.fire("load", None)
def text(mode, msg):
    G.fire("text_in", lua.table(mode=mode, message=msg, injected=False, blocked=False, indent=False))
def tick(n=3):
    import time
    for _ in range(n):
        time.sleep(0.3); G.fire("d3d_present", None)
tick()
print("ERR", G.FIRE_ERR)
ENTS = G.ENTS
ENTS[0x50] = lua.table(Name="Kade", ServerId=101, Distance=4)
G.set_target(0x50)
text(15, "Cassidy waves to Kade.")
text(7, "Cassidy bows.")
text(7, "Cassidy stretches and yawns.")
tick(4)
out = os.path.join(DST, "bridge", "outbox.jsonl")
evs = [json.loads(l) for l in open(out) if l.strip()] if os.path.exists(out) else []
em = [e for e in evs if e.get("t") == "emote"]
check("targeted emote (mode 15) forwarded with target", any(e["text"] == "Cassidy waves to Kade." and e.get("target") == "Kade" for e in em), em)
check("untargeted emote (mode 7) forwarded", any(e["text"] == "Cassidy bows." for e in em), em)
check("custom /em forwarded", any(e["text"] == "Cassidy stretches and yawns." for e in em), em)
check("emotes are not sent as chat", not any(e.get("t") == "chat" and "waves" in str(e.get("text")) for e in evs), evs)

inbox = os.path.join(DST, "bridge", "inbox.txt")
with open(inbox, "a") as f:
    f.write("emote\tKade\tKade waves back.\n")
tick(4)
check("fake emote line printed in emote mode", any(m == 7 and msg == "Kade waves back." for m, msg in injected), injected)
print("ERR", G.FIRE_ERR)
print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
