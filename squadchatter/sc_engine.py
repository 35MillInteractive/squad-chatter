"""SquadChatter v3 - skillchain callouts.

Pure Python, standard library only. NO Ollama: every line comes from data/callout_templates.json.
The bridge imports this module; it works with any object that offers the small interface used below
(see Engine.__init__), which is also how the tests drive it with fake packets and fake party data.
"""
import collections
import json
import os
import random
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))

VERBOSITY = {"off": 0, "minimal": 1, "normal": 2, "full": 3}
SC_KINDS = ("sc", "sc_big")                                   # never throttled by the global/member gaps
NORMAL_KINDS = ("tp_ready", "tp_ready_ws", "tp_ready_open", "tp_ready_close",
                "open_plan", "open_for", "open_for_player")
FULL_KINDS = ("open_bare", "burst_window", "ws_use")

# Main-job -> likely weapon type. ONLY used to guess a weapon-skill pool when a sheet has no "callouts.ws"/"weapon".
JOB_WEAPON_GUESS = {
    "WAR": "axe", "MNK": "hand_to_hand", "WHM": "club", "BLM": "staff", "RDM": "sword", "THF": "dagger",
    "PLD": "sword", "DRK": "scythe", "BST": "axe", "BRD": "dagger", "RNG": "archery", "SAM": "great_katana",
    "NIN": "katana", "DRG": "polearm", "SMN": "staff", "BLU": "sword", "COR": "marksmanship", "PUP": "hand_to_hand",
    "DNC": "dagger",
}
CASTER_JOBS = ("BLM", "RDM", "WHM", "SCH", "SMN", "BLU", "BRD", "NIN", "DRK", "GEO")
# v4.2.7: backline jobs that are left out of skillchain partner suggestions by default.
BACKLINE_SC_JOBS = ("WHM", "BLM", "SMN", "BRD", "SCH", "GEO")
BACKLINE_ROLES = ("healer", "caster", "mage", "backline", "support mage")
SC_DEFAULTS = {"include_player": True, "exclude_mates": [], "exclude_caster_jobs": True}
WEAPON_ALIASES = {
    "h2h": "hand_to_hand", "hth": "hand_to_hand", "handtohand": "hand_to_hand", "hand_to_hand": "hand_to_hand", "fists": "hand_to_hand",
    "dagger": "dagger", "knife": "dagger",
    "sword": "sword",
    "gs": "great_sword", "gsword": "great_sword", "greatsword": "great_sword", "great_sword": "great_sword",
    "axe": "axe",
    "ga": "great_axe", "gaxe": "great_axe", "greataxe": "great_axe", "great_axe": "great_axe",
    "scythe": "scythe",
    "polearm": "polearm", "lance": "polearm", "spear": "polearm",
    "katana": "katana",
    "gk": "great_katana", "gkatana": "great_katana", "greatkatana": "great_katana", "great_katana": "great_katana",
    "club": "club", "mace": "club", "hammer": "club",
    "staff": "staff",
    "archery": "archery", "bow": "archery",
    "marksmanship": "marksmanship", "gun": "marksmanship", "crossbow": "marksmanship", "xbow": "marksmanship",
    "throwing": "throwing",
}


def normalize_weapon(w):
    return WEAPON_ALIASES.get(norm(w))


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


# --------------------------------------------------------------------------- data
WS_ALIASES = {"Gates of Tartarus": "Gate of Tartarus", "Knights of the Round": "Knights of Round"}


class SCData:
    def __init__(self, path=None):
        path = path or os.path.join(HERE, "data", "skillchain_data.json")
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        self.sc = d["skillchains"]
        self.chain = {(a, b): c for a, b, c in d["chain"]}
        self.msgs = {int(k): v for k, v in d["add_effect_messages"].items()}
        self.absorb_msgs = set(int(k) for k, v in d["add_effect_messages"].items() if int(k) >= 385)
        self.proc_kind = {int(k): v for k, v in d["proc_kind"].items()}
        self.ws = d["weaponskills"]
        self.base_ws = list(self.ws)
        self.by_id = {w["id"]: w for w in self.ws}
        self.by_name = {}
        for w in self.ws:
            self.by_name.setdefault(norm(w["name"]), w)
        for alias, real in WS_ALIASES.items():
            if norm(real) in self.by_name:
                self.by_name.setdefault(norm(alias), self.by_name[norm(real)])

    def info(self, name):
        """One-line description of a weapon skill for /sc sc info <name>."""
        w = self.find(name)
        if not w:
            return None
        props = " / ".join(self.sc_name(p) if p in self.sc else p.capitalize() for p in w["sc"]) or "no skillchain property"
        bits = ["%s [%s]" % (w["name"], w.get("category", "normal")), props]
        if w.get("weapon"):
            bits.append("weapon: %s" % w["weapon"])
        if w.get("jobs"):
            bits.append("jobs: %s" % " ".join(j.upper() for j in w["jobs"]))
        bits.append("era: %s" % w["era"])
        if w.get("aftermath"):
            bits.append(w["aftermath"])
        if w.get("confidence") and w["confidence"] != "high":
            bits.append("confidence: %s" % w["confidence"])
        return " | ".join(bits)

    def list_category(self, cat):
        return [w for w in self.ws if w.get("category", "normal") == cat]

    def find(self, name):
        return self.by_name.get(norm(name))

    def apply_extra(self, extra):
        """Merge weapon skills from active content packs (packs/<id>/ws_extra.json). Same id = replace."""
        self.ws = list(self.base_ws)
        idx = {w["id"]: i for i, w in enumerate(self.ws)}
        for w in extra or []:
            if "id" not in w or "name" not in w:
                continue
            w = dict(w)
            w.setdefault("sc", []); w.setdefault("jobs", []); w.setdefault("skill", ""); w.setdefault("skill_req", None)
            w.setdefault("era", "later"); w.setdefault("category", "pack"); w.setdefault("key", norm(w["name"]).replace(" ", "_"))
            if w["id"] in idx:
                self.ws[idx[w["id"]]] = w
            else:
                idx[w["id"]] = len(self.ws)
                self.ws.append(w)
        self.by_id = {w["id"]: w for w in self.ws}
        self.by_name = {}
        for w in self.ws:
            self.by_name.setdefault(norm(w["name"]), w)
        for alias, real in WS_ALIASES.items():
            if norm(real) in self.by_name:
                self.by_name.setdefault(norm(alias), self.by_name[norm(real)])

    def sc_name(self, key):
        return self.sc[key]["name"] if key in self.sc else str(key)

    def tier(self, key):
        return self.sc[key]["tier"] if key in self.sc else 0

    def burst(self, key):
        return list(self.sc[key]["burst"]) if key in self.sc else []

    def form(self, resonance, skill, allow_tier4=False):
        """Same rule order as LandSandBoat's FormSkillchain: for each resonating property, for each of the new
        weapon skill's properties, look up (new, resonance). Returns a chain key or None."""
        for r in resonance:
            for s in skill:
                res = self.chain.get((s, r))
                if res is not None and (allow_tier4 or self.tier(res) < 4):
                    return res
        return None

    def sc_from_action(self, proc_msg, proc_kind):
        """Skillchain key from an action's additional-effect message (288-301, absorbed 385-398), else from the
        add-effect animation id. None if this is not a skillchain effect."""
        if proc_msg in self.msgs:
            return self.msgs[proc_msg]
        return None


# --------------------------------------------------------------------------- packet decoding
class BitStream:
    """FFXI packs bits LSB-first (little-endian bit order)."""

    def __init__(self, data, start_bit=0):
        self.n = int.from_bytes(data, "little")
        self.bits = len(data) * 8
        self.pos = start_bit

    def read(self, k):
        if self.pos + k > self.bits:
            raise ValueError("action packet truncated")
        v = (self.n >> self.pos) & ((1 << k) - 1)
        self.pos += k
        return v


def decode_action(data):
    """Decode incoming packet 0x028 (battle2). Layout (Ashita 'actionparse' / LandSandBoat 0x028_battle2):
    bits start at byte 5: actor(32) trg_sum(6) res_sum(4) cmd_no(4) cmd_arg(32) info(32); per target: id(32)
    result_sum(4); per result: miss(3) kind(2) sub_kind(12) info(5) scale(5) value(17) message(10) bit(31)
    has_proc(1) [proc_kind(6) proc_info(4) proc_value(17) proc_message(10)] has_react(1) [kind(6) info(4) value(14) msg(10)]."""
    if isinstance(data, str):
        data = bytes.fromhex(data)
    if len(data) < 15:
        raise ValueError("action packet too short")
    b = BitStream(data, 40)
    a = {"actor": b.read(32)}
    trg = b.read(6)
    b.read(4)
    a["cmd_no"] = b.read(4)
    a["cmd_arg"] = b.read(32)
    a["param"] = a["cmd_arg"] & 0xFFFF
    b.read(32)
    a["targets"] = []
    for _ in range(trg):
        t = {"id": b.read(32), "results": []}
        for _ in range(b.read(4)):
            r = {"miss": b.read(3), "kind": b.read(2), "sub_kind": b.read(12), "info": b.read(5), "scale": b.read(5),
                 "value": b.read(17), "message": b.read(10), "bit": b.read(31)}
            if b.read(1):
                r.update(proc_kind=b.read(6), proc_info=b.read(4), proc_value=b.read(17), proc_message=b.read(10))
            else:
                r.update(proc_kind=0, proc_info=0, proc_value=0, proc_message=0)
            if b.read(1):
                b.read(6)
                b.read(4)
                b.read(14)
                b.read(10)
            t["results"].append(r)
        a["targets"].append(t)
    return a


def encode_action(actor, cmd_no, param, targets):
    """Inverse of decode_action - used by the tests to build realistic packets.
    targets: [{"id":..., "results":[{"value":..,"message":..,"proc":(kind,info,value,message) or None, ...}]}]"""
    fields = []

    def put(v, k):
        fields.append((int(v), k))
    put(actor, 32)
    put(len(targets), 6)
    put(0, 4)
    put(cmd_no, 4)
    put(param, 32)
    put(0, 32)
    for t in targets:
        put(t["id"], 32)
        put(len(t["results"]), 4)
        for r in t["results"]:
            put(r.get("miss", 0), 3)
            put(r.get("kind", 3), 2)
            put(r.get("sub_kind", 0), 12)
            put(r.get("info", 0), 5)
            put(r.get("scale", 0), 5)
            put(r.get("value", 0), 17)
            put(r.get("message", 0), 10)
            put(0, 31)
            p = r.get("proc")
            if p:
                put(1, 1)
                put(p[0], 6)
                put(p[1], 4)
                put(p[2], 17)
                put(p[3], 10)
            else:
                put(0, 1)
            put(0, 1)
    n, pos = 0, 0
    for v, k in fields:
        n |= (v & ((1 << k) - 1)) << pos
        pos += k
    total_bits = 40 + pos
    body = n << 40
    size = (total_bits + 7) // 8
    raw = bytearray(body.to_bytes(size, "little"))
    raw[0] = 0x28
    raw[4] = size - 1
    return bytes(raw)


# --------------------------------------------------------------------------- engine
class _Safe(dict):
    def __missing__(self, k):
        return ""


class Engine:
    """bridge interface used here:
        bridge.cfg (dict: 'callouts', 'memory', 'style')   bridge.player (name)   bridge.party (list of names)
        bridge.player_level (int)   bridge.active_members() -> Member objects (.name .talk .enabled .data)
        bridge.find_member(name, include_disabled)   bridge.style_for(member)   bridge.rng   bridge.enabled
        bridge.scene_end   bridge.schedule(delay, fn)   bridge.raw_emit(kind, speaker, text)
        bridge.mem.add(who, text, weight, player_flag, kind)   bridge.w(key)   bridge.state (dict)   bridge.log(msg)"""

    def __init__(self, bridge, data=None, templates=None, clock=None):
        self.b = bridge
        self.data = data or SCData()
        if templates is None:
            with open(os.path.join(HERE, "data", "callout_templates.json"), "r", encoding="utf-8") as f:
                templates = json.load(f)
        self.tpl = templates
        self.clock = clock or time.time
        self.window = None
        self.tp = {}                    # lower name -> last known TP
        self.tp_announced = {}          # lower name -> True while a "TP ready" was said for this rise
        self.observed = collections.defaultdict(set)   # lower name -> WS ids seen used
        self.observed_weapon = dict(bridge.state.get("sc_observed_weapons") or {})   # lower name -> weapon skill
        for i in (bridge.state.get("sc_player_ws") or []):
            self.observed[bridge.player.lower()].add(int(i))
        self.last_global = 0.0
        self.last_member = {}           # lower name -> time of their last callout
        self.last_text = {}             # lower name -> last text (no immediate repeats)
        self.recent = collections.deque(maxlen=60)   # timestamps of non-SC callouts
        self.last_sc_t = 0.0
        self.player_equipped_weapon = None    # v4.2.7: from the addon's read-only equipment lookup
        self.player_weapon_manual = None      # v4.2.7: /sc sc weapon player <weapon>
        self.stats = collections.Counter()

    # ---- config helpers
    def ccfg(self):
        c = {"verbosity": "normal", "min_gap_seconds": 3.0, "member_gap_seconds": 12.0, "tp_gap_seconds": 30.0,
             "max_per_minute": 8, "window_open": 3.0, "window_close": 10.0, "speak_delay": 0.5, "tp_ready_delay": 1.5,
             "burst_followup_seconds": 2.5, "player_ws": [], "include_ws_from_party": True}
        c.update(self.b.cfg.get("callouts") or {})
        return c

    def level(self):
        return VERBOSITY.get(str(self.ccfg()["verbosity"]).lower(), 2)

    # ---- member helpers
    def mco(self, m):
        co = m.data.get("callouts", {})
        if co is False:
            return {"enabled": False}
        if co is True or not isinstance(co, dict):
            return {}
        return co

    def co_enabled(self, m):
        return bool(self.mco(m).get("enabled", True))

    def members(self):
        return list(self.b.active_members())

    def eligible(self):
        """Members who may speak callouts (enabled, callouts on, not silent)."""
        return [m for m in self.members() if self.co_enabled(m) and m.talk > 0]

    def actor_kind(self, name):
        if not name:
            return None
        low = name.lower()
        if low == self.b.player.lower():
            return "player"
        if self.b.find_member(name, True):
            return "member"
        if low in [p.lower() for p in (self.b.party or [])]:
            return "party"
        return None

    @staticmethod
    def main_job(m):
        job = str(m.data.get("job", "")).split("/")[0].strip().upper()
        return job

    def member_level(self, m):
        try:
            return int(m.data.get("level") or self.b.player_level or 75)
        except (TypeError, ValueError):
            return 75

    # ---- v4.2.7: skillchain partner rules
    def sccfg(self):
        c = dict(SC_DEFAULTS)
        v = self.b.cfg.get("skillchains")
        if isinstance(v, dict):
            c.update({k: v[k] for k in SC_DEFAULTS if k in v})
        return c

    def partner_ok(self, name):
        """May this character be suggested as a skillchain opener/closer partner?"""
        if not name:
            return False
        low = str(name).lower()
        c = self.sccfg()
        if low == str(self.b.player).lower():
            return bool(c.get("include_player", True))
        m = self.b.find_member(name, True)
        if m is None:
            return True
        ex = {str(x).strip().lower() for x in (c.get("exclude_mates") or [])}
        names = {low, os.path.splitext(os.path.basename(getattr(m, "path", "") or ""))[0].lower()}
        names |= {str(a).lower() for a in (getattr(m, "aliases", []) or [])}
        if ex & names:
            return False
        co = self.mco(m)
        if co.get("skillchain") is True or co.get("sc_partner") is True:
            return True          # explicitly opted in on the sheet
        if c.get("exclude_caster_jobs", True):
            if self.main_job(m) in BACKLINE_SC_JOBS:
                return False
            role = str(m.data.get("role", "")).lower()
            if any(k in role for k in BACKLINE_ROLES):
                return False
        return True

    def confirmed_weapon(self, name):
        """Return confirmed weapon type (explicit sheet/Forever/command weapon or observed in combat), else None."""
        low = name.lower()
        if low == str(self.b.player).lower():
            if self.player_weapon_manual:
                return self.player_weapon_manual
            if self.player_equipped_weapon:
                return self.player_equipped_weapon
        m = self.b.find_member(name, True) if low != self.b.player.lower() else None
        if m is not None:
            w = self.mco(m).get("weapon")
            if w:
                return normalize_weapon(w) or str(w).lower()
        return self.observed_weapon.get(low)

    def pool(self, name, allow_guess=True):
        """Likely weapon skills for a character: explicit sheet list, observed combat WSs, confirmed weapon,
        or (when allow_guess=True) a fallback guess from main job."""
        low = name.lower()
        out, seen = [], set()

        def add(w):
            if w and w["id"] not in seen:
                seen.add(w["id"])
                out.append(w)
        m = None
        explicit = False
        if low == self.b.player.lower():
            for n in self.ccfg().get("player_ws") or []:
                w = self.data.find(n)
                if w:
                    add(w)
                    explicit = True
        else:
            m = self.b.find_member(name, True)
            if m:
                for n in self.mco(m).get("ws") or []:
                    w = self.data.find(n)
                    if w:
                        add(w)
                        explicit = True
        for i in sorted(self.observed.get(low, ())):
            add(self.data.by_id.get(i))
        if explicit or (out and not self.confirmed_weapon(name)):
            return out
        job = ""
        weapon = self.confirmed_weapon(name)
        lvl = int(self.b.player_level or 75)
        if m is not None:
            job = self.main_job(m)
            lvl = self.member_level(m)
            if not weapon and allow_guess:
                weapon = JOB_WEAPON_GUESS.get(job)
        else:
            job = str(getattr(self.b, "player_job", "") or "").split("/")[0].upper()
            if not weapon and allow_guess:
                weapon = JOB_WEAPON_GUESS.get(job)
        if not weapon:
            return out
        est = lvl * 3.2
        for w in self.data.ws:
            if w["skill"] == weapon and w["era"] == "75" and w.get("category", "normal") == "normal" and (w["skill_req"] or 0) <= est and w["sc"]:
                if not job or not w["jobs"] or job.lower() in w["jobs"]:
                    add(w)
        if not out and m is None and weapon and weapon in (self.player_weapon_manual, self.player_equipped_weapon):
            # v4.2.7: the equipped main hand is the truth - don't drop it because of the main-job filter
            for w in self.data.ws:
                if w["skill"] == weapon and w["era"] == "75" and w.get("category", "normal") == "normal" and (w["skill_req"] or 0) <= est and w["sc"]:
                    add(w)
        out.sort(key=lambda w: -(w["skill_req"] or 0))
        return out

    # ---- throttle + speaking
    def allowed_kind(self, kind):
        lv = self.level()
        if lv <= 0:
            return False
        if kind in SC_KINDS:
            return True
        if kind in NORMAL_KINDS:
            return lv >= 2
        return lv >= 3

    def can_speak(self, m, kind):
        if not self.b.enabled or not self.allowed_kind(kind):
            return False
        if self.b.scene_end > time.time():
            return False
        if not self.co_enabled(m) or m.talk <= 0:
            return False
        if kind in SC_KINDS:
            return True
        c = self.ccfg()
        t = self.clock()
        if t - self.last_global < float(c["min_gap_seconds"]):
            return False
        if kind != "tp_ready_close" and t - self.last_member.get(m.name.lower(), 0) < float(c["member_gap_seconds"]):
            return False        # (a closing chance is time-critical, so it skips the per-member gap)
        recent = [x for x in self.recent if t - x < 60]
        if len(recent) >= int(c["max_per_minute"]):
            return False
        return True

    def pick_template(self, m, kind):
        style = self.b.style_for(m)
        tone = str(self.mco(m).get("tone", "plain")).lower()
        pool = None
        if tone != "plain":
            pool = (self.tpl.get("tones", {}).get(tone, {}).get(style, {}) or {}).get(kind)
        if not pool:
            pool = self.tpl["styles"].get(style, {}).get(kind) or self.tpl["styles"]["mixed"].get(kind) or []
        if not pool:
            return None
        last = self.last_text.get(m.name.lower())
        opts = [p for p in pool if p != last] or pool
        return self.b.rng.choice(opts)

    def render(self, tpl, **kw):
        txt = tpl.format_map(_Safe(kw))
        return re.sub(r"\s+", " ", txt).strip()

    def say(self, m, kind, player_involved=False, delay=None, **kw):
        """Speak one callout as member m if allowed. Returns the text or None."""
        if not self.can_speak(m, kind):
            self.stats["throttled"] += 1
            return None
        tpl = self.pick_template(m, kind)
        if not tpl:
            return None
        kw.setdefault("player", self.b.player)
        text = self.render(tpl, **kw)
        if not text:
            return None
        c = self.ccfg()
        t = self.clock()
        if kind not in SC_KINDS:
            self.last_global = t
            self.last_member[m.name.lower()] = t
            self.recent.append(t)
        self.last_text[m.name.lower()] = tpl
        d = float(c["speak_delay"]) if delay is None else delay
        d += self.b.rng.random() * 0.3
        name = m.name
        self.b.schedule(d, lambda: self.b.raw_emit("party", name, text))
        w = self.b.w("w_callout_player") if player_involved else self.b.w("w_callout")
        self.b.mem.add(name, text, w, bool(player_involved), "callout")
        self.stats["said_" + kind] += 1
        return text

    # ---- chain suggestions
    def tp_known_ready(self, name):
        v = self.tp.get(name.lower())
        return None if v is None else v >= 1000

    def closers(self, resonance, exclude=()):
        """[(score tuple, dict)] of other characters who could extend/close a chain resonating `resonance`."""
        out = []
        names = [self.b.player] + [m.name for m in self.members()]
        for n in names:
            if n.lower() in [e.lower() for e in exclude]:
                continue
            if not self.partner_ok(n):
                continue
            ready = self.tp_known_ready(n)
            if ready is False:
                continue
            for w in self.pool(n):
                r = self.data.form(resonance, w["sc"])
                if r:
                    out.append(((self.data.tier(r), 1 if ready else 0, self.b.rng.random()),
                                {"who": n, "ws": w, "sc": r, "ready": ready, "is_player": n.lower() == self.b.player.lower()}))
        out.sort(key=lambda x: x[0], reverse=True)
        return out

    def window_active(self):
        w = self.window
        return bool(w) and self.clock() <= w["t_end"]

    def fmt_burst(self, sc):
        return "/".join(self.data.burst(sc))

    def speaker_for(self, preferred=None, exclude=(), kind="sc"):
        """Choose who says a callout: the preferred member if allowed, else an eligible one (weighted by talkativeness)."""
        ex = [e.lower() for e in exclude]
        cands = [m for m in self.eligible() if m.name.lower() not in ex]
        if preferred is not None and preferred in cands and self.can_speak(preferred, kind):
            return preferred
        cands = [m for m in cands if self.can_speak(m, kind)]
        if not cands:
            return None
        tot = sum(max(m.talk, 5) for m in cands)
        r = self.b.rng.random() * tot
        acc = 0
        for m in cands:
            acc += max(m.talk, 5)
            if r <= acc:
                return m
        return cands[-1]

    # ---- events: packets
    def on_action(self, ev):
        """ev = {'hex': '...', 'actor': 'Kade', 'aid': 12345, 'wsname': optional}. Only weapon-skill finishes matter."""
        try:
            a = decode_action(ev.get("hex", ""))
        except (ValueError, TypeError) as e:
            self.stats["bad_packet"] += 1
            self.b.log("callouts: could not decode action packet (%s)" % e)
            return False
        if a["cmd_no"] != 3:
            return False
        actor = (ev.get("actor") or "").strip()
        sc_key, tid, dmg = None, 0, 0
        for t in a["targets"]:
            tid = tid or t["id"]
            for r in t["results"]:
                if r["proc_message"]:
                    k = self.data.sc_from_action(r["proc_message"], r["proc_kind"])
                    if k and not sc_key:
                        sc_key, dmg = k, r["proc_value"]
        ws = self.data.by_id.get(a["param"])
        return self.on_ws(actor, ws, sc_key, tid=tid, wsname=ev.get("wsname"), wsid=a["param"], dmg=dmg)

    def on_text_sc(self, name):
        """Fallback: chat-log line 'Skillchain: Fragmentation.' (used only if no packet reported one just now)."""
        t = self.clock()
        if t - self.last_sc_t < 4.0:
            return True
        key = None
        for k, v in self.data.sc.items():
            if norm(v["name"]) == norm(name):
                key = k
        if not key or self.level() <= 0:
            return False
        self.last_sc_t = t
        self.window = {"props": [key], "sc": key, "tier": self.data.tier(key), "count": 1, "t0": t,
                       "t_end": t + float(self.ccfg()["window_close"]) - 1, "actors": [], "player_in": False, "tid": 0}
        self.callout_sc(None, key, self.window)
        return True

    def on_ws(self, actor, ws, sc_key, tid=0, wsname=None, wsid=0, dmg=0):
        if self.level() <= 0:
            return False
        kind = self.actor_kind(actor)
        if kind is None:
            self.stats["ignored_actor"] += 1
            return False
        c = self.ccfg()
        t = self.clock()
        low = actor.lower()
        if ws:
            if ws.get("id") and ws["id"] not in self.observed[low]:
                self.observed[low].add(ws["id"])
                if kind == "player":
                    self.b.state["sc_player_ws"] = sorted(self.observed[low])
            if ws.get("skill"):
                self.observed_weapon[low] = ws["skill"]
                if isinstance(self.b.state, dict):
                    self.b.state.setdefault("sc_observed_weapons", {})[low] = ws["skill"]
        self.tp[low] = 0
        self.tp_announced[low] = False
        if kind == "member" and hasattr(self.b, "forever_greeting"):
            self.b.forever_greeting("ws", actor)
        ws_label = ws["name"] if ws else (wsname or "a weapon skill")
        m_actor = self.b.find_member(actor, False) if kind == "member" else None
        w = self.window
        active = bool(w) and t <= w["t_end"] and (not w.get("tid") or not tid or w["tid"] == tid)

        if self.level() >= 3:
            sp = self.speaker_for(m_actor, kind="ws_use")
            if sp is not None and (m_actor is None or sp is m_actor):
                self.say(sp, "ws_use", who=actor, ws=ws_label)

        if sc_key:
            self.last_sc_t = t
            count = (w["count"] + 1) if active and w else 1
            actors = (list(w["actors"]) if active and w else []) + [actor]
            player_in = (active and w and w.get("player_in")) or kind == "player"
            self.window = {"props": [sc_key], "sc": sc_key, "tier": self.data.tier(sc_key), "count": count, "t0": t,
                           "t_end": t + max(5.0, float(c["window_close"]) - count), "actors": actors,
                           "player_in": bool(player_in), "tid": tid}
            self.callout_sc(actor, sc_key, self.window, m_actor)
            return True

        props = list(ws["sc"]) if ws else []
        if props:
            self.window = {"props": props, "sc": None, "tier": 0, "count": 0, "t0": t,
                           "t_end": t + float(c["window_close"]), "actors": [actor], "player_in": kind == "player",
                           "tid": tid, "opener": ws, "opener_who": actor}
            self.callout_open(actor, kind, ws, m_actor)
        else:
            self.window = None
        return True

    def callout_sc(self, actor, sc_key, w, m_actor=None):
        if not self.allowed_kind("sc"):
            return
        info = self.data.sc.get(sc_key)
        big = w["tier"] >= 3 or w["count"] >= 3
        kind = "sc_big" if big else "sc"
        sp = self.speaker_for(m_actor, kind=kind)
        if sp is None:
            return
        burst = self.fmt_burst(sc_key)
        txt = self.say(sp, kind, player_involved=w.get("player_in", False), sc=info["name"], burst=burst,
                       who=actor or "", n=w["count"])
        if txt and self.level() >= 3 and float(self.ccfg()["burst_followup_seconds"]) > 0:
            casters = [m for m in self.eligible() if m is not sp and self.main_job(m) in CASTER_JOBS]
            if casters:
                m2 = casters[0]
                scv = info["name"]
                self.b.schedule(float(self.ccfg()["burst_followup_seconds"]),
                                lambda: self.late_burst(m2, w, scv, burst))

    def late_burst(self, m, w, scv, burst):
        if self.window is w and self.clock() <= w["t_end"]:
            self.say(m, "burst_window", sc=scv, burst=burst, delay=0.0)

    def callout_open(self, actor, kind, ws, m_actor):
        if not self.allowed_kind("open_plan"):
            if self.level() >= 3 and m_actor:
                self.say(m_actor, "open_bare", who=actor, ws=ws["name"])
            return
        cl = self.closers(ws["sc"], exclude=(actor,))
        if not cl:
            if self.level() >= 3 and m_actor:
                self.say(m_actor, "open_bare", who=actor, ws=ws["name"])
            return
        best = cl[0][1]
        sc_name = self.data.sc_name(best["sc"])
        burst = self.fmt_burst(best["sc"])
        common = dict(who=actor, ws=ws["name"], closer=best["who"], closer_ws=best["ws"]["name"], sc=sc_name, burst=burst)
        pinv = kind == "player" or best["is_player"]
        if m_actor is not None:
            sp = self.speaker_for(m_actor, kind="open_plan")
            if sp is m_actor:
                self.say(sp, "open_for_player" if best["is_player"] else "open_plan", player_involved=pinv, **common)
                return
        # player (or other) opened: the best-placed member tells everyone who can close
        bm = self.b.find_member(best["who"], False) if not best["is_player"] else None
        sp = self.speaker_for(bm, exclude=(actor,), kind="open_for")
        if sp is not None:
            self.say(sp, "open_for_player" if best["is_player"] else "open_for", player_involved=pinv, **common)

    # ---- events: TP
    def on_tp(self, who, tp):
        if self.level() <= 0 or not who:
            return
        low = who.lower()
        prev = self.tp.get(low)
        self.tp[low] = int(tp)
        if tp < 1000:
            self.tp_announced[low] = False
            return
        if (prev is not None and prev >= 1000) or self.tp_announced.get(low):
            return
        m = self.b.find_member(who, False)
        if m is None or low == self.b.player.lower():
            return
        self.tp_announced[low] = True
        d = float(self.ccfg()["tp_ready_delay"])
        self.b.schedule(d, lambda: self.tp_ready_fire(m))

    def tp_ready_fire(self, m):
        low = m.name.lower()
        if not self.tp_announced.get(low) or (self.tp.get(low) or 0) < 1000:
            return       # they already used it (the AI squad usually WS's straight away)
        if not self.allowed_kind("tp_ready"):
            return
        c = self.ccfg()
        pool = self.pool(m.name, allow_guess=False)
        kind, kw = "tp_ready", {}
        if pool:
            best = None
            if self.window_active() and self.window.get("props"):
                for w in pool:
                    r = self.data.form(self.window["props"], w["sc"])
                    if r and (best is None or self.data.tier(r) > self.data.tier(best[1])):
                        best = (w, r)
                if best:
                    kind = "tp_ready_close"
                    kw = dict(ws=best[0]["name"], sc=self.data.sc_name(best[1]), burst=self.fmt_burst(best[1]))
            if kind == "tp_ready" and not self.partner_ok(m.name):
                kind = "tp_ready_ws"      # v4.2.7: backline mate - no skillchain plan, just name their WS
                kw = dict(ws=max(pool, key=lambda x: (9999 if x.get("skill_req") is None else x["skill_req"]))["name"])
            if kind == "tp_ready":
                cand = None
                others = [n for n in [self.b.player] + [x.name for x in self.members()] if n.lower() != low and self.partner_ok(n)]
                for w in pool:
                    for n in others:
                        if self.tp_known_ready(n) is False and n.lower() != self.b.player.lower():
                            continue
                        for pw in self.pool(n, allow_guess=False):
                            r = self.data.form(w["sc"], pw["sc"])
                            if r and (cand is None or self.data.tier(r) > self.data.tier(cand[3])):
                                cand = (w, n, pw, r)
                if cand:
                    kind = "tp_ready_open"
                    kw = dict(ws=cand[0]["name"], partner=cand[1], partner_ws=cand[2]["name"],
                              sc=self.data.sc_name(cand[3]), burst=self.fmt_burst(cand[3]))
                else:
                    kind = "tp_ready_ws"
                    kw = dict(ws=max(pool, key=lambda x: (9999 if x.get("skill_req") is None else x["skill_req"]))["name"])
        if kind != "tp_ready_close" and self.clock() - self.last_member.get("tp:" + low, 0) < float(c["tp_gap_seconds"]):
            return
        txt = self.say(m, kind, **kw)
        if txt:
            self.last_member["tp:" + low] = self.clock()

    # ---- player WS from text (fallback when no packet path): 'X uses Y.'
    # (not implemented on purpose: packets are the source of truth)

    # ---- status/commands
    def status(self):
        c = self.ccfg()
        names = []
        for m in self.members():
            names.append("%s%s" % (m.name, "" if self.co_enabled(m) else "(muted)"))
        sc_ = self.sccfg()
        pw = self.player_weapon_manual or self.player_equipped_weapon or self.observed_weapon.get(str(self.b.player).lower()) or "unknown"
        partners = [n for n in [self.b.player] + [x.name for x in self.members()] if self.partner_ok(n)]
        return "Callouts: %s | members: %s | said %d, throttled %d, ignored packets %d\nSkillchain partners: %s | you: %s, your weapon: %s | leave out caster jobs: %s | excluded mates: %s" % (
            str(c["verbosity"]), ", ".join(names) or "none",
            sum(v for k, v in self.stats.items() if k.startswith("said_")), self.stats["throttled"], self.stats["bad_packet"],
            ", ".join(partners) or "none", "included" if sc_.get("include_player", True) else "left out", pw,
            "yes" if sc_.get("exclude_caster_jobs", True) else "no", ", ".join(sc_.get("exclude_mates") or []) or "none")

    def simulate(self):
        """/sc sc test - plays a made-up chain so you can see the lines. Uses real members' pools when they have them."""
        ms = self.eligible()
        if not ms:
            return "No members can speak callouts (enable a member / check talkativeness)."
        a = self.data.find("Raging Fists") or self.data.ws[0]
        r = self.data.find("Spinning Attack") or self.data.ws[1]
        who = ms[0].name
        self.b.schedule(0.0, lambda: self.on_ws(who, a, None))
        sc_key = self.data.form(a["sc"], r["sc"])
        if sc_key:
            self.b.schedule(1.5, lambda: self.on_ws(ms[-1].name, r, sc_key))
        return "Playing a test chain (%s -> %s = %s)." % (a["name"], r["name"], self.data.sc_name(sc_key) if sc_key else "none")
