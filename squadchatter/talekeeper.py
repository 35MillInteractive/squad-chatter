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
    if GROUP_RE.search(t):
        return True
    return False


def is_bare_greeting(text):
    return bool(GREET_RE.match(text or ""))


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
    def choose_topic(self, rng, member, zone_name, weather=None, vtime=None, force=None, player=""):
        """-> (source, hint). source in player_story | mission | zone | interest. Player story first (and always honoured)."""
        c = self.cfg()
        ps_share = float(c.get("player_story_share", 0.35))
        ents = self.ps.entries()
        beats = self.active_beats()
        have = {}
        if beats or ents:
            have["player_story"] = ps_share if not beats else max(ps_share, 0.6)
        rest = {"zone": 0.5, "mission": 0.3, "interest": 0.2}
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
        self.last_choice = (pick, hint)
        return pick, hint
