"""Squad Chatter v4.2.7: squad notebook tallies (kill counts and manual tallies).

Persisted to story/tallies.json (runtime data, gitignored, empty by default).
Natural-language requests from the player start, update, reset or stop tallies;
"kill" tallies count up automatically from defeat lines in the chat log.
"""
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


class TallyBook:
    def __init__(self, path, clock=None):
        self.path = path
        self.clock = clock or time.time
        self.tallies = []
        self.last_touched = None
        self._recent_kills = []
        self.load()

    # ---- persistence
    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            t = d.get("tallies", []) if isinstance(d, dict) else d
            self.tallies = [x for x in (t or []) if isinstance(x, dict) and x.get("label")]
            if isinstance(d, dict):
                self.last_touched = d.get("last_touched")
        except (OSError, ValueError, TypeError):
            self.tallies = []

    def save(self):
        try:
            d = os.path.dirname(self.path)
            if d:
                os.makedirs(d, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                json.dump({"tallies": self.tallies, "last_touched": self.last_touched}, f, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass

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
        return cands[0] if len(cands) == 1 else None

    def last(self):
        for t in self.tallies:
            if self.key(t) == self.last_touched:
                return t
        return self.tallies[-1] if self.tallies else None

    def add(self, label, kind="manual", tracked_by="Squad", count=0):
        label = _clean_label(label)
        if not label:
            return None, False
        if label.islower():
            label = label[:1].upper() + label[1:]
        t = self.find(label)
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
        t["count"] = max(0, int(n))
        t["updated"] = int(self.clock())
        self.last_touched = self.key(t)
        self.save()

    # ---- combat
    def on_defeat(self, mob, actor=None, kill_id=None):
        """Count a defeated mob toward matching kill tallies (never twice for the same kill)."""
        if not mob:
            return []
        now = self.clock()
        kid = str(kill_id) if kill_id is not None else "%s|%s" % (_norm(actor), _norm(mob))
        self._recent_kills = [(k, ts) for k, ts in self._recent_kills if now - ts < 3.0]
        if any(k == kid for k, _ in self._recent_kills):
            return []
        self._recent_kills.append((kid, now))
        changed = []
        for t in self.tallies:
            if t.get("kind") == "kill" and label_matches(t["label"], mob):
                t["count"] = int(t.get("count", 0)) + 1
                t["updated"] = int(now)
                t["last_mob"] = str(mob)
                changed.append(t)
        if changed:
            self.save()
        return changed

    # ---- natural language
    CREATE_RE = re.compile(
        r"\b(?:keep(?:ing)? (?:a |an )?(?:track|count|tally|score|eye)|track(?:ing)?|count(?:ing)? how many|tally(?:ing)?|"
        r"(?:note|jot|write)(?: down)? how many|start (?:a |the )?(?:tally|count)|make (?:a )?(?:tally|count)|log how many)\b", re.I)

    def parse_create(self, text, mates):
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
        if not label or len(label) > 40 or len(label.split()) > 4:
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
        if action == "stop":
            self.remove(t["label"])
            return "Stopped tracking %s." % t["label"]
        if action == "reset":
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
        mine = [t for t in self.tallies if speaker and str(t.get("tracked_by", "")).lower() == str(speaker).lower()]
        others = [t for t in self.tallies if t not in mine]

        def one(t, show_by):
            s = "%s%s: %d" % (t["label"], " kills" if t.get("kind") == "kill" else "", int(t.get("count", 0)))
            if show_by and (t.get("tracked_by") or "Squad") != "Squad":
                s += " (kept by %s)" % t["tracked_by"]
            return s
        lines = []
        if mine:
            lines.append("Your notebook tallies (exact counts - report these accurately when asked): " + ", ".join(one(t, False) for t in mine))
        if others:
            lines.append("Squad notebook tallies (exact counts - report these accurately when asked): " + ", ".join(one(t, True) for t in others))
        lines.append("If the player asks how many, or asks you to check the notebook or tally, answer with the exact number above. Never guess a different number.")
        return "\n".join(lines)
