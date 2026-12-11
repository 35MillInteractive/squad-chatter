"""v3.1 content-pack tests: detection (read-only), overrides, runtime fallback, pack-only guests/scenes/world."""
import json, os, shutil, sys, tempfile, types
sys.path.insert(0, os.path.dirname(__file__))
SRC = os.environ.get("SQUADCHATTER_HOME") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv31_")
fails = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x)
    if not c: fails.append(n)

# fake XI Forever install: <TMP>/Game/{server,Ashita/addons/squadchatter}
GAME = os.path.join(TMP, "Game")
HOME = os.path.join(GAME, "Ashita", "addons", "squadchatter")
os.makedirs(os.path.join(GAME, "server"))
shutil.copytree(SRC, HOME)
sys.path.insert(0, HOME)
import packs as PK

def fresh(cfg=None):
    return PK.PackManager(cfg or {}, HOME)

# ---- vanilla
pm = fresh()
check("install root found by walking up from the addon folder", pm.root == GAME, pm.root)
check("vanilla: altonis pack off", not pm.active("altonis"), pm.summary())
check("summary says off (vanilla)", "off" in pm.summary() and "Kingdom of Altonis" in pm.summary(), pm.summary())

# ---- markers (each one alone turns it on)
markers = ["server/modules/power_up/installed.json", "server/modules/world41", "power-up-plan/world4", "Ashita/addons/altoniswin"]
for mk in markers:
    p = os.path.join(GAME, mk)
    if mk.endswith(".json"):
        os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write("{}")
    else:
        os.makedirs(p, exist_ok=True)
    pm = fresh()
    check("marker %s detected" % mk, pm.active("altonis") and mk in pm.summary(), pm.summary())
    shutil.rmtree(os.path.join(GAME, mk.split("/")[0], mk.split("/")[1]) if not mk.startswith("Ashita/addons") else p)
# backups folder beside the install
bk = os.path.join(TMP, "Altonis Backups"); os.makedirs(bk)
check("sibling 'Altonis Backups' folder detected", fresh().active("altonis"))
shutil.rmtree(bk)
check("back to vanilla after markers removed", not fresh().active("altonis"))

# detection is read-only
before = sorted((os.path.join(dp, f), os.path.getmtime(os.path.join(dp, f))) for dp, _, fs in os.walk(GAME) for f in fs)
fresh(); fresh({"altonis": "on"})
after = sorted((os.path.join(dp, f), os.path.getmtime(os.path.join(dp, f))) for dp, _, fs in os.walk(GAME) for f in fs)
check("detection does not create or modify any file", before == after)

# ---- overrides
check("override on -> active on vanilla", fresh({"altonis": "on"}).active("altonis"))
os.makedirs(os.path.join(GAME, "server/modules/world41"))
check("override off -> inactive even when installed", not fresh({"altonis": "off"}).active("altonis"))
check("override is case-insensitive", fresh({"altonis": "OFF"}).active("altonis") is False)
check("bad override value falls back to auto", fresh({"altonis": "maybe"}).active("altonis"))
shutil.rmtree(os.path.join(GAME, "server/modules/world41"))
check("install_root override used", PK.find_install_root(HOME, GAME) == GAME)
check("install_root override to missing folder -> None", PK.find_install_root(HOME, os.path.join(TMP, "nope")) is None)

# ---- runtime fallback
pm = fresh()
check("runtime: unrelated zone does nothing", pm.runtime_check(zone_name="Selbina") == [] and not pm.active("altonis"))
check("runtime: unrelated npc does nothing", pm.runtime_check(npc_name="Wenzel") == [] and not pm.active("altonis"))
check("runtime: zone 'Port Altonis' turns it on", pm.runtime_check(zone_name="Port Altonis") == ["altonis"] and pm.active("altonis"))
check("runtime reason mentions what was seen", "Port Altonis" in pm.summary(), pm.summary())
pm = fresh()
check("runtime: talking to Nomadi turns it on", pm.runtime_check(npc_name="Nomadi") == ["altonis"] and pm.active("altonis"))
pm = fresh({"altonis": "off"})
check("runtime cannot override 'off'", pm.runtime_check(zone_name="Port Altonis") == [] and not pm.active("altonis"))

# ---- world.md filtering
w = open(os.path.join(HOME, "story", "world.md")).read()
off = PK.filter_world(w, lambda pid: False)
on = PK.filter_world(w, lambda pid: True)
check("world.md: Altonis section hidden when pack off", "Altonis" not in off and "Celcius" not in off and "Moogli" not in off, off)
check("world.md: Altonis section present when pack on", "Port Altonis" in on and "Celcius" in on)
check("world.md: markers never leak into the prompt", "<!--" not in on and "<!--" not in off)
check("world.md: vanilla text kept", "Selbina and Mhaura" in off and "House rules" in off)
check("world.md without markers unchanged", PK.filter_world("a\nb\n", lambda p: False) == "a\nb")
check("unterminated block stays hidden", "secret" not in PK.filter_world("x\n<!-- pack:altonis:start -->\nsecret\n", lambda p: False))

# ---- bridge integration
import squadchatter_bridge as B
B.HOME = HOME
args = types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=1, max_seconds=0)
def mk():
    return B.Bridge(args)
def names(br):
    return sorted({n for sh in br.guest_sheets for n in sh.names})

br = mk()
check("bridge: vanilla guest sheets have no Moogli/Nomadi", "moogli" not in names(br) and "nomadi" not in names(br), names(br))
check("bridge: vanilla keeps townsfolk/_generic", "example townsperson" in names(br) and "*" in names(br), names(br))
check("bridge: vanilla has no Port Altonis scene", not any("altonis" in k for k in br.scenes), list(br.scenes))
check("bridge: vanilla world text has no Altonis", "Altonis" not in br.world_text() and "Celcius" not in br.world_text())
check("bridge: pack status in summary", "Kingdom of Altonis off" in br.packs.summary())
n0 = len(br.engine.data.ws)
check("bridge: ws table unchanged (ws_extra is empty)", n0 >= 226, n0)

# simulate an upgraded v2/v3 install: old copies of Moogli/Nomadi in squad/guests and port_altonis.txt in scripts
os.makedirs(os.path.join(HOME, "squad", "guests"), exist_ok=True)
for n in ("moogli", "nomadi"):
    shutil.copy(os.path.join(HOME, "packs", "altonis", "guests", n + ".json"), os.path.join(HOME, "squad", "guests", n + ".json"))
shutil.copy(os.path.join(HOME, "packs", "altonis", "port_altonis_scene.txt"), os.path.join(HOME, "story", "scripts", "port_altonis.txt"))
br = mk()
check("upgrade: old Moogli/Nomadi copies in squad/guests ignored on vanilla", "moogli" not in names(br) and "nomadi" not in names(br), names(br))
check("upgrade: old port_altonis.txt in scripts ignored on vanilla", not any("altonis" in k for k in br.scenes), list(br.scenes))

# turn the pack on via config override
cfgp = os.path.join(HOME, "config.json")
cfg = json.load(open(cfgp)); cfg["packs"] = {"altonis": "on"}; json.dump(cfg, open(cfgp, "w"))
br = mk()
check("pack on: Moogli and Nomadi are guest sheets", "moogli" in names(br) and "nomadi" in names(br), names(br))
check("pack on: no duplicate Moogli sheets (legacy copy skipped)", sum(1 for sh in br.guest_sheets if "moogli" in sh.names) == 1)
check("pack on: Port Altonis scenes loaded once", "arrive_port_altonis" in br.scenes and "celcius_pirates" in br.scenes, list(br.scenes))
check("pack on: world text has Altonis", "Port Altonis" in br.world_text())
check("pack on: forced reason", "forced on" in br.packs.summary(), br.packs.summary())

# runtime activation through the bridge event handler
cfg["packs"] = {"altonis": "auto"}; json.dump(cfg, open(cfgp, "w"))
br = mk()
check("auto + vanilla: off before any event", not br.packs.active("altonis"))
br.handle({"t": "zone", "id": 250, "name": "Port Altonis", "party": []})
check("auto: arriving in Port Altonis activates the pack", br.packs.active("altonis"))
check("auto: guests and scenes reloaded after activation", "nomadi" in names(br) and "arrive_port_altonis" in br.scenes)
br2 = mk()
br2.handle({"t": "npc", "name": "Moogli", "idx": 5, "how": "talk"})
check("auto: talking to Moogli activates the pack", br2.packs.active("altonis"))

# status command prints packs
sysmsgs = []; br.say_sys = lambda t: sysmsgs.append(t)
br.handle({"t": "cmd", "line": "status"})
check("/sc status reports packs", any("Packs:" in m for m in sysmsgs), sysmsgs)

# extra WS merge
d = br.engine.data
d.apply_extra([{"id": 999, "name": "Test Strike", "sc": ["fusion"], "skill": "sword"}, {"id": 10, "name": "Final Heaven", "sc": ["light"], "skill": "hand_to_hand"}])
check("ws_extra merge adds and replaces by id", d.find("Test Strike") is not None and d.find("Final Heaven")["sc"] == ["light"])
d.apply_extra([])
check("ws_extra reset restores base table", d.find("Test Strike") is None and d.find("Final Heaven")["sc"] == ["light", "fusion"])
check("shipped ws_extra.json is empty", json.load(open(os.path.join(HOME, "packs", "altonis", "ws_extra.json")))["weaponskills"] == [])

# missing packs module/folder must not break anything
check("bridge has packs manager", br.packs is not None)
print("RESULT:", "ALL PASS" if not fails else "FAILED: %s" % fails)
sys.exit(1 if fails else 0)
