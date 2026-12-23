"""Squad Chatter v4.2.8: squad notebook tallies (kill counts and manual tallies).

Persisted to story/tallies.json (runtime data, gitignored, empty by default).
Natural-language requests from the player start, update, reset or stop tallies;
"kill" tallies count up automatically from defeat lines in the chat log.
"""
import copy
import json
import os
import re
import time

NUM_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
}
NUM = r"(?:\d+|" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) + r")"

STOP = {
    "the", "a", "an", "of", "how", "many", "much", "we", "you", "us", "our", "i", "me", "my", "your",
    "kill", "killed", "kills", "killing", "defeat", "defeated", "slay", "slain", "hunt", "hunted",
    "find", "found", "finds", "get", "got", "collect", "collected", "gather", "gathered", "pick",
    "picked", "in", "on", "for", "to", "that", "this", "them", "it", "please", "can", "could",
    "would", "will", "u", "ur", "notebook", "tally", "count", "number", "track", "keep", "start",
    "and", "so", "far", "have", "has", "had", "do", "does", "did", "are", "is", "be", "with",
    "mobs", "monsters", "enemies", "things", "stuff", "up", "down", "more", "now", "from", "total",
}
KILL_WORDS = re.compile(r"\b(kill|killed|kills|killing|defeat|defeated|defeats|slay|slain|slayed|hunt|hunted|hunting|mob|mobs|monster|monsters|take down|took down)\b", re.I)
NICKNAMES = {"rino": "rinonana", "rin": "rinonana", "raim": "raimbaud", "scar": "scarlet"}


def _num(tok):
    if tok is None:
        return None
    tok = str(tok).lower().strip()
    if tok.isdigit():
        return int(tok)
    return NUM_WORDS.get(tok)


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", str(s or "").lower().replace("\u2019", "'"))).strip()


def _clean_label(s):
    words = [w for w in re.sub(r"[^\w' -]", " ", str(s or "")).split() if w]
    while words and words[0].lower() in STOP:
        words.pop(0)
    while words and words[-1].lower() in STOP | {"note", "journal", "notes"}:
        words.pop()
    return " ".join(words).strip(" -'")


def _stem(w):
    w = w.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("ves"):
        return w[:-3] + "f"
    if len(w) > 3 and w.endswith("es") and not w.endswith("ses"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _stems(s):
    return [_stem(w) for w in _norm(s).split() if w and w not in ("the", "a", "an")]


def label_matches(label, mob):
    """Case-insensitive flexible match: 'Quadav' ~ 'Amethyst Quadav', 'bat' ~ 'Ding Bats', 'crystals' ~ 'fire crystal'."""
    ls, ms = _stems(label), _stems(mob)
    if not ls or not ms:
        return False
    mset, lset = set(ms), set(ls)
    if all(x in mset for x in ls):
        return True
    if all(x in lset for x in ms):
        return True
    if len(ls) == 1 and len(ls[0]) >= 4:
        return any(m.startswith(ls[0]) for m in ms)
    return False


def _mate_names(mates):
    """mates: iterable of (name, aliases) -> list of (name, set of lower names incl. nicknames)."""
    out = []
    for name, aliases in mates:
        names = {str(name).lower()} | {str(a).lower() for a in (aliases or []) if a}
        for nick, full in NICKNAMES.items():
            if full == str(name).lower():
                names.add(nick)
        out.append((name, names))
    return out


def mate_in(text, mates):
    low = " " + _norm(text) + " "
    best = None
    for name, names in _mate_names(mates):
        for n in names:
            if n and re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", low):
                if best is None or len(n) > best[1]:
                    best = (name, len(n))
    return best[0] if best else None


def strip_mates(label, mates):
    for name, names in _mate_names(mates):
        for n in names:
            label = re.sub(r"\b" + re.escape(n) + r"\b", " ", label, flags=re.I)
    return label


def kill_label(label):
    # An extra s after a consonant in a plural ("Batss"). Preserve boss,
    # moss, princess, etc. Never use edit distance to award combat credit.
    return re.sub(r"(?i)(?<=[bcdfgklmnprtvwxz]s)s+$", "", label)


def normalize_request(text):
    return re.sub(r"\bhow\s+mann+y\b", "how many", str(text), flags=re.I)


def matches_defeat(label, mob):
    # Never use the symmetric approximate lookup for combat credit.
    wanted, actual = _stems(label), _stems(mob)
    return bool(wanted) and (wanted == actual or (len(wanted) == 1 and wanted[0] in actual))


def generated_count(text, entries):
    """Block unsolicited numerical notebook claims in ordinary generated dialogue."""
    low = text.lower()
    if not re.search(r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", low):
        return False
    if re.search(r"\b(?:tally|kills|killed|left to go|count (?:is|of)|add .*to .*notebook)\b", low):
        return True
    return any(re.search(r"\b\d+\s+" + re.escape(t["label"].lower()) + r"s?\b", low)
               for t in entries if t["kind"] == "kill")


def keepers_of(t):
    by = t.get("tracked_by", "Squad")
    return t.get("keepers", [] if by == "Squad" else [by])


def report(t):
    goal = t.get("goal")
    if not goal:
        return "%d %s%s so far." % (t["count"], t["label"], " kills" if t["kind"] == "kill" else "")
    target = goal["target"]
    done = target if goal["state"] != "active" else min(target, max(0, t["count"] - goal["start"]))
    if done == 0:
        return "%s: 0/%d." % (t["label"], target)
    return "%s: %d/%d. %s" % (t["label"], done, target,
                                "%d left." % (target - done) if done < target else "All done!")


def addressed_keepers(text, mates):
    hits = []
    for name, aliases in _mate_names(mates):
        for alias in aliases:
            match = re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w|'s\b)", text, re.I)
            if match:
                hits.append((match.start(), name))
    return list(dict.fromkeys(name for _, name in sorted(hits)))


TRACK = re.compile(r"\b(?:keep(?:ing)? (?:a )?(?:track|count|tally)|track|tally|count|let (?:me|us) know when|tell (?:me|us) when|notify (?:me|us) when)\b", re.I)
GROUP = re.compile(r"\b(?:everyone|everybody|all of you|you guys|as a group|as a team|together|whole squad)\b", re.I)
QUESTION = re.compile(r"\b(?:how many|how much (?:more|left)|check (?:your|the|our|ur) (?:note\s?book|tally|count)|what(?:'s| is) (?:our|the|my) (?:count|tally)|are we (?:done|there) yet)\b", re.I)
GOAL = re.compile(
    r"\b(?:get|kill|defeat|hunt|slay|take down|need|want|hunting|killing|reach|hit|track|count|tally|track of|count of)\s+"
    r"(?P<number>" + NUM + r")\s+(?P<more>more\s+)?(?P<label>[a-z][\w'-]*(?:\s+[a-z][\w'-]*){0,4}?)"
    r"(?=\s+(?:before|after|then|until|and|in|when|for|now|please|so|we|can|kill[s]?|total|today|this|to|let|together)\b|[.,!?;:)]|$)", re.I)


def goal_request(text, mates):
    body = strip_mates(text, mates).strip()
    match = GOAL.search(body)
    if not match:
        # "Track Copper Quadav and tell me when we hit 3."
        match = re.search(r"\b(?:track|count|tally)(?: of)?\s+(?P<label>[\w' -]+?)\s*(?:,|and|until)\s*"
                          r"(?:(?:tell|notify|let) (?:me|us) (?:know )?when )?(?:we )?(?:hit|reach|kill|get)\s+"
                          r"(?P<number>" + NUM + r")\b(?:\s+(?P<more>more))?", body, re.I)
    if not match:
        return None
    label = _clean_label(match["label"])
    amount = _num(match["number"])
    if not amount or not label or len(label) > 40 or match["number"].lower() in ("a", "an"):
        return None
    if re.search(r"\b(?:crystals?|items?|gil|ores?|drops?|seals?)\b", label, re.I):
        return None
    return dict(label=label, kind="kill", goal=amount,
                total=not match["more"] and bool(re.search(r"\b(?:total|until|reach|hit)\b", body, re.I)))


class TallyBook:
    def __init__(self, path, clock=None):
        self.path = path
        self.clock = clock or time.time
        self.tallies = []
        self.last_touched = None
        self._recent_kills = []
        self.seen = []
        self.load()
        self._remember()

    def _remember(self):
        self._saved = copy.deepcopy((self.tallies, self.last_touched, self.seen))

    # ---- persistence
    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            t = d.get("tallies", []) if isinstance(d, dict) else d
            self.tallies = [x for x in (t or []) if isinstance(x, dict) and x.get("label")]
            if isinstance(d, dict):
                self.last_touched = d.get("last_touched")
            self.seen = d.get("seen", []) if isinstance(d, dict) else []
        except FileNotFoundError:
            self.tallies = []

    def save(self):
        try:
            d = os.path.dirname(self.path)
            if d:
                os.makedirs(d, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                json.dump({"tallies": self.tallies, "last_touched": self.last_touched, "seen": self.seen}, f, indent=2)
            os.replace(tmp, self.path)
            self._remember()
        except OSError:
            self.tallies, self.last_touched, self.seen = copy.deepcopy(self._saved)
            self._recent_kills.clear()
            raise

    # ---- lookup
    @staticmethod
    def key(t):
        return _norm(t.get("label"))

    def find(self, label):
        if not label:
            return None
        n = _norm(_clean_label(label) or label)
        for t in self.tallies:
            if self.key(t) == n or self.key(t) == _norm(label):
                return t
        cands = [t for t in self.tallies if label_matches(n, t["label"]) or label_matches(t["label"], n)]
        for t in cands:
            if _stems(t["label"]) == _stems(n):
                return t
        return None  # Partial labels are for read-only questions, never edits.

    def last(self):
        for t in self.tallies:
            if self.key(t) == self.last_touched:
                return t
        return self.tallies[-1] if self.tallies else None

    def exact(self, label):
        return next((t for t in self.tallies if _stems(t["label"]) == _stems(label)), None)

    def query(self, text, mates):
        """Return (entry, clarification) or None for ordinary conversation."""
        text = normalize_request(text)
        if not QUESTION.search(text):
            return None
        low = _norm(strip_mates(text, mates))
        words = set(_stems(low)) | {_stem(kill_label(w)) for w in low.split()}
        is_count = bool(words & {"left", "remain", "remaining", "kill", "killed", "defeated",
                                 "count", "tally", "notebook", "far", "yet"})
        labels = [t for t in self.tallies if set(_stems(t["label"])) <= words]
        if labels:
            longest = max(len(_stems(t["label"])) for t in labels)
            options = [t for t in labels if len(_stems(t["label"])) == longest]
        else:
            options = [t for t in self.tallies if words.intersection(_stems(t["label"]))]
            if not options:
                if not is_count:
                    return None
                rest = re.sub(r"\b(?:so|how|many|much|are|there|has|did|do|still|have|i|we|we've|left|more|remaining|"
                              r"kill|kills|killed|defeated|far|yet|done|us|for|to|them|those|of|what's|what|is|our|my|"
                              r"your|ur|the|notebook|check|tally|count|please)\b", "", low).strip()
                if rest:
                    return None
                options = self.tallies
                if "left" in words or "yet" in words:
                    goals = [t for t in options if t.get("goal")]
                    options = [t for t in goals if t["goal"]["state"] == "active"] or goals or options
        if not options:
            return None, "I don't have a count for that yet. What should I track?"
        if len(options) > 1:
            return None, "Which count do you mean? " + " or ".join(t["label"] for t in options[:3]) + "?"
        t = options[0]
        if "left" in words and not t.get("goal"):
            return t, report(t) + " What total are we aiming for?"
        return t, None

    def add(self, label, kind="manual", tracked_by="Squad", count=0, *, keepers=None, goal=None, total=False):
        label = _clean_label(label)
        if kind == 'kill' and label:
            label = kill_label(label)
        if not label:
            return None, False
        if label.islower():
            label = label[:1].upper() + label[1:]
        t = self.exact(label)
        created = False
        if t is None:
            t = {"label": label, "kind": kind, "tracked_by": tracked_by or "Squad", "count": int(count or 0),
                 "created": int(self.clock()), "updated": int(self.clock())}
            self.tallies.append(t)
            created = True
        else:
            if tracked_by and tracked_by != "Squad":
                t["tracked_by"] = tracked_by
            if count:
                t["count"] = int(count)
            if kind == "kill":
                t["kind"] = "kill"
        if keepers is not None:
            t["keepers"] = keepers
            t["tracked_by"] = " & ".join(keepers) or "Squad"
        elif tracked_by and tracked_by != "Squad":
            t["keepers"] = [tracked_by]
        if goal is None and kind == "kill" and t.get("goal", {}).get("state") == "done" and keepers is not None:
            t.pop("goal")
        if goal is not None:
            t.pop("batch", None)
            start = 0 if total else t["count"]
            t["goal"] = {"start": start, "target": goal,
                         "state": "done" if t["count"] >= start + goal else "active"}
        self.last_touched = self.key(t)
        self.save()
        return t, created

    def remove(self, label):
        t = self.find(label) if label else self.last()
        if t is None:
            return None
        self.tallies.remove(t)
        if self.last_touched == self.key(t):
            self.last_touched = self.key(self.tallies[-1]) if self.tallies else None
        self.save()
        return t

    def set_count(self, t, n):
        t.pop("batch", None)
        t["count"] = max(0, int(n))
        goal = t.get("goal")
        if goal and goal["state"] == "active" and t["count"] >= goal["start"] + goal["target"]:
            goal["state"] = "done"
        t["updated"] = int(self.clock())
        self.last_touched = self.key(t)
        self.save()

    # ---- combat
    def on_defeat(self, mob, actor=None, kill_id=None, *, report_delay=None, event_ts=None):
        """Count a defeated mob toward matching kill tallies (never twice for the same kill)."""
        if not mob:
            return []
        now = self.clock()
        if kill_id is not None and str(kill_id) in self.seen:
            return []
        kid = str(kill_id) if kill_id is not None else "%s|%s" % (_norm(actor), _norm(mob))
        self._recent_kills = [(k, ts) for k, ts in self._recent_kills if now - ts < 3.0]
        if any(k == kid for k, _ in self._recent_kills):
            return []
        self._recent_kills.append((kid, now))
        changed = []
        for t in self.tallies:
            if t.get("kind") == "kill" and matches_defeat(t["label"], mob):
                t["count"] = int(t.get("count", 0)) + 1
                t["updated"] = int(now)
                t["last_mob"] = str(mob)
                goal = t.get("goal")
                if report_delay is not None and (not goal or goal["state"] != "done"):
                    batch = t.setdefault("batch", {"n": 0, "due": now + report_delay, "first": event_ts})
                    batch["n"] += 1
                if goal and goal["state"] == "active" and t["count"] >= goal["start"] + goal["target"]:
                    goal["state"] = "pending"
                changed.append(t)
        if changed:
            if kill_id is not None:
                self.seen = (self.seen + [str(kill_id)])[-128:]
            self.save()
        return changed

    # ---- natural language
    CREATE_RE = re.compile(
        r"\b(?:keep(?:ing)? (?:a |an )?(?:track|count|tally|score|eye)|track(?:ing)?|count(?:ing)? how many|count(?= [^.!?]*\bkill(?:s|ed)?\b)|tally(?:ing)?|"
        r"(?:note|jot|write)(?: down)? how many|start (?:a |the )?(?:tally|count)|make (?:a )?(?:tally|count)|log how many)\b", re.I)

    def parse_create(self, text, mates):
        text = normalize_request(text)
        if not self.CREATE_RE.search(text):
            return None
        low = text.lower().replace("\u2019", "'")
        if re.search(r"\b(stop|quit|don't|dont|do not|no longer)\b.{0,20}\b(track|count|tally)", low):
            return None
        label = None
        m = re.search(r"how (?:many|much)\s+(?:of\s+)?(?:the\s+)?(.+?)(?:\s+(?:we|you|i|they|we've|i've)\b|[?.!,]|$)", text, re.I)
        if m:
            label = m.group(1)
        if not label:
            m = re.search(r"\b(?:track(?:ing)?|count(?:ing)?|keep(?:ing)? (?:a |an )?(?:track|count|tally|score|eye) (?:of|on)|"
                          r"tally(?:ing)?(?: for| of)?|start (?:a |the )?(?:tally|count) (?:for|of|on))\s+(?:of\s+|for\s+)?(?:the\s+)?(.+?)"
                          r"(?:\s+(?:we|you|i)\b|\s+in (?:your|the|ur) (?:note ?book|journal)|[?.!,]|$)", text, re.I)
            if m:
                label = m.group(1)
        if not label:
            m = re.search(r"\b(?:tally|count) (?:for|of)\s+(.+?)(?:[?.!,]|$)", text, re.I)
            if m:
                label = m.group(1)
        if label is None:
            return None
        label = strip_mates(label, mates)
        label = re.sub(r"\b(?:in|into) (?:your|the|ur|his|her) (?:note ?book|journal|notes)\b", " ", label, flags=re.I)
        start = 0
        sm = re.search(r"\b(?:start(?:ing)? (?:at|from|with)|already(?: killed| have| got)?)\s+(" + NUM + r")\b", low)
        if sm:
            start = _num(sm.group(1)) or 0
        else:
            lm = re.search(r"\b(?:we(?:'ve| have)? (?:already )?killed|killed)\s+(" + NUM + r")\b", low)
            if lm and "how many" not in low[max(0, lm.start() - 12):lm.start()]:
                start = _num(lm.group(1)) or 0
        label = re.sub(r"\b(?:start(?:ing)? (?:at|from|with)|already)\s+" + NUM + r"\b", " ", label, flags=re.I)
        label = _clean_label(label)
        if not label or label.lower() in ("together", "left", "for us", "as a group") or len(label) > 40 or len(label.split()) > 4:
            return None
        kind = "kill" if KILL_WORDS.search(text) else "manual"
        by = mate_in(text, mates) or "Squad"
        return {"label": label, "kind": kind, "tracked_by": by, "count": start}

    def _pick(self, lbl):
        lbl = _clean_label(lbl or "")
        if not lbl or lbl in ("it", "that", "this"):
            return None
        return self.find(lbl)

    def parse_update(self, text, mates):
        """Returns (action, tally, n) or None. action in add/sub/set/reset/stop."""
        low = text.lower().replace("\u2019", "'")
        if not self.tallies:
            return None
        if re.search(r"\bhow many\b|\bcheck (?:your|the|ur) (?:note ?book|tally|count)\b", low):
            return None
        body = strip_mates(low, mates)

        m = re.search(r"\b(?:stop (?:tracking|counting)|untrack|(?:remove|delete|scratch) (?:the )?)\s*(.+?)(?:\s+(?:count|tally|tracking))?\s*[.!?]*$", body)
        if m and re.search(r"\b(stop tracking|stop counting|untrack|remove|delete|scratch)\b", body) and not re.search(r"\b(remove|take)\s+" + NUM + r"\b", body):
            t = self._pick(m.group(1)) or (self.last() if not _clean_label(m.group(1)) or _clean_label(m.group(1)) in ("it", "that") else None)
            return ("stop", t, 0) if t else None
        m = re.search(r"\b(?:reset|clear)\s+(?:the\s+)?(.*?)(?:\s+(?:count|tally))?\s*(?:to (?:zero|0))?\s*[.!?]*$", body)
        if m:
            t = self._pick(m.group(1)) or (self.last() if _clean_label(m.group(1)) in ("", "count", "tally") else None)
            return ("reset", t, 0) if t else None
        m = re.search(r"\b(?:set|change)\s+(?:the\s+)?(.+?)\s+(?:count|tally)?\s*to\s+(" + NUM + r")\b", body)
        if m:
            t = self._pick(m.group(1))
            return ("set", t, _num(m.group(2)) or 0) if t else None
        # "add 2 to the crystal count" / "add 2 crystals" / "add one more"
        m = re.search(r"\b(?:add|plus)\s+(" + NUM + r")\s*(?:more\s+)?(?:(?:to|of)\s+)?(?:the\s+)?(.*?)\s*[.!?]*$", body)
        if m:
            n = _num(m.group(1)) or 1
            rest = re.sub(r"\b(count|tally|total)\b", " ", m.group(2) or "")
            t = self._pick(rest) if _clean_label(rest) else self.last()
            return ("add", t, n) if t else None
        m = re.search(r"\b(?:subtract|remove|take off|minus)\s+(" + NUM + r")\s*(?:from\s+)?(?:the\s+)?(.*?)\s*[.!?]*$", body)
        if m:
            rest = re.sub(r"\b(count|tally|total)\b", " ", m.group(2) or "")
            t = self._pick(rest) if _clean_label(rest) else self.last()
            return ("sub", t, _num(m.group(1)) or 1) if t else None
        # "mark down 2 more" / "2 more crystals" / "jot down two more"
        m = re.search(r"(?:\b(?:mark|jot|note|write)(?: down)?\s+|\bcount\s+)?\b(" + NUM + r")\s+more\b\s*(.*?)\s*[.!?]*$", body)
        if m and (m.start(1) == 0 or re.search(r"\b(mark|jot|note|write|count|that's|thats|got)\b", body)):
            rest = m.group(2) or ""
            t = self._pick(rest) if _clean_label(rest) else self.last()
            return ("add", t, _num(m.group(1)) or 1) if t else None
        m = re.search(r"\b(?:mark|jot|note|write)(?: down)?\s+(" + NUM + r")\s+(?:more\s+)?(.*?)\s*[.!?]*$", body)
        if m:
            rest = re.sub(r"\b(count|tally)\b", " ", m.group(2) or "")
            t = self._pick(rest) if _clean_label(rest) else self.last()
            return ("add", t, _num(m.group(1)) or 1) if t else None
        if re.search(r"\b(?:another one|one more|got another)\b", body):
            t = self.last()
            bs = set(_stems(body))
            for x in self.tallies:
                if set(_stems(x["label"])) & bs:
                    t = x
                    break
            return ("add", t, 1) if t else None
        # "that's 4 now" / "make it 4" / "we're at 4"
        m = re.search(r"\b(?:that's|thats|that is|make (?:it|that)|(?:we're|were|we are) (?:at|up to)|count is|total is)\s+(" + NUM + r")\b(?:\s+(?:now|total))?(?:\s+(?:for|of)\s+(.+?))?\s*[.!?]*$", body)
        if m:
            t = self._pick(m.group(2)) if m.group(2) else self.last()
            return ("set", t, _num(m.group(1)) or 0) if t else None
        return None

    def handle_speech(self, text, mates):
        """Apply a player line. Returns a short system note, or None if nothing tally-related."""
        text = str(text or "")
        text = normalize_request(text)
        req = self.parse_create(text, mates)
        if req:
            t, created = self.add(req["label"], req["kind"], req["tracked_by"], req["count"])
            if t is None:
                return None
            who = t["tracked_by"] if t["tracked_by"] != "Squad" else "The squad"
            extra = "" if t["kind"] == "kill" else " (update it by saying e.g. 'add 1 to the %s count')" % t["label"]
            return "%s %s %s%s: %d%s" % (who, "is now tracking" if created else "is tracking", t["label"],
                                         " kills" if t["kind"] == "kill" else "", int(t["count"]), extra)
        up = self.parse_update(text, mates)
        if not up:
            return None
        action, t, n = up
        if action in ("reset", "stop") and len(self.tallies) > 1 and self.key(t) not in _norm(text):
            return "Which tally? Please name it."
        if t.get("kind") == "kill" and action not in ("reset", "stop"):
            if not re.search(r"\b(add|subtract|remove|set|change|correct)\b", text, re.I) or self.key(t) not in _norm(text):
                return None
        if action == "stop":
            self.remove(t["label"])
            return "Stopped tracking %s." % t["label"]
        if action == "reset":
            t.pop("goal", None)
            self.set_count(t, 0)
            return "%s count reset to 0." % t["label"]
        if action == "add":
            self.set_count(t, int(t["count"]) + n)
        elif action == "sub":
            self.set_count(t, int(t["count"]) - n)
        elif action == "set":
            self.set_count(t, n)
        return "%s%s: %d" % (t["label"], " kills" if t.get("kind") == "kill" else "", int(t["count"]))

    # ---- slash commands
    def command(self, verb, rest, mates):
        rest = (rest or "").strip()
        if verb == "tallies":
            return self.list_lines()
        if verb == "untrack":
            if not rest:
                return ["Usage: /sc untrack <label>"]
            t = self.remove(rest)
            return ["Stopped tracking %s." % t["label"]] if t else ["No tally called '%s'." % rest]
        if verb == "track":
            if not rest:
                return ["Usage: /sc track <label> [mate] [kill|manual]"]
            toks = rest.split()
            kind = None
            if len(toks) > 1 and toks[-1].lower() in ("kill", "kills", "manual"):
                kind = "kill" if toks[-1].lower().startswith("kill") else "manual"
                toks.pop()
            by = "Squad"
            if len(toks) > 1:
                known = set()
                for nm, names in _mate_names(mates):
                    known |= names
                if _norm(toks[-1]) in known:
                    by = mate_in(toks[-1], mates) or "Squad"
                    toks.pop()
            label = " ".join(toks)
            if kind is None:
                kind = "manual" if re.search(r"crystal|item|coin|gil|seal|drop|ore|log|fish|chest|found|gather", label, re.I) else "kill"
            t, created = self.add(label, kind, by, 0)
            if t is None:
                return ["Usage: /sc track <label> [mate] [kill|manual]"]
            return ["%s tracking %s%s (kept by %s): %d" % ("Now" if created else "Already", t["label"],
                                                         " kills" if t["kind"] == "kill" else "", t["tracked_by"], int(t["count"]))]
        if verb == "tally":
            if not rest:
                return self.list_lines()
            m = re.match(r"^(.*?)\s*([+\-=])\s*(\d+)\s*$", rest)
            if not m:
                t = self.find(rest)
                return [self.fmt(t)] if t else ["No tally called '%s'. Use /sc tally <label> +N|-N|=N" % rest]
            label, op, n = m.group(1).strip(), m.group(2), int(m.group(3))
            t = self.find(label) if label else self.last()
            if t is None:
                return ["No tally called '%s'. Start one with /sc track %s" % (label, label)]
            if op == "+":
                self.set_count(t, int(t["count"]) + n)
            elif op == "-":
                self.set_count(t, int(t["count"]) - n)
            else:
                self.set_count(t, n)
            return [self.fmt(t)]
        return None

    @staticmethod
    def fmt(t):
        if t.get("goal"):
            return "%s (kept by %s)" % (report(t), t["tracked_by"])
        return "%s%s: %d (kept by %s)" % (t["label"], " kills" if t.get("kind") == "kill" else "", int(t.get("count", 0)),
                                          t.get("tracked_by") or "Squad")

    def list_lines(self):
        if not self.tallies:
            return ["No tallies yet. Say e.g. 'Rino, track how many Quadav we kill' or use /sc track <label> [mate]."]
        return ["Squad notebook tallies:"] + ["  " + self.fmt(t) for t in self.tallies]

    # ---- prompt
    def prompt_block(self, speaker=None):
        if not self.tallies:
            return ""
        mine = [t for t in self.tallies if speaker and speaker in keepers_of(t)]
        others = [t for t in self.tallies if t not in mine]

        def one(t, show_by):
            s = "%s%s: %d" % (t["label"], " kills" if t.get("kind") == "kill" else "", int(t.get("count", 0)))
            if t.get("goal"):
                s = report(t)
            if show_by and (t.get("tracked_by") or "Squad") != "Squad":
                s += " (kept by %s)" % t["tracked_by"]
            return s
        lines = []
        if mine:
            lines.append("Your notebook tallies (exact counts - report these accurately when asked): " + ", ".join(one(t, False) for t in mine))
        if others:
            lines.append("Squad notebook tallies (exact counts - report these accurately when asked): " + ", ".join(one(t, True) for t in others))
        lines.append("The notebook handles progress and completion automatically. Never announce a tally, invent a number or claim a new update.")
        return "\n".join(lines)
