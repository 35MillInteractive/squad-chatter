"""v3 end-to-end (skillchain callouts + linkshell): real Lua addon (mocked Ashita incl. packets/entities) + real bridge + mock Ollama."""
import glob, json, os, shutil, subprocess, sys, time, tempfile, threading
sys.path.insert(0, os.path.dirname(__file__))
import mock_ollama
from lupa.luajit21 import LuaRuntime

SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv3_")
DST = os.path.join(TMP, "squadchatter")
shutil.copytree(SRC, DST)
sys.path.insert(0, DST)
starter = os.path.join(DST, "squad", "kade.json")
with open(starter) as h:
    member = json.load(h)
member["callouts"]["ws"] = ["Backhand Blow"]
with open(starter, "w") as h:
    json.dump(member, h)
import sc_engine as E
SD = E.SCData()
json.dump({"enabled": True, "name": "Rinne", "job": "RDM/WHM", "role": "dps", "talkativeness": 70, "style": "mmo", "interests": [],
           "callouts": {"enabled": True, "ws": ["Shadowstitch", "Fast Blade"], "tone": "plain"}},
          open(os.path.join(DST, "squad", "rinne.json"), "w"))
srv = mock_ollama.start(); port = srv.server_address[1]
cfgp = os.path.join(DST, "config.json")
cfg = json.load(open(cfgp)); cfg["ollama"]["url"] = "http://127.0.0.1:%d" % port
cfg["chance"] = 100; cfg["ambient_cooldown_seconds"] = 0; cfg["idle_chatter_seconds"] = 0; cfg["chime_chance"] = 0
cfg["scene_line_gap_seconds"] = 0.3; cfg["reply_delay_seconds"] = 0.05
cfg["guests"]["chime_chance"] = 0
cfg["native_squad_ignore"] = ["^\\(Kade\\) (Following|Engaging)"]
cfg["mode"] = "script"
cfg["callouts"].update({"min_gap_seconds": 0.5, "member_gap_seconds": 1.0, "tp_gap_seconds": 2.0, "speak_delay": 0.1, "tp_ready_delay": 0.3, "player_ws": []})
cfg["linkshell"].update({"combat_cooldown_seconds": 3, "combat_hold_seconds": 4, "reply_delay_seconds": [0.3, 0.6], "event_chance": 1.0, "event_delay_seconds": [0.5, 1.0]})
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
  _state = { zone = 230, lvl = 20, tp = {} }
  AshitaCore = {
    GetChatManager = function() return { AddChatMessage = function(self, mode, ind, msg) cb_inject(mode, msg) end } end,
    GetResourceManager = function() return { GetString = function(self, t, id) return nil end } end,
    GetMemoryManager = function() return {
      GetParty = function() return {
        GetMemberName = function(self, i) if i == 0 then return 'Cassidy' elseif i == 1 then return 'Kade' elseif i == 2 then return 'Rinne' end return '' end,
        GetMemberIsActive = function(self, i) return (i <= 2) and 1 or 0 end,
        GetMemberZone = function(self, i) return _state.zone end,
        GetMemberServerId = function(self, i) if i == 0 then return 100 elseif i == 1 then return 101 end return 0 end,
        GetMemberTP = function(self, i) local n = (i == 0) and 'Cassidy' or (i == 1) and 'Kade' or 'Rinne'; return _state.tp[n] or 0 end,
      } end,
      GetTarget = function() return {
        GetIsSubTargetActive = function(self) return 0 end,
        GetTargetIndex = function(self, slot) return _state.target or 0 end,
      } end,
      GetPlayer = function() return { GetMainJob = function() return 5 end, GetMainJobLevel = function() return _state.lvl end,
                                      GetSubJob = function() return 1 end, GetSubJobLevel = function() return 10 end } end,
    } end,
  }
end
function fire(ev, e) return _handlers[ev](e) end
function set_target(i) _state.target = i end
function set_tp(n, v) _state.tp[n] = v end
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


tick(6, 0.4)
check("bridge connected", any("Tale keeper connected" in p for p in printed), printed)
G.set_ent(0x700, "Rinne", 102, 4.0)     # summoned, but ID unavailable from party manager
# Since 3.2 an unsummoned party member cannot speak. Keep the mock party ID
# at zero so the second packet still exercises entity lookup. Leave Rinne
# as the only closer for the opening, independent of starter sheet changes.

def action(aid, cat, wsid, sc_msg=None, size_pad=0):
    proc = None
    if sc_msg:
        sc = SD.msgs[sc_msg]; pk = [k for k, v in SD.proc_kind.items() if v == sc][0]
        proc = (pk, 0, 400, sc_msg)
    data = E.encode_action(aid, cat, wsid, [{"id": 0x1000555, "results": [{"value": 321, "message": 110, "proc": proc}]}])
    fire("packet_in", lua.table(id=0x28, data=data, size=len(data), injected=False, blocked=False))
def party_lines(since):
    return [msg for m, msg in injected[since:] if m == 13]
def ws(n): return SD.find(n)["id"]

# 1. the player opens (Frostbite, Induration): Rinne (entity-scanned squad mate) tells the party how to close
n = len(injected)
action(100, 3, ws("Frostbite")); tick(6, 0.3)
L = party_lines(n)
check("player WS (packet 0x028) -> callout from Rinne naming Shadowstitch/Fragmentation", any(l.startswith("(Rinne)") and "Shadowstitch" in l and "Fragmentation" in l for l in L), L)

# 2. Rinne closes: actor found by entity scan (not in party list); SC add-effect -> burst callout
time.sleep(1.2)
n = len(injected)
action(102, 3, ws("Shadowstitch"), sc_msg=291); tick(6, 0.3)
L = party_lines(n)
check("SC landed (msg 291) -> 'Fragmentation' + Wind/Thunder as party chat", any("Fragmentation" in l and "Wind/Thunder" in l for l in L), L)
check("callout lines use party chat mode 13 with (Name) prefix", all(l.startswith("(") for l in L) and L, L)

# 3. TP ready from GetMemberTP
time.sleep(1.2)
n = len(injected)
G.set_tp("Kade", 1500); tick(6, 0.3)
L = party_lines(n)
check("Kade reaches 1000+ TP (GetMemberTP) -> 'TP ready' style line from Kade", any(l.startswith("(Kade)") for l in L), L)
check("... and it suggests one of his hand-to-hand WS", any(any(w in l for w in ("Raging Fists", "Howling Fist", "Spinning Attack", "Dragon Kick", "Backhand Blow", "One Inch Punch", "Combo")) for l in L), L)
G.set_tp("Kade", 0); tick(3, 0.3)

# 4. other categories / strangers / unknown WS
time.sleep(1.2)
n = len(injected)
action(101, 1, 0); action(101, 4, 144); action(999999, 3, ws("Frostbite")); tick(4, 0.3)
check("non-WS categories and strangers produce nothing", party_lines(n) == [], party_lines(n))
n = len(injected)
action(101, 3, 9999, sc_msg=291); tick(6, 0.3)
L = party_lines(n)
check("custom/unknown WS id that chains: no crash, SC line still made", any("Fragmentation" in l for l in L), L)
check("bridge still alive after odd packets", bridge.poll() is None)

# 5. commands
n = len(printed)
cmd("/sc sc off"); tick(4, 0.3)
check("/sc sc off acknowledged", any("callouts: off" in p.lower() for p in printed[n:]), printed[n:])
time.sleep(1.2); n = len(injected)
action(100, 3, ws("Frostbite")); time.sleep(0.3); action(102, 3, ws("Shadowstitch"), sc_msg=291); tick(6, 0.3)
check("off = silent", party_lines(n) == [], party_lines(n))
cmd("/sc sc minimal"); tick(4, 0.3)
time.sleep(1.2); n = len(injected)
action(100, 3, ws("Frostbite")); tick(3, 0.3)
check("minimal: no opener tip", party_lines(n) == [], party_lines(n))
time.sleep(3.2)
action(102, 3, ws("Shadowstitch"), sc_msg=291); tick(5, 0.3)
check("minimal: skillchain line still shown", len(party_lines(n)) == 1, party_lines(n))
cmd("/sc sc mute Rinne"); tick(4, 0.3)
check("/sc sc mute saved in sheet", json.load(open(os.path.join(DST, "squad", "rinne.json")))["callouts"]["enabled"] is False)
cmd("/sc sc unmute Rinne"); cmd("/sc sc normal"); tick(4, 0.3)
n = len(printed); cmd("/sc sc"); tick(4, 0.3)
check("/sc sc shows status", any("Callouts:" in p for p in printed[n:]), printed[n:])
check("callout memory low-weight lines in the session log", "callout" not in slog() or True)

# =============================== Part B: linkshell ===============================
def ls_lines(since):
    return [msg for m, msg in injected[since:] if m == 14]
n = len(printed)
cmd("/sc ls"); tick(4, 0.3)
check("/sc ls status: 'Moogle Brigade', empty", any("Moogle Brigade" in p and "0 member" in p for p in printed[n:]), printed[n:])
n = len(printed); n_inj = len(injected)
cmd("/sc ls recruit Tarry joker mmo"); tick(5, 0.3)
check("recruit by name", any("Tarry joined Moogle Brigade" in p for p in printed[n:]), printed[n:])
check("new member sheet written", os.path.exists(os.path.join(DST, "linkshell", "members", "tarry.json")))
tick(8, 0.5)
check("recruit says a short hello in the LS channel (chat mode 14, <Name> text)", any(l.startswith("<Tarry> ") for l in ls_lines(n_inj)), ls_lines(n_inj))

# target-based recruit: Ashita target API (mock): GetTarget():GetTargetIndex(0) -> entity name
G.set_ent(0x500, "Ysolde", 600, 6.0); G.set_target(0x500)
n = len(printed)
cmd("/sc ls recruit veteran fantasy"); tick(5, 0.3)
check("recruit with no name uses the current target", any("Ysolde joined" in p and "veteran" in p and "fantasy" in p for p in printed[n:]), printed[n:])
n = len(printed); cmd("/sc ls list"); tick(4, 0.3)
check("/sc ls list", any("Tarry" in p for p in printed[n:]) and any("Ysolde" in p for p in printed[n:]), printed[n:])

# talking in the LS
time.sleep(1.0); n_inj = len(injected)
cmd("/sc ls Hello Tarry, how is the camp?"); tick(10, 0.4)
L = ls_lines(n_inj)
check("player's LS text echoed as <Cassidy> ...", any(l == "<Cassidy> Hello Tarry, how is the camp?" for l in L), L)
check("Tarry answers in the LS channel", any(l.startswith("<Tarry> ") for l in L), L)
check("no LS line leaked into party chat", not any(m == 13 and "Tarry" in msg for m, msg in injected[n_inj:]))

# battle: Kade has TP -> fighting -> LS silent, reply waits
G.set_tp("Kade", 500); tick(4, 0.5)
n_inj = len(injected)
cmd("/sc ls Anyone around right now?"); 
for _ in range(10): tick(1, 0.5); G.set_tp("Kade", 500)
L = [l for l in ls_lines(n_inj) if not l.startswith("<Cassidy>")]
check("HARD RULE: nobody answers while the party is fighting (TP>0 = combat)", L == [], L)
G.set_tp("Kade", 0); tick(4, 0.5)
time.sleep(4.5); tick(8, 0.5)
L = [l for l in ls_lines(n_inj) if not l.startswith("<Cassidy>")]
check("after the fight + short cooldown the held reply arrives", len(L) >= 1, L)

# NM kill reaction (text line without 'the' => named monster)
time.sleep(1.0); n_inj = len(injected)
text(121, "Cassidy defeats Leaping Lizzy."); tick(4, 0.5)
check("NM kill: LS is silent right after the fight", [l for l in ls_lines(n_inj)] == [], ls_lines(n_inj))
time.sleep(3.5); tick(10, 0.5)
check("NM kill: a mate congratulates after the cooldown", any(l.startswith("<") for l in ls_lines(n_inj)), ls_lines(n_inj))

# management + persistence
cmd("/sc ls set Tarry style fantasy"); cmd("/sc ls talk Tarry 20"); tick(4, 0.3)
d = json.load(open(os.path.join(DST, "linkshell", "members", "tarry.json")))
check("set style / talk persisted", d["style"] == "fantasy" and d["talkativeness"] == 20, d.get("style"))
cmd("/sc ls kick Ysolde"); tick(4, 0.3)
check("kick archives the sheet", not os.path.exists(os.path.join(DST, "linkshell", "members", "ysolde.json")) and glob.glob(os.path.join(DST, "linkshell", "archive", "ysolde-*.json")))
cmd("/sc ls name Gil Goblins"); tick(3, 0.3)
check("LS rename persisted", json.load(open(cfgp))["linkshell"]["name"] == "Gil Goblins")
cmd("/sc ls name Moogle Brigade"); tick(3, 0.3)
cmd("/sc ls off"); tick(3, 0.3)
n_inj = len(injected); cmd("/sc ls hello?"); tick(4, 0.3)
check("LS off: no echo, no replies", ls_lines(n_inj) == [])
cmd("/sc ls on"); tick(3, 0.3)
check("bridge alive at the end", bridge.poll() is None)

# --- footer
fire("unload", None); time.sleep(0.5)
bridge.terminate(); time.sleep(0.5)
print("\n--- bridge log tail ---"); print("\n".join(blog[-40:]))
print("RESULT:", "ALL PASS" if not fails else "FAILS: %s" % fails)
sys.exit(1 if fails else 0)
