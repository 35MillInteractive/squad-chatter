"""v3.4: presence awareness (PRESENT vs ABSENT), absent-vocative post-filter + one regen, sentence-boundary trimming/splitting, truncation retry."""
from _v34_fixture import *
B_ = B
hello(["Cassidy", "Rinonana", "Kade"])
rino = br.find_member("rinonana")
# ---- prompt: presence
CALLS.clear()
msgs = br.build_messages(rino, "Cassidy says: hi.")
sysm, user = msgs[0]["content"], msgs[-1]["content"]
check("user prompt lists PRESENT incl. Cassidy, Kade, Rinonana(you)", "PRESENT RIGHT NOW" in user and "Kade" in user.split("NOT WITH")[0] and "Rinonana (you)" in user, user)
check("user prompt lists Raimbaud as NOT WITH THE PARTY", "NOT WITH THE PARTY RIGHT NOW" in user and "Raimbaud" in user.split("NOT WITH THE PARTY RIGHT NOW")[1], user)
check("Raimbaud not in the PRESENT list", "Raimbaud" not in user.split("NOT WITH THE PARTY")[0], user.split("NOT WITH THE PARTY")[0])
check("system prompt carries the same presence block", "NOT WITH THE PARTY RIGHT NOW" in sysm and "Scarlet" in sysm.split("NOT WITH THE PARTY RIGHT NOW")[1])
check("rules tell the model only PRESENT people can hear it", "Only the people listed as PRESENT" in sysm)
check("no old-style 'PARTY:' line that could imply Raimbaud is here", "PARTY:" not in user)
br.mem.add("Raimbaud", "Hold the line, Rinonana!", 0.9, True, "squad")
msgs = br.build_messages(rino, "Cassidy says: hi.")
check("memory line from an absent mate is marked away", "Raimbaud (away now): Hold the line" in msgs[-1]["content"], msgs[-1]["content"][-400:])
hello(["Cassidy", "Rinonana", "Kade", "Raimbaud"])
msgs = br.build_messages(rino, "x")
check("when Raimbaud IS in the party he is listed present", "Raimbaud" in msgs[-1]["content"].split("PRESENT RIGHT NOW")[1].split("NOT WITH")[0], msgs[-1]["content"][:300])
hello(["Cassidy", "Rinonana", "Kade"])

# ---- post-filter
POST = br.drop_absent_addressed
t, hit = POST("Raimbaud, cover me! Kade has this.")
check("vocative to absent mate dropped, rest kept", hit == ["Raimbaud"] and t == "Kade has this.", (t, hit))
t, hit = POST("Kade, you're doing fine, and Raimbaud, you're doing great.")
check("'and Raimbaud, you're' dropped", hit == ["Raimbaud"] and "Raimbaud" not in t, (t, hit))
t, hit = POST("Stay close, Raimbaud!")
check("trailing ', Raimbaud!' dropped", bool(hit) and not t, (t, hit))
t, hit = POST("Raimbaud is right here with us.")
check("'Raimbaud is right here' dropped", bool(hit), (t, hit))
t, hit = POST("I wish Raimbaud were here, he always knew the way.")
check("wishing / remembering Raimbaud is allowed", not hit and "wish Raimbaud" in t, (t, hit))
t, hit = POST("Raimbaud once taught me that trick.")
check("a memory about Raimbaud is allowed", not hit, (t, hit))
t, hit = POST("Kade, cover me!")
check("present mate vocative untouched", not hit and t == "Kade, cover me!", (t, hit))

# ---- regen once on absent address
CALLS.clear()
seq = ["Raimbaud, cover me! Nice weather.", "Nice weather, isn't it, Kade."]
REPLY["fn"] = lambda who, user: seq.pop(0) if seq else "Aye."
lines_ = br.gen_lines(rino, "Cassidy says: hi.")
check("regenerated once after addressing an absent mate", len(CALLS) == 2, len(CALLS))
check("regen prompt carries the absent reminder", "Raimbaud is NOT here right now" in CALLS[1][2], CALLS[1][2][-300:])
check("final lines do not address Raimbaud", lines_ and "Raimbaud" not in " ".join(lines_), lines_)
CALLS.clear()
REPLY["fn"] = lambda who, user: "Raimbaud, cover me!"
lines_ = br.gen_lines(rino, "Cassidy says: hi.")
check("if regen still addresses him the sentence is dropped (no reply)", not lines_ and len(CALLS) == 2, (lines_, len(CALLS)))
CALLS.clear()
REPLY["fn"] = lambda who, user: "I wish Raimbaud were here to see this."
lines_ = br.gen_lines(rino, "x")
check("a wistful mention goes through with no regen", lines_ == ["I wish Raimbaud were here to see this."] and len(CALLS) == 1, (lines_, len(CALLS)))

# ---- trimming
F = B.finalize_reply
def ok_ending(ls):
    return all(l.rstrip(")]\"'*")[-1:] in ".!?~" for l in ls)
r = F("Steady, Cassidy. We've got this. And you're", 100, 2)
check("dangling fragment cut at the last complete sentence", r == ["Steady, Cassidy. We've got this."], r)
r = F("Stay sharp out here, Kade, and don't let the", 100, 2)
check("single cut-off sentence salvaged at a clause boundary", r == ["Stay sharp out here, Kade."], r)
r = F("Hmm, that's... you're...", 100, 2, truncated=True)
check("hopeless fragment dropped rather than trailing off", r == [], r)
check("no result ever ends in an ellipsis", all(not x.endswith("...") for x in F("Well... I suppose we could rest here for a bit.", 100, 2)))
s = "The road to Selbina is long and the wind is cold, but I would rather walk it with you than anyone. Let's keep moving before dusk falls."
r = F(s, 100, 2)
check("over-long reply is split into 2 lines at a sentence boundary", len(r) == 2 and all(len(x) <= 100 for x in r) and ok_ending(r), r)
r = F("The road to Selbina is long and the wind is cold, but I would rather walk it with you than anyone I know.", 100, 2)
check("one over-long sentence is split at a clause boundary, not truncated", len(r) == 2 and " ".join(r).startswith("The road to Selbina is long and the wind is cold,") and r[-1][-1] in ".!?~" and all(len(x) <= 100 for x in r), r)
r = F("One. Two is here. Three is the charm and then some. Four.", 30, 2)
check("line cap keeps only whole sentences", ok_ending(r) and len(r) <= 2, r)
r = F("Short and sweet, kupo!", 100, 2)
check("short complete reply unchanged", r == ["Short and sweet, kupo!"], r)
r = F("Wait for me~", 100, 2)
check("tilde counts as a sentence end", r == ["Wait for me~"], r)
r = F("Hmm...", 100, 2)
check("a bare 'Hmm...' beat is allowed", r == ["Hmm..."], r)
r = F("Nice day for a walk, isn't it", 100, 2)
check("complete clause missing only its period gets one", r == ["Nice day for a walk, isn't it."], r)
check("same but cut by the token limit is salvaged at a clause, not extended", F("Nice day for a walk, isn't it", 100, 2, truncated=True) == ["Nice day for a walk."], F("Nice day for a walk, isn't it", 100, 2, truncated=True))
check("log case: '...you're...' style fragment is never sent", F("Hmm, you're...", 100, 2) == [] and F("Well... you're...", 100, 2) == [])

# ---- truncation retry (done_reason == length)
CALLS.clear()
state = {"n": 0}
def chat2(msgs, num_predict=None, quiet=False):
    import re
    who = re.search(r"Reply as (\w+):", msgs[-1]["content"]).group(1)
    CALLS.append((who, "", msgs[-1]["content"], num_predict))
    state["n"] += 1
    return "Hmm, you're..." if state["n"] == 1 else "We should keep moving."
br.llm.chat = chat2
br.llm._tl.done = None
orig = br.llm.was_truncated
br.llm.was_truncated = lambda: state["n"] == 1
lines_ = br.gen_lines(rino, "Cassidy says: hi.")
check("truncated + unusable reply retried with a bigger budget", len(CALLS) == 2 and CALLS[1][3] and CALLS[1][3] >= 2 * 100, [c[3] for c in CALLS])
check("retry asks for one complete sentence", "ONE short complete sentence" in CALLS[1][2])
check("retry result is clean", lines_ == ["We should keep moving."], lines_)
br.llm.chat = fake_chat; br.llm.was_truncated = orig
check("default num_predict raised to 120", br.cfg["ollama"]["num_predict"] >= 120, br.cfg["ollama"]["num_predict"])

# ---- emote text artifact
parsed = br.parse_emote(B.ascii_chat("Cassidy waves to Kade.\x7f1".replace("\x7f1", "")))
check("emote parse fine without the colour tail", parsed and parsed[1] == "Kade", parsed)
n = len(lines()); REPLY["fn"] = lambda who, user: "Aye."
CALLS.clear()
br.emote_last.clear()
br.handle({"t": "emote", "text": "Cassidy waves to Kade.\x7f1", "target": None})
flush()
check("emote text with \\x7f colour tail is cleaned (no trailing ' 1')", any("waves at you" in c[2] for c in CALLS), [c[2][-160:] for c in CALLS])
print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
