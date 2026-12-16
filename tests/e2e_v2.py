"""v2 end-to-end: real Lua addon (mocked Ashita incl. packets/entities) + real bridge + mock Ollama."""
import json, os, shutil, subprocess, sys, time, tempfile, threading
sys.path.insert(0, os.path.dirname(__file__))
import mock_ollama
from lupa.luajit21 import LuaRuntime

SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv2_")
DST = os.path.join(TMP, "Ashita", "addons", "squadchatter")
os.makedirs(os.path.join(TMP, "server", "modules", "kingdom", "time_mage"))
open(os.path.join(TMP,"server","modules","kingdom","time_mage","shops.lua"),"w").close()
shutil.copytree(os.path.join(SRC, "..", "fixture", "pack"), os.path.join(TMP,"Ashita","squadchatter-packs","altonis"))
shutil.copytree(SRC, DST)
srv = mock_ollama.start(); port = srv.server_address[1]
cfgp = os.path.join(DST, "config.json")
cfg = json.load(open(cfgp)); cfg["ollama"]["url"] = "http://127.0.0.1:%d" % port
cfg["chance"] = 100; cfg["ambient_cooldown_seconds"] = 0; cfg["idle_chatter_seconds"] = 0; cfg["chime_chance"] = 0
cfg["scene_line_gap_seconds"] = 0.3; cfg["reply_delay_seconds"] = 0.05
cfg["guests"]["chime_chance"] = 0
cfg["native_squad_ignore"] = ["^\\(Kade\\) (Following|Engaging)"]
json.dump(cfg, open(cfgp, "w"), indent=2)

lua = LuaRuntime(unpack_returned_tuples=True)
printed, injected = [], []
lua.execute(r"""
bit = require('bit')
struct = {}
function struct.unpack(fmt, s, pos)
  local vals = {}
  local p = pos
  for c in fmt:gmatch('.') do
    if c == 'H' then vals[#vals+1] = s:byte(p) + s:byte(p+1)*256; p = p + 2
    elseif c == 'b' then vals[#vals+1] = s:byte(p); p = p + 1 end
  end
  return table.unpack(vals)
end
ENTS = {}
function GetEntity(i) return ENTS[i] end
function set_ent(i, name, sid, dist)
  ENTS[i] = { Name = name, ServerId = sid, Distance = dist * dist }
end
function del_ent(i) ENTS[i] = nil end
function set_dist(i, d) if ENTS[i] then ENTS[i].Distance = d * d end end
function setup(path, cb_inject, cb_print)
  addon = { path = path }
  print = cb_print
  local handlers = {}
  ashita = { events = { register = function(ev, name, fn) handlers[ev] = fn end },
             fs = { exists = function(p) return true end, create_dir = function(p) end } }
  _handlers = handlers
  _state = { zone = 230, lvl = 20 }
  AshitaCore = {
    GetChatManager = function() return { AddChatMessage = function(self, mode, ind, msg) cb_inject(mode, msg) end } end,
    GetResourceManager = function() return { GetString = function(self, t, id) return nil end } end,
    GetMemoryManager = function() return {
      GetParty = function() return {
        GetMemberName = function(self, i) if i == 0 then return 'Cassidy' elseif i == 1 then return 'Kade' end return '' end,
        GetMemberIsActive = function(self, i) return (i <= 1) and 1 or 0 end,
        GetMemberZone = function(self, i) return _state.zone end,
      } end,
      GetPlayer = function() return { GetMainJob = function() return 5 end, GetMainJobLevel = function() return _state.lvl end,
                                      GetSubJob = function() return 1 end, GetSubJobLevel = function() return 10 end } end,
    } end,
  }
end
function fire(ev, e) return _handlers[ev](e) end
function set_zone(z) _state.zone = z end
""")
lua.globals().SQUADCHATTER_CLOCK = lambda: time.time()
lua.globals().setup(DST, lambda mode, msg: injected.append((mode, msg)), lambda m: printed.append(str(m)))
lua.execute("dofile(...)", os.path.join(DST, "squadchatter.lua"))
G = lua.globals(); fire = G.fire
fire("load", None)

def text(mode, msg, inj=False):
    fire("text_in", lua.table(mode=mode, message=msg, injected=inj, blocked=False, indent=False))
def tick(n=1, wait=0.3):
    for _ in range(n):
        time.sleep(wait); fire("d3d_present", None)
def cmd(c):
    fire("command", lua.table(command=c, blocked=False, mode=1, injected=False))
def talk_npc(idx):
    # outgoing 0x01A: Target(4) TargetIndex(2 @0x08) Category(2 @0x0A)
    data = bytes(4) + (1234).to_bytes(4, "little") + idx.to_bytes(2, "little") + (0).to_bytes(2, "little") + bytes(4)
    fire("packet_out", lua.table(id=0x1A, data=data, injected=False, blocked=False))

bridge = subprocess.Popen([sys.executable, os.path.join(DST, "squadchatter_bridge.py"), "--home", DST, "--seed", "1"],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
blog = []
threading.Thread(target=lambda: [blog.append(l.rstrip()) for l in bridge.stdout], daemon=True).start()
time.sleep(1.5)
fails = []
def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, "" if cond else extra)
    if not cond: fails.append(name)
def slog(): return open(os.path.join(DST, "story", "session_log.md")).read()

tick(6, 0.4)
check("bridge connected", any("Tale keeper connected" in p for p in printed), printed)

# --- style
cmd("/sc style mmo"); tick(4)
check("/sc style mmo saved globally", json.load(open(cfgp))["style"] == "mmo")
cmd("/sc style Kade fantasy"); tick(4)
check("/sc style Kade fantasy saved to sheet", json.load(open(os.path.join(DST, "squad", "kade.json"))).get("style") == "fantasy")
n = len(mock_ollama.REQUESTS)
text(5, "(Cassidy) Kade, ready to fight?"); tick(8)
reqs = mock_ollama.REQUESTS[n:]
sysmsg = reqs[-1]["messages"][0]["content"] if reqs else ""
check("per-member style override used in prompt (fantasy)", "TALK STYLE: fantasy" in sysmsg, sysmsg[:200])
cmd("/sc style Kade default"); tick(3)
n = len(mock_ollama.REQUESTS)
text(5, "(Cassidy) Kade, ready to fight?"); tick(8)
reqs = mock_ollama.REQUESTS[n:]
sysmsg = reqs[-1]["messages"][0]["content"] if reqs else ""
check("global mmo style used after reset", "TALK STYLE: fellow MMO player" in sysmsg, sysmsg[:200])

# --- native ignore
before = slog()
text(13, "(Kade) Following you now")   # matches ignore pattern
text(13, "(Kade) ordinary squad line")
tick(4)
after = slog()
check("native squad line matching pattern ignored", "Following you now" not in after)
check("non-matching squad line still logged", "ordinary squad line" in after)

# --- guests: talk to Moogli
G.set_ent(0x410, "Moogli", 555, 3.0)
n0 = len(injected)
talk_npc(0x410)
tick(4)
cmd("/sc guests"); tick(4)
check("guest Moogli joined after talking (listed)", any(p.find("Moogli - known") >= 0 for p in printed), [p for p in printed if "guest" in p.lower()])
check("guest greeting is a say-style NPC line", any(m == 9 and msg.startswith("Moogli : ") for m, msg in injected[n0:]), injected[n0:])

# player addresses guest by name in say
n1 = len(injected)
text(1, "Cassidy : Moogli, what do you sell?")  # outgoing say
tick(8)
check("guest replies when addressed (say style, not party)", any(m == 9 and msg.startswith("Moogli : ") for m, msg in injected[n1:]) and not any(m == 13 and "Moogli" in msg for m, msg in injected[n1:]), injected[n1:])

# range: walk away
G.set_dist(0x410, 40.0)
tick(8, 0.5)
cmd("/sc guests"); tick(4)
check("guest dropped after leaving range", any("No guests right now" in p for p in printed[-4:]), printed[-4:])

# generic NPC
G.set_ent(0x420, "Zaldon", 777, 2.0)
talk_npc(0x420); tick(4)
cmd("/sc guests"); tick(3)
check("unknown NPC becomes generic guest", any("Zaldon - generic" in p for p in printed[-4:]), printed[-4:])
G.del_ent(0x420); tick(10, 0.5)
cmd("/sc guests"); tick(3)
check("guest dropped when entity disappears", any("No guests right now" in p for p in printed[-4:]), printed[-4:])

# manual add/drop
cmd("/sc guest add Nomadi"); tick(4)
cmd("/sc guests"); tick(3)
check("/sc guest add", any("Nomadi - known" in p for p in printed[-4:]), printed[-4:])
cmd("/sc guest drop Nomadi"); tick(3)
cmd("/sc guests"); tick(3)
check("/sc guest drop", any("No guests right now" in p for p in printed[-4:]), printed[-4:])

# say NPC by name brings sheet guest in (name-based)
n2 = len(injected)
text(1, "Cassidy : Nomadi, when does the ship sail?"); tick(8)
check("addressing known guest by name in say brings it in", any(m == 9 and msg.startswith("Nomadi : ") for m, msg in injected[n2:]), injected[n2:])

# NPC dialogue line logged as low weight
text(150, "Nomadi : Welcome to Port Altonis, kupo!"); tick(3)
import re
m = re.findall(r"w([\d.]+) \| (\w) \| Nomadi: Welcome to Port Altonis", slog())
check("NPC say line logged low-weight, not player-involved", m and float(m[-1][0]) <= 0.2 and m[-1][1] == "A", m)

# guest line weights: story false -> <= 0.35
mw = [float(x) for x in re.findall(r"w([\d.]+) \| \w \| Moogli: Sounds good", slog())]
check("guest lines are low weight (<=0.35) when story:false", mw and max(mw) <= 0.35, mw)

# zone change drops guests
G.set_zone(248); tick(5)
cmd("/sc guests"); tick(3)
check("zone change drops guests", any("No guests right now" in p for p in printed[-4:]), printed[-4:])

fire("unload", None); time.sleep(0.5)
bridge.terminate(); time.sleep(0.5)
print("\n--- bridge log tail ---"); print("\n".join(blog[-40:]))
print("RESULT:", "ALL PASS" if not fails else "FAILS: %s" % fails)
