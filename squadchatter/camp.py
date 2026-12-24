"""Squad Chatter v4.3.0: camp life in the Mog Tent.

The Mog Tent mod writes server/log/mogtent-signal.json: facts only, never dialogue. This module reads that file (read-only)
and answers three questions for the Tale Keeper: is the player at camp right now, what is true there, and what just happened.
No file, an old file, another player's file or an unknown format all mean "no camp", and Squad Chatter behaves as it always has.
"""
import json, os, random, re, time

VERSION = 1
FRESH = 30.0            # the tent writes at least every 10 seconds while the player is in the zone
SPEAK_WITHIN = 20.0     # a moment older than this is history, not news
SIGNAL = ("server", "log", "mogtent-signal.json")

DEFAULTS = {"enabled": True, "sit_seconds": [60, 90], "stand_seconds": [120, 180], "heal_seconds": [280, 320],
            "moment_cooldown_seconds": 45,
            "_help": "v4.3.0: camp talk inside the Mog Tent (needs the Mog Tent mod 0.2.6 or newer). Seconds between small talk while you "
                     "/sit, stand, or /heal; they stretch or shrink with idle_chatter_seconds, and 0 there turns small talk off here too. "
                     "Change in game: /sc camp on|off."}

# Where each cushion is, in words a mate can use. Taken from the tent's real props.
STATIONS = {
    "tanner": ("the hide frame and dye pots", "a stretched hide, rolled leather and two dye pots"),
    "geologist": ("the assay bench", "crystals, ore samples, a balance, a magnifier and rolled maps"),
    "brewer": ("the shelf of seven elixirs", "seven glowing bottles, a mortar, a small still and herb bundles"),
    "cook": ("the butcher block and stockpot", "a stockpot, bread, vegetables and hanging ladles"),
    "blacksmith": ("the anvil and brazier", "an anvil on a stump, a hammer, tongs, a brazier and a quench bucket"),
}

# moment -> (chance a mate says something, must the player still be inside, what happened and what to say about it)
MOMENTS = {
    "pitched": (0.4, False, "{player} has just pitched your {style} Mog Tent. Say you are glad to have a tent to rest in."),
    "moved": (0.3, False, "The Mog Tent has just been moved to a new spot. Say something small about the new spot."),
    "all_seated": (0.8, True, "The whole squad has just settled on the cushions around the fire in the {style} Mog Tent. Say how good it is to sit down together."),
    "calm": (0.8, True, "The danger outside is over and everyone is back on the cushions around the fire. Say you are glad that is over."),
    "last_light": (1.0, False, "The tent has to come down in about five minutes. Tell {player} it is nearly time to pack up and go."),
    "packed": (0.4, False, "The Mog Tent has just been packed up. The fire and the seats are gone. Say you are rested and ready to walk on."),
    "expired": (0.5, False, "The Mog Tent's day has ended and it is gone. Say it was a good rest while it lasted."),
}
KNOWN_MOMENTS = set(MOMENTS) | {"entered", "left", "trouble"}
POSTURES = ("stand", "sit", "heal")


def options(cfg):
    out = dict(DEFAULTS)
    c = (cfg or {}).get("camp")
    if isinstance(c, dict):
        out.update({k: v for k, v in c.items() if k in out})
    return out


def _word(v, n=24):
    """Names and labels end up in prompts and chat: printable, short, one line."""
    return re.sub(r"[^A-Za-z0-9 '\-]", "", str(v or ""))[:n].strip()


class State:
    """One valid signal."""

    def __init__(self, d):
        self.session, self.seq, self.time = int(d["session"]), int(d["seq"]), float(d["time"])
        self.owner, self.zone, self.ends = _word(d["owner"]), int(d["zone"]), float(d["ends"])
        self.camp = d["camp"] is True
        self.style, self.style_name = _word(d.get("style")).lower(), _word(d.get("style_name"))
        self.trouble = d.get("trouble") is True
        self.inside = self.camp and d.get("owner_inside") is True and not self.trouble
        self.posture = d.get("posture") if d.get("posture") in POSTURES else "stand"
        self.mates = []
        for m in (d.get("mates") or [])[:5]:
            name = _word(m.get("name"))
            if name:
                self.mates.append({"name": name, "station": _word(m.get("station")).lower(), "seated": m.get("seated") is True})
        self.moments = [(int(m["id"]), str(m["name"]), float(m["time"])) for m in (d.get("moments") or [])[-8:]]

    def station_of(self, name):
        for m in self.mates:
            if m["name"].lower() == str(name or "").lower():
                return m["station"] if m["seated"] else ""
        return ""

    def seated(self):
        return [m["name"] for m in self.mates if m["seated"]]


class Camp:
    def __init__(self, root_fn, log=None):
        self.root_fn = root_fn
        self.log = log or (lambda s: None)
        self.session, self.last_id = None, 0
        self.why = "no Mog Tent signal"

    def read(self, player, zone_id, t=None):
        """-> State, or None with the reason in .why. Reads the file each time, so it is never out of date."""
        t = time.time() if t is None else t
        root = self.root_fn()
        if not root:
            self.why = "XI Forever folder not found"
            return None
        raw = None
        for _ in range(3):          # caught half written: look again
            try:
                with open(os.path.join(root, *SIGNAL), "rb") as f:
                    raw = f.read(20000)
            except OSError:
                self.why = "no Mog Tent signal"
                return None
            try:
                d = json.loads(raw.decode("utf-8", "replace"))
                if isinstance(d, dict) and d.get("end") is True:
                    break
            except ValueError:
                pass
            d = None
            time.sleep(0.02)
        if d is None:
            self.why = "the signal could not be read"
            return None
        if d.get("v") != VERSION:
            self.why = "this Mog Tent speaks a newer signal; update Squad Chatter"
            return None
        try:
            s = State(d)
        except (KeyError, TypeError, ValueError, AttributeError):
            self.why = "the signal could not be read"
            return None
        if not -5 <= t - s.time <= FRESH:
            self.why = "no tent standing right now"
            return None
        if not player or s.owner.lower() != str(player).lower():
            self.why = "the tent belongs to another character"
            return None
        try:
            here = int(zone_id) == s.zone
        except (TypeError, ValueError):
            here = False
        if not here:
            self.why = "you are not in the tent's zone"
            return None
        self.why = "" if s.camp else "no tent standing right now"
        return s

    def news(self, s, t=None):
        """Moments not seen before, oldest first, each handed out once. Old ones are skipped, for example after a restart."""
        t = time.time() if t is None else t
        if s.session != self.session:
            self.session, self.last_id = s.session, 0
        new = [m for m in s.moments if m[0] > self.last_id]
        if new:
            self.last_id = max(m[0] for m in new)
        return [m[1] for m in new if m[1] in KNOWN_MOMENTS and -5 <= t - m[2] <= SPEAK_WITHIN]


def time_left(s, t=None):
    m = (s.ends - (time.time() if t is None else t)) / 60.0
    if m <= 7:
        return "only a few minutes"
    if m <= 20:
        return "a quarter of an hour or so"
    if m <= 40:
        return "about half an hour"
    return "the better part of an hour"


PROPS = ("The stations are part of the tent and belong to nobody. They are not in use: nobody is cooking, brewing, forging or making anything, "
         "nothing has been made, and nothing there can be made, taken or given away.")


def named(text, names):
    """The mate a line is about or meant for: someone called by name with a comma first, else the first one named."""
    hits = [(0 if re.search(r"(?:^|[.!?] )%s,|, %s\b" % (n, n), text) else 1, text.find(n), n) for n in map(re.escape, names)
            if re.search(r"\b%s\b" % n, text)]
    return min(hits)[2] if hits else None


def about_not_to(text, name):
    """True when a reply meant for this mate talks about them instead of to them."""
    return bool(re.search(r"\b%s(?:'s\b| (?:is|was|has|had|seems|looks|does|always|sure|really)\b)" % re.escape(name), text))


_MAKING = re.compile(r"\b(?:batch(?:es)?|brew(?:s|ed|ing)?|cook(?:s|ed|ing)?|bak(?:es?|ed|ing)|forg(?:ed|ing)|craft(?:s|ed|ing)|dye(?:s|d|ing)|"
                     r"tann(?:ed|ing)|smelt(?:ed|ing)|stew|soup|roast(?:ed|ing)?)\b", re.I)


def claims_work(text):
    """Small talk that has somebody making something at the stations. Nothing is made there, so it is not said."""
    return bool(_MAKING.search(text))


def _words(text):
    return set(re.findall(r"[a-z']{3,}", text.lower()))


def stale(text, recent):
    """True when a line mostly repeats something said a little while ago."""
    a = _words(text)
    return len(a) > 3 and any(len(a & b) >= 0.6 * len(a | b) for b in map(_words, recent))


def facts(s, player, speaker, present, t=None):
    """The camp block for a prompt. Only what is in the signal, and only mates who are really summoned."""
    have = {str(p).lower() for p in present}
    out = ["CAMP: You are inside the %s Mog Tent with %s, around the fire in the middle. This is a safe, quiet place." % (s.style_name or "", player)]
    seats, late = [], []
    for m in s.mates:
        if m["name"].lower() not in have:
            continue
        if not m["seated"]:
            late.append(m["name"])
            continue
        near, props = STATIONS.get(m["station"], ("the fire", ""))
        if m["name"].lower() == str(speaker or "").lower():
            seats.append("YOU sit by %s%s" % (near, " (%s)" % props if props else ""))
        else:
            seats.append("%s sits by %s" % (m["name"], near))
    if seats:
        out.append("Seats: %s." % "; ".join(seats))
    if late:
        out.append("Still finding a cushion: %s." % ", ".join(late))
    out.append("%s is %s." % (player, {"sit": "sitting with you, in the mood to talk", "heal": "resting quietly to recover",
                                       "stand": "on their feet inside the tent"}[s.posture]))
    out.append("The camp can stay for %s." % time_left(s, t))
    out.append("Everyone is just sitting and resting. " + PROPS + " Only mention seats, mates and things listed here.")
    return "\n".join(out)


def short_fact(s, player, speaker, present):
    near = STATIONS.get(s.station_of(speaker), ("", ""))[0]
    here = [m["name"] for m in s.mates if m["seated"] and m["name"].lower() in {str(p).lower() for p in present}
            and m["name"].lower() != str(speaker or "").lower()]
    return "CAMP: You are sitting around the fire inside the %s Mog Tent with %s%s, just resting. %s" % (
        s.style_name, ", ".join([player] + here), ". Your cushion is next to " + near if near else "", PROPS)


# Several ways in, so mates do not all open with the same line.
TO_A_MATE = ("Ask {n}, across the fire, one small question about where they come from.",
             "Tell {n}, across the fire, one thing you like about having them along.",
             "Tease {n}, across the fire, gently about a habit of theirs you know.",
             "Ask {n}, across the fire, what they would do with a free day.",
             "Ask {n}, across the fire, how they are settling in tonight.")


def topics(s, speaker, present, defeated=(), hooks=(), rng=random):
    """Everything true a mate could bring up at camp: [(key, hint)]."""
    have = {str(p).lower() for p in present}
    out = [("fire", "Say something small about the fire, the warmth or having everyone in one place."),
           ("tent", "Say something small about the %s tent you are sitting in." % s.style_name),
           ("story", "Share one short memory or habit that fits your own background. Do not claim the others were there.")]
    st = STATIONS.get(s.station_of(speaker))
    if st:
        out.append(("station", "Say something small about what is beside your cushion: %s. It is only standing there; nobody is using it." % st[1]))
    for name in s.seated():
        if name.lower() in have and name.lower() != str(speaker).lower():
            out.append(("mate:" + name, rng.choice(TO_A_MATE).format(n=name)))
    if defeated:
        out.append(("fights", "Look back on today's fights. You beat: %s. No numbers and no invented details." % ", ".join(defeated[:3])))
    for h in list(hooks)[:3]:
        out.append(("hook", 'Draw naturally on this from your own background: "%s".' % h))
    return out


def pace(s, opts, idle_seconds, roll):
    """Seconds between small talk. roll 0..1 picks a spot in the range. A player who made idle talk rarer keeps it rarer."""
    v = opts.get(s.posture + "_seconds")
    try:
        lo, hi = sorted((float(v[0]), float(v[1])))
    except (TypeError, ValueError, IndexError, KeyError):
        lo, hi = DEFAULTS[s.posture + "_seconds"]
    return max(20.0, (lo + (hi - lo) * roll) * min(6.0, max(0.25, float(idle_seconds) / 300.0)))


# ---- written scenes: "when: camp all_seated", "when: camp quiet sit", "when: camp windy"
def scene_match(arg, what, s):
    """what: a moment name, or 'quiet' for a lull inside the tent."""
    words = set(arg.lower().split())
    if not words & (KNOWN_MOMENTS | {"quiet"}):
        words.add("quiet")
    return words <= {what, s.style, s.posture}


_SLOT = re.compile(r"\{(mate[2-5]?|tanner|geologist|brewer|cook|blacksmith)\}", re.I)


def cast(s, texts, present, rng):
    """Fill {mate}, {mate2}, {cook} ... with mates who are seated right now. None when someone is missing."""
    want = []
    for x in texts:
        for k in _SLOT.findall(x):
            if k.lower() not in want:
                want.append(k.lower())
    by_name = {str(p).lower(): p for p in present}
    seated = [(m["station"], by_name[m["name"].lower()]) for m in s.mates if m["seated"] and m["name"].lower() in by_name]
    out = {}
    for k in want:
        if not k.startswith("mate"):
            who = next((n for st, n in seated if st == k), None)
            if who is None:
                return None
            out[k] = who
    pool = [n for _, n in seated if n not in out.values()]
    rng.shuffle(pool)
    for k in sorted(k for k in want if k.startswith("mate")):
        if not pool:
            return None
        out[k] = pool.pop()
    return out


def fill(text, who, player="", style=""):
    text = _SLOT.sub(lambda m: who.get(m.group(1).lower(), m.group(0)), text)
    return re.sub(r"\{player\}", lambda m: player, re.sub(r"\{style\}", lambda m: style, text, flags=re.I), flags=re.I)
