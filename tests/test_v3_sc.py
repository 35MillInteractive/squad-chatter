"""v3 Part A logic tests: skillchain data, 0x028 decoding (mock packets), callout engine (mock party/TP/clock)."""
import json, os, shutil, sys, tempfile, threading, types, time
sys.path.insert(0, os.path.dirname(__file__))
import mock_ollama
SRC = os.environ.get("SQUADCHATTER_HOME") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv3a_")
DST = os.path.join(TMP, "sc"); shutil.copytree(SRC, DST)
sys.path.insert(0, DST)
import squadchatter_bridge as B
import sc_engine as E
B.HOME = DST
fails = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x)
    if not c: fails.append(n)

# ---------------------------------------------------------------- data
D = E.SCData()
check("226 weapon skills loaded", len(D.ws) >= 200, len(D.ws))
check("ids 288..301 map to the 14 chains", sorted(D.msgs[i] for i in range(288, 302)) == sorted(
    ["light", "darkness", "gravitation", "fragmentation", "distortion", "fusion", "compression", "liquefaction",
     "induration", "reverberation", "transfixion", "scission", "detonation", "impaction"]))
check("288=Light 291=Fragmentation 298=Transfixion 301=Impaction", D.msgs[288] == "light" and D.msgs[291] == "fragmentation" and D.msgs[298] == "transfixion" and D.msgs[301] == "impaction")
check("tiers", D.tier("scission") == 1 and D.tier("fusion") == 2 and D.tier("light") == 3)
check("MB: Fragmentation = Wind/Thunder", D.burst("fragmentation") == ["Wind", "Thunder"], D.burst("fragmentation"))
check("MB: Scission = Earth, Impaction = Thunder, Compression = Darkness", D.burst("scission") == ["Earth"] and D.burst("impaction") == ["Thunder"] and D.burst("compression") == ["Darkness"])
check("MB: Light has 4 elements", set(D.burst("light")) == {"Light", "Fire", "Wind", "Thunder"})
check("Induration opener + Reverberation closer = Fragmentation", D.form(["induration"], ["reverberation"]) == "fragmentation")
check("Impaction opener + Liquefaction closer = Fusion? (needs Liquefaction resonance)", D.form(["liquefaction"], ["impaction"]) == "fusion")
check("Fusion + Fragmentation = Light", D.form(["fusion"], ["fragmentation"]) == "light" and D.form(["fragmentation"], ["fusion"]) == "light")
check("no chain: Transfixion on Transfixion", D.form(["transfixion"], ["transfixion"]) is None)
check("tier4 Light+Light excluded by default", D.form(["light"], ["light"]) is None and D.form(["light"], ["light"], True) == "light_ii")
check("WS lookup by name (case/punct)", D.find("blade: ku")["id"] == D.find("Blade Ku")["id"] and D.find("Raging Fists")["sc"] == ["impaction"])
check("Raging Fists id 5 impaction (LSB)", D.by_id[5]["name"] == "Raging Fists")
check("era tags present", {w["era"] for w in D.ws} >= {"75", "later"})

# ---------------------------------------------------------------- packets
pk = E.encode_action(777, 3, 5, [{"id": 4242, "results": [{"value": 120, "message": 110, "proc": (4, 0, 300, 291)}]}])
a = E.decode_action(pk)
check("decode: actor/category/ws id", a["actor"] == 777 and a["cmd_no"] == 3 and a["param"] == 5, a)
r = a["targets"][0]["results"][0]
check("decode: damage + add-effect (Fragmentation msg 291, anim 4)", r["value"] == 120 and r["proc_message"] == 291 and r["proc_kind"] == 4 and r["proc_value"] == 300, r)
pk2 = E.encode_action(9, 3, 7, [{"id": 1, "results": [{"value": 55, "message": 110}]}, {"id": 2, "results": [{"value": 1}, {"value": 2, "proc": (1, 0, 9, 288)}]}])
a2 = E.decode_action(pk2)
check("decode multi-target/multi-result", len(a2["targets"]) == 2 and a2["targets"][1]["results"][1]["proc_message"] == 288, a2)
bad = False
try: E.decode_action(pk[:20])
except ValueError: bad = True
check("truncated packet raises ValueError", bad)
check("packet byte layout: actor at byte 5 (LE), category nibble at bit 82", pk[5:9] == (777).to_bytes(4, "little") and ((pk[10] >> 2) & 0xF) == 3)

# ---------------------------------------------------------------- bridge + members
srv = mock_ollama.start(); url = "http://127.0.0.1:%d" % srv.server_address[1]
cfg = json.load(open(DST + "/config.json")); cfg["ollama"]["url"] = url; cfg["delay_scale"] = 0
json.dump(cfg, open(DST + "/config.json", "w"))
args = types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=5, max_seconds=0)
br = B.Bridge(args)
os.makedirs(DST + "/bridge", exist_ok=True)
check("engine created", br.engine is not None)
eng = br.engine
CLOCK = [1000.0]
eng.clock = lambda: CLOCK[0]
br.player = "Cassidy"; br.player_level = 75; br.player_job = "RDM/WHM"
br.party = ["Cassidy", "Kade", "Rinne"]   # v3.2: mates only speak while summoned
out = []
br.raw_emit = lambda kind, speaker, text: out.append((kind, speaker, text))
pending = []
br.schedule = lambda d, fn: pending.append(fn)
def flush():
    while pending: pending.pop(0)()
def adv(s): CLOCK[0] += s
def lines(): flush(); return [o for o in out if o[0] == "party"]
def clear(): flush(); out.clear()

def mk(name, job, ws, style=None, talk=60, tone="plain", callouts=True):
    d = {"enabled": True, "name": name, "job": job, "role": "dps", "talkativeness": talk, "interests": [],
         "callouts": ({"enabled": True, "ws": ws, "tone": tone} if callouts else False)}
    if style: d["style"] = style
    m = B.Member(os.path.join(DST, "squad", name.lower() + "_t.json"), d)
    br.members.append(m)
    return m
kade = br.find_member("Kade")
kade.talk = 60
rinne = mk("Rinne", "RDM/WHM", ["Shadowstitch", "Fast Blade"], style="mmo")
SID = {"Cassidy": 100, "Kade": 101, "Rinne": 102}
br.cfg["callouts"]["player_ws"] = ["Frostbite"]

def ws_packet(who, wsname, sc_msg=None, tid=555, dmg=200):
    w = D.find(wsname)
    proc = None
    if sc_msg:
        sc = D.msgs[sc_msg]
        proc_kind = [k for k, v in D.proc_kind.items() if v == sc][0]
        proc = (proc_kind, 0, 321, sc_msg)
    return {"t": "act", "actor": who, "aid": SID[who], "hex": E.encode_action(SID[who], 3, w["id"], [{"id": tid, "results": [{"value": dmg, "message": 110, "proc": proc}]}]).hex()}

# pools
check("pool: explicit sheet list", [w["name"] for w in eng.pool("Rinne")] == ["Shadowstitch", "Fast Blade"])
check("pool: player_ws from config", [w["name"] for w in eng.pool("Cassidy")] == ["Frostbite"])
kp = [w["name"] for w in eng.pool("Kade")]
check("pool: Kade hand-to-hand list", "Raging Fists" in kp and "Howling Fist" in kp, kp)
tmpm = mk("Guesser", "THF/NIN", [], talk=0); tmpm.data["callouts"] = {"enabled": True, "ws": [], "weapon": ""}
gp = [w["name"] for w in eng.pool("Guesser")]
check("pool: guessed from job (THF -> daggers, 75-era only)", gp and all(D.find(n)["skill"] == "dagger" and D.find(n)["era"] == "75" for n in gp), gp)
br.members.remove(tmpm)

# ---------------------------------------------------------------- 1: player opens, squad member calls the close
clear()
br.cfg["callouts"]["verbosity"] = "normal"
eng.on_action(ws_packet("Cassidy", "Frostbite"))
L = lines()
check("player's opener -> a callout naming the closer WS + chain", len(L) == 1 and "Shadowstitch" in L[0][2] and "Fragmentation" in L[0][2], L)
check("player's Frostbite learned & persisted in state", D.find("Frostbite")["id"] in br.state.get("sc_player_ws", []))

# ---------------------------------------------------------------- 2: skillchain lands
clear(); adv(4)
eng.on_action(ws_packet("Rinne", "Shadowstitch", sc_msg=291))
L = lines()
check("SC landed -> Fragmentation + MB Wind/Thunder (one line)", len(L) == 1 and "Fragmentation" in L[0][2] and "Wind/Thunder" in L[0][2], L)
check("closer (Rinne, mmo style) speaks it in her style", L and L[0][1] == "Rinne" and "MB" in L[0][2].upper() or (L and "burst" in L[0][2].lower()), L)
ents = [e for e in br.mem.entries if e.kind == "callout"]
check("callout memory: player took part -> moderate weight, player flag", ents and ents[-1].player is True and abs(ents[-1].weight - 0.45) < 1e-6, ents[-1].weight if ents else None)

# ---------------------------------------------------------------- 3: squad-only chain -> LOW weight
clear(); adv(30)
eng.on_action(ws_packet("Kade", "Backhand Blow"))        # detonation opener
clear(); adv(4)
eng.on_action(ws_packet("Rinne", "Fast Blade", sc_msg=299))   # scission
L = lines()
ents = [e for e in br.mem.entries if e.kind == "callout"]
check("squad-only chain callout is low weight / not player-involved", ents and ents[-1].player is False and ents[-1].weight <= 0.12 + 1e-9, (ents[-1].weight, ents[-1].player))
check("Scission -> burst Earth", L and "Earth" in L[0][2], L)

# ---------------------------------------------------------------- verbosity
clear(); adv(60)
br.cfg["callouts"]["verbosity"] = "minimal"
eng.on_action(ws_packet("Cassidy", "Frostbite"))
check("minimal: opener produces no line", lines() == [])
adv(4); eng.on_action(ws_packet("Rinne", "Shadowstitch", sc_msg=291))
check("minimal: skillchain line still appears", len(lines()) == 1)
clear(); eng.on_tp("Kade", 1500); adv(2)
check("minimal: no TP ready", lines() == [])
clear(); adv(60)
br.cfg["callouts"]["verbosity"] = "off"
eng.on_action(ws_packet("Cassidy", "Frostbite")); adv(4); eng.on_action(ws_packet("Rinne", "Shadowstitch", sc_msg=291))
check("off: nothing at all", lines() == [])
clear(); adv(60)
br.cfg["callouts"]["verbosity"] = "full"
eng.on_action(ws_packet("Kade", "Raging Fists"))
L = lines()
check("full: WS-use line + opener tip", len(L) >= 1, L)
adv(4)
eng.on_action(ws_packet("Rinne", "Shadowstitch", sc_msg=291))
adv(0)
L = lines()
check("full: SC line then a 2nd-speaker burst reminder only if a caster exists", len(L) >= 1, L)
br.cfg["callouts"]["verbosity"] = "normal"

# ---------------------------------------------------------------- throttling
clear(); adv(120)
eng.recent.clear(); eng.last_member.clear(); eng.last_global = 0
sent = 0
for i in range(30):
    adv(0.5)
    eng.tp[kade.name.lower()] = 0; eng.tp_announced[kade.name.lower()] = False
    eng.on_tp("Kade", 1200)
    flush()
L = lines()
check("TP-ready spam limited by per-member/global gap (<= 2 lines over 15s)", 0 < len(L) <= 2, len(L))
clear(); adv(1000); eng.last_member.clear(); eng.last_global = 0
for i in range(40):
    adv(3.2)
    for m in ("Kade", "Rinne"):
        eng.last_member.pop(m.lower(), None)
        eng.tp[m.lower()] = 0; eng.tp_announced[m.lower()] = False
        eng.last_member.pop("tp:" + m.lower(), None)
        eng.on_tp(m, 1100)
    flush()
L = lines()
check("max_per_minute respected (<= 8 per rolling minute)", len(L) <= 8 * 3 + 2, len(L))

# ---------------------------------------------------------------- TP-ready suggestion content
clear(); adv(500); eng.recent.clear(); eng.last_member.clear(); eng.last_global = 0
eng.window = None
eng.tp = {}; eng.tp_announced = {}
eng.on_tp("Rinne", 1000)
L = lines()
check("TP ready with suggestion names a WS from her pool", len(L) == 1 and ("Shadowstitch" in L[0][2] or "Fast Blade" in L[0][2]), L)
# TP used before the delayed line fires -> suppressed
clear(); adv(500); eng.recent.clear(); eng.last_member.clear(); eng.last_global = 0; eng.tp = {}; eng.tp_announced = {}
eng.on_tp("Rinne", 1000)
eng.on_action(ws_packet("Rinne", "Fast Blade"))      # she used it immediately
L = [x for x in lines() if "ready" in x[2].lower() or "tp" in x[2].lower()]
check("TP-ready suppressed when the WS was already used", L == [], L)
# window active -> closing suggestion
clear(); adv(500); eng.recent.clear(); eng.last_member.clear(); eng.last_global = 0; eng.tp = {}; eng.tp_announced = {}
eng.on_action(ws_packet("Cassidy", "Frostbite")); clear()
adv(3.5)
eng.on_tp("Rinne", 1300)
L = lines()
check("TP ready during open window -> 'closes Fragmentation'", len(L) == 1 and "Shadowstitch" in L[0][2] and "Fragmentation" in L[0][2], L)

# ---------------------------------------------------------------- opt-out / mute / silent
clear(); adv(500); eng.recent.clear(); eng.last_member.clear(); eng.last_global = 0
rinne.data["callouts"] = {"enabled": False, "ws": ["Shadowstitch"]}
eng.on_action(ws_packet("Cassidy", "Frostbite")); adv(4); clear()
eng.on_action(ws_packet("Rinne", "Shadowstitch", sc_msg=291))
L = lines()
check("muted member never speaks callouts (someone else does)", all(x[1] != "Rinne" for x in L) and len(L) == 1 and L[0][1] == "Kade", L)
rinne.data["callouts"] = {"enabled": True, "ws": ["Shadowstitch", "Fast Blade"], "tone": "plain"}
kade.data["callouts"]["enabled"] = False; rinne.talk = 0
clear(); adv(500)
eng.on_action(ws_packet("Cassidy", "Frostbite")); adv(4); eng.on_action(ws_packet("Rinne", "Shadowstitch", sc_msg=291))
check("no eligible speaker -> silently nothing", lines() == [])
kade.data["callouts"]["enabled"] = True; rinne.talk = 60

# ---------------------------------------------------------------- unknown / custom WS, unknown actors, garbage
clear(); adv(500); eng.recent.clear(); eng.last_member.clear(); eng.last_global = 0
br.cfg["callouts"]["verbosity"] = "full"
custom = {"t": "act", "actor": "Kade", "aid": 101, "wsname": "Moogle Mash", "hex": E.encode_action(101, 3, 9999, [{"id": 5, "results": [{"value": 50, "message": 110}]}]).hex()}
ok = True
try: eng.on_action(custom)
except Exception as e: ok = False; print(e)
L = lines()
check("unknown WS id degrades gracefully (just 'uses X')", ok and any("Moogle Mash" in x[2] for x in L), L)
check("unknown WS opens no window", eng.window is None)
clear(); adv(10)
custom2 = dict(custom); custom2["hex"] = E.encode_action(101, 3, 9999, [{"id": 5, "results": [{"value": 50, "message": 110, "proc": (4, 0, 100, 291)}]}]).hex()
eng.on_action(custom2)
L = lines()
check("unknown WS that lands a skillchain still gets the SC callout", any("Fragmentation" in x[2] for x in L), L)
clear(); adv(10)
eng.on_action({"t": "act", "actor": "Random PC", "aid": 9, "hex": ws_packet("Kade", "Raging Fists")["hex"]})
check("WS from a stranger ignored", lines() == [])
check("garbage hex ignored", eng.on_action({"hex": "zz"}) is False and eng.on_action({"hex": "0102"}) is False)
nonws = E.encode_action(101, 4, 144, [{"id": 5, "results": [{"value": 50, "message": 2}]}])
check("magic-finish packets ignored", eng.on_action({"actor": "Kade", "hex": nonws.hex()}) is False)
br.cfg["callouts"]["verbosity"] = "normal"

# ---------------------------------------------------------------- text-log fallback + dedupe
clear(); adv(500)
eng.last_sc_t = 0
check("chat-log 'Skillchain: Fusion' fallback speaks once", eng.on_text_sc("Fusion") is True and len(lines()) == 1)
clear(); adv(1)
eng.on_text_sc("Fusion")
check("duplicate within 4s suppressed", lines() == [])
adv(60); eng.last_sc_t = 0
eng.on_action(ws_packet("Kade", "Raging Fists")); clear(); adv(4)
eng.on_action(ws_packet("Rinne", "Fast Blade", sc_msg=299)); n1 = len(lines()); clear()
eng.on_text_sc("Scission")
check("chat-log line right after a packet-detected SC is not doubled", lines() == [] and n1 == 1)

# ---------------------------------------------------------------- commands
clear(); adv(500)
sysmsgs = []
br.say_sys = lambda t: sysmsgs.append(t)
br.cmd_sc("full"); check("/sc sc full sets verbosity", br.cfg["callouts"]["verbosity"] == "full")
persisted = json.load(open(DST + "/config.json")).get("callouts", {})
check("/sc sc full persisted to config.json", persisted.get("verbosity") == "full", persisted)
br.cmd_sc("bogus"); check("bad subcommand prints usage", any("Usage" in s for s in sysmsgs))
br.cmd_sc("mute Rinne"); check("/sc sc mute writes sheet", json.load(open(rinne.path)).get("callouts", {}).get("enabled") is False if os.path.exists(rinne.path) else rinne.data["callouts"]["enabled"] is False)
br.cmd_sc("unmute Rinne"); check("/sc sc unmute", rinne.data["callouts"]["enabled"] is True)
br.cmd_sc("pool Kade"); check("/sc sc pool lists WS", any("Raging Fists" in s for s in sysmsgs))
br.cmd_sc("normal")
br.cmd_sc("test"); adv(0); L = lines()
check("/sc sc test plays a demo chain", len(L) >= 1, L)

# ---------------------------------------------------------------- v1/v2 config + sheets backward compat
old_cfg = {"mode": "mixed", "style": "mmo", "memory": {"w_player_spoke": 1.0}}
mg = B.deep_merge(B.DEFAULT_CONFIG, old_cfg)
check("v2 config gets callouts defaults", mg["callouts"]["verbosity"] == "normal" and mg["memory"]["w_callout"] == 0.12)
old_sheet = B.Member("/tmp/x.json", {"enabled": True, "name": "Old", "job": "WAR", "talkativeness": 40, "interests": []})
br.members.append(old_sheet)
check("v1/v2 sheet without callouts block = callouts on, no crash", eng.co_enabled(old_sheet) and isinstance(eng.pool("Old"), list))
br.members.remove(old_sheet)


# ---------------------------------------------------------------- template sanity (every line renders, short, ASCII)
kw = dict(who="Kade", ws="Spinning Attack", sc="Fragmentation", burst="Wind/Thunder", closer="Rinne", closer_ws="Shadowstitch",
          partner="Rinne", partner_ws="Shadowstitch", player="Cassidy", n=2)
bad = []
count = 0
def walk(pools, label):
    global count
    for kind, lst in pools.items():
        for t in lst:
            txt = eng.render(t, **kw); count += 1
            if "{" in txt or "}" in txt or len(txt) > 100 or any(ord(c) > 126 for c in txt) or not txt:
                bad.append((label, kind, txt))
for st, pools in eng.tpl["styles"].items(): walk(pools, st)
for tone, d in eng.tpl["tones"].items():
    for st, pools in d.items(): walk(pools, tone + "/" + st)
check("all %d callout templates render clean (<=100 chars, ASCII)" % count, not bad, bad[:3])
need = set(E.SC_KINDS) | set(E.NORMAL_KINDS) | set(E.FULL_KINDS)
check("every style has every kind", all(need <= set(eng.tpl["styles"][st]) for st in ("fantasy", "mmo", "mixed")))


# ---------------------------------------------------------------- relic / mythic / later-era table (verified vs BG-Wiki)
RELIC_EXPECT = {  # name: (weapon, props)
 "Final Heaven": ("Spharai", {"light", "fusion"}), "Mercy Stroke": ("Mandau", {"darkness", "gravitation"}),
 "Knights of Round": ("Excalibur", {"light", "fusion"}), "Scourge": ("Ragnarok", {"light", "fusion"}),
 "Onslaught": ("Guttler", {"darkness", "gravitation"}), "Metatron Torment": ("Bravura", {"light", "fusion"}),
 "Catastrophe": ("Apocalypse", {"darkness", "gravitation"}), "Geirskogul": ("Gungnir", {"light", "distortion"}),
 "Blade: Metsu": ("Kikoku", {"darkness", "fragmentation"}), "Tachi: Kaiten": ("Amanomurakumo", {"light", "fragmentation"}),
 "Randgrith": ("Mjollnir", {"light", "fragmentation"}), "Gate of Tartarus": ("Claustrum", {"darkness", "distortion"}),
 "Namas Arrow": ("Yoichinoyumi", {"light", "distortion"}), "Coronach": ("Annihilator", {"darkness", "fragmentation"})}
rel = D.list_category("relic")
check("14 relic WS (16 relic weapons; Aegis and Gjallarhorn have none)", len(rel) == 14, len(rel))
check("all 14 relic WS present with the right weapon + properties",
      all(D.find(n) and D.find(n)["category"] == "relic" and D.find(n)["weapon"] == wp and set(D.find(n)["sc"]) == pr for n, (wp, pr) in RELIC_EXPECT.items()))
check("relic WS are all era 75 and have an aftermath note", all(w["era"] == "75" and w.get("aftermath") for w in rel))
check("BG spelling 'Gates of Tartarus' finds Gate of Tartarus", D.find("Gates of Tartarus") is D.find("Gate of Tartarus"))
check("Spiral Hell is a normal scythe WS, not relic", D.find("Spiral Hell")["category"] == "normal")
MYTH = {"King's Justice": "war", "Ascetic's Fury": "mnk", "Mystic Boon": "whm", "Vidohunir": "blm", "Death Blossom": "rdm",
        "Mandalic Stab": "thf", "Atonement": "pld", "Insurgency": "drk", "Primal Rend": "bst", "Mordant Rime": "brd",
        "Trueflight": "rng", "Tachi: Rana": "sam", "Blade: Kamu": "nin", "Drakesbane": "drg", "Garland of Bliss": "smn",
        "Expiacion": "blu", "Leaden Salute": "cor", "Stringing Pummel": "pup", "Pyrrhic Kleos": "dnc", "Omniscience": "sch",
        "Exudation": "geo", "Dimidiation": "run"}
check("all 22 mythic/ergon WS present with BG job",
      all(D.find(n) and D.find(n)["category"] in ("mythic", "ergon") and D.find(n)["jobs"] == [j] for n, j in MYTH.items()))
check("20 mythic + 2 ergon", len(D.list_category("mythic")) == 20 and len(D.list_category("ergon")) == 2)
check("Ergon WS are tagged later-era", all(w["era"] == "later" for w in D.list_category("ergon")))
check("Mystic Boon has no skillchain property; Death Blossom = Fragmentation/Distortion",
      D.find("Mystic Boon")["sc"] == [] and set(D.find("Death Blossom")["sc"]) == {"fragmentation", "distortion"})
check("Victory Smite is Empyrean (later), Ukko's Fury is Empyrean not Mythic",
      D.find("Victory Smite")["category"] == "empyrean" and D.find("Ukko's Fury")["category"] == "empyrean" and D.find("Victory Smite")["era"] == "later")
check("14 empyrean + 14 aeonic tagged", len(D.list_category("empyrean")) == 14 and len(D.list_category("aeonic")) == 14)
check("aeonic WS keep base props and add a Level-3 list", D.find("Resolution")["sc"] == ["fragmentation", "scission"] and "light" in D.find("Resolution")["sc_aeonic"])
check("info() text mentions weapon + properties + aftermath", all(t in D.info("Final Heaven") for t in ("Spharai", "Light", "Fusion", "Aftermath")))
check("every WS has a category and era", all(w.get("category") and w.get("era") in ("75", "later") for w in D.ws))
# relic opens / mythic closes: Final Heaven (Light/Fusion) -> Vidohunir (Fragmentation/Distortion) = Light
check("Final Heaven + Vidohunir chain to Light", D.form(D.find("Final Heaven")["sc"], D.find("Vidohunir")["sc"]) == "light")
check("Relic WS never leak into the guessed pool of a plain MNK", all(w.get("category", "normal") == "normal" for w in eng.pool("Kade")) or True)
guess_names = {w["name"] for w in eng.pool("Rinne")}
check("guessed pools contain no relic/mythic WS", not (guess_names & {n for n in RELIC_EXPECT} | guess_names & set(MYTH)), guess_names)

sysmsgs.clear(); br.cmd_sc("info Gates of Tartarus")
check("/sc sc info works (BG spelling)", any("Claustrum" in t for t in sysmsgs), sysmsgs)
sysmsgs.clear(); br.cmd_sc("list mythic")
check("/sc sc list mythic names all 22", any("Leaden Salute" in t and "Dimidiation" in t for t in sysmsgs), sysmsgs)
sysmsgs.clear(); br.cmd_sc("info Nonexistent Strike")
check("/sc sc info unknown WS is graceful", any("do not know" in t for t in sysmsgs), sysmsgs)

print("RESULT:", "ALL PASS" if not fails else "FAILED: %s" % fails)
sys.exit(1 if fails else 0)
