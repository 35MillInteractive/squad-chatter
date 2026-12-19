"""SquadChatter v3 - the Linkshell (a fake, offline LS full of personalities).

Standard library only. Hard rules baked in here:
  * the LS NEVER talks while the player/party is in battle (and for a short cooldown afterwards);
  * the LS is always quieter than the party chatter (rate limits + a ratio cap against party lines);
  * LS lines are low-weight memory unless the player engaged with them.
The Bridge hands in a `helpers` namespace (Member, parse_level, mood_label, ascii_chat, ...), which keeps this module
free of circular imports and easy to test with fakes.
"""
import collections
import datetime
import glob
import json
import os
import random
import re
import shutil
import time

DEFAULTS = {
    "enabled": True,
    "name": "Moogle Brigade",
    "chat_mode": 14,
    "format": "<{speaker}> {text}",
    "preset": "normal",
    "default_style": "mmo",
    "use_ai": True,
    "min_gap_seconds": 300,
    "max_per_hour": 6,
    "max_ratio_to_party": 0.5,
    "event_min_gap_seconds": 90,
    "combat_cooldown_seconds": 30,
    "combat_hold_seconds": 12,
    "reply_chance": 0.9,
    "reply_delay_seconds": [3, 8],
    "event_chance": 0.35,
    "event_delay_seconds": [8, 25],
    "event_expire_seconds": 240,
    "max_replies_per_hour": 40,
    "context_lines": 8,
    "notes_max": 10,
    "hook_real_ls": False,
    "presets": {"quiet": {"gap": 2.5, "hour": 0.4}, "normal": {"gap": 1.0, "hour": 1.0}, "chatty": {"gap": 0.5, "hour": 1.75}},
}

STYLES = ("fantasy", "mmo", "mixed")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z'\-]{1,19}$")
SIMPLE_CMDS = ("on", "off", "quiet", "normal", "chatty", "list", "status", "help", "archetypes", "reload")
GREET_RE = re.compile(r"\b(hi|hello|hey|yo|sup|morning|evening|greetings|howdy)\b", re.I)
HELP_RE = re.compile(r"\b(help|need|anyone|stuck|how do|how to|where|looking for|lf[gm]?|party)\b", re.I)
THANKS_RE = re.compile(r"\b(thanks|thank you|thx|ty|cheers)\b", re.I)
TOPIC_SEEDS = ["camping an NM", "forming a merit party", "Dynamis, Sky or Sea plans", "crafting skill-ups", "auction house prices",
               "a Limbus run", "asking for help with a mission or quest", "a gear drop", "a good leveling spot", "Besieged or Assault",
               "a funny thing that happened today", "what the Moogles are up to", "rare/ex items and what they sell for"]


def jread(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jwrite(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=True)
        f.write("\n")
    os.replace(tmp, path)


class Linkshell:
    def __init__(self, bridge, h):
        self.b = bridge
        self.h = h
        self.clock = time.time
        self.members = []
        self.archetypes = {}
        self.recent = collections.deque(maxlen=24)      # (who, text) of the LS conversation
        self.pending = []                                # queued replies/events: dicts
        self.ls_times = collections.deque(maxlen=200)    # ambient+event LS lines
        self.reply_times = collections.deque(maxlen=200)
        self.mute_until = 0.0
        self.combat_until = 0.0
        self.last_combat_end = 0.0
        self.last_idle_check = 0.0
        self.last_event_line = 0.0
        self.last_canned = collections.defaultdict(lambda: collections.deque(maxlen=6))
        self.next_idle = self.clock() + self.cfg()["min_gap_seconds"] * self.preset_gap()
        self.stats = collections.Counter()
        self.load()

    # ------------------------------------------------------------ config + paths
    def cfg(self):
        c = json.loads(json.dumps(DEFAULTS))
        user = self.b.cfg.get("linkshell") or {}
        for k, v in user.items():
            if k == "presets" and isinstance(v, dict):
                c["presets"].update(v)
            else:
                c[k] = v
        return c

    def path(self, *parts):
        return self.b.path("linkshell", *parts)

    def preset(self):
        c = self.cfg()
        return c["presets"].get(str(c["preset"]).lower()) or c["presets"]["normal"]

    def preset_gap(self):
        return float(self.preset()["gap"])

    # ------------------------------------------------------------ loading
    def load(self):
        self.archetypes = {}
        for fp in sorted(glob.glob(self.path("archetypes", "*.json"))):
            d = jread(fp)
            if isinstance(d, dict) and d.get("id"):
                self.archetypes[str(d["id"]).lower()] = d
        self.members = []
        for fp in sorted(glob.glob(self.path("members", "*.json"))):
            if os.path.basename(fp).startswith("_"):
                continue
            d = jread(fp)
            if isinstance(d, dict) and d.get("name"):
                self.members.append(self.h.Member(fp, d))
        for m in self.members:
            m.is_ls = True

    def active(self):
        return [m for m in self.members if m.enabled]

    def find(self, name, include_disabled=True):
        n = str(name).lower().strip()
        for m in self.members:
            if (include_disabled or m.enabled) and n in m.aliases:
                return m
        return None

    def style_for(self, m):
        st = str(m.data.get("style", "")).lower()
        return st if st in STYLES else (self.cfg()["default_style"] if self.cfg()["default_style"] in STYLES else "mmo")

    def flush(self):
        for m in self.members:
            if m.dirty:
                try:
                    m.save()
                except Exception as e:
                    self.b.log("!! could not save LS sheet %s: %s" % (m.path, e))

    # ------------------------------------------------------------ combat (hard rule)
    def note_combat(self, state, hold=None):
        t = self.clock()
        if state == "engaged":
            self.combat_until = max(self.combat_until, t + float(hold if hold is not None else self.cfg()["combat_hold_seconds"]))
        else:
            if self.combat_until > 0:
                self.combat_until = 0.0
                self.last_combat_end = t

    def in_combat(self):
        t = self.clock()
        if t < self.combat_until:
            return True
        ref = max(self.combat_until, self.last_combat_end)
        return t - ref < float(self.cfg()["combat_cooldown_seconds"]) and ref > 0

    # ------------------------------------------------------------ rate limiting
    def quiet_now(self):
        t = self.clock()
        if not self.cfg()["enabled"] or not self.b.enabled or t < self.mute_until:
            return True
        if self.b.scene_end > time.time():
            return True
        return self.in_combat()

    def hour_count(self, dq):
        t = self.clock()
        return len([x for x in dq if t - x < 3600])

    def ambient_allowed(self, event=False):
        """Not in battle (hard), under max_per_hour, quieter than the party, and spaced out."""
        if self.quiet_now():
            return False
        c = self.cfg()
        t = self.clock()
        per_hour = max(1, int(round(float(c["max_per_hour"]) * float(self.preset()["hour"]))))
        n = self.hour_count(self.ls_times)
        if n >= per_hour:
            return False
        party = len([x for x in getattr(self.b, "party_times", []) if t - x < 3600])
        if n + 1 > float(c["max_ratio_to_party"]) * party + 1:
            return False
        last = self.ls_times[-1] if self.ls_times else 0
        gap = float(c["event_min_gap_seconds"] if event else c["min_gap_seconds"]) * self.preset_gap()
        return t - last >= gap

    # ------------------------------------------------------------ emitting
    def emit(self, speaker, text, memory_weight=None, player_flag=False, kind="ls", note=False):
        c = self.cfg()
        text = self.h.ascii_chat(text)[:120]
        if not text:
            return False
        line = c["format"].format(speaker=speaker, text=text, ls=c["name"])
        self.b.raw_emit("ls%d" % int(c["chat_mode"]), speaker, line)
        self.recent.append((speaker, text))
        w = memory_weight if memory_weight is not None else self.b.w("w_ls")
        self.b.mem.add("[LS] " + speaker, text, w, player_flag, kind)
        self.stats["lines"] += 1
        return True

    # ------------------------------------------------------------ line generation
    def canned(self, m, key):
        lines = (m.data.get("lines") or {})
        arch = self.archetypes.get(str(m.data.get("archetype", "")).lower(), {})
        pool = None
        st = self.style_for(m)
        for src in (lines, arch.get("lines") or {}):
            cand_styles = [st] if st != "mixed" else [self.b.rng.choice(["mmo", "fantasy"]), "mmo", "fantasy"]
            for s in cand_styles + ["mmo", "fantasy"]:
                p = (src.get(s) or {}).get(key)
                if p:
                    pool = p
                    break
            if pool:
                break
        if not pool:
            return None
        last = self.last_canned[m.name.lower() + key]
        opts = [p for p in pool if p not in last] or pool
        t = self.b.rng.choice(opts)
        last.append(t)
        return t.replace("{player}", self.b.player)

    def topic_hint(self, m):
        topics = [(i["topic"], i["weight"]) for i in m.interests] + [(s, 0.35) for s in TOPIC_SEEDS]
        tot = sum(max(w, 0.05) for _, w in topics)
        r = self.b.rng.random() * tot
        acc = 0
        for t, w in topics:
            acc += max(w, 0.05)
            if r <= acc:
                return t
        return topics[-1][0]

    def ls_messages(self, m, situation):
        c = self.cfg()
        d = m.data
        st = self.style_for(m)
        mood = self.h.mood_label(m.talk)
        player = self.b.player
        system = (
            "You are %s, a member of the linkshell '%s' in Vana'diel (Final Fantasy XI, 75-level era: base game, Rise of the Zilart, "
            "Chains of Promathia, Treasures of Aht Urhgan only - no Wings of the Goddess, Abyssea, Trusts or later content). You are chatting in linkshell chat "
            "with %s, a friend whose character is %s. You are NOT in %s's party and you are somewhere else in the world; you do not know where they are or what "
            "they see. You are a real person in that world. Never mention AI, models, prompts, servers, mods or real-world things. Reply ONLY as %s: ONE short chat "
            "line (under %d characters), plain text, no quotes, no asterisks, no emoji, no name prefix. Do not speak for anyone else and do not invent named "
            "people, bosses or plot events beyond common game things (camping an NM, a merit party, Dynamis, Sky, Sea, Limbus, crafting, auction house prices, "
            "asking for help). If you truly have nothing to add, reply with exactly: ..."
        ) % (m.name, c["name"], player, self.b.player_info or "an adventurer", player, m.name, int(self.b.cfg["max_reply_chars"]))
        sheet = [
            "CHARACTER: %s, %s %s Lv%s. Archetype: %s." % (m.name, d.get("race", ""), d.get("job", ""), d.get("level", "?"), d.get("archetype", "")),
            "Personality: %s" % d.get("personality", ""),
            "Speech style: %s" % d.get("speech_style", ""),
            "Likes: %s. Dislikes: %s." % (", ".join(d.get("likes", [])), ", ".join(d.get("dislikes", []))),
            m.describe_interests(),
            "Mood: %s." % mood,
            "Use your own fresh words for every reply. Never recite catchphrases or stock lines.",
            self.h.STYLE_GUIDE[st],
        ]
        notes = d.get("notes") or []
        if notes:
            sheet.append("THINGS YOU REMEMBER ABOUT %s (from past chats): %s" % (player, " | ".join(notes[-5:])))
        n = int(c["context_lines"])
        ctx = ["%s: %s" % (w, t) for w, t in list(self.recent)[-n:]]
        user = "LINKSHELL CHAT SO FAR:\n%s\n\nNOW: %s\nReply as %s:" % ("\n".join(ctx) if ctx else "(quiet)", situation, m.name)
        return [{"role": "system", "content": system + "\n\n" + "\n".join(x for x in sheet if x.strip())},
                {"role": "user", "content": user}]

    def generate(self, m, situation, canned_key, max_lines=1):
        """AI when allowed and reachable, else a canned line from the archetype. Returns a list of lines."""
        c = self.cfg()
        if self.b.mode() != "script" and c["use_ai"]:
            try:
                raw = self.b.llm.chat(self.ls_messages(m, situation))
            except Exception as e:
                self.b.log("LS AI failed: %s" % e)
                raw = None
            lines = self.b.clean_reply(m, raw) if raw else []
            if lines and self.b._is_parroted_reply(m, lines) == "example":
                self.b.log("(LS: rejected example copy from %s) %s" % (m.name, " / ".join(lines)))
                try:
                    raw2 = self.b.llm.chat(self.ls_messages(m, situation + " Answer in your own fresh words; do not recite stock lines."))
                except Exception:
                    raw2 = None
                lines2 = self.b.clean_reply(m, raw2) if raw2 else []
                lines = lines2 if (lines2 and self.b._is_parroted_reply(m, lines2) != "example") else []
            if lines:
                return lines[:max_lines]
        t = self.canned(m, canned_key)
        return [t] if t else []

    # ------------------------------------------------------------ choosing speakers
    def pick(self, text="", exclude=(), need_talk=True):
        cands = [m for m in self.active() if m not in exclude and (m.talk > 0 or not need_talk)]
        if not cands:
            return None
        pool = [(m, max(0.05, m.talk / 50.0) * m.interest_factor(text, self.b.cfg)) for m in cands]
        return self.b.weighted_pick(pool)

    def addressed(self, text):
        low = text.lower()
        out = []
        for m in self.active():
            if any(re.search(r"\b" + re.escape(a) + r"\b", low) for a in m.aliases if a):
                out.append(m)
        return out

    # ------------------------------------------------------------ player speaks in the LS
    def player_says(self, text):
        text = self.h.ascii_chat(text)
        if not text:
            return
        c = self.cfg()
        if not c["enabled"]:
            self.b.say_sys("The linkshell is switched off. /sc ls on")
            return
        self.b.touch_player()
        wp = self.b.w("w_ls_player")
        self.emit(self.b.player, text, wp, True, "ls_player")
        addressed = self.addressed(text)
        self.nudge(text, wp, addressed)
        if self.clock() < self.mute_until or not self.active():
            return
        resp = list(addressed[:2])
        if not resp and self.b.rng.random() < float(c["reply_chance"]):
            m = self.pick(text)
            if m:
                resp = [m]
        for i, m in enumerate(resp):
            d = self.b.rng.uniform(*c["reply_delay_seconds"]) * float(self.b.cfg["delay_scale"]) + i * 3 * float(self.b.cfg["delay_scale"])
            self.pending.append({"type": "reply", "m": m, "text": text, "due": self.clock() + d, "exp": self.clock() + 900})
        # one more voice sometimes (LS banter), never more than 2 total
        if len(resp) == 1 and len(self.active()) > 1 and self.b.rng.random() < 0.25:
            m2 = self.pick(text, exclude=resp)
            if m2:
                self.pending.append({"type": "reply", "m": m2, "text": text, "due": self.clock() + 6 * float(self.b.cfg["delay_scale"]) + 3,
                                     "exp": self.clock() + 900, "chime": True})

    def reply_key(self, text):
        if THANKS_RE.search(text):
            return "thanks"
        if GREET_RE.search(text) and len(text) < 40:
            return "greet"
        if HELP_RE.search(text):
            return "help"
        return "reply"

    # ------------------------------------------------------------ events
    def on_level(self, who, lvl):
        if not self.cfg()["enabled"] or who.lower() != self.b.player.lower():
            return
        self.queue_event("level", "%s just reached level %d." % (who, lvl), "level")

    def on_defeat(self, actor, mob, nm=False):
        if not nm or actor.lower() != self.b.player.lower() and actor.lower() not in [m.name.lower() for m in self.b.active_members()]:
            return
        self.queue_event("nm", "%s just defeated the notorious monster %s." % (actor, mob), "nm")

    def queue_event(self, kind, desc, key):
        c = self.cfg()
        if self.b.rng.random() >= float(c["event_chance"]) or not self.active():
            return
        m = self.pick(desc)
        if not m:
            return
        s = float(self.b.cfg["delay_scale"])
        self.pending.append({"type": "event", "kind": kind, "m": m, "text": desc, "key": key,
                             "due": self.clock() + self.b.rng.uniform(*c["event_delay_seconds"]) * s,
                             "exp": self.clock() + float(c["event_expire_seconds"])})

    # ------------------------------------------------------------ the tick (worker thread)
    def tick(self):
        if getattr(self.b, "cs_active", False):
            return          # v4.2.4: linkshell stays quiet during a cutscene
        t = self.clock()
        c = self.cfg()
        if not c["enabled"] or not self.b.enabled:
            return
        self.pending = [p for p in self.pending if p["exp"] > t]
        # 1) queued replies/events: hold everything while fighting
        if self.pending and not self.quiet_now_for_replies():
            for p in sorted(self.pending, key=lambda x: x["due"]):
                if p["due"] > t:
                    continue
                if p["type"] == "event" and p.get("kind") != "join" and not self.ambient_allowed(event=True):
                    continue
                if p["type"] == "reply" and self.hour_count(self.reply_times) >= int(c["max_replies_per_hour"]):
                    self.pending.remove(p)
                    continue
                self.pending.remove(p)
                self.fire(p)
                return          # one thing per tick
        # 2) ambient chatter
        if t >= self.next_idle and t - self.last_idle_check > 5:
            self.last_idle_check = t
            self.idle_chatter()

    def quiet_now_for_replies(self):
        """Replies are exempt from the rate limit but NOT from the battle rule, mute, scenes or the off switch."""
        return self.quiet_now()

    def fire(self, p):
        m = p["m"]
        if m not in self.members or not m.enabled:
            return
        if p["type"] == "reply":
            key = self.reply_key(p["text"])
            sit = '%s said in the linkshell: "%s". Answer %s briefly and naturally.' % (self.b.player, p["text"], self.b.player)
            if p.get("chime"):
                sit = '%s said in the linkshell: "%s". Add a very short reaction (someone else is already answering).' % (self.b.player, p["text"])
                key = "reply"
            lines = self.generate(m, sit, key, max_lines=2)
            if self.quiet_now():          # the fight started while the model was thinking: swallow it, keep the reply for later
                p["due"] = self.clock() + 5
                self.pending.append(p)
                return
            for l in lines:
                self.emit(m.name, l, self.b.w("w_ls_reply"), True, "ls_reply")
                self.reply_times.append(self.clock())
            if lines:
                self.add_note(m, "%s said: %s" % (self.b.player, p["text"][:80]))
                self.stats["replies"] += 1
        else:
            key = p["key"]
            sit = ("%s Say a short hello to everyone, in character." if p.get("kind") == "join"
                   else "%s Say a short congratulation or reaction, in character.") % p["text"]
            lines = self.generate(m, sit, key)
            if self.quiet_now():
                return
            for l in lines:
                self.emit(m.name, l, self.b.w("w_ls_event"), False, "ls_event")
            if lines and p.get("kind") != "join":
                self.ls_times.append(self.clock())
                self.stats["events"] += 1

    def idle_chatter(self):
        c = self.cfg()
        t = self.clock()
        gap = float(c["min_gap_seconds"]) * self.preset_gap()
        # the player has wandered off for a long while: stay quiet (like the squad does)
        if t - self.b.last_player_t > 900 or self.b.mode() == "script" and not any(m.data.get("lines") for m in self.members):
            self.next_idle = t + gap * 0.5
            return
        if not self.ambient_allowed():
            self.next_idle = t + 30
            return
        m = self.pick("")
        if not m:
            self.next_idle = t + gap
            return
        topic = self.topic_hint(m)
        lines = self.generate(m, "A quiet moment in the linkshell. Make brief small talk, maybe about: %s. Do not address anyone specifically unless natural." % topic, "idle")
        if self.quiet_now():
            self.next_idle = t + 20
            return
        if lines and self.emit(m.name, lines[0], self.b.w("w_ls"), False, "ls_idle"):
            self.ls_times.append(self.clock())
            self.stats["idle"] += 1
        self.next_idle = self.clock() + gap * self.b.rng.uniform(1.0, 1.8)

    # ------------------------------------------------------------ notes + nudges
    def add_note(self, m, text):
        notes = list(m.data.get("notes") or [])
        notes.append(self.h.ascii_chat(text)[:100])
        m.data["notes"] = notes[-int(self.cfg()["notes_max"]):]
        m.dirty = True

    def nudge(self, text, weight, addressed=()):
        icfg = self.b.cfg["interest"]
        if weight < icfg["nudge_min_weight"]:
            return
        for m in self.active():
            for it in m.matches(text):
                hi = min(1.0, it["base"] + icfg["max_drift"])
                new = min(hi, it["weight"] + icfg["nudge_step"])
                if new > it["weight"] + 1e-9:
                    self.b.log_nudge("[LS] %s interest '%s' %.2f -> %.2f (player-involved: \"%s\")" % (m.name, it["topic"], it["weight"], new, text[:60]))
                    it["weight"] = new
                    m.dirty = True
            if m in addressed and m.talk < 100:
                new = min(m.talk_base + icfg["talk_max_drift"], m.talk + icfg["talk_nudge"])
                if new > m.talk:
                    self.b.log_nudge("[LS] %s talkativeness %d -> %d (player addressed them)" % (m.name, m.talk, new))
                    m.talk = int(new)
                    m.dirty = True

    # ------------------------------------------------------------ recruiting / management
    def find_archetype(self, word):
        w = str(word).lower().strip()
        if w in self.archetypes:
            return self.archetypes[w]
        for a in self.archetypes.values():
            if w and (w in str(a.get("title", "")).lower().split() or w == str(a.get("title", "")).lower()):
                return a
        return None

    def least_used_archetype(self):
        used = collections.Counter(str(m.data.get("archetype", "")).lower() for m in self.members)
        order = ["veteran", "joker", "minmaxer", "storyteller", "newbie", "leader"]
        ids = [i for i in order if i in self.archetypes] + [i for i in sorted(self.archetypes) if i not in order]
        if not ids:
            return None
        return self.archetypes[min(ids, key=lambda i: (used[i], ids.index(i)))]

    def apply_archetype(self, d, a, keep_talk=False):
        d["archetype"] = a["id"]
        for k in ("personality", "speech_style", "likes", "dislikes", "voice_examples"):
            d[k] = a.get(k, d.get(k))
        d["interests"] = json.loads(json.dumps(a.get("interests", [])))
        d["lines"] = json.loads(json.dumps(a.get("lines", {})))
        if not keep_talk:
            d["talkativeness"] = int(a.get("talkativeness", 50))
            d.pop("talkativeness_base", None)
        return d

    def recruit(self, name, arch_word=None, style=None, source="name"):
        """Returns (Member or None, message)."""
        name = (name or "").strip()
        if not NAME_RE.match(name):
            return None, "'%s' doesn't look like a character name (letters only, 2-20)." % name
        name = name[:1].upper() + name[1:]
        low = name.lower()
        if low == self.b.player.lower():
            return None, "That's you, kupo! You're already the LS leader."
        if self.find(name):
            return None, "%s is already in %s." % (name, self.cfg()["name"])
        if self.b.find_member(name, True):
            return None, "%s is in your Squad (party), not the LS." % name
        a = self.find_archetype(arch_word) if arch_word else self.least_used_archetype()
        if arch_word and not a:
            return None, "Unknown archetype '%s'. Try: %s" % (arch_word, ", ".join(sorted(self.archetypes)))
        if not a:
            return None, "No archetypes found in linkshell\\archetypes."
        if style and style not in STYLES:
            return None, "Style must be fantasy, mmo or mixed."
        # a kicked mate coming back: restore the archived sheet (memories, notes and all)
        arch_files = sorted(glob.glob(self.path("archive", low + "-*.json")))
        d = None
        restored = False
        if arch_files and not arch_word:
            d = jread(arch_files[-1])
            if isinstance(d, dict):
                d["enabled"] = True
                restored = True
        if not restored:
            rng = self.b.rng
            d = collections.OrderedDict()
            d["_help"] = "A linkshell mate (v3). Edit freely; /sc ls reload re-reads it. talkativeness 0-100. 'notes' are what they remember about you (the tale keeper adds a few)."
            d["enabled"] = True
            d["name"] = name
            d["aliases"] = []
            d["race"] = rng.choice(a.get("races") or ["Hume"])
            d["job"] = rng.choice(a.get("jobs") or ["WAR/NIN"])
            lo, hi = (a.get("levels") or [50, 75])[:2]
            d["level"] = rng.randint(int(lo), int(hi))
            d["role"] = "linkshell mate"
            d["joined"] = datetime.date.today().isoformat()
            d["source"] = source
            self.apply_archetype(d, a)
            d["mood"] = self.h.mood_label(int(d["talkativeness"]))
            d["notes"] = []
        if style:
            d["style"] = style
        elif not d.get("style"):
            d["style"] = a.get("default_style") or self.cfg()["default_style"]
        fp = self.path("members", low + ".json")
        jwrite(fp, d)
        m = self.h.Member(fp, d)
        m.is_ls = True
        self.members.append(m)
        s = float(self.b.cfg["delay_scale"])
        if m.talk > 0:
            self.pending.append({"type": "event", "kind": "join", "m": m, "text": "You just joined the linkshell.", "key": "hello",
                                 "due": self.clock() + 4 * s, "exp": self.clock() + 600})
        return m, "%s %s %s (%s, %s style, %s %d)." % (name, "is back in" if restored else "joined", self.cfg()["name"],
                                                       d.get("archetype", "?"), self.style_for(m), self.h.mood_label(m.talk), m.talk)

    def kick(self, name):
        m = self.find(name)
        if not m:
            return "No LS member called '%s'." % name
        self.flush()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        os.makedirs(self.path("archive"), exist_ok=True)
        dst = self.path("archive", "%s-%s.json" % (m.name.lower(), stamp))
        d = m.to_data()
        d["enabled"] = False
        d["archived"] = stamp
        jwrite(dst, d)
        try:
            os.remove(m.path)
        except OSError:
            pass
        self.members.remove(m)
        self.pending = [p for p in self.pending if p.get("m") is not m]
        return "%s left %s. Their sheet was archived (linkshell\\archive\\%s). Recruit them again to bring it back." % (
            m.name, self.cfg()["name"], os.path.basename(dst))

    def save_cfg(self, key, value):
        raw = jread(self.b.path("config.json"), {}) or {}
        ls = raw.get("linkshell") if isinstance(raw.get("linkshell"), dict) else {}
        ls[key] = value
        raw["linkshell"] = ls
        jwrite(self.b.path("config.json"), raw)
        self.b.cfg.setdefault("linkshell", {})[key] = value

    def is_command(self, rest):
        words = rest.split()
        if not words:
            return True
        w = words[0].lower()
        n = len(words)
        if w in SIMPLE_CMDS:
            return n == 1
        if w == "mute":
            return n == 2 and re.match(r"^\d+(\.\d+)?$", words[1]) is not None
        if w in ("recruit", "set", "talk", "kick", "name", "say", "enable", "disable", "mood"):
            return True
        return False

    def command(self, rest, ev=None):
        S = self.b.say_sys
        words = rest.split()
        if not words:
            return self.command("status", ev)
        if not self.is_command(rest):
            return self.player_says(rest)
        w = words[0].lower()
        args = words[1:]
        c = self.cfg()
        if w == "say":
            if not args:
                S("Usage: /sc ls say <text>")
            else:
                self.player_says(rest.split(None, 1)[1])
        elif w in ("on", "off"):
            self.save_cfg("enabled", w == "on")
            S("%s is %s." % (c["name"], "open for chatter" if w == "on" else "switched off (silent)"))
        elif w == "mute":
            mins = float(args[0])
            self.mute_until = self.clock() + mins * 60 if mins > 0 else 0
            S("%s muted for %g minutes." % (c["name"], mins) if mins > 0 else "%s unmuted." % c["name"])
        elif w in ("quiet", "normal", "chatty"):
            self.save_cfg("preset", w)
            S("%s chatter: %s (%s)." % (c["name"], w, {"quiet": "rare", "normal": "occasional", "chatty": "more often, still quieter than the party"}[w]))
            self.next_idle = self.clock() + float(c["min_gap_seconds"]) * float(c["presets"][w]["gap"])
        elif w == "name":
            if not args:
                S("The linkshell is called '%s'. Usage: /sc ls name <new name>" % c["name"])
            else:
                new = self.h.ascii_chat(" ".join(args))[:24]
                self.save_cfg("name", new)
                S("Linkshell renamed to '%s'." % new)
        elif w == "list":
            if not self.members:
                S("%s has no members yet. /sc ls recruit <name> [archetype] [style]  (or target someone and /sc ls recruit)" % c["name"])
            for m in self.members:
                S("%s%s - %s, %s %s Lv%s, %s, %s %d" % (m.name, "" if m.enabled else " (off)", m.data.get("archetype", "?"), m.data.get("race", ""),
                                                       m.data.get("job", ""), m.data.get("level", "?"), self.style_for(m), self.h.mood_label(m.talk), m.talk))
        elif w == "archetypes":
            for a in self.archetypes.values():
                S("%s - %s: %s" % (a["id"], a.get("title", ""), a.get("description", "")[:70]))
        elif w == "status":
            S("%s: %s, %s chatter, %d member(s)%s%s. Lines so far: %d." % (
                c["name"], "on" if c["enabled"] else "OFF", c["preset"], len(self.active()),
                ", MUTED" if self.clock() < self.mute_until else "", ", in battle (silent)" if self.in_combat() else "", self.stats["lines"]))
        elif w == "recruit":
            self.cmd_recruit(args, ev)
        elif w == "set":
            self.cmd_set(args)
        elif w in ("talk", "mood"):
            if len(args) != 2:
                S("Usage: /sc ls talk <name> <0-100|silent|quiet|normal|chatty>")
            else:
                m, lvl = self.find(args[0]), self.h.parse_level(args[1])
                if not m or lvl is None:
                    S("Couldn't find LS member '%s' or level '%s'." % (args[0], args[1]))
                else:
                    m.talk = lvl
                    m.talk_base = lvl
                    m.data.pop("talkativeness_base", None)
                    m.save()
                    S("%s is now %s (%d)." % (m.name, self.h.mood_label(lvl), lvl))
        elif w == "kick":
            S(self.kick(" ".join(args)) if args else "Usage: /sc ls kick <name>")
        elif w in ("enable", "disable"):
            m = self.find(" ".join(args)) if args else None
            if not m:
                S("Usage: /sc ls enable|disable <name>")
            else:
                m.enabled = w == "enable"
                m.save()
                S("%s is now %s." % (m.name, "enabled" if m.enabled else "disabled"))
        elif w == "reload":
            self.flush()
            self.load()
            S("Reloaded %d LS member(s) and %d archetypes." % (len(self.members), len(self.archetypes)))
        else:
            S("Linkshell commands: /sc ls <text> | on|off | mute <min> | quiet|normal|chatty | list | archetypes | name <new> | "
              "recruit [name] [archetype] [style] | set <name> archetype|style <x> | talk <name> <0-100> | kick <name>")

    def cmd_recruit(self, args, ev):
        S = self.b.say_sys
        arch_word, style = None, None
        rest = list(args)
        name = None
        # name is the first word unless it is an archetype id or a style
        if rest and not (self.find_archetype(rest[0]) or rest[0].lower() in STYLES):
            name = rest.pop(0)
            source = "name"
        else:
            name = (ev or {}).get("target") if ev else None
            source = "target"
            if not name:
                S("Give a name, or target someone first: /sc ls recruit <name> [archetype] [style]")
                return
        for w in rest:
            if w.lower() in STYLES:
                style = w.lower()
            elif arch_word is None:
                arch_word = w
            else:
                S("I didn't understand '%s'." % w)
                return
        m, msg = self.recruit(name, arch_word, style, source)
        S(msg)

    def cmd_set(self, args):
        S = self.b.say_sys
        if len(args) < 3:
            S("Usage: /sc ls set <name> archetype <type>   |   /sc ls set <name> style <fantasy|mmo|mixed>")
            return
        m = self.find(args[0])
        if not m:
            S("No LS member called '%s'." % args[0])
            return
        what, val = args[1].lower(), args[2]
        if what == "archetype":
            a = self.find_archetype(val)
            if not a:
                S("Unknown archetype '%s'. Try: %s" % (val, ", ".join(sorted(self.archetypes))))
                return
            self.apply_archetype(m.data, a, keep_talk=True)
            # rebuild from the new data FIRST (Member.save() writes its own interest list, which would undo the re-template)
            new = self.h.Member(m.path, m.data)
            new.is_ls = True
            new.save()
            self.members[self.members.index(m)] = new
            self.pending = [dict(p, m=new) if p.get("m") is m else p for p in self.pending]
            S("%s is now %s (%s)." % (m.name, a["id"], a.get("title", "")))
        elif what == "style":
            if val.lower() not in STYLES:
                S("Style must be fantasy, mmo or mixed.")
                return
            m.data["style"] = val.lower()
            m.save()
            S("%s now talks in %s style." % (m.name, val.lower()))
        else:
            S("You can set: archetype, style.")
