"""v3.4: group addressing (y'all etc.) beats the follow-up partner and single-mate rules; Tale Keeper plans the answer chain."""
from _v34_fixture import *
import random
TK = B.tk_mod
# ---- word list
for w in ["yall", "y'all", "ya'll", "you all", "all of you", "you guys", "hey guys", "everyone", "everybody", "team", "party", "squad", "folks", "gang",
          "friends", "both of you", "you two", "you three", "Y'ALL ready?", "Yall wanna rest?"]:
    check("group word: %r" % w, TK.is_group_address(w), w)
check("plain line is not a group address", not TK.is_group_address("Better lol right kade ?"))
check("bare greetings detected", all(TK.is_bare_greeting(x) for x in ["good morning", "Hello!", "hey there", "yo"]) and not TK.is_bare_greeting("hello Kade, how are you"))

hello(["Cassidy", "Kade", "Rinonana"])
SPOKEN = []
orig_speak = br.speak
def spy(name, text, gap=None, is_member=True):
    SPOKEN.append((name, text, gap)); return orig_speak(name, text, gap=0.05)
br.speak = spy
REPLY["fn"] = lambda who, user: "Give me a minute."

# ---- the logged failure: Rino was just talked to, then "yall"
chat("Rinonana, you ready?")
flush(); SPOKEN.clear(); LOG.clear(); CALLS.clear()
check("setup: Rinonana is the follow-up partner", br.conv_partner is not None and br.conv_partner.name == "Rinonana", br.conv_partner)
REPLY["fn"] = lambda who, user: "%s here, ready." % who
chat("what about the rest of you, yall ready to go?")
flush()
glog = [l for l in LOG if l.startswith("talekeeper: group chain")]
check("'yall' logged as a group chain", len(glog) == 1, LOG)
check("both present mates are in the chain (follow-up partner rule overridden)", glog and "Kade" in glog[0] and "Rinonana" in glog[0], glog)
check("both Kade and Rinonana actually spoke", {s[0] for s in SPOKEN} >= {"Kade", "Rinonana"}, SPOKEN)
check("log format 'talekeeper: group chain -> [A, B]'", glog and glog[0].startswith("talekeeper: group chain -> ["), glog)
check("chain length <= present mates + 1 extra", len({s[0] for s in SPOKEN}) <= 2 and len(SPOKEN) <= 3, SPOKEN)
check("chain clears the single follow-up partner", br.conv_partner is None)

# ---- order: second sees the first's reply; stagger
order = [c[0] for c in CALLS]
check("two LLM calls in chain order (+ optional extra)", len(order) in (2, 3) and order[0] != order[1], order)
check("second mate's prompt contains the first mate's reply", CALLS[1][2].count("here, ready.") >= 1 and ('%s said: "%s here, ready."' % (order[0], order[0])) in CALLS[1][2], CALLS[1][2][-400:])
check("first mate's prompt tells it to answer first and not to see others", "You answer first" in CALLS[0][2] and "So far" not in CALLS[0][2])
check("later gap staggered 1.5-4 s", all(1.5 <= g <= 4.0 for n, t, g in SPOKEN[1:] if g), SPOKEN)

# ---- group word beats the single-mate rule ("only Kade is the sole conversational mate")
hello(["Cassidy", "Kade", "Rinonana"])
SPOKEN.clear(); LOG.clear(); CALLS.clear()
chat("hey everyone, ready to go?")
flush()
check("'everyone' with 2 present -> chain with both", any("group chain" in l and "Kade" in l and "Rinonana" in l for l in LOG), LOG)

# ---- named first
r = random.Random(1)
ms = br.active_members()
chain, extra = TK.plan_chain(ms, "Rinonana, y'all ready?", r, br.cfg, False, [br.find_member("rinonana")])
check("a mate named in the message goes first", chain[0].name == "Rinonana", [m.name for m in chain])

# ---- only one present: chain of one, no extra
hello(["Cassidy", "Kade"])
SPOKEN.clear(); LOG.clear()
chat("y'all alright?")
flush()
check("one present mate -> chain of one, he answers", [s[0] for s in SPOKEN] == ["Kade"] and any("-> [Kade]" in l for l in LOG), (SPOKEN, LOG))
check("absent mate never in a chain", not any("Rinonana" in l for l in LOG if "group chain" in l))

# ---- battle cap, size cap, extra cap
hello(["Cassidy", "Kade", "Rinonana", "Scarlet", "Raimbaud", "Nhaja"])
ms = br.active_members()
check("five present", len(ms) == 5, [m.name for m in ms])
bad = 0
for seed in range(60):
    c, e = TK.plan_chain(ms, "everyone ready?", random.Random(seed), br.cfg, False, [])
    if len(c) > 5 or (e and len(c) < 2): bad += 1
check("chain never longer than present mates; extra only with >=2", bad == 0)
bad = 0
for seed in range(60):
    c, e = TK.plan_chain(ms, "everyone ready?", random.Random(seed), br.cfg, True, [])
    if len(c) > 2 or e: bad += 1
check("in battle: at most 2 and no extra exchange", bad == 0)
cfg2 = json.loads(json.dumps(br.cfg)); cfg2["group_chain"]["max_extra_exchanges"] = 0
check("max_extra_exchanges 0 -> never an extra", all(not TK.plan_chain(ms, "all", random.Random(s), cfg2, False, [])[1] for s in range(60)))
extras = sum(1 for s in range(200) if TK.plan_chain(ms, "all", random.Random(s), br.cfg, False, [])[1])
check("extra exchange happens sometimes with defaults (%d/200)" % extras, 20 < extras < 120)
quiet = br.find_member("scarlet"); quiet.talk = 0
c, e = TK.plan_chain(br.active_members(), "everyone?", random.Random(1), br.cfg, False, [])
check("a silent (talk 0) mate is not in the chain", all(m.name != "Scarlet" for m in c), [m.name for m in c])
quiet.talk = 50

# ---- extra exchange wiring: first mate answers the last speaker
hello(["Cassidy", "Kade", "Rinonana"])
br.cfg["group_chain"]["extra_chance"] = 100
SPOKEN.clear(); CALLS.clear(); LOG.clear()
chat("you two, ready?")
flush()
check("extra exchange: 3 spoken lines, first mate again", len(SPOKEN) == 3 and SPOKEN[0][0] == SPOKEN[2][0], SPOKEN)
check("extra exchange logged", any("+1 extra" in l for l in LOG), LOG)
br.cfg["group_chain"]["extra_chance"] = 0

# ---- battle: shorter
br.in_fight = True
br.cfg["group_chain"]["extra_chance"] = 100
SPOKEN.clear(); LOG.clear()
chat("team, focus fire!")
flush()
check("battle chain <= 2 and no extra", len(SPOKEN) <= 2 and not any("+1 extra" in l for l in LOG), (SPOKEN, LOG))
br.in_fight = False; br.cfg["group_chain"]["extra_chance"] = 35

# ---- bare greeting: group unless an active follow-up partner
hello(["Cassidy", "Kade", "Rinonana"])
br.conv_partner = None
SPOKEN.clear(); LOG.clear()
chat("good morning!")
flush()
check("party-wide greeting with no follow-up -> group chain", any("group chain" in l for l in LOG), LOG)
chat("Rinonana, how are you?")
flush(); SPOKEN.clear(); LOG.clear()
chat("hello!")
flush()
check("bare greeting right after talking to Rinonana stays with her (follow-up)", not any("group chain" in l for l in LOG) and [s[0] for s in SPOKEN] == ["Rinonana"], (LOG, SPOKEN))

# ---- config off -> old behaviour
br.cfg["group_chain"]["enabled"] = False
br.conv_partner = None
SPOKEN.clear(); LOG.clear()
chat("yall ready?")
flush()
check("group_chain.enabled false -> no chain", not any("group chain" in l for l in LOG), LOG)
br.cfg["group_chain"]["enabled"] = True
check("shipped defaults: group_chain.enabled true, max_extra_exchanges 1", B.DEFAULT_CONFIG["group_chain"]["enabled"] is True and B.DEFAULT_CONFIG["group_chain"]["max_extra_exchanges"] == 1)
print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
