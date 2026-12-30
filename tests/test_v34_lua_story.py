"""v3.4 Lua: the real addon forwards quest/mission log (0x056) and weather (0x057) packets, deduped, and the bridge decodes what it sends."""
import time
import json, os, shutil, sys, tempfile
from lupa.luajit21 import LuaRuntime
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv34lua_")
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
launches = []
G.ashita.misc = lua.table(execute=lambda *args: launches.append(args))
G.fire("load", None)
if os.name == "nt":
    check("PLAY uses the installed app once", launches == [(os.path.join(DST, "SquadChatter.exe"), "--play", 7)], launches)
    with open(os.path.join(DST, "app_settings.json"), "w") as prefs:
        json.dump({"start_on_play": False}, prefs)
    G.fire("load", None)
    check("PLAY respects opt-out", len(launches) == 1)
def text(mode, msg):
    G.fire("text_in", lua.table(mode=mode, message=msg, injected=False, blocked=False, indent=False))
def tick(n=3):
    import time
    for _ in range(n):
        time.sleep(0.3); G.fire("d3d_present", None)
tick()
print("ERR", G.FIRE_ERR)
def packet(pid, size, fields):
    b = bytearray(size)
    b[0] = pid & 0xFF
    for off, (v, n) in fields.items():
        b[off:off + n] = int(v).to_bytes(n, "little")
    return bytes(b)
def feed(pid, raw):
    G.fire("packet_in", lua.table(id=pid, data=raw, injected=False, blocked=False, size=len(raw)))
# 0x056 type 0xFFFF: nation 0 (Sandy) @0x04, Sandy mission 5 @0x08; type @0x24
q = packet(0x56, 0x40, {0x04: (0, 4), 0x08: (5, 4), 0x0C: (0xFFFF, 4), 0x10: (0xFFFF, 4), 0x24: (0xFFFF, 2)})
done = bytearray(0x40); done[0] = 0x56; done[0x24:0x26] = (0xD0).to_bytes(2, "little"); done[0x04] = 0b00011111
feed(0x56, q); feed(0x56, q); feed(0x56, bytes(done))        # duplicate packet must not be sent twice
feed(0x57, packet(0x57, 0x20, {0x04: (725, 4), 0x08: (6, 1)})); feed(0x57, packet(0x57, 0x20, {0x04: (726, 4), 0x08: (6, 1)}))
feed(0x57, packet(0x57, 0x20, {0x04: (900, 4), 0x08: (12, 1)}))
tick(4)
out = os.path.join(DST, "bridge", "outbox.jsonl")
evs = [json.loads(l) for l in open(out) if l.strip()] if os.path.exists(out) else []
ql = [e for e in evs if e.get("t") == "qlog"]
wx = [e for e in evs if e.get("t") == "weather"]
check("0x056 forwarded as qlog with ptype and hex", len(ql) == 2 and {e["ptype"] for e in ql} == {0xFFFF, 0xD0}, ql)
check("duplicate 0x056 not re-sent", sum(1 for e in ql if e["ptype"] == 0xFFFF) == 1)
check("qlog hex is the 32 bytes from 0x04", all(len(e["hex"]) == 64 for e in ql), [len(e["hex"]) for e in ql])
check("0x057 forwarded with weather id and vana time", any(e["id"] == 6 and e["tp"] == 725 for e in wx), wx)
check("weather deduped within a Vana'diel hour, new weather sent", len(wx) == 2 and wx[-1]["id"] == 12, wx)
check("addon version bumped", "4.3.6" in open(os.path.join(DST, "squadchatter.lua")).read().split("addon.version")[1][:20])
check("help mentions /sc story", "/sc story" in open(os.path.join(DST, "squadchatter.lua")).read())
# bridge decodes exactly what the addon sent
sys.path.insert(0, SRC)
import talekeeper as TK
sl = TK.StoryLog(os.path.join(SRC, "data", "story_names.json"), os.path.join(TMP, "p.json"))
for e in ql: sl.ingest(e["ptype"], e["hex"])
check("bridge decodes the addon's packets (nation, current mission, completed)", sl.nation == "sandoria" and sl.cur_m.get("sandoria") == 5 and sl.done_m.get("sandoria") == {0, 1, 2, 3, 4}, (sl.nation, sl.cur_m, sl.done_m))
print("ERR", G.FIRE_ERR)
print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
