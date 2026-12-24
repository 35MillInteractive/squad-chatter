"""SquadChatter v3.4 - the Tale Keeper (director layer).

One place that decides WHAT the squad talks about and WHO answers a group:
  * player-written story (story\\player_story.md, notes.md, /sc story add, current scene beats)  = highest priority, never contradicted
  * the player's current/recent missions and quests (decoded from the client's own 0x056 packets; no database)
  * the current zone (data\\zone_flavor.json)
  * personal interests / memories
and plans group answer chains ("yall ..." -> who speaks, in what order, reacting to each other).
Pure Python (no game access): the bridge feeds it data and asks it questions, which keeps it testable.
"""
import json, os, re, time
from typing import NamedTuple

# ----------------------------------------------------------------------------- zone flavor
WEATHER = {0: "clear skies", 1: "sunshine", 2: "clouds", 3: "fog", 4: "a hot spell", 5: "a heat wave", 6: "rain", 7: "a squall",
           8: "a dust storm", 9: "a sand storm", 10: "wind", 11: "gales", 12: "snow", 13: "a blizzard", 14: "thunder",
           15: "thunderstorms", 16: "auroras", 17: "stellar glare", 18: "gloom", 19: "darkness"}


def time_of_day(vtime_minutes):
    """Vana'diel clock minutes -> a word (dawn 4-7, day 7-17, dusk 17-20, night otherwise)."""
    try:
        h = (int(vtime_minutes) // 60) % 24
    except (TypeError, ValueError):
        return ""
    if 4 <= h < 7:
        return "dawn"
    if 7 <= h < 17:
        return "daytime"
    if 17 <= h < 20:
        return "dusk"
    return "night"


class ZoneFlavor:
    def __init__(self, base_path, custom_path=None):
        self.zones, self.regions, self.kw = {}, {}, {}
        for p in (base_path, custom_path):
            if not p or not os.path.exists(p):
                continue
            try:
                d = json.load(open(p, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            self.zones.update({k.lower(): v for k, v in (d.get("zones") or {}).items()})
            self.regions.update(d.get("regions") or {})
            self.kw.update(d.get("region_keywords") or {})

    def lookup(self, name):
        """-> {'name','region','notes':[...], 'exact':bool} (always something: a regional fallback at worst)."""
        n = (name or "").strip().lower()
        if n in self.zones:
            z = self.zones[n]
            return {"name": name, "region": z.get("region", ""), "notes": list(z.get("notes") or []), "exact": True}
        for key, kws in self.kw.items():
            if any(k in n for k in kws) and n:
                return {"name": name, "region": key, "notes": list(self.regions.get(key) or []), "exact": False}
        return {"name": name, "region": "", "notes": list(self.regions.get("default") or []), "exact": False}


# ----------------------------------------------------------------------------- mission / quest log (0x056)
NATIONS = ["sandoria", "bastok", "windurst"]
QUEST_TYPES = {  # packet Type -> (kind, area)
    0x50: ("current", "sandoria"), 0x58: ("current", "bastok"), 0x60: ("current", "windurst"), 0x68: ("current", "jeuno"),
    0x70: ("current", "other"), 0x78: ("current", "outlands"), 0x80: ("current", "toau"),
    0x90: ("completed", "sandoria"), 0x98: ("completed", "bastok"), 0xA0: ("completed", "windurst"), 0xA8: ("completed", "jeuno"),
    0xB0: ("completed", "other"), 0xB8: ("completed", "outlands"), 0xC0: ("completed", "toau"),
}
NONE_ID = 0xFFFF


def bits(data, start, n_bytes):
    out = set()
    chunk = data[start:start + n_bytes]
    for i, b in enumerate(chunk):
        for j in range(8):
            if b & (1 << j):
                out.add(i * 8 + j)
    return out


def u32(data, off):
    if len(data) < off + 4:
        return None
    return int.from_bytes(data[off:off + 4], "little")


class StoryLog:
    """What the player has done, straight from the client's own quest/mission packets. Never knows the future."""

    def __init__(self, names_path, progress_path):
        self.names = {"missions": {}, "quests": {}}
        try:
            self.names = json.load(open(names_path, encoding="utf-8"))
        except (OSError, ValueError):
            pass
        self.path = progress_path
        self.nation = None
        self.cur_m = {}          # area -> current mission id
        self.done_m = {}         # area -> set(ids)
        self.cur_q = {}          # area -> set(ids)
        self.done_q = {}         # area -> set(ids)
        self.recent = []         # [(ts, 'mission'|'quest', area, id)] newly completed since we started watching
        self.seen = False
        self.extra = {}          # v4.2.6: extra read-only facts (e.g. boarding_permit, chat progress notes)
        self.load()

    # ---- persistence
    def load(self):
        try:
            d = json.load(open(self.path, encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return
        self.nation = d.get("nation")
        self.cur_m = {k: int(v) for k, v in (d.get("cur_m") or {}).items()}
        self.done_m = {k: set(v) for k, v in (d.get("done_m") or {}).items()}
        self.cur_q = {k: set(v) for k, v in (d.get("cur_q") or {}).items()}
        self.done_q = {k: set(v) for k, v in (d.get("done_q") or {}).items()}
        self.recent = [tuple(x) for x in (d.get("recent") or [])][-40:]
        self.seen = bool(d.get("seen", True))
        self.extra = {k: v for k, v in d.items() if k not in ("nation", "cur_m", "seen", "done_m", "cur_q", "done_q", "recent")}

    def save(self):
        d = {"nation": self.nation, "cur_m": self.cur_m, "seen": self.seen,
             "done_m": {k: sorted(v) for k, v in self.done_m.items()}, "cur_q": {k: sorted(v) for k, v in self.cur_q.items()},
             "done_q": {k: sorted(v) for k, v in self.done_q.items()}, "recent": self.recent[-40:]}
        d.update(self.extra)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            json.dump(d, open(tmp, "w", encoding="utf-8"))
            os.replace(tmp, self.path)
        except OSError:
            pass

    # ---- decoding (data = packet bytes from offset 0x04, i.e. the addon sends bytes 4..0x23)
    def ingest(self, ptype, hexstr, now=None):
        """Decode one 0x056 packet. hexstr = packet bytes starting at 0x04. Returns True if our picture changed."""
        try:
            data = bytes.fromhex(hexstr)
        except (ValueError, TypeError):
            return False
        now = now or time.time()
        data = bytes(4) + data           # restore the 4-byte header so offsets match the documented layout
        changed = False
        if ptype in QUEST_TYPES:
            kind, area = QUEST_TYPES[ptype]
            n = 16 if area == "toau" else 32
            s = bits(data, 4, n)
            if kind == "current":
                s -= self.done_q.get(area, set())
                if self.cur_q.get(area) != s:
                    self.cur_q[area] = s
                    changed = True
                if area == "toau":
                    v = u32(data, 0x18)
                    changed |= self._set_current("toau", v)
            else:
                old = self.done_q.get(area, set())
                if s != old:
                    if self.seen and old:
                        for i in sorted(s - old):
                            self.recent.append((now, "quest", area, i))
                    self.done_q[area] = s
                    changed = True
        elif ptype == 0xD0:
            for k, area in enumerate(NATIONS + ["zilart"]):
                s = bits(data, 4 + 8 * k, 8)
                changed |= self._set_done(area, s, now)
        elif ptype == 0xD8:
            changed |= self._set_done("toau", bits(data, 4, 8), now)
        elif ptype == 0xFFFF:
            nat = u32(data, 0x04)
            if nat is not None and nat in (0, 1, 2):
                if self.nation != NATIONS[nat]:
                    self.nation = NATIONS[nat]
                    changed = True
                changed |= self._set_current(self.nation, u32(data, 0x08))
            changed |= self._set_current("zilart", u32(data, 0x0C))
            changed |= self._set_current("cop", u32(data, 0x10))
        else:
            return False
        if changed:
            self.seen = True
            self.save()
        return changed

    def _set_done(self, area, s, now):
        old = self.done_m.get(area, set())
        if s == old:
            return False
        if self.seen and old:
            for i in sorted(s - old):
                self.recent.append((now, "mission", area, i))
        self.done_m[area] = s
        return True

    def _set_current(self, area, v):
        if v is None:
            return False
        if v == NONE_ID or v == 0xFFFFFFFF:
            if area in self.cur_m:
                del self.cur_m[area]
                return True
            return False
        if self.cur_m.get(area) != v:
            self.cur_m[area] = v
            return True
        return False

    # ---- names
    def mname(self, area, i):
        return (self.names.get("missions", {}).get(area, {}) or {}).get(str(i))

    def qname(self, area, i):
        return (self.names.get("quests", {}).get(area, {}) or {}).get(str(i))

    # ---- what the story knows, never beyond the player's own log
    def current_missions(self):
        out = []
        for area, i in self.cur_m.items():
            if i in self.done_m.get(area, set()):
                continue
            nm = self.mname(area, i)
            if nm:
                out.append(nm)
        return out

    def recent_completed_missions(self, n=3):
        out = []
        for area, ids in self.done_m.items():
            top = sorted(ids, reverse=True)[:2]
            for i in top:
                nm = self.mname(area, i)
                if nm:
                    out.append((i, nm))
        # newly seen this session first
        new = [self.mname(a, i) for _, k, a, i in reversed(self.recent) if k == "mission"]
        res = [x for x in new if x]
        for _, nm in sorted(out, reverse=True):
            if nm not in res:
                res.append(nm)
        return res[:n]

    def current_quests(self, n=4):
        out = []
        for area, ids in self.cur_q.items():
            for i in sorted(ids):
                nm = self.qname(area, i)
                if nm and i not in self.done_q.get(area, set()):
                    out.append(nm)
        return out[:n]

    def recent_completed_quests(self, n=3):
        new = [self.qname(a, i) for _, k, a, i in reversed(self.recent) if k == "quest"]
        return [x for x in new if x][:n]

    def allowed_names(self):
        """Every mission/quest name the topic sampler is allowed to use (completed or current ONLY)."""
        s = set()
        for area, ids in self.done_m.items():
            s |= {self.mname(area, i) for i in ids}
        for area, i in self.cur_m.items():
            s.add(self.mname(area, i))
        for area, ids in self.done_q.items():
            s |= {self.qname(area, i) for i in ids}
        for area, ids in self.cur_q.items():
            s |= {self.qname(area, i) for i in ids}
        s.discard(None)
        return s

    def topics(self):
        """[(kind, text)] candidate story topics; completed/current only, current ones named as in progress."""
        t = []
        for nm in self.current_missions():
            t.append(("current_mission", 'is working on the mission "%s" right now' % nm))
        for nm in self.recent_completed_missions(2):
            t.append(("done_mission", 'recently finished the mission "%s"' % nm))
        for nm in self.current_quests(3):
            t.append(("current_quest", 'has the quest "%s" in progress' % nm))
        for nm in self.recent_completed_quests(2):
            t.append(("done_quest", 'recently finished the quest "%s"' % nm))
        return t

    def summary(self):
        return "story log: nation=%s | current missions: %s | recent done: %s | quests in progress: %d" % (
            self.nation or "?", ", ".join(self.current_missions()) or "none known", ", ".join(self.recent_completed_missions(2)) or "none known",
            sum(len(v) for v in self.cur_q.values()))


# ----------------------------------------------------------------------------- the player's own written story
class PlayerStory:
    def __init__(self, story_dir):
        self.dir = story_dir
        self.path = os.path.join(story_dir, "player_story.md")

    HEADER = ("# My story (player_story.md)\n"
              "Write what is TRUE in your story, one note per line (or a short paragraph). The Tale Keeper treats this as canon: the squad talks about it and never contradicts it.\n"
              "`/sc story add <text>` adds a dated line here. You can edit this file by hand any time; lines starting with # are ignored.\n\n")

    def add(self, text, when=None):
        os.makedirs(self.dir, exist_ok=True)
        new = not os.path.exists(self.path)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            if new:
                f.write(self.HEADER)
            f.write("- [%s] %s\n" % (when or time.strftime("%Y-%m-%d %H:%M"), text.strip()))

    def entries(self):
        """[(date or '', text)] newest last. Reads player_story.md, then notes.md (the /sc note canon notes)."""
        out = []
        for fn, is_story in (("player_story.md", True), ("notes.md", False)):
            p = os.path.join(self.dir, fn)
            if not os.path.exists(p):
                continue
            try:
                lines = open(p, encoding="utf-8").read().splitlines()
            except OSError:
                continue
            for ln in lines:
                ln = ln.strip()
                if not ln or ln.startswith("#") or ln.startswith("`/sc") or ln.lower().startswith("write what is true"):
                    continue
                ln = re.sub(r"^[-*]\s*", "", ln)
                m = re.match(r"^\[(\d{4}-\d{2}-\d{2}[^\]]*)\]\s*(.*)$", ln)
                date, text = (m.group(1), m.group(2)) if m else ("", ln)
                if text:
                    out.append((date, text))
        return out


# ----------------------------------------------------------------------------- group answer chains
BASE_GROUP = (r"y'?all|ya'?ll|you all|all of you|you guys|guys|everyone|everybody|team|party|squad|folks|gang|friends|both of you|you two|you three|"
              r"you lot|the rest of you|rest of you|the others|all of us|everyone's")
GROUP_RE = re.compile(r"\b(%s)\b" % BASE_GROUP, re.I)
GREET_RE = re.compile(r"^\s*(hey|hi|hello|yo|hiya|howdy|greetings|good (morning|evening|afternoon|night|day)|morning|evening|sup|what'?s up|well met)\b[\s!.,:;~^_)(:-]*"
                      r"(there|all|again|you|folks)?\W*$", re.I)


def is_group_address(text):
    """Words that speak to the whole group."""
    t = (text or "").strip()
    if GROUP_RE.search(t.replace("\u2019", "'")):
        return True
    return False


def is_bare_greeting(text):
    return bool(GREET_RE.match(text or ""))


# Short turn-specific cues for dialogue. Keep these independent of authored names,
# jobs and model choice. Topic matches only select existing facts, never create them.
_TOPICS = {
    "payment": r"gil|pay(?:ing|ment|s)?|paid|price[sd]?|costs?|charg(?:e[sd]?|ing)|fees?|rates?|discount|free|premium",
    "craft": r"craft\w*|smith\w*|forg(?:e[ds]?|ing)|weld\w*|repair\w*|anvil|swords?|blades?|weapons?|armor",
    "music": r"sing(?:s|ing)?|sang|song[s]?|music\w*|rhym\w*|verse[s]?|ballad[s]?|perform\w*|tune[s]?",
    "danger": r"fugitives?|wanted|guards?|arrest\w*|hide|hiding|pursu\w*|outlaws?|disguise\w*",
}
_TOPICS = {key: re.compile(r"\b(?:" + value + r")\b", re.I) for key, value in _TOPICS.items()}
_SMALL_TALK = set(("this that these those your yours they their them from have what when where with then "
                   "some just will would could should that about there here make more like doing says said "
                   "know want something really thanks ever been being into only other very").split())


def picks_up(text, remark, speaker, player):
    """Did the player invite the most recent aside into this conversation?"""
    if re.search(r"\b(?:tell me more|what do you mean|what about (?:that|them)|go on|"
                 r"why (?:is that|do you say that)|how so|you think so)\b", text, re.I):
        return True
    ignored = _SMALL_TALK | {speaker.casefold(), player.casefold(), "think", "good", "like", "love",
                             "feel", "well", "time", "yeah", "adventuring", "again", "still", "haha"}
    def terms(s):
        return set(re.findall(r"[a-z]{4,}", s.casefold())) - ignored
    return bool(terms(text) & terms(remark))


_COMPANY = re.compile(r"\b(?:love|like|enjoy|miss|missed|happy|glad|lucky)\b.{0,64}\b(?:with you|with u|"
                      r"having you|you're here|your company|by my side|you around|together)\b", re.I)
_OPINION = re.compile(r"\b(?:you|u) (?:really )?(?:think|believe|feel|reckon) (?:that )?(?:i|i'm|ive|i've|my|we)\b", re.I)


def personal_cue(text, listener):
    if _COMPANY.search(text):
        return ("%s is telling you they enjoy your company. Answer with how YOU feel about being with them. "
                "Start with I. Let your bond and personality decide the feeling." % listener)
    if _OPINION.search(text):
        return ("%s is asking what you think of them. Stand by what you just said about them. "
                "Tell them what you see in them and why. Use I for yourself and you for them." % listener)
    return "Respond to what %s just said in one personal line, in your own voice." % listener


def relationship_for(relationships, listener):
    """Prefer the named relationship. Don't transfer feelings between people."""
    for line in relationships:
        name, sep, detail = line.partition(":")
        if sep and name.strip().casefold() == listener.casefold():
            return detail.strip()
    for line in relationships:
        if ":" not in line and re.search(r"\b" + re.escape(listener) + r"\b", line, re.I):
            return line
    return ""


def _shared_favor(fact, speaker, listener):
    """Require both a specific favor and an unambiguous refusal by the speaker."""
    if not re.search(r"\b" + re.escape(listener) + r"(?:'s)?\b", fact, re.I):
        return False
    actor = r"(?:I|he|she|they|" + re.escape(speaker) + r")"
    refusal = r"(?:refuses?|refused) to (?:take|accept) (?:any )?(?:gil|payment|money)\b"
    if re.search(r"^" + actor + r"\s+" + refusal + r" for ", fact, re.I):
        return True
    # Subject omitted on sheets written as short biographical fragments.
    action = r"(?:welded|repaired|fixed|made|forged|crafted|gave|healed|rescued|helped|saved|built|mended)"
    return bool(re.search(r"^(?:" + actor + r"\s+)?" + action + r"\b[^.!?]+?\band " + refusal, fact, re.I))


class SocialTurn(NamedTuple):
    intent: str = ""
    warm: bool = False
    cue: str = ""
    playful: bool = False
    after_play: bool = False
    subject: str = ""


def answer_subject(last, current, listener):
    """Bind a short confirmation to the subject of the preceding spoken line.

    'You' in the companion's question becomes 'I' in the player's answer.
    Don't infer an answer from a laugh, a quote or a new question.
    """
    if "?" in current or not last:
        return "", ""
    clean = current.lower().replace("\u2019", "'")
    words = re.findall(r"[a-z]+(?:'[a-z]+)?", _LAUGH.sub(" ", clean))
    if not words or len(words) > 6:
        return "", ""
    leading = words[0] if words[0] in ("yes", "yeah", "yep", "yup", "no", "nope", "nah") else ""
    body = " ".join(words[1:] if leading else words)
    # Take only a simple, unquoted, present-tense clause. Skip negative
    # questions and competing referents instead of guessing their polarity.
    clause = re.split(r"(?<=[.?!])\s+", last.strip())[-1].replace("\u2019", "'")
    clause = re.sub(r",?\s+(?:aren't (?:you|we|i)|right|huh)\s*\?$", "?", clause, flags=re.I)
    question = clause.endswith("?")
    match = re.fullmatch(
        r"(you're|you are|are you|i'm|i am|am i|we're|we are|are we|do you|do i|do we) "
        r"([a-z][a-z '-]{0,55})[.!?]*", clause, re.I)
    if not match or (not body and not question):
        return "", ""
    head, detail = match[1].lower(), match[2].strip()
    if re.search(r"\b(?:not|never|i|you|we|he|she|they|or|but|because|if|when|that)\b|n't\b", detail, re.I):
        return "", ""
    subject = ("listener" if "you" in head else "both" if "we" in head else "speaker")
    who, verb = {"listener": ("i", "am"), "speaker": ("you", "are"), "both": ("we", "are")}[subject]
    if head.startswith("do "):
        verb = "do"
    if body and not re.fullmatch(who + r" (?:(?:really|sure|certainly) )?" + verb + r"(?: not)?|" +
                                 who + (r" don't" if verb == "do" else r" aren't" if verb == "are" else r"'m not"), body):
        return "", ""
    negative = bool(re.search(r"(?:not|n't)$", body)) if body else leading in ("no", "nope", "nah")
    if leading and (leading in ("no", "nope", "nah")) != negative:
        return "", ""
    target = {"listener": listener, "speaker": "yourself", "both": "the two of you"}[subject]
    if verb == "do":
        start = 'You asked about %s: "%s".' % (target, clause)
    elif re.match(r"an? ", detail, re.I):
        start = "You just called %s %s." % (target, detail)
    else:
        start = "You described %s as %s." % (target, detail)
    reaction = "disagrees" if negative else "agrees"
    if subject == "listener":
        reaction += " about themself"
    if _LAUGH.search(current):
        reaction += " and is laughing with you"
    address = {"listener": "Address %s as you." % listener,
               "speaker": "Use I for yourself.", "both": "Use we for the two of you."}[subject]
    response = "admission" if not negative and subject == "listener" and verb == "am" else "answer"
    return subject, "%s %s %s. React to that %s in one short line. %s Keep your own voice." % (
        start, listener, reaction, response, address)


def reversed_followup(turn, speech):
    """Only retry clear reversals of who made the observation."""
    return bool(turn and turn.subject == "listener" and re.search(
        r"\b(?:you (?:caught|got) me|you(?:'re| are) (?:calling|teasing) me|"
        r"(?:you|you'd) (?:call|called) me that|(?:i'm|i am) the one you)\b",
        speech.replace("\u2019", "'"), re.I))


_LAUGH = re.compile(r"\b(?:ha(?:ha)*h?|he(?:he)+|lol+|lmao|giggles?|chuckles?|laughs?|laughing)\b", re.I)
_APPRECIATION = re.compile(r"\b(?:means? (?:a lot|so much)|special to me|special .*to me|appreciate|thank you|thanks)\b|<3", re.I)
_STOP = re.compile(r"\b(?:(?<!don't )(?<!never )(?<!can't )stop(?:[.!?,]|\s*[:;][)(D]|$|\s+(?:it|that|please|pok\w*|teas\w*|tickl\w*|jok\w*|laugh\w*)\b)|"
                   r"please don't\b|don't (?:touch|poke|tease|joke|laugh)\b|leave me alone\b|back off\b|enough already\b)", re.I)
_SERIOUS = re.compile(r"\b(?:"
                      r"not (?:funny|okay|ok|playing|kidding|joking)|i(?:'m| am) (?:serious|hurt|upset|angry|scared)|"
                      r"that hurt[s]?|no joke|be serious|you idiot|shut up|hate you|you suck|mock(?:s|ing)?|cruelly|bull(?:y|ies)|in pain|i need help)\b", re.I)
_RESERVED = re.compile(r"\b(?:hostile|distrust\w*|despise\w*|enemy|resent\w*|estranged|antagonis\w*|defensive|touchy|"
                       r"(?:trusts?|loves?) (?:nobody|no one)|"
                       r"(?:can't|cannot|doesn't|won't) (?:stand|tolerate|enjoy) (?:\w+ ){0,3}(?:teas\w*|pok\w*|touch\w*)|"
                       r"(?:no|never|not|without|lacks?|doesn't|isn't) (?:\w+ ){0,2}(?:warm\w*|close\w*|fond\w*|affection\w*|trust\w*|love\w*)|"
                       r"(?:avoid\w*|hate\w*|dislike\w*|refuse\w*|uncomfortable|doesn't like|do not|never) "
                       r"(?:\w+ ){0,4}(?:teas\w*|touch\w*|pok\w*|banter|jok\w*|flirt\w*))\b", re.I)
_WARM = re.compile(r"\b(?:warm\w*|affection\w*|fond|close(?:ness)?|loves?|beloved|best friends?|dear friends?|"
                   r"trusts?|trusted|like (?:family|siblings)|soft spot|softens|adores?)\b", re.I)


# A standalone "how are you doing?" asks about the addressee. Keep this
# narrower than "how": "how are you doing that?" asks about a method.
_CHECKIN = re.compile(
    r"\bhow(?:'s|s|'re|re)?\s+(?:(?:are|r|is|have)\s+)?"
    r"(?:y'?all|ya'll|you(?: all| guys| two| lot| folks)?|u|ya|everyone|everybody|both of you)"
    r"(?:\s+(?:doin['g]?|feelin['g]?|holding up|holdin' up|been(?: doing)?|getting on))?"
    r"(?:\s+(?:today|tonight|this morning|this evening|lately|so far|right now))?"
    r"(?:\s+(?:lol|haha|hehe))?[\W_]*$", re.I)


def is_checkin(text):
    text = (text or "").replace("\u2019", "'").strip()
    m = _CHECKIN.search(text)
    if not m or re.search(r"\b(?:asked|said|says|wonder|know|remember|tell me)\s*$", text[:m.start()], re.I):
        return False
    return not (_STOP.search(text) or _SERIOUS.search(text))


def reversed_checkin(speech, listener):
    """Catch a verdict on the asker, leaving self-reports and reciprocal questions intact."""
    subject = r"(?:you(?:'re| are| seem| look| sound)?|your(?= doin)|ur|u(?: r)?|" + re.escape(listener) + r"(?:'s| is| seems| looks| sounds))"
    for sentence in re.split(r"(?<=[.!?])\s+", speech.replace("\u2019", "'").strip()):
        if sentence.endswith("?"):
            continue
        if re.search(r"(?:^|[,;]\s*|^(?:hey|well|oh|why)\s+)" + subject +
                     r"\s+(?:(?:doin[g']?|looking|feeling|sounding)\s+)?"
                     r"(?:(?:pretty|really|quite|just|so|very|much|a bit|a little)\s+)?"
                     r"(?:well|good|great|fine|okay|ok|alright|all right|better|badly|poorly|wonderful|fantastic|"
                     r"rough|tired|worn out|exhausted|worse|sick|unwell)\b", sentence, re.I):
            return True
    return False


def social_turn(current, relation, personality="", voice="", previous="", gesture="", mood=""):
    """Read the player's intent separately from what this mate feels about them."""
    text = current.replace("\u2019", "'")
    if _STOP.search(text):
        return SocialTurn("stop", False, "The speaker is asking YOU to stop. End the banter now.")
    if _SERIOUS.search(text):
        return SocialTurn("serious", False, "Listen seriously to what they said, even if they laugh.")
    check = re.search(r"\b(?:you|u|you're|ur)\s+(?:feeling |doing |seem (?:a little |a bit )?)?(?:ok(?:ay)?|alright|grumpy|upset|mad)\b", text, re.I)
    laugh = bool(_LAUGH.search(text))
    if is_checkin(text):
        intent = "greeting"
    elif check or mood == "grumpy" or (previous == "check" and re.fullmatch(
            r"(?:really|you sure|are (?:you|u) sure|are you certain)[?!. ]*", text, re.I)):
        intent = "check"
    elif _APPRECIATION.search(text):
        intent = "thanks"
    elif gesture in ("laugh", "tease", "poke") or mood or re.search(
            r"\b(?:bursts? (?:out laughing|into laughter)|playfully (?:pokes|teases))\b", text, re.I):
        intent = "play"
    elif re.search(r"\b(?:just (?:teasing|kidding|playing)|teasing you|i kid|(?:you(?:'re| are)?|someone'?s|somones) playful)\b", text, re.I):
        intent = "play"
    elif laugh and (_TOPICS["payment"].search(text) or re.search(r"\btripp?le\b", text, re.I)):
        intent = "joke"
    elif previous and re.search(r"[a-z]", text, re.I) and len(text.split()) <= 6 and re.fullmatch(
            r"[\W_]*(?:(?:ha(?:ha)*h?|he(?:he)+|lol+|fine|okay|ok|alright|sure|fair|deal|you got me|yeah|really|oh)[\W_]+)*",
            text + " ", re.I):
        intent = "ease" if previous == "check" else "play"
    elif laugh and len(text.split()) <= 5 and not re.search(r"\b(?:what|when|how|where|who|why|which|can|could|should|he|she|they)\b", text, re.I):
        intent = "play"
    else:
        return SocialTurn()

    # A surface manner (gruff, shy, formal) isn't a judgment about the listener.
    # Prefer the specific bond over a general personality. Never borrow another bond.
    reserved = _RESERVED.search(" ".join((relation, personality, voice)).replace("\u2019", "'"))
    warm = bool(_WARM.search(relation) and not reserved)
    # Playfulness can be part of a custom voice without implying affection.
    traits = relation or " ".join((personality, voice))
    playful = bool(not reserved and re.search(
        r"\b(?:playful|fun[- ]loving|good[- ]humou?red|mischievous|jokester|"
        r"(?:loves?|enjoys?|likes?) (?:\w+ ){0,2}(?:banter|being teased|jokes?))\b", traits, re.I)
        and not re.search(r"\b(?:never|isn't|not|rarely|hardly) (?:\w+ ){0,2}playful\b", traits, re.I))
    cues = {
        "greeting": "A friendly hello. Share your own mood right now, in your usual way.",
        "check": "They are checking on you. Answer how you feel honestly. A light laugh can soften a real concern.",
        "thanks": "They appreciate you. Let them see how that lands with you.",
        "joke": "They are playing along with a joke. Keep the joke between you two.",
        "ease": "They accepted your answer. Let that concern settle and pick up their lighter tone.",
        "play": "They are inviting a moment of play. React to the gesture or the joke itself.",
    }
    cue = cues[intent]
    if reserved:
        cue += " Keep your own limits and attitude toward them. You can decline or be reserved."
    elif warm:
        cue += " Let your warmth toward them come through in your own voice."
        if intent == "ease":
            cue += " They were looking out for you. Let them know you noticed, with a few words about your own mood."
        elif intent in ("play", "joke"):
            cue += " This is a shared joke. Enjoy it together. Aim any wit at the situation or yourself."
    elif intent in ("play", "joke", "ease"):
        if playful:
            cue += " Take this as an invitation to banter. Use your own playful style and speak directly to them."
        else:
            cue += " How you take it depends on your personality and your history with them."
    after_play = intent == "check" and warm and previous == "play"
    if after_play:
        cue += " Their laughter was part of the shared joke. Now they want to know how you feel."
    return SocialTurn(intent, warm, cue, playful, after_play)


def defensive_reply(turn, speech, gestures=(), listener=""):
    """Only retry clear misreadings in friendly play. A stated boundary stands."""
    if not speech or (turn.intent not in ("play", "ease", "joke", "thanks") and not turn.after_play):
        return False
    if not turn.warm and (not turn.playful or turn.intent == "thanks"):
        return False
    if re.search(r"\b(?:stop|please don't|don't touch|don't poke|uncomfortable|hurt|rather not|not in the mood|leave me alone|back off|need space|need a minute)\b", speech, re.I):
        return False
    # Explicitly enjoying a joke changes the meaning of a dry retort.
    if re.search(r"\b(?:i (?:actually |really )?(?:love|like|enjoy) (?:it|that|this)|"
                 r"you (?:do |always )?make me (?:smile|laugh)|you (?:got|caught) me|"
                 r"i(?:'m| am) (?:just |only )?(?:teasing|kidding|joking))\b", speech, re.I):
        return False
    if turn.after_play:
        # Preserve genuine answers about mood. Only challenge a new claim
        # that this specific listener was ridiculing the speaker.
        subject = "you" + ("|" + re.escape(listener) if listener else "")
        return bool(re.search(r"\b(?:" + subject + r")(?:'re| were| are| just| burst out)? "
                              r"(?:laugh(?:ed|ing)? at|mock(?:ed|ing)?) me\b", speech, re.I))
    # A smile doesn't cancel a personal put-down or directions that explicitly
    # describe a defensive delivery.
    if re.search(r"\b(?:you(?:'re| are) (?:a (?:sore loser|bad judge of my mood)|bad at reading my mood|"
                 r"(?:still |just )?trying to (?:lowball|provoke|guilt trip|mock|irritate) me)|"
                 r"i should be angry|give you (?:a |an )?(?:good )?scolding|you(?:'re| are) laughing like a fool)\b", speech, re.I):
        return True
    # Dry delivery with a clear playful tell is a valid in-character response.
    delivery = " ".join(gestures)
    if (re.search(r"\b(?:grins?|chuckles?|winks?|laughs?|playfully|mock[- ]\w+)\b", delivery, re.I)
            and not re.search(r"\b(?:defensive\w*|resent\w*|irritat\w*|angr\w*)\b", delivery, re.I)):
        if not re.search(r"\b(?:annoy|mock me|irritate|leave me|guilt trip|i'm not (?:playing|being playful))\b", speech, re.I):
            return False
    if turn.intent == "ease" and re.search(
            r"\byou(?:'re| are)?\b.{0,45}\b(?:mak(?:e|ing) me (?:grumpy|angry|mad|upset)|"
            r"bring(?:ing)? out (?:the )?(?:grump|worst|anger|bad mood) in me|put(?:ting)? me in a bad mood)\b", speech, re.I):
        return True
    return bool(re.search(
        r"\b(?:get(?:ting)? (?:under my skin|a rise out of me)|you think you're funny|you(?:'re| are) (?:just )?making it worse|"
        r"(?:you(?:'re| are) |are you |^)(?:just |still )?trying to (?:annoy|provoke|distract|rattle|guilt trip|mock|irritate|wind up) me|"
        r"(?:you(?:'re| are) |are you )(?:just |still )?(?:trying to )?(?:wind me up|push(?:ing)? my buttons|pick(?:ing)? a fight|"
        r"(?:rattle|rattling|test|testing|get on|getting on|fray|fraying) my (?:nerves|patience))|"
        r"you(?:'re| are) (?:making fun of|laughing at) me|you think .{0,45}means (?:something|anything) to me|"
        r"i(?:'m| am) not (?:being |feeling )?(?:playful|playing)|"
        r"leave me in peace|you can't rattle me|don't think you can rattle me)\b", speech, re.I))


def dialogue_focus(speaker, listener, current, recent, relationships, hooks, voice, zone, backstory="", tone=None):
    """The latest exchange wins. A short follow-up can borrow the preceding topic."""
    favor = ""
    relation = relationship_for(relationships, listener)
    last = recent[-3:]
    context = " ".join(last + [current])
    exclude = _SMALL_TALK | {speaker.casefold(), listener.casefold()}

    def terms(line):
        return set(re.findall(r"[a-z]{4,}", line.casefold())) - exclude

    def topics(line):
        return {key for key, pattern in _TOPICS.items() if pattern.search(line)}

    active = topics(current)
    followup = (not is_checkin(current) and not active and len(terms(current)) <= 4 and
                bool(re.search(r"\b(?:that|it|those|what|why|which|really|how|again|more|deal)\b", current, re.I)))
    if followup:
        active = topics(" ".join(last))
    keywords = terms(current)
    if followup:
        keywords |= terms(context)

    def relevance(fact):
        overlap = keywords & terms(fact)
        categories = active & topics(fact)
        local = terms(zone or "") & terms(fact)
        return 3 * len(overlap) + 2 * len(categories) + (3 if "payment" in categories else 0) + bool(local and (overlap or categories))

    # In a shared saga, another character's exploits are not this speaker's.
    personal = [line.strip() for line in re.split(r"(?<=[.!?])\s+", backstory)
                if re.match(r"^(?:I|we|" + re.escape(speaker) + r")\b", line.strip(), re.I)]
    best = max(hooks + personal, key=relevance, default="")
    fact = best if best and relevance(best) else ""
    cues = ["Speak as %s to %s. Use I for yourself and you for %s in dialogue." % (speaker, listener, listener)]
    if relation:
        cues.append("How you feel about %s: %s" % (listener, relation[:260]))
    if tone is None:
        tone = social_turn(current, relation, voice=voice)
    if voice:
        # The full voice is already in the sheet. Give an explicit "with X"
        # exception priority over general mannerisms during a personal moment.
        if tone.intent in ("play", "check", "ease"):
            specific = [part for part in re.split(r"(?<=[.!?;])\s+", voice)
                        if re.search(r"\b" + re.escape(listener) + r"\b", part, re.I)]
            if specific:
                voice = " ".join(specific)
        cues.append("Your voice: " + voice[:210])
    if fact and tone.intent not in ("play", "check", "ease", "greeting"):
        cues.append("Relevant history: " + fact[:300])
    if tone.intent == "stop":
        return (cues[0] + " " + tone.cue + " " + listener + " is the one asking. "
                "Acknowledge their request in a few words, in your own voice. No further actions.", "")
    if tone.cue:
        cues.append(tone.cue)
    if tone.intent == "thanks":
        if "craft" in active and re.search(r"\b(?:special|means? a lot)\b", current, re.I):
            cues.append("They value your handiwork because YOU made it. Tell them how that feels to hear, in one short line.")
    if (tone.intent == "joke" or (followup and not tone.intent and _LAUGH.search(context)
                                   and "payment" in active and re.search(r"\b(?:tripp?le|deal|what|how much)\b", current, re.I))):
        cues.append("Answer the teasing in your own temperament.")
        if "payment" in active and fact and _TOPICS["payment"].search(fact) and re.search(r"\b" + re.escape(listener) + r"\b", fact, re.I):
            cues.append("In ONE short line, play along with a callback to the actual payment in that memory. No made-up rates, debts or obligations.")
            if _shared_favor(fact, speaker, listener):
                favor = fact
                cues.append("Name the specific favor and playfully ask them to remember how much you accepted for it. The answer was zero.")
    return "\n".join(cues), favor


def favor_mismatch(favor, listener, speech):
    """Only check specific free-favor callbacks. Never require a rote line."""
    if not favor or not speech:
        return False
    if re.search(r"\b(?:i'll take|i received|you (?:fixed|repaired|made|gave) (?:my|me))\b.{0,60}\bfor free\b", speech, re.I):
        return True
    # An explicit positive amount or a debt contradicts a recorded refusal.
    if (re.search(r"\b(?:[1-9][\d,]*|one|ten|hundred|thousand) (?:gil|gold(?: pieces?)?)\b", speech, re.I)
            and not re.search(r"\b(?:didn't|never|not even|wouldn't|refused|did not)\b.{0,36}\b(?:gil|gold(?: pieces?)?)\b", speech, re.I)):
        return True
    if re.search(r"\b(?:you owe me|i was owed|you still owe|you can afford|you can't afford)\b", speech, re.I) and not re.search(
            r"\b(?:nothing|zero|0|free)\b", speech, re.I):
        return True
    # A correct zero-price reply can use a generic "repair" without
    # naming the object again. Don't retry it into an invented price.
    if re.search(r"\b(?:zero|0) gil\b", speech, re.I) and re.search(r"\b(?:a|the|that) repair\b", speech, re.I):
        return False
    # A named object from the recipient's possessive phrase distinguishes the
    # favor from an unrelated weapon, quest or other recent subject.
    match = re.search(r"\b" + re.escape(listener) + r"'s (.+?) and refus", favor, re.I)
    if not match:
        return False
    nouns = set(re.findall(r"[a-z]{4,}", match[1].casefold())) - _SMALL_TALK
    if not nouns or any(word in speech.casefold() for word in nouns):
        return False
    return bool(re.search(r"\b(?:remember|fix|repair|paid|charged|cost)\b", speech, re.I))


def notebook_keepers(members, label):
    """Choose once from the current crew. A tie means shared responsibility."""
    scores = {}
    for member in members:
        sheet = member.data
        # Shared backstories can describe someone else's habits. Only use
        # personal fields and sentences that start with this member's name.
        personal = [str(sheet.get(k) or "") for k in ("personality", "quirk", "goal")]
        for hook in sheet.get("story_hooks") or sheet.get("hooks") or []:
            personal.append(str(hook))
        personal.extend(line for line in re.split(r"[.!?]", str(sheet.get("backstory", "")))
                        if line.strip().lower().startswith(member.name.lower() + " "))
        traits = " ".join(personal).lower()
        if re.search(r"\b(?:hates?|refuses?|avoids?) (?:keeping |taking |to take )?(?:notes|records|count|bookkeeping)", traits):
            continue
        score = 5 if re.search(r"\b(?:notebook|bookworm|ledger|scribe|historian|bookkeeper|record keeper|field notes|keeps? (?:count|records|notes))\b", traits) else 0
        if re.search(r"\b(?:meticulous|scholar|research\w*|studious|quartermaster|accountant|organized)\b", traits):
            score += 2
        if re.search(r"\b(?:hunter|tracker|bestiary|monster researcher)\b", traits):
            score += 1
        if re.search(r"\b" + re.escape(label.lower()) + r"\b", traits):
            score += 1
        scores[member.name] = score
    best = max(scores.values(), default=0)
    return sorted(name for name in scores if scores[name] == best)


def plan_chain(members, text, rng, cfg, battle=False, named=()):
    """Decide who answers a group message and in what order.
    members: present mates (with .name .talk and .interest_factor(text, cfg)).  named: mates the player also named (go first).
    Returns (ordered list of members, extra_exchange: bool)."""
    gc = cfg.get("group_chain", {}) or {}
    pool = [m for m in members if m.talk > 0 or m in named]
    if not pool:
        pool = list(members)
    if not pool:
        return [], False
    cap = len(pool)
    if battle:
        cap = min(cap, 2)

    def rel(m):
        try:
            r = float(m.interest_factor(text, cfg))
        except Exception:
            r = 1.0
        return max(r, 0.1)

    scored = []
    for m in pool:
        score = (0.35 + m.talk / 100.0) * rel(m) * (0.85 + 0.3 * rng.random())
        if m in named:
            score += 5.0
        scored.append((score, m))
    scored.sort(key=lambda x: -x[0])
    chain = [scored[0][1]]
    for score, m in scored[1:]:
        if len(chain) >= cap:
            break
        p = min(0.97, max(0.35, 0.55 + 0.4 * (m.talk / 100.0) + 0.15 * (rel(m) - 1.0)))
        guaranteed = (not battle) and len(chain) < 2          # spoken to the whole group: at least two voices when two can answer
        if m in named or guaranteed or rng.random() < p:
            chain.append(m)
    extra = False
    if (not battle and len(chain) >= 2 and int(gc.get("max_extra_exchanges", 1)) >= 1
            and rng.random() * 100 < float(gc.get("extra_chance", 35))):
        extra = True
    return chain, extra


# ----------------------------------------------------------------------------- the director
class Director:
    """Builds each ambient topic and the shared context from one prioritized blend."""

    def __init__(self, bridge_dir, cfg_get, zone_flavor, story_log, player_story):
        self.dir = bridge_dir
        self.cfg_get = cfg_get
        self.zf = zone_flavor
        self.story = story_log
        self.ps = player_story
        self.beats = []          # [(ts, text)] current scene beats (what was just played / said in a scripted scene)
        self.last_choice = ("", "")
        self.camp_recent = []    # v4.3.0: fireside subjects used lately

    def cfg(self):
        c = self.cfg_get().get("talekeeper")
        return c if isinstance(c, dict) else {}

    def add_beat(self, text, now=None):
        self.beats.append((now or time.time(), text))
        self.beats = self.beats[-12:]

    def active_beats(self, now=None, ttl=240):
        now = now or time.time()
        return [t for ts, t in self.beats if now - ts <= ttl]

    # ---- context blocks used in every prompt
    def canon_block(self, limit=8):
        ents = self.ps.entries()[-limit:]
        beats = self.active_beats()
        if not ents and not beats:
            return ""
        s = "THE PLAYER'S OWN STORY (canon, HIGHEST PRIORITY: never contradict it; if it disagrees with the zone, a mission, or anything else below, this wins):\n"
        s += "\n".join("- " + (("(%s) " % d) if d else "") + t for d, t in ents)
        if beats:
            s += ("\n" if ents else "") + "CURRENT SCENE (just happened): " + " / ".join(beats[-4:])
        return s

    def progress_block(self):
        topics = self.story.topics() if self.story else []
        if not topics:
            return ""
        return ("GAME PROGRESS (what the player has actually done or is doing; lower priority than the player's own story; "
                "never mention missions, quests, places or events beyond these):\n" +
                "\n".join("- the player %s" % t for _, t in topics))

    def zone_block(self, zone_name, weather=None, vtime=None):
        z = self.zf.lookup(zone_name) if zone_name else None
        if not z:
            return ""
        bits_ = ["ZONE: %s" % (zone_name or "unknown")]
        if z["region"]:
            bits_.append("(%s)" % z["region"])
        s = " ".join(bits_)
        extra = []
        if weather is not None and weather in WEATHER:
            extra.append("weather: %s" % WEATHER[weather])
        tod = time_of_day(vtime) if vtime is not None else ""
        if tod:
            extra.append("time: %s" % tod)
        if extra:
            s += " [%s]" % ", ".join(extra)
        return s

    @staticmethod
    def _fill_player(text, player):
        if not text or not player:
            return text or ""
        return re.sub(r"\{(?:player|master)\}", player, text, flags=re.I)

    @classmethod
    def _personal_topics(cls, member, player=""):
        """Extract concrete hooks, relationships, and backstory snippets from a member sheet."""
        if member is None:
            return []
        d = getattr(member, "data", None) or {}
        if not isinstance(d, dict):
            return []
        items = []

        def _add(kind, raw):
            if not raw:
                return
            if isinstance(raw, dict):
                vals = ["%s: %s" % (k, v) for k, v in raw.items() if str(v).strip()]
            elif isinstance(raw, list):
                vals = [str(x).strip() for x in raw if str(x).strip()]
            else:
                vals = [x.strip() for x in re.split(r"[\r\n;]+", str(raw)) if x.strip()]
            for v in vals:
                v = cls._fill_player(v, player).strip()
                if v:
                    items.append((kind, v[:220]))

        _add("hook", d.get("story_hooks") or d.get("hooks"))
        _add("relationship", d.get("relationships"))
        bs = d.get("backstory")
        if isinstance(bs, str) and bs.strip():
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", bs.strip()) if len(s.strip()) >= 18]
            for s in sents[:6]:
                items.append(("backstory", cls._fill_player(s, player)[:220]))
        if not items and isinstance(d.get("personality"), str):
            pers = d["personality"]
            for kind, label in (("hook", "Story hooks"), ("relationship", "Relationships"), ("backstory", "Backstory")):
                m_ = re.search(r"\b%s:\s*(.+?)(?=\s+(?:Quirk|Goal|Fear|Backstory|Story hooks|Relationships):|$)" % label, pers, re.I)
                if m_:
                    _add(kind, m_.group(1))
        return items

    # ---- ambient topic choice
    def choose_topic(self, rng, member, zone_name, weather=None, vtime=None, force=None, player="", camp=None):
        """-> (source, hint). source in player_story | mission | zone | interest | camp. Player story first (and always honoured).
        camp: [(key, hint)] while the squad sits in the Mog Tent. It takes about half of what the player's story leaves, and
        zone and mission talk step back for the squad's own lives."""
        c = self.cfg()
        ps_share = float(c.get("player_story_share", 0.35))
        ents = self.ps.entries()
        beats = self.active_beats()
        have = {}
        if beats or ents:
            have["player_story"] = ps_share if not beats else max(ps_share, 0.6)
        rest = {"zone": 0.1, "mission": 0.1, "interest": 0.3, "camp": 0.5} if camp else {"zone": 0.5, "mission": 0.3, "interest": 0.2}
        topics = self.story.topics() if self.story else []
        if not topics:
            rest.pop("mission")
        if not zone_name:
            rest.pop("zone")
        topics_int = sorted(member.interests, key=lambda i: -i["weight"])[:3] if member is not None and getattr(member, "interests", None) else []
        personal = self._personal_topics(member, player=player)
        if not topics_int and not personal:
            rest.pop("interest")
        tot = sum(rest.values())
        remain = 1.0 - have.get("player_story", 0.0)
        weights = dict(have)
        for k, v in rest.items():
            weights[k] = remain * v / tot if tot else 0
        if not weights:
            return "", ""
        keys = list(weights)
        r = rng.random() * sum(weights.values())
        acc, pick = 0.0, keys[-1]
        for k in keys:
            acc += weights[k]
            if r <= acc:
                pick = k
                break
        if force and force in weights:
            pick = force
        hint = ""
        if pick == "player_story":
            pool = [("", b) for b in beats] if beats else ents[-6:]
            # newest entries are likelier
            idx = min(len(pool) - 1, int(len(pool) * (1 - rng.random() ** 2))) if len(pool) > 1 else 0
            d, text = pool[idx]
            hint = ("Touch on this from the player's own story, as fact: \"%s\". Never contradict it." % text)
        elif pick == "mission":
            kind, text = topics[int(rng.random() * len(topics)) % len(topics)]
            hint = ("The player %s. You may bring that up in a line; do not hint at what comes next." % text)
        elif pick == "zone":
            z = self.zf.lookup(zone_name)
            note = z["notes"][int(rng.random() * len(z["notes"])) % len(z["notes"])] if z["notes"] else ""
            hint = ("Comment on where you are (%s%s): %s. Keep to this flavor; do not invent named monsters, NPCs or events." % (
                zone_name, (", " + z["region"]) if z["region"] else "", note))
            wx = []
            if weather is not None and weather in WEATHER:
                wx.append("the weather is %s" % WEATHER[weather])
            tod = time_of_day(vtime) if vtime is not None else ""
            if tod:
                wx.append("it is %s" % tod)
            if wx:
                hint += " Right now " + " and ".join(wx) + "."
        elif pick == "interest":
            if personal and (not topics_int or rng.random() < 0.65):
                kind, detail = personal[int(rng.random() * len(personal)) % len(personal)]
                if kind == "relationship":
                    hint = ('Draw naturally on this relationship (remember: only people listed as PRESENT can hear you; '
                            'anyone away is only a memory): "%s".' % detail)
                else:
                    hint = 'Draw naturally on this from your own background: "%s".' % detail
            else:
                it = topics_int[int(rng.random() * len(topics_int)) % len(topics_int)]
                hint = "Maybe touch on: %s." % it["topic"]
        elif pick == "camp":
            pool = [x for x in camp if x[0] not in self.camp_recent] or camp
            key, hint = pool[int(rng.random() * len(pool)) % len(pool)]
            self.camp_recent = (self.camp_recent + [key])[-min(4, max(1, len(camp) - 1)):]
        self.last_choice = (pick, hint)
        return pick, hint
