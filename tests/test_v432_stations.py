"""v4.3.2 Lua: using a Mog Tent station tells the bridge nothing; real NPCs still join as guests; gold station lines stay out."""
import time
import json, os, shutil, sys, tempfile
from lupa.luajit21 import LuaRuntime
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv432_")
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
def packet(pid, size, fields):
    b = bytearray(size)
    b[0] = pid & 0xFF
    for off, (v, n) in fields.items():
        b[off:off + n] = int(v).to_bytes(n, "little")
    return bytes(b)
def feed(pid, raw):
    G.fire("packet_in", lua.table(id=pid, data=raw, injected=False, blocked=False, size=len(raw)))

ents = {0x701: "Hungry Hearth", 0x702: "Camp Desk", 0x703: "Geologist", 0x704: "Brewer", 0x705: "Cook", 0x706: "Blacksmith", 0x707: "Tanner",
        0x410: "Cook", 0x411: "Cid", 0x708: "Wandering Bard"}
for i, n in ents.items():
    G.ENTS[i] = lua.table(Name=n, ServerId=0x1000000 + i)
for i in ents:
    raw = bytearray(28); raw[0] = 0x1A; raw[8:10] = i.to_bytes(2, "little")
    G.fire("packet_out", lua.table(id=0x01A, data=bytes(raw), injected=False, blocked=False, size=28))
G.fire("text_in", lua.table(mode=5, message="\x1e\x45(Kade) Here you go: Potion. You have 5 points left.\x1e\x01", injected=True, blocked=False, indent=False))
tick(4)
out = os.path.join(DST, "bridge", "outbox.jsonl")
raw = open(out, encoding="utf-8").read() if os.path.exists(out) else ""
evs = [json.loads(l) for l in raw.splitlines() if l.strip()]
met = [(e["idx"], e["name"]) for e in evs if e.get("t") == "npc"]
check("only the real people became guests", met == [(0x410, "Cook"), (0x411, "Cid"), (0x708, "Wandering Bard")], met)
check("no station business in what the bridge hears", "Potion" not in raw and "Hungry" not in raw, raw[-400:])
check("no Lua error", G.FIRE_ERR is None, G.FIRE_ERR)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fails else 0)
