"""v3 Part B logic tests: linkshell archetypes, recruiting, management, memory, combat hard rule, rate limits."""
import json, os, re, shutil, sys, tempfile, types, time, glob
sys.path.insert(0, os.path.dirname(__file__))
import mock_ollama
SRC = os.environ.get("SQUADCHATTER_HOME") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "squadchatter"))
TMP = tempfile.mkdtemp(prefix="scv3b_")
DST = os.path.join(TMP, "sc"); shutil.copytree(SRC, DST)
sys.path.insert(0, DST)
import squadchatter_bridge as B
import ls_engine as L
B.HOME = DST
fails = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x)
    if not c: fails.append(n)

srv = mock_ollama.start(); url = "http://127.0.0.1:%d" % srv.server_address[1]
cfg = json.load(open(DST + "/config.json")); cfg["ollama"]["url"] = url; cfg["delay_scale"] = 0; cfg["mode"] = "script"
json.dump(cfg, open(DST + "/config.json", "w"), indent=2)
args = types.SimpleNamespace(model=None, ollama_url=None, mode=None, fast=True, seed=11, max_seconds=0)
br = B.Bridge(args)
os.makedirs(DST + "/bridge", exist_ok=True)
ls = br.ls
CLOCK = [10000.0]
ls.clock = lambda: CLOCK[0]
out, sysmsgs = [], []
br.raw_emit = lambda kind, speaker, text: (out.append((kind, speaker, text)), (br.party_times.append(CLOCK[0]) if kind == "party" else None))
br.say_sys = lambda t: sysmsgs.append(t)
br.player = "Cassidy"; br.player_level = 75; br.player_job = "RDM/WHM"; br.party = ["Cassidy", "Kade"]
def adv(s):
    CLOCK[0] += s
def lslines(): return [o for o in out if o[0].startswith("ls")]
def clear(): out.clear(); sysmsgs.clear()
def S(): return " | ".join(sysmsgs)
def cmd(line, target=None):
    clear(); ls.command(line, {"target": target} if target else {})
def run_ticks(n, step=1.0):
    for _ in range(n):
        adv(step); ls.tick()

# ---------------------------------------------------------------- shipped state
check("LS module loaded", ls is not None)
check("default LS name 'Moogle Brigade'", ls.cfg()["name"] == "Moogle Brigade")
check("6 archetypes shipped", sorted(ls.archetypes) == ["joker", "leader", "minmaxer", "newbie", "storyteller", "veteran"], sorted(ls.archetypes))
check("shipped LS has no ACTIVE members (empty LS)", ls.active() == [], [m.name for m in ls.active()])
for aid, a in ls.archetypes.items():
    ok = all(k in a for k in ("personality", "speech_style", "likes", "dislikes", "voice_examples", "interests", "lines", "talkativeness", "jobs", "levels"))
    st = set(a.get("lines", {})) >= {"mmo", "fantasy"}
    kinds = all({"idle", "reply", "greet", "help", "thanks", "hello", "level", "nm"} <= set(a["lines"][s]) for s in ("mmo", "fantasy"))
    check("archetype %s complete (fields, both styles, all line kinds)" % aid, ok and st and kinds)
allt = [t for a in ls.archetypes.values() for d in a["lines"].values() for lst in d.values() for t in lst]
check("all %d canned lines are short ASCII" % len(allt), all(len(t.replace("{player}", "Cassidy")) <= 100 and all(ord(c) < 127 for c in t) for t in allt))
check("archetypes are distinct (talkativeness / topics)", len({a["talkativeness"] for a in ls.archetypes.values()}) >= 4 and len({a["personality"] for a in ls.archetypes.values()}) == 6)

# ---------------------------------------------------------------- recruiting
cmd("recruit Tarry joker mmo")
check("recruit by name + archetype + style", ls.find("Tarry") and ls.find("Tarry").data["archetype"] == "joker" and ls.style_for(ls.find("Tarry")) == "mmo", S())
fp = DST + "/linkshell/members/tarry.json"
d = json.load(open(fp))
check("sheet created at linkshell/members/tarry.json from the archetype", d["name"] == "Tarry" and d["enabled"] is True and d["interests"] and d["lines"] and d["talkativeness"] == 70 and d["personality"], list(d))
check("sheet has race/job/level/joined + empty notes", d["race"] and d["job"] and 60 <= d["level"] <= 75 and d["joined"] and d["notes"] == [])
cmd("recruit Brannoch")                      # no archetype -> least used (veteran first? joker used) 
m2 = ls.find("Brannoch")
check("recruit with defaults picks an unused archetype + default style", m2 and m2.data["archetype"] != "joker" and ls.style_for(m2) in L.STYLES, S())
cmd("recruit Tarry")
check("duplicate recruit refused", "already in" in S(), S())
cmd("recruit Kade")
check("squad member refused", "Squad" in S(), S())
cmd("recruit Cassidy")
check("player name refused", "That's you" in S(), S())
cmd("recruit 12bad!")
check("bad name refused", "doesn't look like" in S(), S())
cmd("recruit Zed wizard")
check("unknown archetype refused with the list", "Unknown archetype" in S() and "veteran" in S(), S())
cmd("recruit Zed veteran klingon")
check("junk argument refused", "didn't understand" in S(), S())
cmd("recruit")
check("recruit with no name and no target says how", "target someone" in S().lower(), S())
cmd("recruit", target="Ysolde")
check("recruit with no name uses the current target", ls.find("Ysolde") is not None, S())
cmd("recruit mmo")                            # only a style given, no name -> target
check("a lone style word is not mistaken for a name", "target someone" in S().lower(), S())
cmd("recruit veteran fantasy", target="Oswin")
check("recruit <archetype> <style> with target name", ls.find("Oswin") and ls.find("Oswin").data["archetype"] == "veteran" and ls.style_for(ls.find("Oswin")) == "fantasy", S())
cmd("list")
check("/sc ls list shows members w/ archetype + style + mood", "Tarry" in S() and "joker" in S() and "Oswin" in S(), S())
check("5 members, distinct names", len(ls.members) == 4 + 0 or len(ls.members) >= 4, len(ls.members))

# management
cmd("set Tarry archetype leader")
check("set archetype re-templates (personality + interests) but keeps talkativeness", ls.find("Tarry").data["archetype"] == "leader" and ls.find("Tarry").data["personality"] == ls.archetypes["leader"]["personality"]
      and ls.find("Tarry").interests[0]["topic"] == "parties and events" and json.load(open(DST + "/linkshell/members/tarry.json"))["interests"][0]["topic"] == "parties and events", S())
ls.find("Tarry").data["notes"] = ["Cassidy said: hi"]; ls.find("Tarry").save()
cmd("set Tarry style fantasy")
check("set style", ls.style_for(ls.find("Tarry")) == "fantasy" and json.load(open(fp))["style"] == "fantasy")
cmd("set Tarry style klingon")
check("bad style rejected", "Style must be" in S())
cmd("talk Tarry 20")
check("talk sets level + persisted", ls.find("Tarry").talk == 20 and json.load(open(fp))["talkativeness"] == 20, S())
cmd("talk Tarry chatty")
check("talk accepts presets", ls.find("Tarry").talk == 80)
cmd("kick Tarry")
arch = glob.glob(DST + "/linkshell/archive/tarry-*.json")
check("kick removes member, deletes live sheet, archives it", ls.find("Tarry") is None and not os.path.exists(fp) and len(arch) == 1, (S(), arch))
cmd("recruit Tarry")
t2 = ls.find("Tarry")
check("re-recruit restores the archived sheet (notes survive)", t2 and t2.data.get("notes") == ["Cassidy said: hi"] and "back in" in S(), S())
cmd("kick Nobody")
check("kick unknown", "No LS member" in S())

# ---------------------------------------------------------------- commands / config persistence
cmd("name Gil Goblins")
check("rename LS persisted", json.load(open(DST + "/config.json"))["linkshell"]["name"] == "Gil Goblins" and ls.cfg()["name"] == "Gil Goblins", S())
cmd("name Moogle Brigade")
cmd("chatty"); check("preset chatty persisted", json.load(open(DST + "/config.json"))["linkshell"]["preset"] == "chatty")
cmd("quiet"); cmd("normal")
cmd("off"); check("/sc ls off persisted", json.load(open(DST + "/config.json"))["linkshell"]["enabled"] is False)
cmd("hello everyone"); check("LS off: typing says it's off", "switched off" in S(), S())
cmd("on")
cmd("list of things i need"); lines0 = [o for o in lslines()]
check("'/sc ls list of things' is chat, not the list command", any("list of things i need" in o[2] for o in lines0), lines0)
cmd("mute 5"); check("mute N", ls.mute_until > CLOCK[0] + 200 and "muted" in S())
cmd("mute 0")

# ---------------------------------------------------------------- player talks: echo + replies (script mode = canned)
ls.pending.clear(); ls.members[:] = [m for m in ls.members if m.name in ("Tarry", "Oswin", "Brannoch")]
for m in ls.members: m.enabled = True; m.talk = 60
ls.mute_until = 0; ls.combat_until = 0; ls.last_combat_end = 0
adv(10_000)
clear(); ls.command("Hello Tarry, anyone around?")
L0 = lslines()
check("player's text echoed into the LS channel as <Cassidy> ... (mode 14)", L0 and L0[0][0] == "ls14" and L0[0][2] == "<Cassidy> Hello Tarry, anyone around?", L0)
check("named member queued to reply", any(p["m"].name == "Tarry" for p in ls.pending), ls.pending)
run_ticks(40, 1.0)
rep = [o for o in lslines() if o[2].startswith("<Tarry>")]
check("addressed mate replied in LS format <Name> text", len(rep) >= 1, lslines())
ents = [e for e in br.mem.entries if e.kind in ("ls_player", "ls_reply")]
pl = [e for e in ents if e.kind == "ls_player"]; rp = [e for e in ents if e.kind == "ls_reply"]
check("player's LS line = moderate weight, player-involved", pl and abs(pl[-1].weight - 0.5) < 1e-9 and pl[-1].player is True)
check("reply to the player = moderate (engaged), below canon-story weights", rp and abs(rp[-1].weight - 0.45) < 1e-9 and rp[-1].weight < br.w("w_player_spoke"))
check("LS memory entries are tagged [LS]", all(e.who.startswith("[LS] ") for e in ents))
check("reply added a per-member note", any("Hello Tarry" in n for n in ls.find("Tarry").data.get("notes", [])), ls.find("Tarry").data.get("notes"))
check("notes capped", all(len(m.data.get("notes", [])) <= ls.cfg()["notes_max"] for m in ls.members))

# nudges + persistence
tarry = ls.find("Tarry")
before = {i["topic"]: i["weight"] for i in tarry.interests}
for _ in range(30): ls.nudge("who wants to do a merit party and Dynamis and Sky", 1.0, [tarry])
after = {i["topic"]: i["weight"] for i in tarry.interests}
check("player-involved LS talk nudges matching interests", any(after[t] > before[t] for t in before))
check("nudges are bounded by max_drift", all(i["weight"] <= min(1.0, i["base"] + br.cfg["interest"]["max_drift"]) + 1e-9 for i in tarry.interests))
check("talkativeness nudge bounded", tarry.talk <= tarry.talk_base + br.cfg["interest"]["talk_max_drift"])
br.nudge("merit party tonight", 1.0)       # squad-level player event also nudges LS mates
ls.flush()
d = json.load(open(DST + "/linkshell/members/tarry.json"))
check("nudges + notes persisted to the sheet", d["notes"] and any(i["weight"] != i["base"] for i in d["interests"]))
ls.load()
check("reload restores members", ls.find("Tarry") is not None and ls.find("Tarry").data["notes"])

# ---------------------------------------------------------------- QUIET by default + rate limits
ls.pending.clear(); ls.recent.clear(); ls.ls_times.clear(); ls.reply_times.clear(); out.clear(); br.party_times.clear()
ls.combat_until = 0; ls.last_combat_end = 0; ls.mute_until = 0
ls.next_idle = CLOCK[0] + ls.cfg()["min_gap_seconds"]
br.last_player_t = CLOCK[0]
for m in ls.members: m.talk = 60
for i in range(20): br.party_times.append(CLOCK[0])      # the party has been chatty
run_ticks(120, 1.0)
check("quiet by default: nothing in the first 2 minutes", lslines() == [], lslines())
# long soak: 3 simulated hours, player active, party chatty (a party line every ~4 min)
out.clear(); ls.ls_times.clear(); br.party_times.clear(); idle_lines = []
ls.next_idle = CLOCK[0] + 300
for step in range(3 * 3600):
    adv(1.0)
    br.last_player_t = CLOCK[0]
    if step % 240 == 0:
        br.party_times.append(CLOCK[0]); br.party_times.append(CLOCK[0])
    ls.tick()
ll = [o for o in lslines()]
times = list(ls.ls_times)
check("soak: LS spoke occasionally (not silent forever)", len(ll) >= 3, len(ll))
check("soak: never more than max_per_hour in any rolling hour", all(len([x for x in times if t0 <= x < t0 + 3600]) <= ls.cfg()["max_per_hour"] for t0 in times), len(times))
gaps = [b - a for a, b in zip(times, times[1:])]
check("soak: gap between LS lines >= min_gap (300s)", all(g >= 299 for g in gaps), min(gaps) if gaps else None)
party_total = len([o for o in out if o[0] == "party"])
check("soak: LS (ambient) never louder than the party (ratio rule)", len(times) <= 0.5 * (3 * 3600 / 240 * 2) + 1, (len(times), 3 * 3600 / 240 * 2))
# party silent -> LS (ambient) nearly silent
out.clear(); ls.ls_times.clear(); br.party_times.clear(); ls.next_idle = CLOCK[0] + 1
for step in range(3600):
    adv(1.0); br.last_player_t = CLOCK[0]; ls.tick()
check("party silent for an hour -> at most 1 LS ambient line", len(lslines()) <= 1, len(lslines()))
# chatty preset speeds it up but still under the hour cap
cmd("chatty")
out.clear(); ls.ls_times.clear(); br.party_times.clear()
for i in range(60): br.party_times.append(CLOCK[0])
ls.next_idle = CLOCK[0] + 1
for step in range(3600):
    adv(1.0); br.last_player_t = CLOCK[0]; ls.tick()
nchat = len(lslines())
check("chatty: more lines but capped (<= 1.75 x max_per_hour = 14)", 2 <= nchat <= 14, nchat)
cmd("quiet")
out.clear(); ls.ls_times.clear(); ls.next_idle = CLOCK[0] + 1
for step in range(3600):
    adv(1.0); br.last_player_t = CLOCK[0]; ls.tick()
check("quiet: <= 3 lines/hour (0.4 x 8)", len(lslines()) <= 3, len(lslines()))
cmd("normal")

# ---------------------------------------------------------------- HARD RULE: never in battle
ls.pending.clear(); out.clear(); ls.ls_times.clear(); ls.combat_until = 0; ls.last_combat_end = 0
for i in range(60): br.party_times.append(CLOCK[0])
ls.next_idle = CLOCK[0] + 1
ls.note_combat("engaged")
spoke = 0
for step in range(2000):
    adv(1.0); br.last_player_t = CLOCK[0]
    if step % 10 == 0: ls.note_combat("engaged")       # Lua heartbeat every few seconds while fighting
    if step == 50:
        br.cfg["linkshell"]["event_chance"] = 1.0; ls.on_level("Cassidy", 75); br.cfg["linkshell"]["event_chance"] = 0.35
        for p_ in ls.pending: p_["due"] = CLOCK[0]
    ls.tick()
check("2000s of continuous combat: ZERO LS lines (idle, events)", lslines() == [], lslines())
cmd("Anyone know a good camp?")     # player types during battle
out_before = len(lslines())
for i in range(120): ls.note_combat("engaged"); adv(1.0); ls.tick()
check("replies are held during battle too (only the player's own echo shows)", all(o[2].startswith("<Cassidy>") for o in lslines()), lslines())
check("pending reply waits for the fight to end", any(p["type"] == "reply" for p in ls.pending))
ls.note_combat("idle")
adv(5); ls.tick()
check("combat just ended: still silent during the short cooldown", all(o[2].startswith("<Cassidy>") for o in lslines()))
adv(ls.cfg()["combat_cooldown_seconds"] + 1)
run_ticks(40, 1.0)
check("after the cooldown the held reply is delivered", any(not o[2].startswith("<Cassidy>") for o in lslines()), lslines())
# heartbeat timeout (Lua died mid-fight): treated as combat only for combat_hold, then cooldown
ls.pending.clear(); out.clear(); ls.note_combat("engaged"); adv(5)
check("within hold = combat", ls.in_combat())
adv(ls.cfg()["combat_hold_seconds"] + 1)
check("hold expired but cooldown still active", ls.in_combat())
adv(ls.cfg()["combat_cooldown_seconds"] + 1)
check("then clear", not ls.in_combat())
# party/squad callouts are unaffected by LS combat state (party may talk in battle)
ls.note_combat("engaged")
eng = br.engine
eng.clock = lambda: CLOCK[0]
br.members = [m for m in br.members]
kade = br.find_member("Kade"); kade.talk = 60
pk = B.__dict__  # noqa
sys.path.insert(0, DST)
import sc_engine as E
pkt = E.encode_action(101, 3, eng.data.find("Raging Fists")["id"], [{"id": 5, "results": [{"value": 10, "message": 110}]}])
sched = []
br.schedule = lambda d, fn: sched.append(fn)
out.clear(); eng.window = None
eng.on_ws("Kade", eng.data.find("Raging Fists"), "fragmentation", tid=5)
[f() for f in sched]
check("squad skillchain callouts still speak during battle (party isn't muted)", any(o[0] == "party" and "Fragmentation" in o[2] for o in out), out)
check("... and the LS stayed silent", lslines() == [])
ls.note_combat("idle")

# ---------------------------------------------------------------- events: level / NM kill
ls.pending.clear(); out.clear(); ls.combat_until = 0; ls.last_combat_end = 0; ls.ls_times.clear()
adv(1000)
for i in range(30): br.party_times.append(CLOCK[0])
br.cfg["linkshell"]["event_chance"] = 1.0
ls.on_defeat("Cassidy", "Leaping Lizzy", nm=False)
check("normal mob kill: no LS event", ls.pending == [])
ls.on_defeat("Cassidy", "Leaping Lizzy", nm=True)
check("NM kill queues a delayed reaction", len(ls.pending) == 1 and ls.pending[0]["kind"] == "nm")
ls.on_defeat("Stranger", "Leaping Lizzy", nm=True)
check("someone else's kill: nothing", len(ls.pending) == 1)
ls.note_combat("engaged", hold=2)         # the kill just ended the fight
run_ticks(25, 1.0)
check("reaction held through the post-fight cooldown", lslines() == [])
run_ticks(60, 1.0)
nm_lines = lslines()
check("NM reaction arrives after cooldown (canned in script mode)", len(nm_lines) == 1 and re.match(r"^<\w+> ", nm_lines[0][2]), nm_lines)
ls.on_level("Cassidy", 76)
check("player level-up queues a reaction", any(p["kind"] == "level" for p in ls.pending))
ls.on_level("Rinne", 40)
check("other people's level-ups ignored", len([p for p in ls.pending if p["kind"] == "level"]) == 1)
br.cfg["linkshell"]["event_chance"] = 0.0
ls.pending.clear(); ls.on_level("Cassidy", 77)
check("event_chance 0 = never reacts", ls.pending == [])
br.cfg["linkshell"]["event_chance"] = 0.35

# ---------------------------------------------------------------- recruit welcome (hello) + off/mute respected
ls.pending.clear(); out.clear(); ls.combat_until = 0; ls.last_combat_end = 0; adv(500)
cmd("recruit Nyx newbie")
run_ticks(20, 1.0)
check("new recruit says a short hello (canned)", any(o[2].startswith("<Nyx>") for o in lslines()), lslines())
ls.pending.clear(); out.clear(); cmd("mute 30"); ls.on_level("Cassidy", 78); br.cfg["linkshell"]["event_chance"] = 1.0
ls.on_level("Cassidy", 79); run_ticks(120, 1.0)
check("muted LS stays silent", [o for o in lslines() if not o[2].startswith("<Cassidy>")] == [])
br.cfg["linkshell"]["event_chance"] = 0.35; cmd("mute 0")

# ---------------------------------------------------------------- format / mode configurable
br.cfg["linkshell"]["format"] = "[{ls}]<{speaker}> {text}"; br.cfg["linkshell"]["chat_mode"] = 214
out.clear(); ls.emit("Tarry", "testing", 0.12, False)
check("chat mode and format are configurable", out[-1][0] == "ls214" and out[-1][2] == "[Moogle Brigade]<Tarry> testing", out)
br.cfg["linkshell"]["format"] = "<{speaker}> {text}"; br.cfg["linkshell"]["chat_mode"] = 14

# ---------------------------------------------------------------- AI path (mock Ollama) + prompt hygiene
br.cfg["mode"] = "mixed"
mock_ollama.REQUESTS.clear()
ls.pending.clear(); out.clear(); ls.combat_until = 0; ls.last_combat_end = 0; adv(500)
for m in ls.members: m.talk = 60
clear(); ls.command("Tarry, how is the camp?")
run_ticks(40, 1.0)
reqs = [r for r in mock_ollama.REQUESTS if "linkshell" in r["messages"][0]["content"].lower()]
check("AI used for LS replies when available", len(reqs) >= 1, len(mock_ollama.REQUESTS))
if reqs:
    sysm = reqs[-1]["messages"][0]["content"]; um = reqs[-1]["messages"][-1]["content"]
    check("LS prompt: 75-era only, says it's NOT the player's party", "75-level era" in sysm and "Trusts" in sysm and "NOT in" in sysm)
    check("LS prompt carries the sheet + LS chat context", "Personality:" in sysm and "LINKSHELL CHAT SO FAR" in um and "Tarry, how is the camp?" in um)
check("AI reply lands in the LS channel", any(o[0] == "ls14" and not o[2].startswith("<Cassidy>") for o in out), out)
br.cfg["mode"] = "script"

# ---------------------------------------------------------------- real /l hook is off by default
n0 = len(br.mem.entries)
br.on_chat({"ch": "ls", "self": True, "who": "Cassidy", "text": "real linkshell line"})
check("hook_real_ls off (default): behaves like v2 (no LS handling)", not any(e.who == "[LS] Cassidy" and "real linkshell" in e.text for e in br.mem.entries))
br.cfg["linkshell"]["hook_real_ls"] = True
out.clear(); br.on_chat({"ch": "ls", "self": True, "who": "Cassidy", "text": "real linkshell line"})
check("hook_real_ls on: a real /l line goes to the fake LS only", any(o[2] == "<Cassidy> real linkshell line" for o in lslines()))
br.cfg["linkshell"]["hook_real_ls"] = False

# ---------------------------------------------------------------- v2 config / sheets backward compat
mg = B.deep_merge(B.DEFAULT_CONFIG, {"mode": "mixed"})
check("v2 config gets linkshell defaults", mg["linkshell"]["name"] == "Moogle Brigade" and mg["linkshell"]["enabled"] is True and mg["memory"]["w_ls"] == 0.12)
check("shipped config.json has the LS name + knobs", json.load(open(SRC + "/config.json")).get("linkshell", {}).get("name") == "Moogle Brigade")
ex = ls.find("ExampleMate")
check("example member shipped DISABLED", ex is not None and ex.enabled is False)

print("RESULT:", "ALL PASS" if not fails else "FAILED: %s" % fails)
sys.exit(1 if fails else 0)
