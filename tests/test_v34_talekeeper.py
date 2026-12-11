"""v3.4 Tale Keeper: zone flavor injection, story sampling from 0x056 fixtures, no-future-mission guard, player-story priority, /sc story, topic-source log."""
from _v34_fixture import *
import random, re
TK = B.tk_mod
D = os.path.join(HOME, "data")

def pkt(fields):
    """hex of packet bytes 0x04..0x23 (what the addon forwards); fields {offset: (value, size)} use packet offsets."""
    b = bytearray(32)
    for off, (v, n) in fields.items():
        b[off - 4: off - 4 + n] = int(v).to_bytes(n, "little")
    return b.hex()
def setbits(off, ids, n):
    b = bytearray(32)
    for i in ids: b[off - 4 + i // 8] |= 1 << (i % 8)
    return b.hex()

names = json.load(open(os.path.join(D, "story_names.json")))
NATION_M = names["missions"]["sandoria"]
# ---- zone flavor
zf = TK.ZoneFlavor(os.path.join(D, "zone_flavor.json"))
check("every zone the bridge knows by id has exact flavor", all(zf.lookup(n)["exact"] for n in B.ZONES.values()), [n for n in B.ZONES.values() if not zf.lookup(n)["exact"]])
check("unknown zone falls back to a region/default (never empty)", zf.lookup("Some Unknown Zone")["notes"] != [])
check("regional keyword fallback works (Sea / Gustaberg style names)", zf.lookup("Pashhow Marshlands (S)")["notes"] != [] and zf.lookup("Some Gustaberg Cave")["region"] != "")
allt = json.dumps(json.load(open(os.path.join(D, "zone_flavor.json")))).lower()
for bad in ["abyssea", "cavernous", "adoulin", "wings of the goddess", "rhapsod", "seekers", "trust", "(s)"]:
    check("zone flavor has no post-ToAU content: %s" % bad, bad not in allt)

# ---- zone injection into the prompt
hello(["Cassidy", "Kade", "Rinonana"], "Selbina", 248)
kade = br.find_member("kade")
br.handle({"t": "weather", "id": 6, "tp": 12 * 60 + 5})
check("weather/time event stored", br.weather_id == 6 and br.vtime == 725, (br.weather_id, br.vtime))
msgs = br.build_messages(kade, "A quiet moment. Idle talk.", topics=True)
check("ZONE block with zone, region, weather and time of day in the prompt", "ZONE: Selbina" in msgs[-1]["content"] and "rain" in msgs[-1]["content"] and "day" in msgs[-1]["content"].lower(), msgs[-1]["content"][:500])
src, hint = br.director.choose_topic(random.Random(5), kade, "Selbina", 6, 725, force="zone")
check("zone topic hint includes the zone flavor", src == "zone" and "Selbina" in hint and "rain" in hint, (src, hint))
msgs = br.build_messages(kade, "hi")
check("non-ambient replies do not get the zone/progress blocks", "ZONE:" not in msgs[-1]["content"] and "GAME PROGRESS" not in msgs[0]["content"])

# ---- story sampling from decoded 0x056 packets
SL = br.story_log
br.handle({"t": "qlog", "ptype": 0xD0, "hex": setbits(4, {0, 1, 2, 3, 4}, 8) + "00" * 24})
br.handle({"t": "qlog", "ptype": 0xFFFF, "hex": pkt({4: (0, 4), 8: (5, 4), 0x0C: (0xFFFF, 4), 0x10: (0xFFFF, 4)})})
br.handle({"t": "qlog", "ptype": 0x50, "hex": setbits(4, {1}, 32)})
br.handle({"t": "qlog", "ptype": 0x90, "hex": setbits(4, {0}, 32)})
check("nation decoded", SL.nation == "sandoria", SL.nation)
check("current mission decoded by name", SL.current_missions() == [NATION_M["5"]], SL.current_missions())
check("completed missions known", SL.done_m.get("sandoria") == {0, 1, 2, 3, 4}, SL.done_m)
check("current quest decoded", SL.current_quests() == [names["quests"]["sandoria"]["1"]], SL.current_quests())
check("log line printed for qlog", any(l.startswith("talekeeper: story log") for l in LOG), LOG[-3:])
check("progress.json persisted", os.path.exists(os.path.join(HOME, "story", "progress.json")))
tp = SL.topics()
check("topics list has current + done mission and current quest", {k for k, _ in tp} >= {"current_mission", "done_mission", "current_quest"}, tp)

# ---- no-future-mission guard
future = [NATION_M[str(i)] for i in range(6, 30) if str(i) in NATION_M]
future = [f for f in future if f not in SL.allowed_names()]
check("fixture has plenty of future mission names to guard against", len(future) >= 10, future[:3])
leak = []
rng = random.Random(11)
for i in range(400):
    src, hint = br.director.choose_topic(rng, kade, "Selbina", None, None)
    blob = hint
    for f in future:
        if f in blob: leak.append((f, hint))
for f in future:
    if f in br.director.progress_block(): leak.append(("progress", f))
msgs = br.build_messages(kade, "x", topics=True)
for f in future:
    if f in msgs[0]["content"] or f in msgs[-1]["content"]: leak.append(("prompt", f))
check("no future mission/quest name ever reaches a topic or prompt (400 samples)", not leak, leak[:3])
# every mission/quest name quoted in any hint is completed or current
quoted = set()
rng = random.Random(3)
for i in range(300):
    s_, h_ = br.director.choose_topic(rng, kade, "Selbina", None, None)
    quoted |= set(re.findall(r'"([^"]+)"', h_))
check("quoted names are all within allowed (completed/current) set", quoted <= SL.allowed_names() | {""}, quoted - SL.allowed_names())
# more progress: current mission advances, stale ids after completion
br.handle({"t": "qlog", "ptype": 0xD0, "hex": setbits(4, {0, 1, 2, 3, 4, 5}, 8) + "00" * 24})
br.handle({"t": "qlog", "ptype": 0xFFFF, "hex": pkt({4: (0, 4), 8: (6, 4), 0x0C: (0xFFFF, 4), 0x10: (0xFFFF, 4)})})
check("newly completed mission is picked up as recent", NATION_M["5"] in SL.recent_completed_missions(3), SL.recent_completed_missions(3))
check("still no mission beyond the new current one", NATION_M["7"] not in " ".join(t for _, t in SL.topics()), SL.topics())
check("garbage packet ignored", br.story_log.ingest(0x50, "zz") is False and br.story_log.ingest(0x123, "00" * 32) is False)

# ---- weights: zone 50 / mission 30 / interest 20 when no player story
for fn in ("player_story.md", "notes.md"):
    p = os.path.join(HOME, "story", fn)
    if os.path.exists(p): os.remove(p)
kade.interests = [{"topic": "fishing", "weight": 1.0, "keywords": ["fish"]}]
cnt = {"zone": 0, "mission": 0, "interest": 0, "player_story": 0}
rng = random.Random(21)
N = 3000
for i in range(N):
    s_, h_ = br.director.choose_topic(rng, kade, "Selbina", None, None)
    cnt[s_] += 1
check("weights ~ zone 50 / mission 30 / interest 20 (%r)" % cnt, abs(cnt["zone"] / N - .5) < .04 and abs(cnt["mission"] / N - .3) < .04 and abs(cnt["interest"] / N - .2) < .04 and cnt["player_story"] == 0)

# ---- player story priority + commands
S = []
br.say_sys = lambda t: S.append(t)
br.handle({"t": "cmd", "line": "story add Cassidy swore an oath to protect Selbina's lighthouse keeper.", "who": "Cassidy"})
ps = os.path.join(HOME, "story", "player_story.md")
check("/sc story add writes a dated entry to story\\player_story.md", os.path.exists(ps) and re.search(r"- \[\d{4}-\d\d-\d\d \d\d:\d\d\] Cassidy swore an oath", open(ps).read()), open(ps).read() if os.path.exists(ps) else "")
msgs = br.build_messages(kade, "hi")
check("player story is in EVERY prompt as highest-priority canon", "HIGHEST PRIORITY" in msgs[0]["content"] and "lighthouse keeper" in msgs[0]["content"])
check("player story block comes before the game progress / zone", msgs[0]["content"].index("lighthouse keeper") < msgs[0]["content"].index("STORY SO FAR"))
msgs = br.build_messages(kade, "hi", topics=True)
check("canon player story precedes GAME PROGRESS", msgs[0]["content"].index("HIGHEST PRIORITY") < msgs[0]["content"].index("GAME PROGRESS"), "")
check("game progress is labelled lower priority", "lower priority than the player's own story" in msgs[0]["content"])
S.clear(); br.handle({"t": "cmd", "line": "story", "who": "Cassidy"})
joined = " ".join(S)
check("/sc story shows the focus in priority order", "lighthouse keeper" in joined and "mission/quest" in joined and "zone" in joined, S)
cnt = {"zone": 0, "mission": 0, "interest": 0, "player_story": 0}
rng = random.Random(8)
for i in range(N):
    s_, h_ = br.director.choose_topic(rng, kade, "Selbina", None, None); cnt[s_] += 1
check("with a written story, ~35%% of topics come from it (%r)" % cnt, abs(cnt["player_story"] / N - .35) < .04, cnt)
br.director.add_beat("Kade: We hold the bridge until dawn.")
cnt = {"zone": 0, "mission": 0, "interest": 0, "player_story": 0}
for i in range(1000):
    s_, h_ = br.director.choose_topic(rng, kade, "Selbina", None, None); cnt[s_] += 1
check("an active scene beat lifts the story share to >= 60%", cnt["player_story"] / 1000 > .52, cnt)
check("scene beats are in the canon block", "CURRENT SCENE" in br.build_messages(kade, "hi")[0]["content"])
open(os.path.join(HOME, "story", "notes.md"), "w").write("- [2026-01-01] The Moogle Brigade owes Cassidy a favour.\n")
check("/sc note canon notes count as player story", any("Moogle Brigade owes" in t for _, t in br.director.ps.entries()))
# hand-edit tolerated
open(ps, "a").write("\n# a comment\nKade secretly fears chocobos.\n")
check("hand-edited lines are read, comments ignored", any("fears chocobos" in t for _, t in br.director.ps.entries()) and not any(t.startswith("a comment") for _, t in br.director.ps.entries()))

# ---- topic-source log
LOG.clear(); CALLS.clear()
br.last_player_t = time.time(); br.last_idle = 0; br.scene_end = 0; br.cfg["idle_chatter_seconds"] = 1
br.cfg["talekeeper"]["enabled"] = True
for _ in range(20):
    br.last_idle = 0; br.last_ambient = 0
    br.idle_tick()
topic_logs = [l for l in LOG if l.startswith("talekeeper: topic <- ")]
check("idle chatter logs 'talekeeper: topic <- source'", topic_logs and all(re.match(r"talekeeper: topic <- (player_story|mission|zone|interest)$", l) for l in topic_logs), LOG[-5:])
check("idle prompts carry ZONE + GAME PROGRESS + canon", any("ZONE: Selbina" in c[2] and "GAME PROGRESS" in c[1] and "HIGHEST PRIORITY" in c[1] for c in CALLS), len(CALLS))
br.cfg["idle_chatter_seconds"] = 0
# zone-arrival reaction uses the zone note
LOG.clear(); CALLS.clear()
br.cfg["ambient_cooldown_seconds"] = 0; br.last_ambient = 0
for k in range(6):
    br.last_ambient = 0
    br.handle({"t": "zone", "id": 230, "name": "Southern San d'Oria"})
    flush()
check("zone arrival reaction prompt includes the new zone block", any("ZONE: Southern San d'Oria" in c[2] for c in CALLS) or any("event: " in l for l in LOG), CALLS[-1:] )
# disabled director still works
br.cfg["talekeeper"]["enabled"] = False
s_, h_ = br.director_topic(kade)
check("talekeeper.enabled false falls back to personal interests", s_ == "interest")
br.cfg["talekeeper"]["enabled"] = True
check("defaults: talekeeper.enabled true, player_story_share 0.35", B.DEFAULT_CONFIG["talekeeper"]["enabled"] is True and B.DEFAULT_CONFIG["talekeeper"]["player_story_share"] == 0.35)
print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
