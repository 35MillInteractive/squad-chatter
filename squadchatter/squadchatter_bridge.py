#!/usr/bin/env python3
"""
SquadChatter bridge  -  the "tale keeper" brain.   (Python 3.8+, standard library only)

Reads   bridge/outbox.jsonl   (written by the Ashita addon: your chat + game events)
Writes  bridge/inbox.txt      (lines the addon prints as party chat)

Modes (config.json "mode" or /sc mode):
  ai      the local Ollama model writes squad dialogue
  script  only hand-written scenes in story/scripts/*.txt
  mixed   scenes play when triggered, AI fills the gaps

Run:  start_bridge.bat   (or: python squadchatter_bridge.py)
"""
import argparse
import collections
import datetime
import heapq
import json
import os
import queue
import random
import re
import shlex
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request

VERSION = "4.3.6"

# --------------------------------------------------------------------------- paths
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
HOME = os.path.dirname(os.path.abspath(__file__))
import narration
import awareness
try:
    import forever_sync as fsync_mod
except Exception:
    fsync_mod = None
try:
    import packs as packs_mod
except Exception:
    packs_mod = None
try:
    import talekeeper as tk_mod
except Exception:
    tk_mod = None
try:
    import camp as camp_mod
except Exception:
    camp_mod = None
try:
    import tallies as tallies_mod
except Exception:  # pragma: no cover
    tallies_mod = None
try:
    import ls_engine
except Exception:        # the rest of the bridge must still run if the linkshell module is missing
    ls_engine = None


def P(*parts):
    return os.path.join(HOME, *parts)


# --------------------------------------------------------------------------- constants
PRESETS = {"silent": 0, "mute": 0, "quiet": 25, "normal": 50, "chatty": 80, "talkative": 80}

DEFAULT_CONFIG = {
    "narration": narration.DEFAULTS.copy(),
    "mode": "mixed",
    "style": "fantasy",
    "native_squad_ignore": [],
    "forever_sync": dict(fsync_mod.DEFAULTS, _help="Read XI Forever's own Squad data (read-only) and refresh squad sheets from it. path: file/folder (empty = auto-detect). mapping: logical field -> key(s) in that data. native_ai_chat: auto|on|off.") if fsync_mod else {},
    "packs": {"_help": "Optional content packs in packs\\<name>. auto = detect the mod (read-only), on = always load, off = never. install_root = your XI Forever folder (empty = find it automatically).",
              "altonis": "auto", "install_root": ""},
    "guests": {"enabled": True, "range_yalms": 15, "timeout_seconds": 300, "max_active": 3, "generic_enabled": True,
               "greet_on_join": True, "chime_chance": 30, "w_guest": 0.2, "w_guest_with_player": 0.35},
    "camp": dict(camp_mod.DEFAULTS) if camp_mod else {},
    "nearby_mobs_radius": 35,
    "nearby_mobs_enabled": True,
    "nearby_mobs_stale_seconds": 20,
    "nearby_reactions_enabled": True,
    "nearby_reaction_cooldown_seconds": 75,
    "_nearby_mobs": "Read-only observations within 10-40 yalms (default 35). Disable nearby_reactions_enabled to keep reports and questions only.",
    "tallies": {"enabled": True, "announce": True, "report_delay_seconds": 2.0,
                "_help": "v4.2.8 notebook. Try 'Rino, count three more Copper Quadav' or 'Everyone, keep track of how many Quadav we kill'. Set report_delay_seconds from 0 to 5 to group rapid kills. Turn announce off to mute automatic reports. Direct questions still work."},
    "skillchains": {"include_player": True, "exclude_mates": [], "exclude_caster_jobs": True,
                    "_help": "v4.2.7: who can be named as a skillchain partner. include_player: suggest chains between you (your equipped main-hand weapon) and a melee mate. exclude_mates: mate names left out of suggestions. exclude_caster_jobs: leave out WHM/BLM/SMN/BRD/SCH/GEO and healer/caster/mage roles. Change in game: /sc sc player on|off, /sc sc exclude <mate> on|off."},
    "callouts": {"verbosity": "normal", "min_gap_seconds": 3.0, "member_gap_seconds": 12.0, "tp_gap_seconds": 30.0,
                 "max_per_minute": 8, "window_open": 3.0, "window_close": 10.0, "speak_delay": 0.5,
                 "tp_ready_delay": 1.5, "burst_followup_seconds": 2.5, "player_ws": []},
    "linkshell": dict(ls_engine.DEFAULTS) if ls_engine else {"enabled": False},
    "player_name": "",
    "player_desc": "", "player_pronouns": "",
    "_player_pronouns": "v4.2.6: pronouns for the player's character: \"\" = auto from the character's race, or \"he/him\", \"she/her\", \"they/them\". Change in game with /sc pronouns he|she|they|auto.",
    "ollama": {"url": "http://localhost:11434", "model": "llama3.2:3b", "keep_alive": "30m", "think": False,
               "num_predict": 120, "num_ctx": 8192, "temperature": 0.65, "timeout_seconds": 60},
    "chance": 35, "chime_chance": 25, "max_chimes": 1, "ambient_cooldown_seconds": 8,
    "idle_chatter_seconds": 300, "max_reply_chars": 100, "max_reply_lines": 2,
    "reply_delay_seconds": 1.0, "scene_line_gap_seconds": 2.5, "scene_quiet_seconds": 8,
    "require_in_party": True, "delay_scale": 1.0,
    "group_chain": {"enabled": True, "max_extra_exchanges": 1, "extra_chance": 35, "gap_min_seconds": 1.5, "gap_max_seconds": 4.0,
                    "_help": "v3.4: when you speak to the whole group (y'all, guys, everyone, team, party, squad, folks, you two ...) the Tale Keeper plans who answers and in what order; each later mate sees the earlier replies. max_extra_exchanges: at most this many extra back-and-forth lines (0 = none). In battle the chain is at most 2."},
    "talekeeper": {"enabled": True, "player_story_share": 0.35,
                   "_help": "v3.4: the Tale Keeper picks every ambient topic from one prioritized blend: your own written story (story\\player_story.md, notes.md, /sc story add, current scene beats) first and never contradicted, then your current mission/quest, then the zone, then personal interests. player_story_share = share of ambient topics that come from your own story when you have written some (the rest splits zone 50 / mission 30 / interests 20)."},
    "emotes": {"enabled": True, "reply_style": "both", "cooldown_seconds": 3, "emote_line_chance": 60,
               "_help": "Pick text for a generated reply with a spoken fallback, emote for a preset gesture, or both for a generated reply with either fallback. In both mode emote_line_chance sets the percentage chance of a gesture when the model has no usable response outside battle. Each mate has a cooldown in seconds."},
    "implicit_address": {"enabled": True, "followup_seconds": 45, "group_second_reply_chance": 40,
                         "_help": "v3.3: with exactly one summoned squad mate, a party line without a name is treated as said to that mate and always gets a reply. followup_seconds: a line without a name soon after you talked to a mate goes to that mate. With 2+ mates, a greeting/question/'everyone' line gets 1-2 replies."},
    "event_chance": {"zone": 1.0, "level": 1.0, "ko": 1.0, "sc": 0.8, "defeat": 0.5, "item": 0.3},
    "interest": {"boost": 1.0, "offtopic_factor": 0.85, "nudge_step": 0.02, "max_drift": 0.25,
                 "talk_nudge": 1, "talk_max_drift": 15, "nudge_min_weight": 0.6},
    "memory": {"w_player_spoke": 1.0, "w_player_event": 0.7, "w_script_line": 0.8,
               "w_reply_to_player": 0.8, "w_reaction": 0.6, "w_ambient": 0.2, "chain_decay": 0.6,
               "ambient_half_life_minutes": 10, "context_lines": 14, "context_min_weight": 0.35,
               "context_always_last": 2, "summary_min_weight": 0.5, "summary_ambient_max": 3,
               "session_min_ratio": 0.15, "w_unknown_speaker": 0.15, "w_callout": 0.12, "w_callout_player": 0.45,
               "w_ls": 0.12, "w_ls_event": 0.12, "w_ls_reply": 0.45, "w_ls_player": 0.5, "summary_every": 30, "recap_chars": 1600, "world_chars": 2600},
}

# Fallback zone names (only used if the addon could not resolve a name). Known base-game ids.
ZONES = {
    100: "West Ronfaure", 101: "East Ronfaure", 102: "La Theine Plateau", 103: "Valkurm Dunes",
    104: "Jugner Forest", 105: "Batallia Downs", 106: "North Gustaberg", 107: "South Gustaberg",
    108: "Konschtat Highlands", 109: "Pashhow Marshlands", 110: "Rolanberry Fields",
    111: "Beaucedine Glacier", 112: "Xarcabard", 113: "Cape Teriggan", 114: "Eastern Altepa Desert",
    115: "West Sarutabaruta", 116: "East Sarutabaruta", 117: "Tahrongi Canyon",
    118: "Buburimu Peninsula", 119: "Meriphataud Mountains", 120: "Sauromugue Champaign",
    121: "The Sanctuary of Zi'Tah", 122: "Ro'Maeve", 123: "Yuhtunga Jungle", 124: "Yhoator Jungle",
    125: "Western Altepa Desert", 126: "Qufim Island", 127: "Behemoth's Dominion", 128: "Valley of Sorrows",
    230: "Southern San d'Oria", 231: "Northern San d'Oria", 232: "Port San d'Oria",
    234: "Bastok Mines", 235: "Bastok Markets", 236: "Port Bastok", 237: "Metalworks",
    238: "Windurst Waters", 239: "Windurst Walls", 240: "Port Windurst", 241: "Windurst Woods",
    243: "Ru'Lud Gardens", 244: "Upper Jeuno", 245: "Lower Jeuno", 246: "Port Jeuno",
    247: "Rabao", 248: "Selbina", 249: "Mhaura", 250: "Kazham", 252: "Norg",
    50: "Aht Urhgan Whitegate", 53: "Nashmau",
}


# v3.3 emote table: verb -> log phrases (after the actor name), prompt wording, canned fallbacks, fake emote-back text
EMOTES = {
    "wave":     {"phrases": ["waves", "wave"], "does": "waves", "tone": "They are greeting you warmly.", "back": "waves back.", "canned": ["Hey, {player}.", "Good to see you."]},
    "bow":      {"phrases": ["bows courteously", "bows"], "does": "bows", "tone": "They are showing respect.", "back": "bows in return.", "canned": ["No need for that.", "Likewise."]},
    "cheer":    {"phrases": ["cheers"], "does": "cheers", "tone": "They are encouraging you.", "back": "cheers along.", "canned": ["Ha! Let's keep it up.", "That's the spirit."]},
    "clap":     {"phrases": ["claps", "applauds"], "does": "claps", "tone": "They are applauding.", "back": "claps.", "canned": ["Thanks.", "Appreciate it."]},
    "laugh":    {"phrases": ["bursts out laughing", "bursts into laughter", "starts laughing", "laughs out loud", "laughs", "laugh", "chuckles", "giggles"], "does": "laughs", "tone": "They find something funny. React to the last exchange.", "back": "laughs along.", "canned": ["Heh.", "Got you laughing, at least."]},
    "cry":      {"phrases": ["cries", "begins to cry", "bursts into tears"], "does": "cries", "tone": "They are sad; be kind.", "back": "looks concerned.", "canned": ["Hey... you alright?", "I'm here."]},
    "kneel":    {"phrases": ["kneels"], "does": "kneels", "tone": "They are kneeling before you.", "back": "nods solemnly.", "canned": ["Get up, {player}.", "Rise."]},
    "salute":   {"phrases": ["salutes"], "does": "salutes", "tone": "They are saluting you.", "back": "salutes.", "canned": ["Sir.", "At ease."]},
    "tease":    {"phrases": ["teases", "playfully teases", "gently teases"], "does": "teases you", "tone": "They are teasing you. Respond in character.", "back": "grins back.", "canned": ["Oh, really?", "Is that so?"]},
    "poke":     {"phrases": ["pokes", "playfully pokes", "gently pokes"], "does": "pokes", "tone": "They are poking you playfully.", "back": "pokes back.", "canned": ["Hey!", "What was that for?"]},
    "slap":     {"phrases": ["slaps"], "does": "slaps", "tone": "They slapped you; react with surprise.", "back": "rubs the spot.", "canned": ["Ow!", "Easy there."]},
    "hurray":   {"phrases": ["cheers with", "lets out a hurray", "hurrahs", "hurrays"], "does": "cheers hurray", "tone": "They are celebrating.", "back": "raises a fist.", "canned": ["Hurray!", "Yeah!"]},
    "no":       {"phrases": ["shakes", "shakes head"], "does": "shakes their head no", "tone": "They disagree.", "back": "shrugs.", "canned": ["No? Alright.", "Fair enough."]},
    "yes":      {"phrases": ["nods"], "does": "nods yes", "tone": "They agree.", "back": "nods.", "canned": ["Good.", "Agreed."]},
    "thank":    {"phrases": ["thanks", "bows in thanks"], "does": "thanks you", "tone": "They are thanking you.", "back": "nods.", "canned": ["Anytime.", "You're welcome."]},
    "point":    {"phrases": ["points"], "does": "points", "tone": "They are pointing something out.", "back": "looks over.", "canned": ["What is it?", "See something?"]},
    "think":    {"phrases": ["thinks", "ponders"], "does": "thinks", "tone": "They are thinking.", "back": "thinks.", "canned": ["What's on your mind?", "Hm."]},
    "doze":     {"phrases": ["dozes", "dozes off"], "does": "dozes off", "tone": "They are sleepy.", "back": "yawns.", "canned": ["Tired, {player}?", "Rest if you need to."]},
    "angry":    {"phrases": ["looks angry", "motions angrily", "is angry"], "does": "looks angry", "tone": "They are angry; stay calm.", "back": "stands ready.", "canned": ["Easy.", "Who upset you?"]},
    "sulk":     {"phrases": ["sulks"], "does": "sulks", "tone": "They are sulking.", "back": "sighs.", "canned": ["What's wrong?", "Come on, cheer up."]},
    "blush":    {"phrases": ["blushes"], "does": "blushes", "tone": "They are embarrassed.", "back": "looks away.", "canned": ["Heh.", "..."]},
    "smile":    {"phrases": ["smiles"], "does": "smiles", "tone": "They are smiling at you.", "back": "smiles.", "canned": ["Good to see you smile.", "Heh."]},
    "stagger":  {"phrases": ["staggers"], "does": "staggers", "tone": "They look hurt or dizzy; check on them.", "back": "steps closer.", "canned": ["You alright?", "Steady."]},
    "jump":     {"phrases": ["jumps"], "does": "jumps", "tone": "They are jumping.", "back": "watches.", "canned": ["Energetic today.", "Ha."]},
    "praise":   {"phrases": ["praises", "offers praise"], "does": "praises you", "tone": "They are praising you; be modest.", "back": "nods.", "canned": ["Thanks, {player}.", "Couldn't do it without you."]},
    "welcome":  {"phrases": ["welcomes"], "does": "welcomes you", "tone": "They are welcoming you.", "back": "bows in welcome.", "canned": ["Glad to be here.", "Thanks."]},
    "farewell": {"phrases": ["waves farewell", "waves goodbye", "bids farewell"], "does": "waves farewell", "tone": "They are saying goodbye.", "back": "waves farewell.", "canned": ["See you, {player}.", "Take care."]},
    "dance":    {"phrases": ["dances", "begins dancing", "starts dancing"], "does": "dances", "tone": "They are dancing.", "back": "taps a foot.", "canned": ["Nice moves.", "Ha!"]},
    "panic":    {"phrases": ["panics"], "does": "panics", "tone": "They are panicking; calm them.", "back": "looks around.", "canned": ["Calm down.", "What's wrong?"]},
    "upset":    {"phrases": ["looks upset", "looks disgusted", "is upset"], "does": "looks upset", "tone": "They are upset.", "back": "frowns.", "canned": ["What's wrong?", "Talk to me."]},
    "amazed":   {"phrases": ["looks amazed", "is amazed"], "does": "looks amazed", "tone": "They are amazed.", "back": "looks amazed.", "canned": ["Something special?", "Impressive, huh?"]},
    "surprised":{"phrases": ["looks surprised", "is surprised"], "does": "looks surprised", "tone": "They are surprised.", "back": "blinks.", "canned": ["What happened?", "Hm?"]},
    "fume":     {"phrases": ["fumes"], "does": "fumes", "tone": "They are annoyed.", "back": "raises an eyebrow.", "canned": ["Easy now.", "Let it go."]},
    "shocked":  {"phrases": ["looks shocked", "is shocked"], "does": "looks shocked", "tone": "They are shocked.", "back": "stares.", "canned": ["What is it?", "You okay?"]},
    "comfort":  {"phrases": ["comforts", "offers comfort"], "does": "comforts you", "tone": "They are comforting you; accept kindly.", "back": "nods gently.", "canned": ["Thanks, {player}.", "I'm fine. Really."]},
    "sigh":     {"phrases": ["sighs"], "does": "sighs", "tone": "They are sighing.", "back": "glances over.", "canned": ["Long day?", "Something wrong?"]},
    "grin":     {"phrases": ["grins"], "does": "grins", "tone": "They are grinning.", "back": "grins.", "canned": ["What are you planning?", "Heh."]},
    "joy":      {"phrases": ["jumps for joy", "motions joyfully"], "does": "is joyful", "tone": "They are happy.", "back": "smiles.", "canned": ["Good mood, huh?", "Glad to see it."]},
    "stare":    {"phrases": ["stares"], "does": "stares", "tone": "They are staring at you.", "back": "stares back.", "canned": ["What?", "Something on my face?"]},
    "doubt":    {"phrases": ["looks doubtful", "motions doubtfully"], "does": "looks doubtful", "tone": "They are doubtful.", "back": "shrugs.", "canned": ["Trust me.", "You'll see."]},
    "huh":      {"phrases": ["shrugs", "looks confused"], "does": "looks confused", "tone": "They are confused.", "back": "tilts their head.", "canned": ["Hm?", "What is it?"]},
    "psych":    {"phrases": ["is psyched", "pumps"], "does": "is psyched up", "tone": "They are pumped up.", "back": "cracks their knuckles.", "canned": ["Let's go!", "Ready when you are."]},
    "custom":   {"phrases": [], "does": "emotes", "tone": "React to the gesture itself.", "back": "looks over.", "canned": ["Heh.", "Alright, {player}."]},
}

BROADCAST_WORDS = re.compile(r"\b(squad|party|everyone|everybody|guys|team|all of you|you all|y'all)\b", re.I)


# --------------------------------------------------------------------------- small utils
def now():
    return time.time()


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def deep_merge(base, over):
    out = json.loads(json.dumps(base))
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception as e:  # bad JSON: tell the user clearly
        log("!! could not read %s: %s" % (os.path.basename(path), e))
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def read_text(path, default=""):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return f.read()
    except FileNotFoundError:
        return default


def append_text(path, text):
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(text)


_print_lock = threading.Lock()


def log(msg):
    with _print_lock:
        try:
            print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)
        except UnicodeEncodeError:
            print("[%s] %s" % (time.strftime("%H:%M:%S"), msg.encode("ascii", "replace").decode()), flush=True)


def strip_think(text):
    """Remove <think>...</think> blocks some models emit (and an unterminated trailing one)."""
    if not text:
        return text or ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I)
    text = re.sub(r"<think>.*\Z", "", text, flags=re.S | re.I)
    text = re.sub(r"\A.*?</think>", "", text, flags=re.S | re.I)
    return text.strip()


def strip_ffxi_codes(text):
    """Strip FFXI chat colour/control sequences (0x1E/0x1F/0x7F + payload byte, auto-translate markers)."""
    if not text:
        return ""
    text = re.sub(r"[\x1e\x1f\x7f].", "", text, flags=re.S)
    text = re.sub(r"\xef[\x27\x28]", "", text)
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    return text


def ascii_chat(text):
    """FFXI chat is happiest with plain ASCII."""
    text = strip_ffxi_codes(text or "")
    rep = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
           "\u2026": "...", "\u00a0": " "}
    for a, b in rep.items():
        text = text.replace(a, b)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def clean_recap(text):
    """Strip LLM boilerplate like 'Here's a recap:' or 'Option 1 / Option 2' from auto-recap text."""
    if not text:
        return ""
    t = text.strip()
    t = re.split(r"\n\s*(?:\*\*)?(?:Option\s*[2-9]|Alternative\b|---)", t, maxsplit=1, flags=re.I)[0].strip()
    lines = [l.strip() for l in t.splitlines() if l.strip()]
    cleaned = []
    for l in lines:
        if re.match(r"^(?:\*\*|#+\s*)?(?:sure[,!]?\s*)?(?:here(?:'s| is)\s+(?:a\s+|the\s+)?(?:short\s+|brief\s+)?(?:story\s+)?(?:recap|summary)|previously on\.{0,3}|option\s*1|recap|summary)\s*:?\s*(?:\*\*)?$", l, flags=re.I):
            continue
        l = re.sub(r"^(?:\*\*)?(?:sure[,!]?\s*)?(?:here(?:'s| is)\s+(?:a\s+|the\s+)?(?:short\s+|brief\s+)?(?:story\s+)?(?:recap|summary)|previously on\.{0,3}|option\s*1|recap|summary)\s*:\s*(?:\*\*)?", "", l, flags=re.I)
        l = re.sub(r"^[-*]\s+", "", l).strip()
        if l:
            cleaned.append(l)
    return ascii_chat(" ".join(cleaned))


def parse_level(val, default=50):
    """talkativeness: number 0-100 or a preset name."""
    if isinstance(val, (int, float)):
        return int(clamp(val, 0, 100))
    s = str(val).strip().lower()
    if s in PRESETS:
        return PRESETS[s]
    try:
        return int(clamp(float(s), 0, 100))
    except ValueError:
        return None


def mood_label(talk):
    if talk <= 0:
        return "silent"
    if talk <= 35:
        return "quiet"
    if talk < 65:
        return "normal"
    return "chatty"


def word_hit(text, kw):
    kw = kw.lower().strip()
    if not kw:
        return False
    if " " in kw or len(kw) <= 2:
        return kw in text
    return re.search(r"\b" + re.escape(kw), text) is not None


# --------------------------------------------------------------------------- squad members
class Member:
    def __init__(self, path, data):
        self.path = path
        self.data = data
        self.name = str(data.get("name", "")).strip()
        self.aliases = [a.lower() for a in data.get("aliases", [])] + [self.name.lower()]
        self.enabled = bool(data.get("enabled", False))
        self.talk = parse_level(data.get("talkativeness", 50), 50)
        self.talk_base = parse_level(data.get("talkativeness_base", self.talk), self.talk)
        self.interests = []
        for it in data.get("interests", []):
            w = clamp(float(it.get("weight", 0.5)), 0.0, 1.0)
            kws = [k.lower() for k in it.get("keywords", [])]
            if not kws:
                kws = [t for t in re.split(r"[^a-z]+", str(it.get("topic", "")).lower()) if len(t) > 3]
            self.interests.append({"topic": str(it.get("topic", "")), "weight": w,
                                   "base": clamp(float(it.get("base", w)), 0, 1), "keywords": kws})
        self.dirty = False

    # ---- persistence
    def to_data(self):
        d = dict(self.data)
        d["enabled"] = self.enabled
        d["talkativeness"] = self.talk
        d["mood"] = mood_label(self.talk)
        if self.talk_base != self.talk or "talkativeness_base" in d:
            d["talkativeness_base"] = self.talk_base
        d["interests"] = [{"topic": i["topic"], "weight": round(i["weight"], 3),
                           "base": round(i["base"], 3), "keywords": i["keywords"]} for i in self.interests]
        return d

    def save(self):
        if self.data.get("source") == "forever" and FSYNC is not None:
            # synced sheet: Squad Chatter's own fields go to the overlay, the sheet keeps Forever's values
            try:
                FSYNC.write_overlay(self)
            except Exception as e:
                log("!! could not write overlay for %s: %s" % (self.name, e))
            d = self.to_data()
            base = read_json(self.path, None)
            if isinstance(base, dict):
                for k in fsync_mod.OVERLAY_KEYS:
                    if k in base:
                        d[k] = base[k]
                d["talkativeness"] = base.get("talkativeness", d["talkativeness"])
                d.pop("talkativeness_base", None)
            write_json(self.path, d)
            self.dirty = False
            return
        write_json(self.path, self.to_data())
        self.data = self.to_data()
        self.dirty = False

    # ---- interests
    def matches(self, text):
        t = text.lower()
        return [i for i in self.interests if any(word_hit(t, k) for k in i["keywords"])]

    def interest_factor(self, text, cfg):
        """>1 when the text touches something they love, <1 for things they find dull."""
        hits = self.matches(text)
        icfg = cfg["interest"]
        if not hits:
            return icfg["offtopic_factor"]
        w = sum(i["weight"] for i in hits) / len(hits)
        return clamp(1.0 + 2.0 * (w - 0.5) * icfg["boost"], 0.1, 2.5)

    def find_interest(self, topic):
        t = topic.lower().strip()
        for i in self.interests:
            if i["topic"].lower() == t:
                return i
        return None

    def set_interest(self, topic, weight, keywords=None, as_base=True):
        it = self.find_interest(topic)
        weight = clamp(weight, 0.0, 1.0)
        if it is None:
            kws = [k.lower() for k in (keywords or [])] or \
                  [t for t in re.split(r"[^a-z]+", topic.lower()) if len(t) > 3] or [topic.lower()]
            it = {"topic": topic, "weight": weight, "base": weight, "keywords": kws}
            self.interests.append(it)
        else:
            it["weight"] = weight
            if as_base:
                it["base"] = weight
            if keywords:
                it["keywords"] = [k.lower() for k in keywords]
        self.dirty = True
        return it

    def describe_interests(self):
        hi = sorted(self.interests, key=lambda i: -i["weight"])
        loves = [i["topic"] for i in hi if i["weight"] >= 0.65][:4]
        dull = [i["topic"] for i in reversed(hi) if i["weight"] <= 0.35][:3]
        parts = []
        if loves:
            parts.append("Cares about: " + "; ".join(loves) + ".")
        if dull:
            parts.append("Finds dull: " + "; ".join(dull) + ".")
        return " ".join(parts)


def load_members():
    members = []
    d = P("squad")
    if not os.path.isdir(d):
        return members
    for fn in sorted(os.listdir(d)):
        if not fn.lower().endswith(".json") or fn.startswith("_"):
            continue
        data = read_json(os.path.join(d, fn))
        if isinstance(data, dict) and data.get("name"):
            if data.get("source") == "forever" and FSYNC is not None:
                data = FSYNC.apply_overlay(data)
            members.append(Member(os.path.join(d, fn), data))
    return members


STYLES = ("fantasy", "mmo", "mixed")

STYLE_GUIDE = {
    "fantasy": (
        "TALK STYLE: fantasy role-play. Speak fully in character as a person who lives in Vana'diel. No player slang, no abbreviations."),
    "mmo": (
        "TALK STYLE: fellow MMO player. Sound like a real person playing Final Fantasy XI in the level-75 era with friends, chatting in party chat. "
        "Casual and relaxed, contractions, short. Light chat abbreviations are fine but use them sparingly (lol, gj, brb, ty, np, gz). "
        "Talk about the things players talk about: pulls, TP, gear and upgrades, drops, camping NMs, leveling spots and camps, EXP chains, "
        "skillchains and magic bursts, subjobs, food, resting, AFK. Stay inside the game world: no real-world topics, no mention of software, "
        "mods, servers, AI, or anything outside the game. Do not break character as a fellow player."),
    "mixed": (
        "TALK STYLE: mixed. Mostly in-character fantasy role-play, with an occasional casual player-style remark (a short 'gj' or a comment about TP, "
        "gear or pulls) now and then. Stay inside the game world: no real-world, software or AI references."),
}
STYLE_EXAMPLES = {
    "fantasy": ["Stay close, the road ahead is unkind.", "Well fought. Rest a moment before we press on.", "The sea wind carries old songs tonight."],
    "mmo": ["pulling next, ready?", "nice sc! gj", "anyone need this drop?", "tp at 100, ws when ready", "brb 2 min", "this camp is slow, try the dunes?"],
    "mixed": ["Well struck! gj on that skillchain.", "Hold a moment, my TP is nearly ready.", "A fine drop. Anyone need it?"],
}


def norm_style(v, default=None):
    if v is None:
        return default
    t = str(v).strip().lower()
    return t if t in STYLES else default


# --------------------------------------------------------------------------- guest NPCs
class GuestSheet:
    def __init__(self, path, data):
        self.path, self.data = path, data
        self.names = [str(n).strip().lower() for n in data.get("names", []) if str(n).strip()]
        if data.get("name"):
            self.names.append(str(data["name"]).strip().lower())
        self.enabled = bool(data.get("enabled", True))
        self.generic = "*" in self.names
        z = data.get("zone")
        self.zones = [str(x).strip().lower() for x in (z if isinstance(z, list) else ([z] if z not in (None, "") else []))]

    def zone_ok(self, zone_name, zone_id):
        if not self.zones:
            return True
        return (zone_name or "").lower() in self.zones or str(zone_id) in self.zones


PACKS = None     # packs.PackManager, set by Bridge
FSYNC = None     # forever_sync.ForeverSync, set by Bridge


def load_guest_sheets():
    """squad/guests/*.json plus the guest sheets of every active content pack. A sheet that belongs to a pack
    (marked "pack": "<id>", or an old copy of a pack sheet left in squad/guests) is skipped while that pack is off."""
    sheets = []
    files = []
    d = P("squad", "guests")
    if os.path.isdir(d):
        files = [os.path.join(d, fn) for fn in sorted(os.listdir(d)) if fn.lower().endswith(".json")]
    pack_files = PACKS.guest_files() if PACKS else []
    pack_names = {os.path.basename(f).lower() for f in pack_files}
    for path in files:
        data = read_json(path)
        if not isinstance(data, dict):
            continue
        if PACKS:
            pid = PACKS.pack_of_legacy_guest(path, data)
            if pid and (not PACKS.active(pid) or os.path.basename(path).lower() in pack_names):
                continue          # pack off, or the pack's own copy is the one to use
        elif data.get("pack"):
            continue
        sheets.append(GuestSheet(path, data))
    for path in pack_files:
        data = read_json(path)
        if isinstance(data, dict):
            sheets.append(GuestSheet(path, data))
    return sheets


class Guest:
    """A live guest: a Member-like object so the prompt / interest code can be reused."""
    is_guest = True

    def __init__(self, name, sheet, generic):
        d = dict(sheet.data) if sheet else {}
        self.sheet = sheet
        self.name = name
        self.generic = generic
        self.enabled = True
        self.aliases = [name.lower()]
        self.data = d
        self.talk = parse_level(d.get("talkativeness", 40), 40)
        self.talk_base = self.talk
        self.style = norm_style(d.get("style"))
        self.story = bool(d.get("story", False))
        self.special = bool(d.get("special", False))
        self.interests = []
        for it in d.get("interests", []):
            w = clamp(float(it.get("weight", 0.5)), 0.0, 1.0)
            kws = [k.lower() for k in it.get("keywords", [])] or \
                  [t for t in re.split(r"[^a-z]+", str(it.get("topic", "")).lower()) if len(t) > 3]
            self.interests.append({"topic": str(it.get("topic", "")), "weight": w, "base": w, "keywords": kws})
        self.idx = None
        self.dist = None
        self.joined = now()
        self.last_touch = now()
        self.manual = False
        self.dirty = False

    matches = Member.matches
    interest_factor = Member.interest_factor
    describe_interests = Member.describe_interests
    find_interest = Member.find_interest
    set_interest = Member.set_interest

    def save(self):
        pass


# --------------------------------------------------------------------------- memory / weights
class Entry:
    __slots__ = ("ts", "who", "text", "weight", "player", "kind")

    def __init__(self, who, text, weight, player, kind):
        self.ts, self.who, self.text, self.weight, self.player, self.kind = now(), who, text, weight, player, kind


LOG_LINE = re.compile(r"^- (\d\d:\d\d:\d\d) \| w([\d.]+) \| ([PA]) \| (.*)$")



# --------------------------------------------------------------------------- v3.4 reply finishing (sentence boundaries, never trail off)
_TERM = re.compile(r"[.!?~][\"')\]*]*$")
_ELL = re.compile(r"(\.\.\.|\u2026)[\"')\]*]*$")
_DANGLING = {"and", "or", "but", "the", "a", "an", "to", "of", "in", "on", "at", "for", "with", "is", "are", "was", "were", "be", "you're",
             "we", "my", "your", "that", "than", "as", "so", "if", "when", "because", "could", "would", "should", "can", "will",
             "not", "just", "his", "her", "their", "from", "by", "about", "into", "who", "what"}


def split_sentences(text):
    parts = re.findall(r".+?(?:[.!?~]+[\"')\]*]*(?=\s|$)|$)", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def sentence_complete(sent):
    sent = (sent or "").strip()
    return bool(sent) and bool(_TERM.search(sent) or _ELL.search(sent))   # an ellipsis ending is vetted in finalize_reply


def _last_word(sent):
    w = re.findall(r"[\w']+", sent)
    return w[-1].lower() if w else ""


def salvage_clause(sent):
    """A cut-off sentence: keep the longest finished clause (cut at a comma that doesn't leave 'and'/'the' dangling)."""
    t = _ELL.sub("", sent).rstrip(" ,;:-")
    pos = [m.start() for m in re.finditer(r",", t)]
    for p in reversed(pos):
        head = t[:p].rstrip(" ,;:-")
        words = re.findall(r"[\w']+", head)
        if len(words) >= 3 and words[-1].lower() not in _DANGLING:
            return head + "."
    return None


SENTENCE_LINE_CHARS = 120   # v4.2.5: one sentence stays on one chat line up to here


def sentence_limit(maxc, cfg=None):
    """v4.2.5: limit for keeping a single sentence whole (at least maxc)."""
    lim = SENTENCE_LINE_CHARS
    if cfg:
        try:
            lim = int(cfg.get("sentence_line_chars", SENTENCE_LINE_CHARS))
        except (TypeError, ValueError):
            pass
    return max(int(maxc), lim)


def split_long(sent, maxc):
    """Split one over-long sentence into lines <= maxc at clause boundaries (no truncation, no ellipsis)."""
    out = []
    rest = sent.strip()
    while len(rest) > maxc:
        cut = -1
        for pat in (r", ", r"; ", r": ", r" - ", r" and ", r" but ", r" so ", r" because "):
            for m in re.finditer(pat, rest):
                end = m.end() if pat.startswith(r",") or pat.startswith(r";") or pat.startswith(r":") else m.start()
                left = rest[:end].rstrip()
                if 20 <= len(left) <= maxc:
                    cut = max(cut, end)
            if cut > 0:
                break
        if cut <= 0:
            cut = rest.rfind(" ", 0, maxc)
            if cut < 20:
                cut = maxc
        out.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        out.append(rest)
    return out


def finalize_reply(text, maxc, maxl, truncated=False, sent_max=None):
    """Model text -> chat lines: whole sentences only, packed to <= maxc chars, split at sentence/clause boundaries, at most maxl lines."""
    sents = split_sentences(text)
    if not sents:
        return []
    kept, broke = [], False
    for i, sent in enumerate(sents):          # an ellipsis is fine only for a one/two-word beat ("Hmm...", "Well...") and never at the very end of a longer reply
        if _ELL.search(sent):
            w = len(re.findall(r"\w+", sent))
            if not truncated and w <= 2 and (i < len(sents) - 1 or len(sents) == 1):
                kept.append(sent)
                continue
            broke = True
            break
        kept.append(sent)
    if broke and kept and _ELL.search(kept[-1]):
        kept.pop()
    sents = kept
    if not sents:
        return []
    last = sents[-1]
    if not (_TERM.search(last) or _ELL.search(last)):
        if not truncated and _last_word(last) not in _DANGLING:
            sents[-1] = last.rstrip(" ,;:-") + "."          # finished thought, just no full stop
        elif len(sents) > 1:
            sents = sents[:-1]
        else:
            fixed = salvage_clause(last)
            if not fixed:
                return []
            sents = [fixed]
    lines, cur = [], ""
    for sent in sents:
        pieces = split_long(sent, sent_max or maxc)
        if len(pieces) == 1:
            if cur and len(cur) + 1 + len(pieces[0]) <= maxc:
                cur += " " + pieces[0]
            else:
                if cur:
                    lines.append(cur)
                cur = pieces[0]
        else:
            if cur:
                lines.append(cur)
                cur = ""
            lines.extend(pieces)
    if cur:
        lines.append(cur)
    if len(lines) > maxl:
        kept = lines[:maxl]
        while kept and not sentence_complete(kept[-1]):
            kept.pop()
        if not kept:
            kept = lines[:maxl]
            kept[-1] = kept[-1].rstrip(" ,;:-") + "."
        lines = kept
    return lines


class Memory:
    """Weighted story memory: session log, recent context, recap and summaries."""

    def __init__(self, cfg_get, state, llm):
        self.cfg_get = cfg_get
        self.state = state
        self.llm = llm
        self.entries = collections.deque(maxlen=500)
        self.since_summary = 0
        self.lock = threading.RLock()
        self.session_started = False

    @property
    def mc(self):
        return self.cfg_get()["memory"]

    def add(self, who, text, weight, player, kind="line"):
        if isinstance(text, narration.Action):
            who, kind = "Narration", "scene"
        text = ascii_chat(text)
        if not text:
            return None
        e = Entry(who, text, clamp(weight, 0.0, 1.0), player, kind)
        with self.lock:
            self.entries.append(e)
            self.since_summary += 1
            if not self.session_started:
                append_text(P("story", "session_log.md"), "\n## Session %s\n" % time.strftime("%Y-%m-%d %H:%M"))
                self.session_started = True
            append_text(P("story", "session_log.md"), "- %s | w%.2f | %s | %s: %s\n" % (
                time.strftime("%H:%M:%S"), e.weight, "P" if player else "A", who, text))
        return e

    def eff_weight(self, e, t=None):
        t = t or now()
        if e.player:
            return e.weight
        half = max(1.0, float(self.mc["ambient_half_life_minutes"])) * 60.0
        return e.weight * (0.5 ** ((t - e.ts) / half))

    def context(self, who_label=None, personal=False):
        """(important lines, banter lines) - high-weight first, low-weight ambient mostly dropped.
        who_label(name) -> display name (v3.4: marks squad mates who are not with the party right now)."""
        mc = self.mc
        t = now()
        with self.lock:
            # Filter at the source, before the always-keep-last rule. The session
            # log still records overheard speech for diagnostics.
            items = [e for e in self.entries if e.kind not in ("other", "squad_server", "npc")
                     and (not personal or e.player)]
        keep, banter = [], []
        always = set(id(e) for e in items[-int(mc["context_always_last"]):]) if mc["context_always_last"] else set()
        for e in items:
            w = self.eff_weight(e, t)
            if w >= mc["context_min_weight"] or id(e) in always:
                (keep if (e.weight >= mc["summary_min_weight"] or e.player) else banter).append(e)
        n = int(mc["context_lines"])
        keep = keep[-n:]
        banter = banter[-3:]
        lab = who_label or (lambda w: w)
        fmt = lambda e: "%s: %s" % (lab(e.who), e.text)
        return [fmt(e) for e in keep], [fmt(e) for e in banter]

    def last_direct(self, speaker, player, text):
        """Only the immediately preceding personal reply can supply a missing subject."""
        with self.lock:
            turns = (e for e in reversed(self.entries) if e.kind not in ("scene", "event", "other", "npc"))
            e = next(turns, None)
            if e and e.kind == "player" and e.who == player and e.text == text:
                e = next(turns, None)
            aside = getattr(self, "last_callout", None)
            if (e and e.kind == "squad" and e.player and e.who == speaker and
                    0 <= now() - e.ts <= 90 and not (aside and aside.ts > e.ts)):
                return e.text
        return ""

    def conversation(self, speaker, player, text):
        """Recent turns with this speaker. Only bring in idle talk if answered."""
        t = now()
        with self.lock:
            rows = [e for e in self.entries if 0 <= t - e.ts <= 300 and
                    e.kind in ("player", "player_emote", "squad", "group", "reaction", "notebook")]
        if rows and rows[-1].who == player and rows[-1].text == text:
            rows.pop()  # already quoted in NOW
        aside = getattr(self, "last_callout", None)
        if aside and (not rows or aside.ts > rows[-1].ts):
            rows.append(aside)
        recent = []
        for e in reversed(rows):
            if e.who not in (player, speaker):
                break
            if not e.player or e.kind in ("reaction", "notebook"):
                if not recent and t - e.ts <= 60 and tk_mod and tk_mod.picks_up(text, e.text, speaker, player):
                    recent.append(e)
                    break
                continue
            recent.append(e)
            if len(recent) == 4:
                break
        return ["%s: %s" % (e.who, e.text) for e in reversed(recent)]

    # ---- recap / notes
    def recap_text(self):
        mc = self.mc
        parts = []
        manual = "\n".join(l for l in read_text(P("story", "recap.md")).splitlines()
                           if l.strip() and not l.lstrip().startswith("#")).strip()
        if manual:
            parts.append(manual)
        autos = self.parse_auto()
        # rank auto-summaries by weight * recency, keep the best within the budget, show chronologically
        scored = [((w * (0.9 ** (len(autos) - 1 - idx))), idx, w, txt) for idx, (h, w, txt) in enumerate(autos)]
        budget = int(mc["recap_chars"]) - sum(len(p) for p in parts)
        chosen = []
        for sc_, idx, w, txt in sorted(scored, reverse=True):
            if budget - len(txt) < 0:
                continue
            chosen.append((idx, txt))
            budget -= len(txt)
        for idx, txt in sorted(chosen):
            parts.append(txt)
        return "\n".join(parts).strip()

    def parse_auto(self):
        out, cur = [], None
        for line in read_text(P("story", "recap_auto.md")).splitlines():
            m = re.match(r"^### (.*?)\(weight ([\d.]+)\)", line)
            if m:
                cur = [m.group(1).strip(), float(m.group(2)), ""]
                out.append(cur)
            elif cur is not None and line.strip():
                cur[2] += (" " if cur[2] else "") + line.strip()
        return [tuple(x) for x in out]

    def notes_text(self, n=10):
        lines = [l.strip() for l in read_text(P("story", "notes.md")).splitlines() if l.strip() and not l.startswith("#")]
        return "\n".join(lines[-n:])

    def add_note(self, text):
        append_text(P("story", "notes.md"), "- [%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M"), ascii_chat(text)))
        self.add("NOTE", text, 1.0, True, "note")

    # ---- summaries
    def pending_entries(self):
        """Parse session_log.md from the saved offset."""
        path = P("story", "session_log.md")
        try:
            size = os.path.getsize(path)
        except OSError:
            return [], 0
        off = int(self.state.get("summarized_offset", 0))
        if off > size:
            off = 0
        with open(path, "rb") as f:
            f.seek(off)
            raw = f.read(max(0, size - off)).decode("utf-8", "replace")
        out = []
        for line in raw.splitlines():
            m = LOG_LINE.match(line)
            if m:
                out.append((m.group(1), float(m.group(2)), m.group(3) == "P", m.group(4)))
        return out, size

    def summarize(self, force=False):
        """Fold unsummarized log lines into recap_auto.md. Returns a short status string."""
        mc = self.mc
        entries, size = self.pending_entries()
        if not entries:
            return "Nothing new to summarize."
        total = len(entries)
        player_n = sum(1 for e in entries if e[2])
        ratio = player_n / float(total)
        # Both model and offline digest use the persisted participation flag,
        # even for old logs and unusually high ambient weights.
        high = [e for e in entries if e[2] and e[1] >= mc["summary_min_weight"]]
        stamp = time.strftime("%Y-%m-%d %H:%M")
        if len(high) < 2 or ratio < mc["session_min_ratio"]:
            text = "A quiet stretch; nothing you did changed the story."
            weight = round(ratio, 2)
            note = "quiet"
        else:
            weight = round(min(1.0, ratio + 0.2), 2)
            text = self.llm_summary(high) or self.digest(high)
            note = "ok"
        append_text(P("story", "recap_auto.md"), "\n### %s (weight %.2f)\n%s\n" % (stamp, weight, text))
        self.state["summarized_offset"] = size
        self.since_summary = 0
        save_state(self.state)
        return "Summary saved (%s, interaction ratio %.0f%%, weight %.2f)." % (note, ratio * 100, weight)

    def digest(self, high):
        lines = ["%s" % e[3] for e in high[-6:]]
        return " ".join(l if l.endswith((".", "!", "?")) else l + "." for l in lines)[:600]

    def llm_summary(self, high, amb=None):
        if self.cfg_get()["mode"] == "script" or not self.llm.available_hint():
            return None
        key = "\n".join("- " + e[3] for e in high[-25:] if e[2])
        extra = ""
        try:
            extra = self.summary_context() if callable(getattr(self, "summary_context", None)) else ""
        except Exception:
            extra = ""
        prompt = ("Write 2-3 plain sentences for a 'Previously on...' recap of a Final Fantasy XI-style adventure. "
                  "Use ONLY the KEY EVENTS below: things the player said, did, or was directly involved in. "
                  "Record concrete events: where the party went (zones), what they did or fought, and any mission or quest progress. "
                  "Omit greetings, casual check-ins, temporary health, fatigue, warnings and speculation. A plan is not proof of travel. "
                  "Do not describe moods, demeanor or personality, and never turn one joke or snarky line into a lasting trait. "
                  "Do not invent anything. Do not start with a heading like 'Here is a recap'.\n"
                  + (extra + "\n" if extra else "") +
                  "\nKEY EVENTS:\n%s\n" % key)
        out = self.llm.chat([{"role": "system", "content": "You write short, faithful, factual story recaps."},
                             {"role": "user", "content": prompt}], num_predict=140, quiet=True)
        if not out:
            return None
        out = awareness.past_only(clean_recap(out))[:700]
        return out or None


# --------------------------------------------------------------------------- Ollama
class LLM:
    def __init__(self, cfg_get, say_sys):
        self.cfg_get = cfg_get
        self.say_sys = say_sys
        self.last_hint = 0.0
        self.up = None
        self.last_error = ""
        self._tl = threading.local()

    def was_truncated(self):
        """v3.4: True if the last chat() on this thread stopped because it ran out of tokens (reply cut mid-thought)."""
        return getattr(self._tl, "done", None) == "length"

    def available_hint(self):
        return self.up is not False

    def _post(self, path, payload, timeout):
        url = self.cfg_get()["ollama"]["url"].rstrip("/") + path
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def chat(self, messages, num_predict=None, quiet=False):
        o = self.cfg_get()["ollama"]
        payload = {"model": o["model"], "messages": messages, "stream": False, "keep_alive": o["keep_alive"],
                   "think": bool(o.get("think", False)),
                   "options": {"num_predict": int(num_predict or o["num_predict"]),
                               "num_ctx": int(o.get("num_ctx", 8192)),
                               "temperature": float(o["temperature"]), "top_p": 0.9}}
        try:
            data = self._post("/api/chat", payload, float(o["timeout_seconds"]))
            self._tl.done = data.get("done_reason")
            self.up = True
            return strip_think((data.get("message") or {}).get("content", "")).strip()
        except urllib.error.HTTPError as e:
            self.up = True
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                pass
            if e.code == 404 or "not found" in body.lower():
                self.hint("Ollama is running but model '%s' is missing. Run:  ollama pull %s" % (o["model"], o["model"]))
            else:
                self.hint("Ollama error %s: %s" % (e.code, body[:120]))
        except Exception as e:
            self.up = False
            self.hint("Can't reach Ollama at %s (%s). Start it (it usually runs in the tray) and I'll try again." % (
                o["url"], getattr(e, "reason", e)))
        return None

    def hint(self, msg):
        self.last_error = msg
        if now() - self.last_hint > 120:
            self.last_hint = now()
            log("!! " + msg)
            self.say_sys(msg)


# --------------------------------------------------------------------------- scripted scenes
RESERVED = {"title", "when", "once", "chance", "cooldown", "needs", "desc"}


class Scene:
    def __init__(self, name, path):
        self.name, self.path = name, path
        self.title = name
        self.triggers = []   # (kind, arg)
        self.once = False
        self.chance = 100
        self.cooldown = 60
        self.needs = []
        self.steps = []      # ("say", speaker, text) | ("narr", text) | ("wait", s) | ("act", [tokens])
        self.last_played = 0.0


LEGACY_PACK_SCENES = {"port_altonis.txt": "altonis"}     # old installs keep this scene in story/scripts


def parse_scripts():
    scenes = {}
    files = []
    d = P("story", "scripts")
    if os.path.isdir(d):
        for fn in sorted(os.listdir(d)):
            if fn.lower().endswith(".txt") and fn.lower() != "readme.txt":
                pid = LEGACY_PACK_SCENES.get(fn.lower())
                if pid and (PACKS is None or not PACKS.active(pid)):
                    continue
                files.append(os.path.join(d, fn))
    if PACKS:
        files += PACKS.scene_files()
    for path in files:
        fn = os.path.basename(path)
        cur = None
        with open(path, "r", encoding="utf-8-sig") as f:
            for n, raw in enumerate(f, 1):
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("=="):
                    nm = line.strip("= ").strip().lower().replace(" ", "_")
                    cur = Scene(nm, fn)
                    scenes[nm] = cur
                    continue
                if cur is None:
                    log("!! %s line %d: text before the first '== scene' line, ignored" % (fn, n))
                    continue
                if line.startswith("@"):
                    try:
                        toks = shlex.split(line[1:])
                        if toks and toks[0].lower() == "wait":
                            cur.steps.append(("wait", float(toks[1]) if len(toks) > 1 else 1.0))
                        elif toks:
                            cur.steps.append(("act", toks))
                    except ValueError as e:
                        log("!! %s line %d: bad action (%s)" % (fn, n, e))
                    continue
                m = re.match(r"^([^:]{1,40}):\s*(.*)$", line)
                if not m:
                    log("!! %s line %d: don't understand '%s'" % (fn, n, line[:40]))
                    continue
                key, val = m.group(1).strip(), m.group(2).strip()
                lk = key.lower()
                if lk in RESERVED:
                    if lk == "title":
                        cur.title = val
                    elif lk == "when":
                        parts = val.split(None, 1)
                        if parts:
                            cur.triggers.append((parts[0].lower(), parts[1].strip().strip('"') if len(parts) > 1 else ""))
                    elif lk == "once":
                        cur.once = val.lower() in ("yes", "true", "1", "y")
                    elif lk == "chance":
                        cur.chance = int(clamp(float(val.rstrip("%")), 0, 100))
                    elif lk == "cooldown":
                        cur.cooldown = float(val.rstrip("s"))
                    elif lk == "needs":
                        cur.needs = [x.strip().lower() for x in val.split(",") if x.strip()]
                elif lk == "act":
                    cur.steps.append(("named_action", val))
                elif lk == "narrate":
                    cur.steps.append(("narr", val))
                else:
                    cur.steps.append(("say", key, val))
    return scenes


# --------------------------------------------------------------------------- state file
def load_state():
    s = read_json(P("story", "state.json"), {}) or {}
    s.setdefault("played_once", [])
    s.setdefault("summarized_offset", 0)
    return s


_state_lock = threading.Lock()


def save_state(s):
    with _state_lock:
        try:
            write_json(P("story", "state.json"), s)
        except Exception as e:
            log("!! could not save state.json: %s" % e)


# --------------------------------------------------------------------------- the bridge
class Bridge:
    camp, camp_token, camp_polled, camp_was_inside = None, 0, 0.0, False
    camp_visited, camp_last_moment, camp_roll, camp_scene_end, camp_said = None, 0.0, 0.5, None, []

    def __init__(self, args):
        global PACKS
        self.args = args
        self.cfg = self.load_config()
        self.packs = None
        if packs_mod:
            try:
                self.packs = packs_mod.PackManager(self.cfg.get("packs"), HOME, log)
            except Exception as e:
                log("!! content packs unavailable (%s)" % e)
        PACKS = self.packs
        global FSYNC
        self.fsync = None
        self.greet_last = {}
        self.native_lines = []
        self.native_last = 0.0
        if fsync_mod:
            try:
                self.fsync = fsync_mod.ForeverSync(self, self.cfg.get("forever_sync"), self.forever_root, log)
                FSYNC = self.fsync
                self.fsync.sync_into_sheets()
            except Exception as e:
                log("!! forever_sync unavailable (%s)" % e)
        self.state = load_state()
        self.members = load_members()
        self.guest_sheets = load_guest_sheets()
        self.guests = {}            # lower name -> Guest
        self.last_npcsay = {}
        self.scenes = parse_scripts()
        self.player = self.cfg["player_name"]
        self.player_info = self.cfg.get("player_desc", "")
        self.player_level = 0
        self.player_job = ""
        self.party = []
        self.party_seen = False     # v3.2: True once the addon has reported the party list
        self._tl = threading.local()
        self.weather_id = None      # v3.4: from the addon (0x057)
        self.vtime = None
        self.director = None
        self.story_log = None
        self._gesture_turn = self._social_turn = None
        self.emote_last = {}
        self.emote_last_text = {}        # v3.3: mate name -> last emote reaction time
        self.conv_partner = None    # v3.3: mate the player last talked to
        self.conv_partner_t = 0.0
        self.in_fight = False       # v3.3: last combat state from the addon
        self.cs_active = False      # v4.2.4: player is inside a cutscene/event
        self.cs_lines = []          # NPC dialogue captured during the current cutscene (chain)
        self.cs_progress = []       # mission/quest/key-item updates seen during/around it
        self.cs_token = 0           # bumped to cancel a pending post-cutscene banter
        self.cs_last_fire = 0.0
        self.zone_name = ""
        self.zone_id = None
        self.enabled = True
        self.llm = LLM(lambda: self.cfg, self.say_sys)
        self.mem = Memory(lambda: self.cfg, self.state, self.llm)
        self.mem.summary_context = self.summary_context
        self.events = queue.Queue()
        self.sched = []
        self.sched_seq = 0
        self.sched_cv = threading.Condition()
        self.inbox_lock = threading.Lock()
        self.speech_end = 0.0
        self.scene_end = 0.0
        self.last_ambient = 0.0
        self.last_player_t = now()
        self.last_idle = now()
        self.running = True
        self.lvl_seen = {}
        self.out_pos = 0
        self.rng = random.Random(args.seed)
        self.nudge_dirty_at = 0.0
        self.party_times = collections.deque(maxlen=400)
        self.ls = None
        try:
            if ls_engine:
                self.ls = ls_engine.Linkshell(self, self.ls_helpers())
        except Exception as e:
            log("!! linkshell unavailable (%s) - everything else still works.\n%s" % (e, traceback.format_exc()))
        try:
            if tk_mod:
                self.story_log = tk_mod.StoryLog(P("data", "story_names.json"), P("story", "progress.json"))
                self.director = tk_mod.Director(P("story"), lambda: self.cfg, tk_mod.ZoneFlavor(P("data", "zone_flavor.json"), P("story", "zone_flavor_custom.json")),
                                                self.story_log, tk_mod.PlayerStory(P("story")))
        except Exception as e:
            log("!! tale keeper director unavailable (%s) - the rest still works.\n%s" % (e, traceback.format_exc()))
        self.reset_nearby()
        self.recent_defeats = collections.deque(maxlen=6)   # v4.2.7: (time, mob) just defeated
        self.tallies = None
        if tallies_mod:
            try:
                self.tallies = tallies_mod.TallyBook(P("story", "tallies.json"))
            except Exception as e:
                log("!! tallies unavailable (%s)" % e)
        self.recent_player_lines = collections.deque(maxlen=4)   # v4.2.7: (time, text) for 'keep track for us' follow-ups
        self.camp = camp_mod.Camp(self.forever_root, log) if camp_mod else None      # v4.3.0
        self.shelf = camp_mod.Shelf() if camp_mod else None      # v4.3.3
        self.engine = None
        try:
            import sc_engine
            self.engine = sc_engine.Engine(self)
        except Exception as e:
            log("!! skillchain callouts unavailable (%s) - everything else still works." % e)

    def log(self, msg):
        log(msg)

    def path(self, *parts):
        return P(*parts)

    def ls_helpers(self):
        import types as _t
        return _t.SimpleNamespace(Member=Member, parse_level=parse_level, mood_label=mood_label, ascii_chat=ascii_chat,
                                  STYLE_GUIDE=STYLE_GUIDE, STYLE_EXAMPLES=STYLE_EXAMPLES)

    def party_lines_last_hour(self):
        t = now()
        return len([x for x in self.party_times if t - x < 3600])

    # ---- config
    def load_config(self):
        cfg = deep_merge(DEFAULT_CONFIG, read_json(P("config.json"), {}) or {})
        if self.args.model:
            cfg["ollama"]["model"] = self.args.model
        if self.args.ollama_url:
            cfg["ollama"]["url"] = self.args.ollama_url
        if self.args.mode:
            cfg["mode"] = self.args.mode
        if self.args.fast:
            cfg["delay_scale"] = 0.0
        if cfg["mode"] not in ("ai", "script", "mixed"):
            log("!! config mode '%s' is not ai/script/mixed; using mixed" % cfg["mode"])
            cfg["mode"] = "mixed"
        return cfg

    def save_cfg_key(self, key, value):
        raw = read_json(P("config.json"), {}) or {}
        raw[key] = value
        write_json(P("config.json"), raw)

    # ---- output (inbox)
    def raw_emit(self, kind, speaker, text):
        action = kind in ("act_you", "act_other")
        squad_action = action and speaker and self.is_squad_speaker(speaker) is not None
        text = ascii_chat(text)[:230]
        if not text:
            return
        # v4.2.4: squad mates, guests, narration and linkshell stay completely quiet during a cutscene (system lines still print).
        if getattr(self, "cs_active", False) and kind != "sys":
            log("(cutscene: held quiet) %s: %s" % (speaker or kind, text))
            return
        if (kind in ("party", "emote") or squad_action) and self.presence_required():
            sm = self.is_squad_speaker(speaker)
            if sm is not None and (not sm.enabled or self.is_template(sm) or not self.is_present(sm)):
                log("(skipped: %s is not summoned right now) %s" % (sm.name, text))
                return
        # Forever 0.4.22 owns party chat for squad mates. Guests (say), narration, and the linkshell stay.
        if (kind in ("party", "emote") or squad_action) and self.party_step_aside():
            log("(step aside: Forever owns party chat) %s: %s" % (speaker or kind, text))
            return
        if kind == "party" and self.native_dup(speaker, text):
            log("(skipped: Forever's AI chat just said this) %s: %s" % (speaker, text))
            return
        if kind == "party":
            self.party_times.append(now())
        if action:
            opts = narration.options(self.cfg)
            if not opts["enabled"] or not opts["max_per_reply"]:
                return
            # Action lines have no speech prefix. Transport the mode in the unused field.
            speaker = str(opts["you_mode" if kind == "act_you" else "other_mode"])
        line = "%s\t%s\t%s\n" % (kind, ascii_chat(speaker).replace("\t", " "), text)
        with self.inbox_lock:
            with open(P("bridge", "inbox.txt"), "a", encoding="utf-8", newline="\n") as f:
                f.write(line)
        log("-> %s %s%s" % (kind, speaker + ": " if speaker else "", text))

    def schedule(self, delay, fn):
        delay = delay * self.cfg["delay_scale"]
        with self.sched_cv:
            self.sched_seq += 1
            heapq.heappush(self.sched, (now() + delay, self.sched_seq, fn))
            self.sched_cv.notify()

    def say_sys(self, text):
        for chunk in self.wrap(text):
            self.raw_emit("sys", "", chunk)

    @staticmethod
    def wrap(text, width=100):
        import textwrap
        return textwrap.wrap(ascii_chat(text), width) or []

    def beat_gap(self, lines, i, gap):
        """v4.2.5: a spoken line and its paired action from the same reply follow each other closely."""
        if i > 0 and isinstance(lines[i], narration.Action) != isinstance(lines[i - 1], narration.Action):
            try:
                return float(self.cfg.get("beat_pair_gap_seconds", 0.8))
            except (TypeError, ValueError):
                return 0.8
        return gap

    def speak(self, member_name, text, gap=None, is_member=True):
        """Queue a line to appear after the current speech finishes."""
        cfgd = self.cfg
        base = max(now(), self.speech_end)
        gap = cfgd["reply_delay_seconds"] if gap is None else gap
        t = base + gap * cfgd["delay_scale"]
        self.speech_end = t
        if is_member and getattr(self, "party", None) and not isinstance(text, narration.Action):
            self.vitals().warned.update(awareness.condition_keys(text, member_name, self.player, self.party or []))
        kind = "party" if is_member else "say"
        if isinstance(text, narration.Action):
            kind = text.kind
        with self.sched_cv:
            self.sched_seq += 1
            heapq.heappush(self.sched, (t, self.sched_seq, lambda: self.raw_emit(kind, member_name, text)))
            self.sched_cv.notify()
        return t

    # ---- member helpers
    @staticmethod
    def norm_party_name(n):
        """Party-list / entity name -> comparable name: drop chat colour bytes, bracket tags, edge punctuation, lowercase."""
        n = str(n or "")
        n = re.sub(r"[\x00-\x1f\x7f-\xff]", "", n)
        n = re.sub(r"[\[<({][^\]>)}]*[\]>)}]", " ", n)
        return n.strip(" \t.:*'-_!?").lower()

    def presence_required(self):
        return bool(self.cfg.get("require_in_party", True))

    def is_present(self, m):
        """v3.2: a squad mate is present only while it is in the party list reported by the addon.
        The roster synced from Forever (forever_sync) never implies presence. Unknown party = nobody present."""
        if not self.presence_required():
            return True
        if not self.party_seen and not self.party:
            return False
        have = {self.norm_party_name(p) for p in (self.party or [])}
        have.discard("")
        names = {self.norm_party_name(m.name)} | {self.norm_party_name(a) for a in m.aliases}
        names.discard("")
        if names & have:
            return True
        for h in have:      # tolerate a short suffix/prefix on the in-game name
            for n in names:
                if len(n) >= 3 and (h.startswith(n) or h.endswith(n)) and len(h) - len(n) <= 3:
                    return True
        return False

    def is_squad_speaker(self, name):
        n = self.norm_party_name(name)
        if not n:
            return None
        for m in self.members:
            if n == self.norm_party_name(m.name) or n in {self.norm_party_name(a) for a in m.aliases}:
                return m
        return None

    @staticmethod
    def is_template(m):
        # still an unfilled placeholder: renamed/filled sheets are real members
        return bool(re.match(r"^slot\d+name(\s*\(off\))?$", str(m.name).strip(), re.I))

    def active_members(self):
        return [m for m in self.members if m.enabled and not self.is_template(m) and self.is_present(m)]

    def find_member(self, name, include_disabled=True):
        n = name.lower().strip()
        for m in self.members:
            if (include_disabled or m.enabled) and (n in m.aliases or n == os.path.splitext(os.path.basename(m.path))[0].lower()):
                return m
        return None

    def addressed(self, text, target=None):
        found = []
        if target:
            m = self.find_member(target, False)
            if m:
                found.append(m)
        low = text.lower()
        for m in self.active_members():
            if m in found:
                continue
            if any(re.search(r"\b" + re.escape(a) + r"\b", low) for a in m.aliases if a):
                found.append(m)
        return found

    def ambient_p(self, m, text, event_mult=1.0):
        """Chance this member speaks up unprompted."""
        if m.talk <= 0:
            return 0.0
        base = self.cfg["chance"] / 100.0
        return clamp(base * (m.talk / 50.0) * m.interest_factor(text, self.cfg) * event_mult, 0.0, 0.95)

    # ---- talk style
    def style_for(self, m):
        st = norm_style(getattr(m, "style", None)) or norm_style(m.data.get("style"))
        return st or norm_style(self.cfg.get("style"), "fantasy")

    def set_member_style(self, m, style, why):
        if isinstance(m, Guest):
            m.style = style
        else:
            m.data["style"] = style
            m.save()
        self.log_nudge("%s style -> %s (%s)" % (m.name, style, why))

    # ---- guests
    def gcfg(self):
        return self.cfg["guests"]

    def write_track(self):
        try:
            names = sorted(g.name for g in self.guests.values())
            with open(P("bridge", "track.txt"), "w", encoding="utf-8", newline="\n") as f:
                f.write("".join(n + "\n" for n in names))
            self.raw_emit("track", "", "update")
        except Exception as e:
            log("!! could not write track.txt: %s" % e)

    def find_guest_sheet(self, name):
        n = name.lower().strip()
        generic = None
        for sh in self.guest_sheets:
            if sh.generic:
                generic = generic or sh
                continue
            if n in sh.names and sh.zone_ok(self.zone_name, self.zone_id):
                return sh, False
        return generic, True

    def is_known_name(self, name):
        n = name.lower()
        if n == self.player.lower() or any(n == p.lower() for p in self.party):
            return True
        return any(n in m.aliases for m in self.members)

    def active_guests(self):
        if not self.gcfg()["enabled"]:
            return []
        return [g for g in self.guests.values() if g.enabled]

    def add_guest(self, name, how="talk", idx=None, manual=False, quiet=False, greet=True):
        name = ascii_chat(name).strip()
        if not name or not self.gcfg()["enabled"] or self.is_known_name(name):
            return None
        key = name.lower()
        if key in self.guests:
            g = self.guests[key]
            g.last_touch = now()
            if idx is not None:
                g.idx = idx
            return g
        sheet, generic = self.find_guest_sheet(name)
        if sheet is not None and not sheet.enabled:
            return None
        if generic and not self.gcfg()["generic_enabled"]:
            return None
        if sheet is None and generic:
            return None
        if len(self.guests) >= int(self.gcfg()["max_active"]):
            oldest = min(self.guests.values(), key=lambda g: g.last_touch)
            self.drop_guest(oldest.name, "limit", quiet=True)
        g = Guest(name, sheet, generic)
        g.idx, g.manual = idx, manual
        self.guests[key] = g
        self.write_track()
        log("guest joined: %s (%s%s)" % (name, how, ", generic" if generic else ""))
        if not quiet:
            self.mem.add("EVENT", "%s talked with %s." % (self.player, name) if how != "manual" else "%s is nearby." % name,
                         float(self.gcfg()["w_guest_with_player"]), False, "guest")
        if greet and self.gcfg()["greet_on_join"] and self.mode() != "script" and g.talk > 0 and (g.special or how == "manual" or self.rng.random() < 0.5):
            self.guest_say(g, "%s just came to talk to you. Greet %s briefly." % (self.player, self.player), player_involved=True)
        return g

    def drop_guest(self, name, why, quiet=False):
        g = self.guests.pop(name.lower(), None)
        if g is None:
            return False
        self.write_track()
        log("guest left: %s (%s)" % (g.name, why))
        return True

    def drop_all_guests(self, why):
        if self.guests:
            self.guests.clear()
            self.write_track()
            log("all guests left (%s)" % why)

    def guest_weight(self, g, player_involved):
        gc = self.gcfg()
        if g.story and player_involved:
            return self.w("w_reply_to_player"), True
        return float(gc["w_guest_with_player"] if player_involved else gc["w_guest"]), False

    def guest_say(self, g, situation, player_involved, emote=False):
        if self.mode() == "script":
            return None
        raw = self.llm.chat(self.build_messages(g, situation, listener=self.player if player_involved else None))
        lines = self.clean_reply(g, raw, responder_only=emote)
        if player_involved and (self._is_parroted_reply(g, lines) == "example" or (not emote and self._action_only(lines))):
            log("(guest %s: example copy or action-only reply to player; retrying)" % g.name)
            raw2 = self.llm.chat(self.build_messages(g, situation + " Answer %s directly with a short SPOKEN sentence in your own fresh words." % self.player, listener=self.player))
            lines2 = self.clean_reply(g, raw2, responder_only=emote)
            if lines2 and self._is_parroted_reply(g, lines2) != "example" and not self._action_only(lines2):
                lines = lines2
            elif self._is_parroted_reply(g, lines) == "example":
                lines = []
        if emote:
            lines = self.emote_response(lines)
        if not lines:
            return None
        w, canon = self.guest_weight(g, player_involved)
        for i, l in enumerate(lines):
            self.speak(g.name, l, gap=self.beat_gap(lines, i, self.cfg["reply_delay_seconds"] + (0.04 * len(l)) + (1.5 if i else 0.0)), is_member=False)
            self.mem.add(g.name, l, w, canon, "guest")
        g.last_touch = now()
        return lines

    def addressed_guests(self, text):
        low = text.lower()
        return [g for g in self.active_guests() if re.search(r"\b" + re.escape(g.name.lower()) + r"\b", low)]

    def guest_named_in(self, text):
        """Names of guests (by sheet) the player mentions, even if not active yet."""
        low = text.lower()
        out = []
        for sh in self.guest_sheets:
            if sh.generic or not sh.enabled or not sh.zone_ok(self.zone_name, self.zone_id):
                continue
            for n in [x for x in sh.data.get("names", [])] + ([sh.data["name"]] if sh.data.get("name") else []):
                n = str(n)
                if re.search(r"\b" + re.escape(n.lower()) + r"\b", low):
                    out.append(n)
        return out

    def guest_reply_to_player(self, text, targets):
        last = None
        for g in targets[:2]:
            g.last_touch = now()
            lines = self.guest_say(g, '%s says to you: "%s"' % (self.player, text), True)
            if lines:
                last = (g, lines[-1])
        return last

    def guest_chime(self, text, exclude=()):
        pool = []
        for g in self.active_guests():
            if g in exclude or g.talk <= 0:
                continue
            p = clamp(self.gcfg()["chime_chance"] / 100.0 * (g.talk / 50.0) * g.interest_factor(text, self.cfg) * (1.3 if g.special else 1.0), 0, 0.9)
            if self.rng.random() < p:
                pool.append((g, p))
        if pool:
            g = self.weighted_pick(pool)
            self.guest_say(g, 'You overheard the party talking: "%s". Add one short remark if you have something to say.' % text, False)

    def on_guestdist(self, ev):
        rng_ = float(self.gcfg()["range_yalms"])
        for item in ev.get("list") or []:
            name, _, d = str(item).rpartition("|")
            g = self.guests.get(name.lower())
            if g is None:
                continue
            try:
                dist = float(d)
            except ValueError:
                continue
            if dist < 0:
                self.drop_guest(g.name, "gone")
            else:
                g.dist = dist
                if dist > rng_ and not g.manual:
                    self.drop_guest(g.name, "out of range (%.1f yalms)" % dist)
                elif dist > rng_ * 2:
                    self.drop_guest(g.name, "far away")

    def guest_timeout_tick(self):
        tmo = float(self.gcfg()["timeout_seconds"])
        if tmo <= 0:
            return
        for g in list(self.guests.values()):
            if g.dist is None and now() - g.last_touch > tmo:
                self.drop_guest(g.name, "timeout")

    # ---- LLM prompt
    def era_rules(self, m):
        c = self.cfg
        if narration.options(c)["enabled"]:
            narr_rule = "Write speech as plain text. Optionally include one brief action in *asterisks*, with names in the third person, never I or you inside the action."
        else:
            narr_rule = "Spoken dialogue only: no asterisks, no stage directions, no action narration."
        if getattr(m, "is_guest", False):
            return (
                "You are %s, an NPC in Vana'diel (Final Fantasy XI, 75-level era) whom %s, an adventurer, has stopped to talk with. "
                "You are a real person in that world. Never mention games, AI, models, prompts, servers or being a character. Reply ONLY as %s: "
                "one or two SHORT spoken lines (each under %d characters), plain text, no quotes, no emoji or speech prefix. %s "
                "Do not speak for anyone else. Do not invent new named people, places or plot events: only use what is in WORLD, STORY and NOTES. "
                "If you truly have nothing to add, reply with exactly: ..."
            ) % (m.name, self.player, m.name, c["max_reply_chars"], narr_rule)
        return (
            "You are %s, a member of %s's adventuring party in Vana'diel (Final Fantasy XI, 75-level era: base game, Rise of the Zilart, "
            "Chains of Promathia, Treasures of Aht Urhgan only). You are a real person in that world. Never mention games, AI, models, prompts, "
            "servers or being a character. Reply ONLY as %s: ONE or TWO complete sentences, each short (under %d characters), plain text, no quotes, "
            "no emoji or speech prefix. %s Always finish your thought: end every sentence with . ! or ? and never "
            "trail off or end with an ellipsis. Do not speak for anyone else. Do not invent new named people, places, "
            "bosses or plot events: only use what is in WORLD, STORY and NOTES. Lines marked as banter are idle flavor and are never plot. "
            "Only the people listed as PRESENT can hear you; anyone listed as away is not here. "
            "Answer what %s actually said, directly and in the moment: a greeting gets a greeting back, and a casual question "
            "(how are you, what are you doing) gets a plain personal answer. Do not drift into dramatic talk about journeys, "
            "battles or the road ahead unless %s brought it up. "
            "If you truly have nothing to add, reply with exactly: ..."
        ) % (m.name, self.player, m.name, c["max_reply_chars"], narr_rule, self.player, self.player)

    def forever_greeting(self, kind, who):
        """Say a member's Forever greeting line (level up / knocked out / called), tokens filled. Only for synced members."""
        try:
            if not self.fsync or not self.fsync.cfg.get("greetings_as_lines", True) or not self.enabled:
                return
            m = self.find_member(str(who or ""))
            if not m or not m.enabled or m.talk <= 0 or self.is_template(m) or not self.is_present(m):
                return
            lines = (m.data.get("greetings") or {}).get(kind) or []
            if not lines:
                return
            last = self.greet_last.get(m.name.lower(), 0)
            if now() - last < 20:
                return
            self.greet_last[m.name.lower()] = now()
            txt = fsync_mod.fill_tokens(self.rng.choice(lines), self.player, self.zone_name or "", str(m.data.get("job", "")).split("/")[0])
            if txt.strip():
                self.speak(m.name, txt.strip())
        except Exception as e:
            log("!! greeting failed: %s" % e)

    def forever_live(self, info):
        """Live party-list jobs/levels from the addon override the backup's levels."""
        if not self.fsync or not isinstance(info, list):
            return
        changed = False
        for e in info:
            if not isinstance(e, dict) or not e.get("name"):
                continue
            d = {}
            try:
                if e.get("level"):
                    d["level"] = int(e["level"])
            except (TypeError, ValueError):
                pass
            if e.get("job"):
                d["job"] = str(e["job"]) + ("/" + str(e["sjob"]) if e.get("sjob") else "")
            if d and self.fsync.live.get(str(e["name"]).lower()) != d:
                self.fsync.live[str(e["name"]).lower()] = d
                changed = True
        if changed:
            self.forever_sync_now("party list levels")

    def native_active(self):
        return bool(self.fsync and self.fsync.owns_party() and self.fsync.cfg.get("respect_native_ai_chat", True))

    def party_step_aside(self):
        """Do not put a squad mate's line in party chat. Forever 0.4.22 already does that."""
        return self.native_active()

    def native_say_line(self, ev):
        """A party or say line from a squad mate while Forever owns party chat.

        Forever 0.4.22 prints mate lines in party chat (the sidecar writes SAY, the server shows it as party).
        Remember it, and never treat it as the player talking.
        """
        if not self.party_step_aside() or ev.get("self") or ev.get("ch") not in ("say", "party"):
            return False
        who = str(ev.get("who", ""))
        if not who or not self.find_member(who, True):
            return False
        self.native_lines.append((now(), who.lower(), ascii_chat(ev.get("text", "")).strip().lower()))
        self.native_last = now()
        log("(Forever AI chat) %s: %s" % (who, ev.get("text", "")))
        return True

    def native_dup(self, speaker, text):
        if not self.native_active():
            return False
        win = float(self.fsync.cfg.get("native_dedupe_seconds", 25))
        t = now()
        self.native_lines = [x for x in self.native_lines if t - x[0] < win]
        low = ascii_chat(text).strip().lower()
        return any(sp == str(speaker).lower() and tx == low for _, sp, tx in self.native_lines)

    def forever_root(self):
        if self.packs is not None and getattr(self.packs, "root", None):
            return self.packs.root
        if packs_mod:
            try:
                return packs_mod.find_install_root(HOME, (self.cfg.get("packs") or {}).get("install_root", ""))
            except Exception:
                return None
        return None

    def forever_sync_now(self, why=""):
        if not self.fsync:
            return
        try:
            if self.fsync.sync(self.members):
                self.flush_dirty()
                self.members = load_members()
                log("forever_sync: sheets refreshed%s" % (" (%s)" % why if why else ""))
        except Exception as e:
            log("!! forever_sync failed: %s" % e)

    def forever_tick(self):
        if not self.fsync or not self.fsync.cfg.get("enabled", True):
            return
        t = now()
        if t - self.fsync.last_poll < float(self.fsync.cfg.get("poll_seconds", 15)):
            return
        self.fsync.last_poll = t
        try:
            if self.fsync.changed():
                self.forever_sync_now("file change")
        except Exception as e:
            log("!! forever_sync poll failed: %s" % e)

    def ambient_deferred(self):
        return bool(self.fsync and self.fsync.defer_ambient())

    def world_text(self):
        """story/world.md with the sections of inactive content packs removed, plus lore from active packs."""
        txt = read_text(P("story", "world.md"))
        if packs_mod:
            txt = packs_mod.filter_world(txt, lambda pid: bool(self.packs and self.packs.active(pid)))
        if self.packs:
            for extra in self.packs.lore_texts():
                txt = txt.rstrip() + "\n" + extra + "\n"
        return txt

    def pack_runtime(self, zone_name=None, npc_name=None):
        if not self.packs:
            return
        try:
            new = self.packs.runtime_check(zone_name, npc_name)
        except Exception as e:
            log("!! pack runtime check failed: %s" % e)
            return
        if new:
            self.apply_packs()
            for pid in new:
                log("content pack '%s' turned on: %s" % (pid, self.packs.packs[pid].reason))

    def apply_packs(self):
        """Re-read the things that depend on which packs are active."""
        self.guest_sheets = load_guest_sheets()
        self.scenes = parse_scripts()
        if self.engine is not None:
            try:
                self.engine.data.apply_extra(self.packs.ws_extra() if self.packs else [])
            except Exception as e:
                log("!! pack weapon skills not applied: %s" % e)

    def present_names(self):
        """Display names of everyone present right now (player first), from the addon's party list."""
        names = []
        for p in (self.party or []):
            n = re.sub(r"[\x00-\x1f\x7f-\xff]", "", str(p)).strip()
            if n and n not in names:
                names.append(n)
        if not names:
            names = [self.player] + [x.name for x in self.active_members()]
        return names

    def absent_members(self):
        """v3.4: squad mates (real sheets) who are NOT in the party right now."""
        pres = {self.norm_party_name(n) for n in self.present_names()}
        return [x for x in self.members if x.enabled and not self.is_template(x) and not self.is_present(x)
                and self.norm_party_name(x.name) not in pres]

    def who_label(self, who):
        sm = self.is_squad_speaker(who)
        if sm is not None and sm in self.absent_members():
            return "%s (away now)" % sm.name
        return who

    def presence_block(self, m):
        pres = []
        for n in self.present_names():
            tag = " (you)" if self.norm_party_name(n) == self.norm_party_name(m.name) else (" (the player)" if self.norm_party_name(n) == self.norm_party_name(self.player) else "")
            pres.append(n + tag)
        if not any(self.norm_party_name(m.name) == self.norm_party_name(n) for n in self.present_names()):
            pres.append(m.name + " (you)")
        s_ = "PRESENT RIGHT NOW (the only people who can hear you): %s." % ", ".join(pres)
        ab = [x.name for x in self.absent_members() if x is not m]
        if ab:
            s_ += ("\nNOT WITH THE PARTY RIGHT NOW: %s. They are away: they cannot hear you or answer. You may remember them or wish they were here, "
                   "but never speak to them, call to them, give them orders, or say or suggest they are here." % ", ".join(ab))
        return s_

    def build_messages(self, m, situation, topics=False, listener=None, utterance=""):
        messages, _, _ = self._compose_messages(m, situation, topics, listener, utterance)
        return messages

    _STORY_ASK = re.compile(r"\b(?:quests?|missions?|objectives?|story so far|recap|current goal|"
                            r"where (?:are we headed|to next)|what(?:'s| is) (?:our|the) plan|what (?:do we do|is) next)\b", re.I)
    _COUNT_ASK = re.compile(r"\b(?:tall(?:y|ies)|notebook|kill count|how many (?:kills|have we killed)|"
                            r"(?:what(?:'s| is)|check) (?:our|the) count)\b", re.I)

    def scouting_question(self, text):
        # "Where are we on the quest?" and "how close are we as friends?"
        # do not request a location or distance report.
        topic = re.sub(r"\bwhere are we (?:on|with|in)\b|\bhow close (?:are we|are you and i) (?:as|to being)\b",
                       "", text, flags=re.I)
        return bool(awareness.TOPIC.search(topic) or any(
            re.search(r"\b" + re.escape(x.name) + r"\b", text, re.I)
            for x in getattr(self, "sightings", ()) if x.name))

    def _compose_messages(self, m, situation, topics, listener, utterance):
        favor = ""
        d = m.data
        mc = self.cfg["memory"]
        # A direct turn starts with the conversation. Opt into each source
        # separately, so scouting doesn't bring in a notebook or quest recap.
        direct = bool(listener and utterance and not getattr(m, "is_guest", False))
        checkin = bool(direct and tk_mod and listener == self.player and tk_mod.is_checkin(utterance))
        story = not direct or (not checkin and bool(self._STORY_ASK.search(utterance)))
        scouting = direct and not checkin and self.scouting_question(utterance)
        counting = direct and not checkin and self._COUNT_ASK.search(utterance)
        world = self.world_text() if story else ""
        altonis_on = bool(self.packs and self.packs.active("altonis")) if getattr(self, "packs", None) else False
        if altonis_on and story:
            world = self.filter_altonis_world(world)
        world = world[: int(mc["world_chars"])]
        recap = awareness.past_only(self.mem.recap_text()) if story else ""
        notes = self.mem.notes_text() if story else ""
        if checkin:
            important, banter = [], []
        elif direct and isinstance(self.mem, Memory):
            important, banter = self.mem.conversation(m.name, listener, utterance), []
        elif listener and isinstance(self.mem, Memory):
            important, banter = self.mem.context(self.who_label, personal=True)
        else:
            important, banter = self.mem.context(self.who_label)
        # Keep the player's own words. A companion's old warning is not a new observation.
        def current_lines(rows):
            return [row for row in rows if row.startswith((self.player or "") + ":") or
                    awareness.past_only(row) == row.strip()]
        important, banter = current_lines(important), current_lines(banter)
        mood = mood_label(m.talk)
        def _fp(val):
            s = str(val or "").strip()
            if s and self.player:
                s = re.sub(r"\{(?:player|master)\}", self.player, s, flags=re.I)
            return s

        def _rows(val):
            if isinstance(val, dict):
                return ["%s: %s" % (_fp(k), _fp(v)) for k, v in val.items() if str(v).strip()]
            if isinstance(val, list):
                return [_fp(x) for x in val if str(x).strip()]
            return [row.strip() for row in _fp(val).splitlines() if row.strip()]

        pers = _fp(d.get("personality", ""))
        quirk = _fp(d.get("quirk", ""))
        goal = _fp(d.get("goal", ""))
        fear = _fp(d.get("fear", ""))
        backstory = _fp(d.get("backstory", ""))
        # Forever sync writes the active local override into story_hooks.
        # Older sheets can still have a stale stock hooks array.
        hook_rows = _rows(d.get("story_hooks") or d.get("hooks"))
        rel_rows = _rows(d.get("relationships"))
        hooks = "; ".join(hook_rows)
        rels = "; ".join(rel_rows)
        voice = _fp(d.get("speech_style") or d.get("voice"))
        if pers and not any((quirk, goal, fear, backstory, hooks, rels)):
            _lbls = ("Quirk", "Goal", "Fear", "Backstory", "Story hooks", "Relationships")
            _m = re.split(r"\s+(?=(?:Quirk|Goal|Fear|Backstory|Story hooks|Relationships):)", pers, flags=re.I)
            if len(_m) > 1:
                pers = _m[0].strip()
                for _seg in _m[1:]:
                    _k, _, _v = _seg.partition(":")
                    _kl, _v = _k.strip().lower(), _v.strip()
                    if _kl == "quirk" and not quirk:
                        quirk = _v
                    elif _kl == "goal" and not goal:
                        goal = _v
                    elif _kl == "fear" and not fear:
                        fear = _v
                    elif _kl == "backstory" and not backstory:
                        backstory = _v
                    elif _kl == "story hooks" and not hooks:
                        hooks = _v
                    elif _kl == "relationships" and not rels:
                        rels = _v

        sheet = [
            "CHARACTER: %s, %s %s, role: %s." % (m.name, d.get("race", ""), d.get("job", ""), d.get("role", "")),
        ]
        if pers:
            sheet.append("PERSONALITY: %s" % pers)
        # Keep the mate's temperament, voice and relationship. A casual hello
        # doesn't call for a new incident to illustrate a history or story hook.
        if quirk and not checkin:
            sheet.append("QUIRK: %s" % quirk)
        if story:
            if goal:
                sheet.append("GOAL: %s" % goal)
            if fear:
                sheet.append("FEAR: %s" % fear)
            if backstory:
                sheet.append("BACKSTORY: %s" % backstory)
            if hooks:
                sheet.append("HOOKS: %s" % hooks)
        if direct and tk_mod:
            rels = tk_mod.relationship_for(rel_rows or rels.splitlines(), listener)
            if rels:
                rels = listener + ": " + rels
        if rels:
            sheet.append("RELATIONSHIPS: %s" % rels)
        if story and any((quirk, goal, fear, backstory, hooks, rels)):
            sheet.append("Draw naturally on your backstory, quirks, hooks, and relationships when it fits the moment.")
        if voice:
            sheet.append("Speech style: %s" % voice)
        if d.get("alignment"):
            sheet.append("Alignment: " + _fp(d["alignment"]))
        if d.get("likes") or d.get("dislikes"):
            sheet.append("Likes: %s. Dislikes: %s." % (", ".join(_fp(x) for x in d.get("likes", [])), ", ".join(_fp(x) for x in d.get("dislikes", []))))
        sheet.extend([
            m.describe_interests(),
            "Current mood: %s (%s)." % (mood, {"silent": "says almost nothing", "quiet": "terse, few words",
                                               "normal": "natural", "chatty": "talkative, a bit more animated"}[mood]),
            "Use your own fresh words for every reply. Never recite catchphrases or stock lines.",
        ])
        style = self.style_for(m)
        sheet.append(STYLE_GUIDE[style])
        sheet.append("Keep the tone of that talk style, but always phrase replies yourself.")
        presence = self.presence_block(m)
        canon = self.director.canon_block() if self.director and story else ""
        system = self.era_rules(m) + "\n\n" + "\n".join(x for x in sheet if x.strip())
        if story:
            system += "\n\nWORLD:\n" + world + ("\n\n" + canon if canon else "")
            system += "\n\nSTORY SO FAR:\n" + (recap or "(the story has just begun)")
        system += ("\n\nNOTES (canon):\n" + notes if notes else "") + "\n\n" + presence
        loc = self.zone_name or "unknown"
        if story and topics and self.director:
            prog = self.director.progress_block()
            if prog:
                system += "\n\n" + prog
            loc = self.director.zone_block(self.zone_name or "", self.weather_id, self.vtime) or loc
        user = presence + "\n"
        if story:
            user += "\n(%s is the player's character: %s)\n%s\n%s\n" % (
                self.player, self.player_info, self.pronoun_line(),
                ("LOCATION: " + loc) if not loc.startswith("ZONE:") else loc)
            obj = self.objective_line()
            if obj:
                user += obj + "\n"
            if altonis_on:
                user += "ALTONIS:\n" + self.altonis_guidance() + "\n"
        if not direct or scouting:
            user += "\n" + self.awareness_block(m, utterance, not direct or bool(counting)) + "\n"
        elif counting and getattr(self, "tallies", None) and self.tallies_enabled():
            user += "\n" + self.tallies.prompt_block(m.name) + "\n"
        fire = None if checkin or getattr(m, "is_guest", False) else self.camp_inside()
        if fire and getattr(self._tl, "at_station", False):
            user += "\n" + camp_mod.work_facts(fire, self.player, m.name) + "\n"
        elif fire:
            user += ("\n" + (camp_mod.short_fact(fire, self.player, m.name, [x.name for x in self.active_members()]) if direct else
                             camp_mod.facts(fire, self.player, m.name, [x.name for x in self.active_members()])) + "\n")
        tone, gesture, mood_hint = None, "", ""
        if listener and tk_mod and not getattr(m, "is_guest", False):
            prev = getattr(self, "_social_turn", None)
            previous = ""
            if prev and prev[:2] == (m.name, listener) and 0 <= now() - prev[2] <= 90:
                previous = prev[3]
            turn = getattr(self, "_gesture_turn", None)
            if listener == self.player:
                if turn and turn[0] == m.name and utterance.startswith(listener + " "):
                    gesture = turn[1]
                elif self.gesture_followup(m, utterance):
                    mood_hint = self._gesture_mood(utterance)
            relation = tk_mod.relationship_for(rel_rows or rels.splitlines(), listener)
            preferences = " ".join("dislikes " + _fp(item) for item in (d.get("dislikes") or []))
            tone = tk_mod.social_turn(utterance, relation, pers + " " + preferences, voice, previous, gesture, mood_hint)
            if (listener == self.player and isinstance(self.mem, Memory) and not gesture and
                    tone.intent in ("", "play", "ease") and not getattr(self, "_in_group", False)):
                last = self.mem.last_direct(m.name, listener, utterance)
                subject, cue = tk_mod.answer_subject(last, utterance, listener)
                if subject:
                    tone = tone._replace(subject=subject, cue=cue)
        if important and not (tone and tone.intent == "stop"):
            recent = important
            if tone and tone.intent in ("play", "check", "ease"):
                # Keep the immediate response, including its gesture. Long histories
                # otherwise bring closed topics back into short social exchanges.
                recent = important[-4:]
            user += "RECENT (important):\n" + "\n".join(recent) + "\n"
        if banter and not listener:
            user += "BACKGROUND BANTER (flavor only, not plot):\n" + "\n".join(banter) + "\n"
        user += "\nNOW: %s\n" % situation
        if tone is not None:
            # Context text is already weighted and formatted by Memory.context.
            participants = {m.name.casefold(), listener.casefold()}
            exchange = [row.partition(":")[2].strip() for row in important
                        if row.partition(":")[0].casefold() in participants]
            if exchange and exchange[-1] == utterance:
                exchange.pop()
            focus, favor = tk_mod.dialogue_focus(m.name, listener, utterance, exchange,
                                           rel_rows or rels.splitlines(), hook_rows or hooks.splitlines(),
                                           voice, self.zone_name, backstory, tone)
            # Laughter can answer a price joke without repeating the item.
            # Reuse just the verified favor for this reaction, never another mate's.
            if (previous == "joke" and gesture == "laugh" and tone.intent == "play"
                    and not favor and len(prev) > 4 and prev[4]):
                favor = prev[4]
                focus += " They are laughing at the joke you shared. That favor was free and settled."
            if tone.subject:
                # The character sheet already carries the voice and relationship.
                # A short answer needs the speaker roles more than a general joke cue.
                focus = tone.cue
            elif tone.intent in ("play", "check", "ease"):
                if mood_hint and tone.intent == "play":
                    focus += " After that %s, they are teasing YOU about being %s." % (turn[1], mood_hint)
                if gesture:
                    focus += " A small reaction to their %s can say enough." % gesture
                focus += (" Stay with %s in this moment. One short line about what just happened between you. "
                          "Use I when talking about yourself." % listener)
            user += ("\n" if tone.subject else "\nTHIS EXCHANGE:\n") + focus + "\n"
        if scouting:
            user += ("Answer the question in one short spoken sentence. Use the location words given or your role's specific "
                     "tactic. You cannot tell direction, intentions, movement or current HP. No extra mechanics.\n")
        if checkin:
            user += ("%s wants to hear how YOU, %s, are doing. Give a very short first-person reply to %s. "
                     "Start with I or I'm. Just your mood or how it feels to see them. Use your own voice. "
                     "Skip explanations, activities, plans and events.\n"
                     % (listener, m.name, listener))
        elif direct and not (tone and tone.subject) and not (story or scouting or counting or re.search(r"\b(?:hp|mp|health|healing|hurt|injured)\b", utterance, re.I)):
            if tk_mod:
                user += tk_mod.personal_cue(utterance, listener) + "\n"
            user += "Stay on this subject. Leave plans and other business for later.\n"
        elif not (tone and tone.subject):
            user += self.vitals().prompt(now()) + "\n"
        user += "Reply as %s:" % m.name
        return [{"role": "system", "content": system}, {"role": "user", "content": user}], favor, tone


    # ---- v4.2.8: nearby mob awareness + squad notebook tallies
    MOB_RULE = ("MOBS: Only mention or react to monsters that are listed under 'Nearby mobs', that the party is fighting right now, "
                "or that were just defeated. Never invent monsters or name a monster that is not there. A quest or mission title "
                "(for example 'Lure of the Wildcat') is a name, not a creature.")

    def vitals(self):
        if not hasattr(self, "_vitals"):
            self._vitals = awareness.PartyVitals()
        return self._vitals

    def nearby_radius(self):
        try:
            r = int(float(self.cfg.get("nearby_mobs_radius", 35)))
        except (TypeError, ValueError):
            r = 35
        return max(10, min(40, r))

    def reset_nearby(self):
        if isinstance(getattr(self, "mem", None), Memory):
            self.mem.last_callout = None
        self.nearby_mobs = None
        self.nearby_mobs_t = 0.
        self.nearby_mobs_radius = None
        self.nearby_scan = ""
        self.nearby_battle = None
        self.sightings = []
        self.encounters = awareness.Encounters()

    def nearby_ttl(self):
        try:
            return max(1., min(60., float(self.cfg.get("nearby_mobs_stale_seconds", 20))))
        except (TypeError, ValueError):
            return 20.

    def on_nearby_mobs(self, ev):
        if not self.cfg.get("nearby_mobs_enabled", True):
            self.reset_nearby()
            return
        if not hasattr(self, "encounters"):
            self.reset_nearby()
        modern = "scan" in ev
        if ev.get("zone", self.zone_id) != self.zone_id or (modern and not ev.get("zone")):
            return
        t = now()
        try:
            stamp = float(ev.get("ts", t))
            radius = min(self.nearby_radius(), max(10, int(ev.get("radius", self.nearby_radius()))))
            level = int(ev.get("level") or self.player_level or 0)
        except (TypeError, ValueError, OverflowError):
            return
        if not -1 <= t - stamp <= self.nearby_ttl() or stamp < self.nearby_mobs_t:
            return
        self.nearby_mobs_t, self.nearby_mobs_radius = stamp, radius
        self.nearby_scan = ("%s %s" % (ev.get("scan", "legacy"), ev.get("diag", ""))).strip()
        self.sightings, self.nearby_mobs = [], None
        self.nearby_battle = ev["state"] == "battle" if ev.get("state") in ("battle", "idle") else None
        if not modern:
            # Old clients send species totals only. Empty legacy scans have no health indicator.
            rows = []
            for row in ev.get("mobs") or []:
                try:
                    if isinstance(row, dict):
                        name, count, dist = row["name"], row.get("count", 1), row["min_dist"]
                    else:
                        name, count, dist = row.split("|")
                    name = ascii_chat(name).strip()
                    if name and 0 <= float(dist) <= radius and int(count) > 0:
                        rows.append(dict(name=name, count=int(count), min_dist=float(dist)))
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                    continue
            self.nearby_mobs = sorted(rows, key=lambda x: x["min_dist"])[:10] or None
            return
        if ev["scan"] not in ("ok", "partial") or not isinstance(ev.get("mobs"), list):
            return
        ranges = awareness.level_ranges(self.forever_root(), self.zone_name) if ev["mobs"] else {}
        self.sightings = awareness.read_sightings(ev, self.zone_id, radius, ranges, level)
        groups = {}
        for item in self.sightings:
            if not item.landmark:
                group = groups.setdefault(item.name, dict(name=item.name, count=0, min_dist=item.distance))
                group["count"] += 1
        if not groups and (ev["scan"] != "ok" or ev["mobs"]):
            if not self.sightings:
                return
            # A measured landmark remains useful even when mob reads failed.
            if not self.nearby_scan.startswith("partial"):
                self.nearby_scan = "partial " + self.nearby_scan
        self.nearby_mobs = list(groups.values())[:10]
        candidates = self.encounters.update(self.sightings, t)
        if candidates and t - stamp <= 3:
            self.react_nearby(candidates, t, ev.get("state") == "battle")

    def react_nearby(self, candidates, t, battle):
        if (not self.enabled or not self.cfg.get("nearby_reactions_enabled", True)
                or getattr(self, "cs_active", False) or not self.ai_allowed()
                or self.party_step_aside() or self.ambient_deferred()
                or any(x.get("batch") or (x.get("goal") or {}).get("state") == "pending"
                       for x in getattr(getattr(self, "tallies", None), "tallies", ()))
                or self.speech_end > t or (getattr(self, "events", None) and not self.events.empty())):
            return
        try:
            cooldown = max(10., float(self.cfg.get("nearby_reaction_cooldown_seconds", 75)))
        except (TypeError, ValueError):
            cooldown = 75.
        quiet = (battle or self.in_conversation() or t - self.last_player_t < 15 or t - self.last_ambient < self.cfg["ambient_cooldown_seconds"]
                 or t - getattr(self, "last_sighting", 0) < cooldown)
        # Serious incoming attacks have a separate limit so a landmark cannot mask them.
        choices = [x for x in candidates if (x.urgent and t - getattr(self, "last_warning", 0) >= 25)
                   or (not x.urgent and not quiet)]
        if not choices:
            return
        item = max(choices, key=lambda x: (x.urgent, x.probability(.35), -x.distance))
        pool = []
        for m in self.active_members():
            if m.talk > 0:
                weight = m.talk * m.interest_factor(item.name, self.cfg)
                if item.danger == "high" and awareness.role(m) == "tank":
                    weight *= 1.6
                pool.append((m, weight))
        if not pool or self.rng.random() >= item.probability(float(self.cfg["chance"]) / 100):
            return
        m = self.weighted_pick(pool)
        remark = awareness.callout(m, item, self.rng)
        self.raw_emit("party", m.name, remark)
        if isinstance(self.mem, Memory):
            # Ephemeral, never added to the recap or permanent session history.
            self.mem.last_callout = Entry(m.name, remark, 0, False, "reaction")
        self.last_sighting = self.last_ambient = self.last_idle = t
        if item.urgent:
            self.last_warning = t

    def nearby_current(self):
        if (not self.cfg.get("nearby_mobs_enabled", True)
                or now() - getattr(self, "nearby_mobs_t", 0.) > self.nearby_ttl()):
            return None
        return self.nearby_mobs

    def nearby_line(self, measured=True):
        cur = self.nearby_current()
        if cur is None:
            return ""
        r = self.nearby_mobs_radius or self.nearby_radius()
        if not cur:
            if getattr(self, "nearby_scan", "").startswith("partial"):
                return "Nearby mobs: incomplete scan."
            return "Nearby mobs: none detected within %dy." % r if measured else "Nearby mobs: none detected."
        if not measured:
            return "Nearby mobs: %s." % ", ".join(
                "%dx %s (%s)" % (d["count"], d["name"], awareness.distance_words(d["min_dist"]))
                for d in cur)
        return "Nearby mobs (within %dy): %s." % (r, ", ".join(
            "%dx %s (nearest %gy)" % (d["count"], d["name"], d["min_dist"]) for d in cur))

    def recently_defeated(self, seconds=90):
        t = now()
        out = []
        for ts, mob in getattr(self, "recent_defeats", []) or []:
            if t - ts <= seconds and mob and mob not in out:
                out.append(mob)
        return out

    def awareness_block(self, m=None, utterance="", notebook=True):
        lines = []
        nl = self.nearby_line(measured=False)
        items = getattr(self, "sightings", []) if nl else []
        named = [x for x in items if x.name.lower() in utterance.lower()]
        requested = awareness.TOPIC.search(utterance) or named
        rd = self.recently_defeated()
        if rd:
            lines.append("Just defeated: %s." % ", ".join(rd))
        battle = getattr(self, "nearby_battle", None) if nl else None
        if battle or (battle is None and getattr(self, "in_fight", False)):
            lines.append("The party is in combat right now.")
        tb = getattr(self, "tallies", None)
        if notebook and tb is not None and self.tallies_enabled():
            blk = tb.prompt_block(getattr(m, "name", None))
            if blk:
                lines.append(blk)
        lines.append(self.MOB_RULE)
        if requested:
            lines.append("Describe distance in everyday words only. Never give measurements or units, even when asked.")
            if not nl:
                lines.append("No reliable nearby scan. Say you cannot tell what is here.")
            else:
                places_only = re.search(r"\blandmarks?\b", utterance, re.I) and not named
                if places_only:
                    items = [x for x in items if x.landmark]
                    lines.append("Name a landmark and say how close it feels. No guesses about its powers or effects."
                                 if items else "No recognized landmark in range. Say so.")
                else:
                    lines.append(nl)
                ranked = sorted(items, key=lambda x: (x not in named, not x.urgent, not x.boss, not x.landmark, x.distance))
                for item in ranked[:8]:
                    lines.append(("Landmark: " if item.landmark else "Sighting: ") + item.description())
                boss = next((x for x in (named or ranked) if x.boss), None)
                if boss and m:
                    lines.append("Give this specific tactic as a plan in one sentence. Their current HP is unknown. "
                                 + "For %s: %s" % (boss.name, awareness.tactics(m, boss)))
                elif not places_only:
                    lines.append("Keep distant things distant. Only report an attack if observed. Weaker foes merit a "
                                 "casual remark. Be ready before pulling a dangerous foe. No invented abilities or HP.")
        return "\n".join(lines)

    def tallies_enabled(self):
        c = self.cfg.get("tallies")
        return not (isinstance(c, dict) and c.get("enabled") is False)

    def tallies_announce(self):
        c = self.cfg.get("tallies")
        return not (isinstance(c, dict) and c.get("announce") is False)

    def tally_mates(self):
        return [(m.name, list(getattr(m, "aliases", []) or [])) for m in self.members if not self.is_template(m)]

    TALLY_CONTEXT_STOP = {"now", "lol", "haha", "so", "lets", "let's", "that", "this", "them", "they", "the", "we", "i", "you",
                          "are", "is", "actually", "hunting", "hunt", "killing", "kill", "killed", "work", "on", "think", "far",
                          "more", "some", "of", "and", "to", "for", "a", "an", "our", "us", "go", "going", "need", "have", "got"}

    def tally_label_from_context(self, prev):
        """Find what to track from an earlier player line, e.g. 'we are actually hunting 20 copper Quadav now'."""
        low = str(prev or "").lower()
        label = None
        m = re.search(r"\b(?:killed|kill|killing|hunting|hunt|fighting|fight|defeat(?:ed|ing)?|slay(?:ing)?)\s+(?:\d+|some|the|a|those|these|more)?\s*((?:[a-z'-]+\s+){0,2}[a-z'-]+)", low)
        if m:
            words = [w for w in m.group(1).split() if w not in self.TALLY_CONTEXT_STOP]
            label = " ".join(words)
        if not label:
            # a nearby mob the player named
            names = [d["name"] for d in (self.nearby_current() or [])] + self.recently_defeated(600)
            for n in names:
                if tallies_mod.label_matches(n, low) or any(tallies_mod.label_matches(tok, n) for tok in low.split() if len(tok) >= 4):
                    label = n
                    break
        if not label:
            return None
        return {"label": label, "kind": "kill", "tracked_by": "Squad"}

    def notebook_line(self, names, message):
        """Emit from the event worker in order, without a model round-trip or random chimes."""
        present = {m.name: m for m in self.summoned_mates()}
        speaker = next((n for n in names if n in present), None)
        if not speaker or self.party_step_aside() or getattr(self, "cs_active", False):
            self.say_sys("Notebook: " + message)
        else:
            traits = present[speaker].data
            studious = re.search(r"\b(?:notebook|research\w*|scholar|field notes|bookworm)\b",
                                 str(traits.get("personality", "")) + " " + str(traits.get("hooks", "")), re.I)
            if studious:
                message = message.replace("I'll keep count. ", "I've got my notebook ready. ")
                if message.endswith("All done!"):
                    message += " Marked the last one in my notes."
            self.raw_emit("party", speaker, message)
            self.mem.add(speaker, message, self.w("w_reply_to_player"), True, "notebook")
        return message

    def notebook_delay(self):
        try:
            return min(5.0, max(0.0, float(self.cfg["tallies"].get("report_delay_seconds", 2))))
        except (KeyError, AttributeError, ValueError, TypeError):
            return 2.0

    def flush_goals(self, event_ts=None):
        """Only the worker mutates the book. A fixed window prevents starvation during long fights."""
        book = getattr(self, "tallies", None)
        if not book or not self.tallies_enabled() or getattr(self, "cs_active", False):
            return
        for entry in book.tallies:
            goal = entry.get("goal")
            completed = goal and goal["state"] == "pending"
            batch = entry.get("batch")
            if not batch and not completed:
                continue
            if batch:
                first = batch.get("first")
                if event_ts is not None and first is not None:
                    if event_ts - first < self.notebook_delay():
                        continue
                elif book.clock() < batch["due"]:
                    continue
            amount = batch["n"] if batch else 1
            if self.tallies_announce():
                if completed or amount > 1:
                    lead = "Wow, %d of them at once! " % amount if amount > 1 else ""
                    self.notebook_line(tallies_mod.keepers_of(entry), lead + tallies_mod.report(entry))
                elif not goal:
                    self.say_sys("Tally: " + book.fmt(entry))
            if completed:
                goal["state"] = "done"
            entry.pop("batch", None)
            book.save()

    def tally_speech(self, text):
        book = getattr(self, "tallies", None)
        if book is None or not self.tallies_enabled():
            return None
        try:
            note = self.notebook_request(tallies_mod.normalize_request(text))
        except OSError as exc:
            log("!! notebook write failed: %s" % exc)
            self.say_sys("Notebook unavailable. Check the bridge log before continuing.")
            return "unavailable"
        self.recent_player_lines.append((now(), text))
        if note:
            log("tally: " + note)
        return note

    def notebook_request(self, text):
        book = self.tallies
        mates = self.tally_mates()
        named = tallies_mod.addressed_keepers(text, mates)
        present = self.summoned_mates()
        available = [m.name for m in present]
        low = text.lower()
        negative = re.search(r"\b(stop|quit|don't|dont|do not|no longer|reset|untrack|remove|delete)\b", low)
        if negative and re.search(r"\b(?:don't|dont|do not|quit|no longer)\b", low):
            return None
        track = tallies_mod.TRACK.search(text) and not negative
        goal = tallies_mod.goal_request(text, mates) if track else None
        request = book.parse_create(text, mates) if not negative else None
        if not goal and not request:
            result = book.query(text, mates)
            if result is not None:
                entry, clarification = result
                names = named or (tallies_mod.keepers_of(entry) if entry else [])
                response = self.notebook_line(names, clarification or tallies_mod.report(entry))
                # The direct answer supersedes queued progress for these kills.
                if entry and entry.pop("batch", None):
                    if entry.get("goal", {}).get("state") == "pending":
                        entry["goal"]["state"] = "done"
                    book.save()
                return response
            if re.search(r"\btake over (?:the count|the tally|for)\b", low) and named:
                old = tallies_mod.mate_in(low.split("take over for")[-1], mates) if "take over for" in low else None
                new = [n for n in named if n != old]
                options = [t for t in book.tallies if not old or old in tallies_mod.keepers_of(t)]
                if len(options) != 1 or len(new) != 1 or new[0] not in available:
                    return self.notebook_line([], "Which tally and which present keeper?")
                entry = options[0]
                entry.update(keepers=new, tracked_by=new[0])
                book.save()
                return self.notebook_line(new, "I'll take over. " + tallies_mod.report(entry))
            if track and re.search(r"\b(keep (?:a )?(?:track|count|tally)|track (?:it|them|that|this)|count (?:them|it|for us))\b", low):
                for ts, prev in reversed(self.recent_player_lines):
                    if now() - ts > 120:
                        break
                    goal = tallies_mod.goal_request(prev, mates)
                    request = goal or self.tally_label_from_context(prev)
                    if request:
                        start = re.search(r"\b(?:killed|defeated|got)\s+(\d+)\b", prev, re.I)
                        if start:
                            request.update(count=int(start[1]), total=True)
                        break
                if not request:
                    return self.notebook_line(named, "What should I count?")
        req = goal or request
        if not req:
            note = book.handle_speech(text, mates)
            if note and self.tallies_announce():
                self.say_sys("Notebook: " + note)
            return note
        if re.search(r"\b\w+'s kills\b", low):
            return self.notebook_line(named, "I can count party kills. Which monster?")
        if any(n not in available for n in named):
            return self.notebook_line([], "That keeper isn't here. Who should keep count?")
        if named:
            names = named
        elif tallies_mod.GROUP.search(text):
            names = available
        else:
            existing = book.exact(req["label"])
            if existing:
                names = tallies_mod.keepers_of(existing)
            else:
                names = tk_mod.notebook_keepers(present, req["label"]) if tk_mod else available
        entry, _ = book.add(req["label"], req["kind"], count=req.get("count", 0),
                            keepers=names, goal=req.get("goal"), total=req.get("total", False))
        if entry is None:
            return self.notebook_line(named, "What should I count?")
        if len(names) == 2:
            ack = "%s and I will keep count. " % names[1]
        elif len(names) > 2:
            ack = "We'll keep count together. "
        else:
            ack = "I'll keep count. " if names else "Tracking. "
        message = ack + tallies_mod.report(entry)
        if self.tallies_announce():
            self.notebook_line(names, message)
        return message

    def notebook_chat(self, text):
        if not self.tally_speech(text):
            return False
        self._gesture_turn = self._social_turn = None
        self.touch_player()
        return True

    # ---- v4.2.6: player pronouns, live mission/quest objective, Port Altonis gating
    RACE_PRONOUNS = {1: "he/him", 2: "she/her", 3: "he/him", 4: "she/her", 5: "he/him", 6: "she/her", 7: "she/her", 8: "he/him"}
    PRONOUN_WORDS = {
        "he/him": ("he", "him", "his", ("she", "her", "hers", "herself")),
        "she/her": ("she", "her", "her", ("he", "him", "his", "himself")),
        "they/them": ("they", "them", "their", ("he", "she", "him", "his", "her", "hers")),
    }
    ALTONIS_ZONES = {214, 199, 219}          # Port Altonis (residential 214), Celcius deck (199), Celcius pirate sailing (219)
    HARBOR_ZONES = {248, 249}                # Selbina, Mhaura
    BOARDING_PERMIT_KI = 781                 # xi.keyItem.BOARDING_PERMIT: Altonis passage to Port Altonis needs it

    @staticmethod
    def normalize_pronouns(v):
        v = str(v or "").strip().lower().replace(" ", "")
        return {"he": "he/him", "him": "he/him", "he/him": "he/him", "male": "he/him", "m": "he/him",
                "she": "she/her", "her": "she/her", "she/her": "she/her", "female": "she/her", "f": "she/her",
                "they": "they/them", "them": "they/them", "they/them": "they/them"}.get(v, "")

    def player_pronouns(self):
        """Explicit config wins; otherwise infer from the FFXI race id the addon reported. '' = unknown."""
        explicit = self.normalize_pronouns(self.cfg.get("player_pronouns", ""))
        if explicit:
            return explicit
        try:
            return self.RACE_PRONOUNS.get(int(getattr(self, "player_race", 0) or 0), "")
        except (TypeError, ValueError):
            return ""

    def pronoun_line(self):
        p = self.player_pronouns()
        name = self.player or "the player"
        if not p:
            return "Player: %s (the player's character; refer to %s by name)." % (name, name)
        subj, obj, poss, wrong = self.PRONOUN_WORDS[p]
        return ("Player: %s (%s - always refer to %s as %s/%s/%s, never %s)."
                % (name, p, name, subj, obj, poss, "/".join(wrong)))

    def note_boarding_permit(self, value, how=""):
        sl = getattr(self, "story_log", None)
        if sl is None:
            return
        val = bool(value) if not isinstance(value, str) else value.strip().lower() in ("1", "true", "yes")
        if sl.extra.get("boarding_permit") != val:
            sl.extra["boarding_permit"] = val
            sl.save()
            log("progress: Boarding Permit %s (%s)" % ("held" if val else "not held", how))

    def note_progress_chat(self, text):
        """Chat supplement: key item / mission / quest system lines update the live picture right away."""
        t = str(text or "").strip()
        low = t.lower()
        if not t:
            return
        if "boarding permit" in low and ("key item" in low or "obtain" in low):
            self.note_boarding_permit(True, "chat")
        sl = getattr(self, "story_log", None)
        if sl is None:
            return
        notes = list(sl.extra.get("chat_progress") or [])
        if any(k in low for k in ("mission", "quest", "key item", "rank")) and t not in notes:
            notes.append(t[:160])
            sl.extra["chat_progress"] = notes[-6:]
            sl.save()

    def boarding_permit(self):
        sl = getattr(self, "story_log", None)
        return bool(sl is not None and sl.extra.get("boarding_permit"))

    def objective_line(self):
        sl = getattr(self, "story_log", None)
        if sl is None:
            return ""
        bits = []
        try:
            ms = sl.current_missions()
            qs = sl.current_quests(3)
        except Exception:
            ms, qs = [], []
        if ms:
            bits.append("mission " + ", ".join('"%s"' % x for x in ms))
        if qs:
            bits.append("quest " + ", ".join('"%s"' % x for x in qs))
        recent = [x for x in (sl.extra.get("chat_progress") or []) if x][-2:]
        line = "Active mission / objective: " + ("; ".join(bits) if bits else "none known")
        if recent:
            line += ". Recent progress: " + " | ".join(recent)
        if sl.extra.get("boarding_permit") is True:
            line += ". %s holds a Boarding Permit (passage to Port Altonis)." % (self.player or "The player")
        return line + "." if not line.endswith(".") else line

    def _zone_id_int(self):
        try:
            return int(getattr(self, "zone_id", None))
        except (TypeError, ValueError):
            return None

    def in_altonis(self):
        z = (self.zone_name or "").lower()
        return self._zone_id_int() in self.ALTONIS_ZONES or "altonis" in z or "celcius" in z

    def near_harbor(self):
        z = (self.zone_name or "").lower()
        return self._zone_id_int() in self.HARBOR_ZONES or "selbina" in z or "mhaura" in z

    def altonis_guidance(self):
        """Gating text for Altonis lore: Port Altonis only after the Boarding Permit (or while there); Celcius only near the harbors."""
        here = self.in_altonis()
        permit = self.boarding_permit()
        out = []
        if not (permit or here):
            out.append("The player has not earned passage to Port Altonis yet: do not suggest, plan or steer the party toward Port Altonis.")
        if not (here or self.near_harbor()):
            out.append("Do not bring up the ship Celcius here; it only comes up casually in or around Selbina, Mhaura or Port Altonis.")
        out.append("Stay grounded in the party's current zone (%s) and the active mission or quest; do not steer them to unrelated places."
                   % (self.zone_name or "unknown"))
        return "\n".join("- " + x for x in out)

    def filter_altonis_world(self, world):
        here = self.in_altonis()
        permit = self.boarding_permit()
        harbor_ok = here or self.near_harbor()
        kept = []
        for line in world.splitlines():
            low = line.lower()
            if "port altonis" in low and not (permit or here):
                if harbor_ok and "celcius" in low:
                    kept.append("- The ship Celcius sails from Selbina.")
                continue
            if "celcius" in low and not harbor_ok:
                continue
            kept.append(line)
        return "\n".join(kept)

    def summary_context(self):
        parts = [self.pronoun_line()]
        obj = self.objective_line()
        if obj:
            parts.append(obj)
        if self.zone_name:
            parts.append("Current zone: %s." % self.zone_name)
        return "\n".join(parts)

    # ---- v3.4: never speak to a mate who is not here
    def absent_vocative_patterns(self):
        pats = []
        for x in self.absent_members():
            names = {x.name} | {a for a in x.aliases if a and len(str(a)) >= 3}
            for n in names:
                e = re.escape(str(n))
                pats.append((x.name, re.compile(
                    r"(?:^\W*%(n)s\s*[,:!?]"
                    r"|\b(?:and|hey|oh|ah|yo|well|so|then|no|yes|come on|look|listen|sorry|thanks|thank you|right|okay|ok)\s+%(n)s\s*[,!?:]"
                    r"|,\s*%(n)s\s*[!?.]*\W*$"
                    r"|\b%(n)s\s*(?:is|'s|are)\s+(?:right\s+)?(?:here|with us|beside|next to|behind|over there|nearby)\b"
                    r"|\b%(n)s\s*,?\s+(?:you|you're|you'll|you've|your)\b)" % {"n": e}, re.I)))
        return pats

    def drop_absent_addressed(self, text):
        """Remove sentences that speak to / treat as present an absent squad mate. Returns (text, [names hit])."""
        pats = self.absent_vocative_patterns()
        if not pats:
            return text, []
        keep, hit = [], []
        for sent in split_sentences(text):
            bad = [nm for nm, rx in pats if rx.search(sent)]
            if bad:
                hit.extend(x for x in bad if x not in hit)
            else:
                keep.append(sent)
        return " ".join(keep), hit

    def action_parts(self, m, text, scripted=False, responder_only=False):
        names = [a.name for a in getattr(self, "members", ())]
        names.extend(getattr(g, "name", "") for g in getattr(self, "guests", {}).values())
        settings = narration.options(self.cfg)
        settings["responder_only"] = responder_only
        return narration.parts(text, getattr(m, "name", ""), getattr(self, "player", ""),
                               getattr(m, "data", {}), names, settings,
                               split_sentences, log, scripted)

    _SELF_ANSWER_RE = re.compile(
        r"^(?:yes|yeah|yep|yup|no|nope|nah|sure|right|well|actually|honestly|probably|maybe|"
        r"definitely|certainly|of course|aye|nay|true|fair|good point|i think|i'd say|oh,|ah,|hmph,)\b",
        re.I,
    )

    @classmethod
    def _trim_self_qa(cls, lines):
        """Drop a self-answer when one reply asks a question and then answers itself."""
        if not lines:
            return lines
        # Case 1: two separate chat lines where line 1 ends with '?' and line 2 answers it.
        if len(lines) >= 2 and lines[0].rstrip().endswith("?") and cls._SELF_ANSWER_RE.match(lines[1].lstrip()):
            return [lines[0]]
        # Case 2: single packed line containing 'Question? Yes, ...'
        out = []
        for line in lines:
            sents = split_sentences(line)
            if len(sents) >= 2 and sents[0].rstrip().endswith("?") and cls._SELF_ANSWER_RE.match(sents[1].lstrip()):
                out.append(sents[0])
                break
            out.append(line)
        return out

    def clean_reply(self, m, text, truncated=False, responder_only=False):
        if not text:
            return []
        # Cut off fake multi-speaker dialogue if the model wrote a second speaker on a new line.
        raw_lines = [l.strip() for l in str(text).splitlines() if l.strip()]
        if len(raw_lines) > 1:
            kept_raw = [raw_lines[0]]
            for rl in raw_lines[1:]:
                if re.match(r"^(?:\([A-Za-z][A-Za-z' -]{1,20}\)|[A-Z][A-Za-z'-]{1,20}\s*:)", rl):
                    break
                kept_raw.append(rl)
            text = " ".join(kept_raw)
        text = ascii_chat(text)
        text = re.sub(r"^(\(%s\)\s*|%s\s*[:>-]\s*)" % (re.escape(m.name), re.escape(m.name)), "", text, flags=re.I)
        text = text.strip(" \"'")
        if not text or text.strip(". ") == "" or re.search(r"\b(as an ai|language model|ollama|i cannot roleplay)\b", text, re.I):
            return []
        book = getattr(self, "tallies", None)
        if book and book.tallies and self.tallies_enabled() and tallies_mod.generated_count(text, book.tallies):
            log("(discarded model-generated notebook claim)")
            return []
        text, hit = self.drop_absent_addressed(text)
        self._tl.absent_hit = hit
        if hit:
            log("(dropped a sentence that spoke to %s, who is not here)" % ", ".join(sorted(set(hit))))
        if not text.strip():
            return []
        maximum = int(self.cfg["max_reply_lines"])
        width = int(self.cfg["max_reply_chars"])
        parts = list(self.action_parts(m, text, responder_only=responder_only))
        if not any(isinstance(p, narration.Action) for p in parts):
            plain = " ".join(parts)
            return self._trim_self_qa(finalize_reply(plain, width, maximum, truncated, sentence_limit(width, self.cfg))) if plain else []
        result, speech = [], []
        for part in parts + [None]:
            if part is not None and not isinstance(part, narration.Action):
                speech.append(part)
                continue
            if speech and maximum > 0:
                lines = self._trim_self_qa(finalize_reply(" ".join(speech), width, maximum, truncated and part is None, sentence_limit(width, self.cfg)))
                result.extend(lines)
                maximum -= len(lines)
                speech.clear()
            if part is not None:
                result.append(part)
        return result

    @staticmethod
    def _norm_parrot(text):
        return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()

    @staticmethod
    def _parrot_tokens(text):
        return [t for t in Bridge._norm_parrot(text).split() if t]

    def _example_texts(self, m):
        out = []
        for ex in (getattr(m, "data", {}) or {}).get("voice_examples") or []:
            out.append(str(ex).replace("{player}", self.player or "").replace("{master}", self.player or ""))
        for exs in STYLE_EXAMPLES.values():
            out.extend(exs)
        return out

    def _overlaps_example(self, spoken, examples):
        """True when a spoken line copies an example fully or in part (prefix, substring, or high word overlap)."""
        rt = self._parrot_tokens(spoken)
        if len(rt) < 3 or len(" ".join(rt)) < 10:
            return False
        rset = set(rt)
        rstr = " ".join(rt)
        for ex in examples:
            et = self._parrot_tokens(ex)
            if len(et) < 3:
                continue
            estr = " ".join(et)
            if rstr == estr or rstr in estr or (len(et) >= 4 and estr in rstr):
                return True
            eset = set(et)
            inter = len(rset & eset)
            if inter >= 4 and inter / len(rset) >= 0.75 and inter / len(eset) >= 0.6:
                return True
            for i in range(len(rt) - 3):
                gram = " ".join(rt[i:i + 4])
                if (" " + gram + " ") in (" " + estr + " ") and len(rt) <= len(et) + 3:
                    return True
        return False

    def _is_parroted_reply(self, m, lines):
        """Return 'example' if copying voice/style examples (full or partial), 'repeat' if repeating a recent line, else None."""
        if not lines:
            return None
        spoken = [l for l in lines if not isinstance(l, narration.Action)]
        if not spoken:
            return None
        examples = self._example_texts(m)
        for l in spoken:
            if self._overlaps_example(l, examples):
                return "example"
            for sent in split_sentences(l):
                if self._overlaps_example(sent, examples):
                    return "example"
        repeats = set()
        last_own = self._last_own_spoken(m)
        entries = getattr(getattr(self, "mem", None), "entries", None) or []
        recent = 0
        for e in reversed(entries):
            ewho = e.get("who", "") if isinstance(e, dict) else getattr(e, "who", "")
            ekind = e.get("kind", "") if isinstance(e, dict) else getattr(e, "kind", "")
            etext = e.get("text", "") if isinstance(e, dict) else getattr(e, "text", "")
            if str(ewho).lower() == m.name.lower() and ekind in ("squad", "guest"):
                n = self._norm_parrot(etext)
                if len(n) >= 8:
                    repeats.add(n)
                recent += 1
                if recent >= 4:
                    break
        for l in spoken:
            n = self._norm_parrot(l)
            if len(n) >= 8 and n in repeats:
                return "repeat"
        if self._echoes_opening(spoken, last_own):
            return "repeat"
        return None

    def _last_own_spoken(self, m):
        entries = getattr(getattr(self, "mem", None), "entries", None) or []
        for e in reversed(entries):
            ewho = e.get("who", "") if isinstance(e, dict) else getattr(e, "who", "")
            ekind = e.get("kind", "") if isinstance(e, dict) else getattr(e, "kind", "")
            etext = e.get("text", "") if isinstance(e, dict) else getattr(e, "text", "")
            if str(ewho).lower() == m.name.lower() and ekind in ("squad", "guest"):
                return str(etext)
        return ""

    def _echoes_opening(self, spoken, last_own):
        """v4.2.5: True when the reply opens with the same 3+ word phrase as this mate's previous line
        (e.g. "Don't need to look for you..." then "Don't need to, actually.")."""
        if not spoken or not last_own:
            return False
        a = self._norm_parrot(spoken[0]).split()
        b = self._norm_parrot(last_own).split()
        return len(a) >= 3 and len(b) >= 3 and a[:3] == b[:3]

    @staticmethod
    def _action_only(lines):
        return bool(lines) and all(isinstance(l, narration.Action) for l in lines)

    def _direct_reply(self, m, raw, truncated, listener, responder_only):
        lines = self.clean_reply(m, raw, truncated, responder_only=responder_only)
        if not listener or not lines or not tk_mod:
            return lines
        # Avoid addressing someone by a third-person description from their sheet.
        rels = m.data.get("relationships") or []
        if isinstance(rels, dict):
            rels = ["%s: %s" % pair for pair in rels.items()]
        if isinstance(rels, str):
            rels = rels.splitlines()
        rows = [re.sub(r"\{(?:player|master)\}", self.player, str(row), flags=re.I) for row in rels]
        relation = tk_mod.relationship_for(rows, listener)
        label = re.match(r"^(?:his|her|their) [\w'-]+(?: [\w'-]+)?(?=\.|$)", relation, re.I)
        if label:
            address = re.compile(r",\s*" + re.escape(label[0]) + r"(?=[.?!]|$)", re.I)
            return [line if isinstance(line, narration.Action) else address.sub("", line) for line in lines]
        return lines

    @staticmethod
    def _friendly_parts(tone, lines, listener):
        """Keep a usable reply after the single retry, without reciting a second accusation."""
        if not tone or not lines:
            return lines
        gestures = [line for line in lines if isinstance(line, narration.Action)]
        speech = " ".join(line for line in lines if not isinstance(line, narration.Action))
        if not tk_mod.defensive_reply(tone, speech, gestures, listener):
            return lines
        kept = []
        for line in lines:
            if isinstance(line, narration.Action):
                kept.append(line)
                continue
            sentences = split_sentences(line)
            clean = " ".join(s for s in sentences if not tk_mod.defensive_reply(tone, s, gestures, listener))
            if clean:
                kept.append(clean)
        log("(removed defensive phrasing after retry)")
        return kept

    _PIVOT = re.compile(r"\b(?:(?:let's|let us|we (?:should|need to|better)) (?:get|keep) moving|"
                        r"(?:won't|aren't going to) defeat themselves)\b", re.I)

    def _stay_on_subject(self, parts, question, prompt):
        """Remove unsolicited hunt instructions without losing a valid personal line."""
        if not parts or re.search(r"\b(?:moving|move|go|hunt|hunting|fight|kill|pull|leave|travel)\b", question, re.I):
            return parts
        labels = [t["label"] for t in getattr(getattr(self, "tallies", None), "tallies", ())
                  if t.get("label") and t["label"].casefold() not in prompt.casefold()]
        def pivot(sentence):
            return self._PIVOT.search(sentence) or any(
                re.search(r"\b" + re.escape(label) + r"\b", sentence, re.I) for label in labels)
        kept = []
        for part in parts:
            if isinstance(part, narration.Action):
                if not pivot(part):
                    kept.append(part)
            else:
                clean = " ".join(s for s in split_sentences(part) if not pivot(s))
                if clean:
                    kept.append(clean)
        return kept

    def gen_lines(self, m, situation, topics=False, needs_speech=False, listener=None, utterance=""):
        """Ask the model once; retry once on absent mate, truncation, empty post-filter, verbatim parroting,
        or (when needs_speech) an action-only reply to direct player speech."""
        msgs, favor, tone = self._compose_messages(m, situation, topics, listener, utterance)
        raw = self.llm.chat(msgs)
        trunc = self.llm.was_truncated()
        self._tl.absent_hit = []
        turn = getattr(self, "_gesture_turn", None)
        emote = bool(turn and turn[0] == m.name and listener and utterance.startswith(listener + " "))
        responder_only = emote or bool(listener == self.player and tone and tone.intent)
        lines = self._direct_reply(m, raw, trunc, listener, responder_only)
        if tone and tone.intent == "stop":
            lines = [line for line in lines if not isinstance(line, narration.Action)]
        hit = list(getattr(self._tl, "absent_hit", []) or [])
        parroted = self._is_parroted_reply(m, lines)
        if parroted:
            log("(rejected verbatim example/repeat for %s) %s" % (m.name, " / ".join(lines)))
        empty_after_filter = bool(raw and not lines)
        action_only = bool(needs_speech and self._action_only(lines))
        if action_only:
            log("(action-only reply to player speech from %s; asking for spoken words) %s" % (m.name, " / ".join(lines)))
        speech = " ".join(line for line in (lines or []) if not isinstance(line, narration.Action))
        drift = (tone and tone.intent == "play" and listener == self.player and self.gesture_followup(m, utterance) and
                 re.match(r"^(?:he is|she is|they are|he's|she's|they're)\b", speech, re.I))
        mismatch = favor and tk_mod.favor_mismatch(favor, listener, speech)
        defensive = tone and tk_mod.defensive_reply(
            tone, speech, [line for line in lines or [] if isinstance(line, narration.Action)], listener)
        def ungrounded(parts):
            return self.vitals().reject(" ".join(parts or []), m.name, self.player, self.party or [], utterance or "", now())
        checkin = bool(tone and tone.intent == "greeting" and listener == self.player)
        def reversed_answer(parts):
            words = " ".join(l for l in parts or [] if not isinstance(l, narration.Action))
            return ((checkin and tk_mod.reversed_checkin(words, listener))
                    or (tone and tk_mod.reversed_followup(tone, words)))
        reversed_subject = reversed_answer(lines)
        false_alarm = ungrounded(lines)
        personal = (listener == self.player and utterance and not getattr(m, "is_guest", False)
                    and not (self.scouting_question(utterance) or self._COUNT_ASK.search(utterance)
                             or self._STORY_ASK.search(utterance)))
        def on_subject(parts):
            return self._stay_on_subject(parts, utterance, msgs[1]["content"]) if personal else parts
        kept = on_subject(lines)
        pivot = kept != lines
        if pivot:
            lines = None if needs_speech and self._action_only(kept) else kept
            action_only = False
        if false_alarm or reversed_subject:
            lines = None
            action_only = False
        if hit or parroted or empty_after_filter or action_only or mismatch or drift or defensive or false_alarm or reversed_subject or pivot:
            extra = ""
            if pivot:
                log("(retrying unrelated topic change for %s)" % m.name)
                extra += " Answer only their last remark. Give one personal sentence without changing the subject."
            if reversed_subject and not checkin:
                log("(retrying swapped follow-up subject for %s)" % m.name)
                extra += " You made the observation about %s. They are answering you. Keep the focus on them." % listener
            elif reversed_subject:
                log("(retrying reversed check-in for %s)" % m.name)
                extra += " You answered about the asker. Start by saying how you yourself feel, using I."
            if false_alarm:
                log("(retrying unsupported or repeated health concern for %s)" % m.name)
                extra += (" Drop the medical advice. Respond to the present topic in your own voice. "
                          "If the player proposed a plan, engage with what interests you about it.")
            if defensive:
                log("(retrying defensive reading of friendly banter for %s)" % m.name)
                if tone.intent == "thanks":
                    extra += " Accept the sincere compliment. Tell them what their words mean to you in your own voice."
                elif tone.intent == "check":
                    extra += " Share how you feel honestly in first person. Speak directly to the person checking on you."
                elif tone.intent == "ease":
                    extra += (" They checked on you because they care. Reassure them briefly in your own voice. "
                              "Say how YOU feel now. Leave their motives out of it.")
                else:
                    extra += (" They are laughing WITH you. Let them see what amused you. Keep your own way of speaking. "
                              "Use a first-person observation about yourself. No guesses about their motives.")
            if drift:
                log("(retrying third-person self-reference after emote)")
                extra += " Speak for yourself using I. Respond to the playful gesture."
            if mismatch:
                log("(retrying confused shared memory for %s)" % m.name)
                extra += " Correct the reference. You performed the favor for %s. Refer only to the object in this memory: %s" % (listener, favor[:260])
            npred = None
            if hit:
                extra += " Reminder: %s is NOT here right now. Do not speak to them or treat them as present." % " and ".join(sorted(set(hit)))
            if parroted:
                extra += " Do NOT repeat example lines or anything you already said. Answer the player's actual message in fresh words."
            if action_only:
                extra += (" You only described an action. Now give one short SPOKEN reply to %s. "
                          "Write only the words spoken aloud, without describing any movements.") % (listener or self.player)
            if empty_after_filter and trunc:
                extra += " Answer in ONE short complete sentence."
                npred = int(self.cfg["ollama"]["num_predict"]) * 2
            elif empty_after_filter:
                extra += " Reply with ONE short plain spoken sentence in character, without *actions*."
            msgs2 = self.build_messages(m, situation + extra, topics, listener, utterance)
            raw2 = self.llm.chat(msgs2, num_predict=npred)
            trunc2 = self.llm.was_truncated()
            self._tl.absent_hit = []
            lines2 = self._direct_reply(m, raw2, trunc2, listener, responder_only)
            lines2 = on_subject(lines2)
            if pivot and needs_speech and self._action_only(lines2):
                lines2 = None
            if tone and tone.intent == "stop":
                lines2 = [line for line in lines2 if not isinstance(line, narration.Action)]
            if favor and tk_mod.favor_mismatch(favor, listener, " ".join(
                    line for line in lines2 or [] if not isinstance(line, narration.Action))):
                log("(rejected conflicting favor on retry for %s)" % m.name)
                lines2 = None
            if mismatch and not lines2:
                # Both attempts conflicted with an explicit refusal of payment.
                # Keep the fact grounded even when the model cannot follow it.
                self._social_turn = None
                return self.clean_reply(m, "I didn't take any gil for that.")
            if defensive and (mismatch or parroted == "example"):
                lines = None
            if defensive and self._is_parroted_reply(m, lines2) == "example":
                lines2 = None
            if ungrounded(lines2) or reversed_answer(lines2):
                lines2 = None
            lines2 = self._friendly_parts(tone, lines2, listener)
            if defensive:
                lines = self._friendly_parts(tone, lines, listener)
                if self._action_only(lines2) and needs_speech and lines and not self._action_only(lines):
                    lines2 = None
                if not lines and not lines2 and needs_speech:
                    # Both attempts consisted entirely of blame. Never generate
                    # an extra gesture or send the rejected draft into memory.
                    fallback = {"check": "Thanks for asking.", "ease": "I'm glad you asked.", "thanks": "That means a lot.",
                                "play": "You got me.", "joke": "Fair enough."}
                    lines2 = self.clean_reply(m, fallback[tone.intent])
            if action_only:
                if lines2 and not self._action_only(lines2) and self._is_parroted_reply(m, lines2) != "example":
                    # A retry for speech complements an existing reaction. If
                    # the retry stages its own action, choose just that version.
                    keep = (tone and tone.intent in ("play", "check", "ease", "thanks", "joke")
                            and not hit and not any(isinstance(l, narration.Action) for l in lines2)
                            and all(l.kind == "act_other" and len(l.split()) > 2 for l in lines))
                    lines = lines + lines2 if keep else lines2
            elif parroted == "example":
                lines = lines2 if (lines2 and self._is_parroted_reply(m, lines2) != "example"
                                   and not (needs_speech and self._action_only(lines2))) else None
            else:
                lines = lines2 or lines
        if ungrounded(lines) or reversed_answer(lines):
            return None
        if listener == self.player and utterance and not checkin and self.scouting_question(utterance):
            spoken = " ".join(l for l in (lines or []) if not isinstance(l, narration.Action))
            fresh = self.nearby_current() is not None
            factual = awareness.correction(m, utterance, spoken, getattr(self, "sightings", []) if fresh else [], fresh)
            if factual:
                lines = [factual]
        if listener == self.player and utterance:
            self._social_turn = ((m.name, listener, now(), tone.intent, favor) if lines and tone and
                                 tone.intent in ("play", "check", "joke", "thanks") else None)
        return lines or None

    def native_answered_since(self, t):
        return self.native_active() and self.native_last >= t

    def ai_reply(self, m, situation, weight, player_flag, trigger_text="", speak=True, topics=False, needs_speech=False):
        listener = self.player if player_flag and trigger_text else None
        lines = self.gen_lines(m, situation, topics, needs_speech=needs_speech,
                               listener=listener, utterance=trigger_text)
        if not lines:
            return None
        if not speak:
            return lines
        for i, l in enumerate(lines):
            self.speak(m.name, l, gap=self.beat_gap(lines, i, self.cfg["reply_delay_seconds"] + (0.04 * len(l)) + (1.5 if i else 0.0)))
            self.mem.add(m.name, l, weight, player_flag, "reaction" if player_flag and not trigger_text else "squad")
        return lines

    # ---- weights
    def w(self, key):
        return float(self.cfg["memory"][key])

    # ---- nudges (player-involved only)
    def nudge(self, text, weight, addressed=()):
        icfg = self.cfg["interest"]
        if weight < icfg["nudge_min_weight"]:
            return
        self.ls_nudge(text, weight)
        for m in self.active_members():
            for it in m.matches(text):
                lim_hi = min(1.0, it["base"] + icfg["max_drift"])
                new = min(lim_hi, it["weight"] + icfg["nudge_step"])
                if new > it["weight"] + 1e-9:
                    self.log_nudge("%s interest '%s' %.2f -> %.2f (player-involved: \"%s\")" % (
                        m.name, it["topic"], it["weight"], new, text[:60]))
                    it["weight"] = new
                    m.dirty = True
            if m in addressed and m.talk < 100:
                new = min(m.talk_base + icfg["talk_max_drift"], m.talk + icfg["talk_nudge"])
                if new > m.talk:
                    self.log_nudge("%s talkativeness %d -> %d (player addressed them)" % (m.name, m.talk, new))
                    m.talk = int(new)
                    m.dirty = True

    def ls_nudge(self, text, weight):
        if self.ls:
            self.ls.nudge(text, weight)

    def log_nudge(self, msg):
        append_text(P("story", "nudge_log.md"), "- %s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
        log("~ nudge: " + msg)

    def flush_dirty(self):
        if self.ls:
            self.ls.flush()
        for m in self.members:
            if m.dirty:
                try:
                    m.save()
                except Exception as e:
                    log("!! could not save %s: %s" % (m.path, e))

    # ---- scenes
    def scene_blocked(self, sc_):
        have = set()
        for m in self.active_members():
            have.update(m.aliases)
        return any(n not in have for n in sc_.needs)

    def find_scenes(self, kind, text, auto=True):
        out = []
        for sc_ in self.scenes.values():
            for k, arg in sc_.triggers:
                if k != kind:
                    continue
                low, a = text.lower(), arg.lower()
                ok = False
                if kind == "zone":
                    ok = a == low or (a.isdigit() and str(self.zone_id) == a)
                elif kind in ("defeat", "item", "say"):
                    ok = bool(a) and a in low
                elif kind == "level":
                    ok = a.rstrip("+").isdigit() and int(a.rstrip("+")) == int(text)
                elif kind == "start":
                    ok = True
                if ok:
                    out.append(sc_)
                    break
        return out

    def can_play(self, sc_, manual=False):
        if manual:
            return True
        if sc_.once and sc_.name in self.state["played_once"]:
            return False
        if now() - sc_.last_played < sc_.cooldown:
            return False
        if self.scene_blocked(sc_):
            return False
        return self.rng.random() * 100 < sc_.chance

    def play_scene(self, sc_, manual=False, camp=None):
        """camp: (cast, State) for a camp scene. It stops if the camp is disturbed, and a line counts only once spoken."""
        steps = sc_.steps
        if camp:
            who, st = camp
            steps = [tuple(camp_mod.fill(x, who, self.player, st.style_name) if isinstance(x, str) else x for x in s) for s in steps]
            still = self.camp_guard(st.inside, by_player=False)
        sc_.last_played = now()
        if sc_.once and sc_.name not in self.state["played_once"]:
            self.state["played_once"].append(sc_.name)
            save_state(self.state)
        log("# scene: %s (%s)" % (sc_.name, sc_.title))
        gap = self.cfg["scene_line_gap_seconds"]

        def later(t, fn, *notes):
            if not camp:
                self.schedule_at(t, fn)
                for note in notes:
                    note()
                return

            def go():
                if still():
                    for f in (fn,) + notes:
                        f()
            self.schedule_at(t, go)
        self.speech_end = max(now(), self.speech_end, self.scene_end)
        member_names = {m.name.lower(): m for m in self.active_members()}
        for a in [m for m in self.active_members()]:
            for al in a.aliases:
                member_names.setdefault(al, a)
        first = True
        for step in steps:
            kind = step[0]
            if kind == "wait":
                self.speech_end += float(step[1]) * self.cfg["delay_scale"]
            elif kind == "named_action":
                for part in self.action_parts(None, step[1], scripted=True):
                    if not isinstance(part, narration.Action):
                        continue
                    t = max(now(), self.speech_end) + (0 if first else gap * self.cfg["delay_scale"])
                    self.speech_end = t
                    later(t, lambda line=part: self.raw_emit(line.kind, "", line),
                          lambda line=part: self.note_scene_line("Narration", line, str(line)))
                    first = False
            elif kind == "narr":
                t = max(now(), self.speech_end) + (0 if first else gap * self.cfg["delay_scale"])
                self.speech_end = t
                later(t, lambda txt=step[1]: self.raw_emit("narr", "", txt),
                      lambda txt=step[1]: self.note_scene_line("Narration", txt, txt))
                first = False
            elif kind == "say":
                spk, text = step[1], step[2]
                mem_ = member_names.get(spk.lower())
                t = max(now(), self.speech_end) + (0 if first else gap * self.cfg["delay_scale"])
                self.speech_end = t
                absent = self.is_squad_speaker(spk) if mem_ is None else None
                if absent is not None:
                    log("(scene line skipped: %s is not summoned or not enabled)" % absent.name)
                elif mem_ is not None:
                    later(t, lambda n=mem_.name, x=text: self.raw_emit("party", n, x),
                          lambda n=mem_.name, x=text: self.note_scene_line(n, x, "%s: %s" % (n, x)))
                else:
                    later(t, lambda n=spk, x=text: self.raw_emit("say", n, x),
                          lambda n=spk, x=text: self.note_scene_line(n, x))
                first = False
            elif kind == "act":
                t = max(now(), self.speech_end)
                later(t, lambda toks=step[1]: self.run_action(toks))
        self.scene_end = self.speech_end + self.cfg["scene_quiet_seconds"] * self.cfg["delay_scale"]

    def note_scene_line(self, who, text, beat=None):
        self.mem.add(who, text, self.w("w_script_line"), True, "scene")
        if beat and self.director:
            self.director.add_beat(beat)

    # wait steps are parsed as actions; convert here
    def schedule_at(self, t, fn):
        with self.sched_cv:
            self.sched_seq += 1
            heapq.heappush(self.sched, (t, self.sched_seq, fn))
            self.sched_cv.notify()

    def run_action(self, toks):
        try:
            verb = toks[0].lower()
            if verb == "set_style":
                if len(toks) == 2:
                    st = norm_style(toks[1])
                    if st:
                        self.cfg["style"] = st
                        self.save_cfg_key("style", st)
                        self.log_nudge("global style -> %s (script)" % st)
                elif len(toks) >= 3:
                    m = self.find_member(toks[1]) or self.guests.get(toks[1].lower())
                    st = norm_style(toks[2])
                    if m and st:
                        self.set_member_style(m, st, "script")
            elif verb == "note":
                self.mem.add_note(" ".join(toks[1:]))
            elif verb in ("set_talkativeness", "mood"):
                m = self.find_member(toks[1])
                lvl = parse_level(toks[2])
                if m and lvl is not None:
                    self.set_talk(m, lvl, "scene")
            elif verb == "add_interest":
                m = self.find_member(toks[1])
                kws = toks[4].split(",") if len(toks) > 4 else None
                if m:
                    m.set_interest(toks[2], self.parse_weight(toks[3]), kws)
                    self.log_nudge("%s interest '%s' set to %.2f (script)" % (m.name, toks[2], self.parse_weight(toks[3])))
                    m.save()
            elif verb == "set_interest_weight":
                m = self.find_member(toks[1])
                if m:
                    it = m.set_interest(toks[2], self.parse_weight(toks[3]))
                    self.log_nudge("%s interest '%s' set to %.2f (script)" % (m.name, toks[2], it["weight"]))
                    m.save()
            else:
                log("!! unknown scene action @%s" % verb)
        except Exception as e:
            log("!! scene action failed %s: %s" % (toks, e))

    @staticmethod
    def parse_weight(x):
        v = float(x)
        return clamp(v / 100.0 if v > 1.0 else v, 0.0, 1.0)

    def set_talk(self, m, lvl, why):
        old = m.talk
        m.talk = lvl
        m.talk_base = lvl
        m.data.pop("talkativeness_base", None)
        m.save()
        self.log_nudge("%s talkativeness %d -> %d (%s)" % (m.name, old, lvl, why))

    # ---- main event handlers
    def mode(self):
        return self.cfg["mode"]

    def ai_allowed(self):
        return self.mode() in ("ai", "mixed") and now() >= self.scene_end

    def handle(self, ev):
        t = ev.get("t")
        if not self.enabled and t not in ("cmd", "hello", "unload"):
            return
        if t == "chat":
            self.on_chat(ev)
        elif t == "hello":
            self.player = ev.get("player") or self.player
            job, lvl = ev.get("job", ""), ev.get("level", 0)
            if job or lvl:
                self.player_info = "%s Lv%s" % (job, lvl)
                self.player_job = str(job or "")
                self.player_level = int(lvl or 0)
            if isinstance(ev.get("party"), list):
                self.party = ev.get("party")
                self.party_seen = True
            self._vitals = awareness.PartyVitals()
            self.reset_nearby()
            self.zone_id = ev.get("id")
            self.zone_name = ev.get("name") or ZONES.get(self.zone_id, "") or ""
            if ev.get("race") is not None:
                try:
                    self.player_race = int(ev.get("race"))
                except (TypeError, ValueError):
                    pass
            if ev.get("boarding_permit") is not None:
                self.note_boarding_permit(ev.get("boarding_permit"), "hello")
            log("hello: player=%s %s zone=%s party=%s" % (self.player, self.player_info, self.zone_name, self.party))
            self.pack_runtime(zone_name=self.zone_name)
            self.forever_live(ev.get("info"))
            self.flush_goals()
            self.say_sys("Tale keeper connected (%s mode, model %s). /sc help for commands." % (self.mode(), self.cfg["ollama"]["model"]))
            for sc_ in self.find_scenes("start", ""):
                if self.mode() != "ai" and self.can_play(sc_):
                    self.play_scene(sc_)
        elif t == "npc":
            self.pack_runtime(npc_name=ev.get("name", ""))
            self.add_guest(ev.get("name", ""), how=ev.get("how", "talk"), idx=ev.get("idx"))
        elif t == "guestdist":
            self.on_guestdist(ev)
        elif t == "npcsay":
            who = (ev.get("who") or "").strip()
            txt = ascii_chat(ev.get("text", ""))
            if txt and self.cs_active:
                self.cs_lines.append(("%s: %s" % (who, txt)) if who else txt)
                self.cs_lines = self.cs_lines[-20:]
            if txt:
                g = self.guests.get(who.lower()) if who else None
                self.mem.add(who or "NPC", txt, float(self.gcfg()["w_guest"]) if g else float(self.cfg["memory"]["w_unknown_speaker"]), False, "npc")
                if g:
                    g.last_touch = now()
        elif t == "party":
            new_party = ev.get("party") or []
            changed = new_party != self.party or not self.party_seen
            self.party_seen = True
            self.party = new_party
            if changed:
                self._vitals = awareness.PartyVitals()
                self._gesture_turn = self._social_turn = None
            if changed and self.presence_required():
                log("party: %s | summoned squad: %s" % (new_party, ", ".join(m.name for m in self.active_members()) or "none"))
            self.forever_live(ev.get("info"))
            self.forever_sync_now("party list")
        elif t == "zone":
            self._vitals = awareness.PartyVitals()
            self._gesture_turn = self._social_turn = None
            self.reset_nearby()
            self.zone_id = ev.get("id")
            self.zone_name = ev.get("name") or ZONES.get(self.zone_id, "") or "zone %s" % self.zone_id
            if isinstance(ev.get("party"), list):
                self.party = ev.get("party")
                self.party_seen = True
            self.drop_all_guests("zone change")
            self.recent_defeats.clear()
            log("zone: %s (id %s)" % (self.zone_name, self.zone_id))
            self.pack_runtime(zone_name=self.zone_name)
            self.on_event("zone", "%s and the party arrive in %s." % (self.player, self.zone_name), self.zone_name, True)
        elif t == "defeat":
            actor, mob = ev.get("actor", "?"), ev.get("mob", "?")
            mob = re.sub(r"[\x7f][0-9]?", "", str(mob)).strip()
            actor = re.sub(r"[\x7f][0-9]?", "", str(actor)).strip()
            self.recent_defeats.append((now(), mob))
            if self.tallies is not None and self.tallies_enabled():
                try:
                    roster = {self.norm_party_name(n) for n in [self.player, *self.party] if n}
                    if self.norm_party_name(actor) in roster:
                        kid = ev.get("kill_id")
                        if kid is None and ev.get("ts") is not None:
                            kid = "%s|%s|%s" % (ev["ts"], actor.lower(), mob.lower())
                        self.flush_goals(ev.get("ts"))
                        changed = self.tallies.on_defeat(mob, actor, kid, report_delay=self.notebook_delay(),
                                                         event_ts=ev.get("ts"))
                        for tl in changed:
                            log("tally: %s defeated %s -> %s" % (actor, mob, self.tallies.fmt(tl)))
                        if not self.notebook_delay():
                            self.flush_goals()
                except OSError as exc:
                    log("!! tally update failed (%s)" % exc)
                    self.say_sys("Notebook update failed. Check the bridge log.")
            if self.ls:
                self.ls.note_combat("engaged", hold=2)      # fight just ended: the LS cooldown starts now
                self.ls.on_defeat(actor, mob, nm=(ev.get("how") == "nm"))
            self.on_event("defeat", "%s defeated the %s." % (actor, mob), mob, True)
        elif t == "level":
            who, lvl = ev.get("who", "?"), int(ev.get("level", 0))
            key = (who.lower(), lvl)
            if now() - self.lvl_seen.get(key, 0) < 10:
                return
            self.lvl_seen[key] = now()
            mine = who.lower() == self.player.lower()
            if mine:
                self.player_level = lvl
            if self.ls:
                self.ls.on_level(who, lvl)
            self.on_event("level", "%s reached level %d!" % (who, lvl), str(lvl), mine, level=lvl if mine else None,
                          weight=self.w("w_player_event") if mine else 0.5)
            self.forever_greeting("level", who)
        elif t == "ko":
            if self.ls:
                self.ls.note_combat("engaged", hold=2)
            self.on_event("ko", "%s fell in battle!" % ev.get("who", "?"), "ko", True)
            self.forever_greeting("ko", ev.get("who", ""))
        elif t == "item":
            self.on_event("item", "%s obtained %s." % (ev.get("who", "?"), ev.get("item", "?")), ev.get("item", ""), True)
        elif t == "act":
            if self.ls:
                self.ls.note_combat("engaged")       # a weapon skill = a fight
            if self.engine:
                self.engine.on_action(ev)
        elif t == "tp":
            if self.ls and int(ev.get("tp", 0) or 0) > 0:
                self.ls.note_combat("engaged")
            if self.engine:
                self.engine.on_tp(ev.get("who", ""), int(ev.get("tp", 0) or 0))
        elif t == "emote":
            self.on_emote(ev)
        elif t == "qlog":
            if self.story_log is not None:
                try:
                    sl = self.story_log
                    before = (dict(sl.cur_m), {k: set(v) for k, v in sl.done_m.items()},
                              {k: set(v) for k, v in sl.cur_q.items()}, {k: set(v) for k, v in sl.done_q.items()}, sl.seen)
                    if sl.ingest(int(ev.get("ptype", -1)), str(ev.get("hex", ""))):
                        log("talekeeper: " + sl.summary())
                        if before[4]:
                            notes = []
                            for area, v in sl.cur_m.items():
                                if before[0].get(area) != v:
                                    nm = sl.mname(area, v)
                                    notes.append("Mission accepted: %s" % nm if nm else "A new mission was accepted")
                            for area in set(sl.done_m) | set(before[1]):
                                for i in sorted(sl.done_m.get(area, set()) - before[1].get(area, set())):
                                    nm = sl.mname(area, i)
                                    notes.append("Mission completed: %s" % nm if nm else "A mission was completed")
                            for area in set(sl.cur_q) | set(before[2]):
                                for i in sorted(sl.cur_q.get(area, set()) - before[2].get(area, set())):
                                    nm = sl.qname(area, i)
                                    notes.append("Quest accepted: %s" % nm if nm else "A new quest was accepted")
                            for area in set(sl.done_q) | set(before[3]):
                                for i in sorted(sl.done_q.get(area, set()) - before[3].get(area, set())):
                                    nm = sl.qname(area, i)
                                    notes.append("Quest completed: %s" % nm if nm else "A quest was completed")
                            for nline in notes:
                                self.cs_note_progress(nline)
                except Exception as e:
                    log("!! story log packet ignored (%s)" % e)
        elif t == "weather":
            try:
                self.weather_id = int(ev.get("id"))
                self.vtime = int(ev.get("tp")) if ev.get("tp") is not None else self.vtime
            except (TypeError, ValueError):
                pass
        elif t == "cutscene":
            self.on_cutscene(str(ev.get("state", "")))
        elif t == "sysline":
            self.cs_note_progress(ev.get("text", ""))
            self.note_progress_chat(ev.get("text", ""))
        elif t == "progress":
            if ev.get("boarding_permit") is not None:
                self.note_boarding_permit(ev.get("boarding_permit"), "memory")
        elif t == "combat":
            self.in_fight = ev.get("state") != "idle"
            if self.ls:
                self.ls.note_combat("idle" if ev.get("state") == "idle" else "engaged")
        elif t == "sc":
            if self.engine and self.engine.on_text_sc(ev.get("name", "")):
                return
            self.on_event("sc", "The party closed a skillchain: %s." % ev.get("name", "?"), ev.get("name", ""), True)
        elif t == "vitals":
            self.vitals().update(ev, self.zone_id, self.party or [], now())
        elif t == "nearby_mobs":
            self.on_nearby_mobs(ev)
        elif t == "player_weapon":
            w = str(ev.get("weapon") or "").strip().lower()
            if w and self.engine is not None:
                if getattr(self.engine, "player_equipped_weapon", None) != w:
                    log("player weapon: %s" % w)
                self.engine.player_equipped_weapon = w
        elif t == "cmd":
            self.on_command((ev.get("line") or "").strip(), ev)
        elif t == "unload":
            self._vitals = awareness.PartyVitals()
            self.reset_nearby()
            log("addon unloaded (game closed or /addon unload)")
            self.flush_dirty()

    def touch_player(self):
        self.last_player_t = now()
        self.last_idle = now()

    def in_conversation(self):
        return now() < getattr(self, "_talk_until", 0)

    def hold_idle(self):
        self._talk_until = now() + float(self.icfg().get("followup_seconds", 45))

    def ignored_native(self, ev):
        pats = self.cfg.get("native_squad_ignore") or []
        if not pats:
            return False
        text = ascii_chat(ev.get("text", ""))
        who = ev.get("who", "")
        full = "(%s) %s" % (who, text)
        for p in pats:
            try:
                if re.search(p, text, re.I) or re.search(p, full, re.I):
                    return True
            except re.error as e:
                log("!! bad native_squad_ignore pattern %r: %s" % (p, e))
        return False

    def on_chat(self, ev):
        if ev.get("ch") == "ls":
            # v4.3.6: real linkshell chat is for the people in it, never for the squad: no reply, no memory, no commands.
            # optional: a REAL /l line you type is treated as chat to the fake LS (never to the squad)
            if self.ls and self.ls.cfg().get("hook_real_ls") and ev.get("self") and ev.get("text"):
                self.ls.player_says(ev.get("text", ""))
            return
        if self.ignored_native(ev):
            log("(ignored native squad line) %s: %s" % (ev.get("who", "?"), ev.get("text", "")))
            return
        if self.native_say_line(ev):
            return
        if not ev.get("self"):
            who = ascii_chat(ev.get("who", "?")) or "?"
            ev_text = ascii_chat(ev.get("text", ""))
            m = self.find_member(who, False)
            if m:   # Diagnostic log only.
                self.mem.add(m.name, ev_text, self.w("w_ambient"), False, "squad_server")
            elif who and who != "?":
                # Keep overheard lines in the session log only.
                g = self.guests.get(who.lower())
                self.mem.add(who, ev_text, float(self.gcfg()["w_guest"]) if g else float(self.cfg["memory"]["w_unknown_speaker"]), False, "other")
            return
        txt0 = ascii_chat(ev.get("text", ""))
        if txt0.startswith("!") or txt0.startswith("/"):
            log("(command ignored) %s" % txt0)
            return
        if self.notebook_chat(txt0):
            return
        self.player_says(txt0, ev.get("target"), broadcast=False, channel=ev.get("ch"))

    def player_says(self, text, target=None, broadcast=False, channel=None):
        prior = getattr(self, "_social_turn", None)
        try:
            return self._player_says(text, target, broadcast, channel)
        finally:
            self._gesture_turn = None
            if getattr(self, "_social_turn", None) is prior:
                self._social_turn = None

    def _player_says(self, text, target, broadcast, channel):
        text = ascii_chat(text)
        if not text:
            return
        self.touch_player()
        if awareness.REASSURE.search(text):
            self.vitals().reassured_until = now() + 180
        wsp = self.w("w_player_spoke")
        self.hold_idle()
        self.mem.add(self.player, text, wsp, True, "player")
        log("<- %s: %s" % (self.player, text))
        addressed = self.addressed(text, target)
        implicit = None
        group = self.is_group_message(text, broadcast, addressed)
        guest_named = (not addressed) and bool(self.addressed_guests(text) or (not target and self.guest_named_in(text)))
        if not group and not addressed and not broadcast and not guest_named:
            implicit = self.implicit_address(text, channel)
            if implicit:
                addressed = implicit[0]
        self.nudge(text, wsp, addressed)
        if addressed and self.mode() == "script":
            self.forever_greeting("called", addressed[0].name)

        # scripts: keyword triggers
        if self.mode() in ("script", "mixed"):
            played = False
            for sc_ in self.find_scenes("say", text):
                if self.can_play(sc_):
                    self.play_scene(sc_)
                    played = True
            if played:
                return
        if self.mode() == "script":
            return

        # guests: addressing an NPC by name in say/tell brings it in (if it has a sheet) and it answers
        if not addressed:
            gts = self.addressed_guests(text)
            if not gts and not target:
                for n in self.guest_named_in(text):
                    g = self.add_guest(n, how="name", quiet=True)
                    if g:
                        gts.append(g)
            elif target and not gts:
                g = self.guests.get(str(target).lower())
                if g is None and ch == "say" and ev.get("target_guest_ok") and self.mate_by_name(target) is None:
                    g = self.add_guest(target, how="say", idx=ev.get("target_idx"), quiet=True, greet=False)
                if g:
                    gts = [g]
            if gts:
                self.guest_reply_to_player(text, gts)
                return
        if self.party_step_aside():
            if broadcast:
                why = self.fsync.native_why if self.fsync else "Forever squad chat is on"
                self.say_sys("Forever owns party chat right now (%s). Talk in party chat and Forever's mates answer. "
                             "This pack still does the linkshell, guest NPCs, and scene lines that are not a mate in party." % why)
            else:
                log("(step aside: Forever owns party chat) %s" % text)
            return
        if not (addressed or broadcast or group) and now() < self.scene_end:
            return          # let a scripted scene breathe; but anything aimed at the squad always gets an answer
        if group:
            self._social_turn = None
            self._in_group = True
            try:
                self.run_group_chain(text, addressed)
            finally:
                self._in_group = False
                self._social_turn = None
            if self.active_guests() and self.mode() != "script":
                self.guest_chime(text)
            return

        cands = [m for m in self.active_members()]
        if not cands:
            self.say_sys("No enabled squad members. Edit squad\\kade.json (enabled: true) and /sc reload.")
            return
        is_broadcast = broadcast or bool(BROADCAST_WORDS.search(text))
        responders = []
        if addressed:
            responders = addressed[:2]
            self.conv_partner, self.conv_partner_t = responders[0], now()
        elif self.ambient_deferred() and not (broadcast or bool(BROADCAST_WORDS.search(text))):
            return          # unaddressed party chatter: leave it to Forever's own AI chat
        else:
            if not broadcast and now() - self.last_ambient < self.cfg["ambient_cooldown_seconds"]:
                return
            pool = [(m, self.ambient_p(m, text)) for m in cands if m.talk > 0]
            if is_broadcast:
                # spoken to everyone: somebody (not a silent member) answers; talkative/interested ones are likelier
                pool = [(m, m.interest_factor(text, self.cfg) * m.talk / 100.0 + 0.05) for m in cands if m.talk > 0]
                if pool:
                    responders = [self.weighted_pick(pool)]
            else:
                passed = [(m, p) for m, p in pool if self.rng.random() < p]
                if passed:
                    responders = [self.weighted_pick(passed)]
        if not responders:
            return
        self.last_ambient = now()
        last_line, last_m = None, None
        t_said = now()
        for m in responders:
            lines = self.ai_reply(m, '%s says to the party: "%s"' % (self.player, text), self.w("w_reply_to_player"), True, text, speak=False, needs_speech=True)
            if lines and self.native_answered_since(t_said):
                log("(Forever's AI chat already answered; not repeating)")
                lines = None
            if lines:
                for i, l in enumerate(lines):
                    self.speak(m.name, l, gap=self.beat_gap(lines, i, self.cfg["reply_delay_seconds"] + (0.04 * len(l)) + (1.5 if i else 0.0)))
                    self.mem.add(m.name, l, self.w("w_reply_to_player"), True, "squad")
            if lines:
                last_line, last_m = lines[-1], m
        if last_line and (not addressed or is_broadcast):
            self.chimes(last_m, last_line, self.w("w_reply_to_player"), text)
        if (not addressed or is_broadcast) and self.active_guests() and self.mode() != "script":
            self.guest_chime(text)


    # ---- v4.2.4: post-cutscene & mission/quest progress banter
    CS_DEFAULTS = {"enabled": True, "delay_min_seconds": 6.0, "delay_max_seconds": 9.0, "chance": 0.35,
                   "mission_chance": 0.85, "cooldown_seconds": 100.0, "max_context_lines": 8, "max_context_chars": 700,
                   "_help": "v4.2.4: after a cutscene ends (or a mission/quest/key item update happens outside one), one summoned squad mate may react after a short random delay. A new cutscene before it fires cancels it, so chained scenes get one reaction after the last one. chance = ordinary cutscenes, mission_chance = when a mission/quest/key item progressed. cooldown_seconds applies to ordinary cutscenes only."}

    def cscfg(self):
        c = dict(self.CS_DEFAULTS)
        v = self.cfg.get("cutscene_banter")
        if isinstance(v, dict):
            c.update({k: x for k, x in v.items() if k in c})
        return c

    def cs_note_progress(self, text):
        text = ascii_chat(str(text or "")).strip()
        if not text:
            return
        if text not in self.cs_progress:
            self.cs_progress.append(text)
            self.cs_progress = self.cs_progress[-6:]
        log("cutscene banter: progress noted: %s" % text[:120])
        if not self.cs_active:
            self.cs_arm("mission progress")

    def on_cutscene(self, state):
        if state == "start":
            if not self.cs_active:
                self.cs_active = True
                self.cs_token += 1          # cancel any pending reaction (chained cutscenes)
                log("cutscene: start")
            return
        if state == "end":
            if self.cs_active:
                self.cs_active = False
                self.flush_goals()
                log("cutscene: end (%d NPC lines, %d progress notes)" % (len(self.cs_lines), len(self.cs_progress)))
                self.cs_arm("cutscene end")

    def cs_arm(self, why):
        c = self.cscfg()
        if not c.get("enabled", True):
            self.cs_lines, self.cs_progress = [], []
            return
        self.cs_token += 1
        tok = self.cs_token
        lo, hi = float(c["delay_min_seconds"]), float(c["delay_max_seconds"])
        if hi < lo:
            lo, hi = hi, lo
        delay = self.rng.uniform(lo, hi)
        lines, prog = list(self.cs_lines), list(self.cs_progress)
        self.cs_lines, self.cs_progress = [], []
        log("cutscene banter: scheduled in %.1fs (%s)" % (delay, why))
        self.schedule(delay, lambda: self.cs_fire(tok, lines, prog, why))

    def cs_fire(self, tok, lines, prog, why):
        if tok != self.cs_token or self.cs_active:
            log("(cutscene banter: cancelled, another cutscene started)")
            return
        c = self.cscfg()
        if not c.get("enabled", True) or not self.enabled:
            return
        if self.in_fight:
            log("(cutscene banter: skipped, in combat)")
            return
        mates = [m for m in self.summoned_mates() if m.talk > 0 and not self.is_template(m)]
        if not mates:
            log("(cutscene banter: skipped, no summoned squad mate)")
            return
        mission = bool(prog)
        if not mission and now() - self.cs_last_fire < float(c["cooldown_seconds"]):
            log("(cutscene banter: skipped, cooldown)")
            return
        chance = float(c["mission_chance"] if mission else c["chance"])
        if self.rng.random() >= chance:
            log("(cutscene banter: skipped by chance %.2f)" % chance)
            return
        m = self.rng.choice(mates)
        keep = lines[-int(c["max_context_lines"]):]
        budget = int(c["max_context_chars"])
        ctx = []
        for ln in reversed(keep):
            if sum(len(x) for x in ctx) + len(ln) > budget:
                break
            ctx.insert(0, ln)
        zone = self.zone_name or "this area"
        sit = "The cutscene you and %s just watched in %s has ended. " % (self.player, zone) if why == "cutscene end" else "Something just happened for %s in %s. " % (self.player, zone)
        if prog:
            sit += "Progress: " + "; ".join(prog[-3:]) + ". "
        if ctx:
            sit += "What was said in the scene: " + " / ".join(ctx) + " "
        sit += ("React naturally in one or two short spoken sentences, as %s's party mate who was there and heard it. "
                "Mention only what happened here; do not guess what comes next and do not use stock lines." % self.player)
        self.cs_last_fire = now()
        log("cutscene banter: %s reacts (%s)" % (m.name, "mission/quest progress" if mission else "cutscene"))
        self.ai_reply(m, sit, self.w("w_reaction"), True, needs_speech=True)

    # ---- v3.3 emote reactions
    def ecfg(self):
        e = self.cfg.get("emotes")
        return e if isinstance(e, dict) else {}

    def icfg(self):
        e = self.cfg.get("implicit_address")
        return e if isinstance(e, dict) else {}

    def summoned_mates(self):
        return [m for m in self.active_members()]

    def mate_by_name(self, name, pool=None):
        """Match an in-game name (colour bytes, case, short suffix) to a squad sheet."""
        n = self.norm_party_name(name)
        if not n:
            return None
        for m in (self.members if pool is None else pool):
            names = {self.norm_party_name(m.name)} | {self.norm_party_name(a) for a in m.aliases}
            names.discard("")
            if n in names:
                return m
            for x in names:
                if len(x) >= 3 and (n.startswith(x) or n.endswith(x)) and len(n) - len(x) <= 3:
                    return m
        return None

    def parse_emote(self, text, player=None):
        """'Player waves to Kade.' -> ('wave', 'Kade', False); 'Player waves.' -> ('wave', None, False);
        custom /em 'Player grins at Kade' -> ('custom', 'Kade' or None, True). Returns (verb, target_text, custom) or None."""
        text = ascii_chat(text)
        player = player or self.player
        mm = re.match(r"^(\S+)\s+(.+)$", text)
        if not mm or self.norm_party_name(mm.group(1)) != self.norm_party_name(player):
            return None
        rest = mm.group(2).strip()
        low = rest.lower()
        best = None
        for verb, info in EMOTES.items():
            for ph in info["phrases"]:
                if low == ph or low.startswith(ph + " ") or low.startswith(ph + ".") or low.startswith(ph + "!") or low.startswith(ph + ","):
                    if best is None or len(ph) > best[1]:
                        best = (verb, len(ph))
        if best:
            verb, n = best
            tail = rest[n:].strip().rstrip(".!").strip()
            tgt = None
            if verb in ("laugh", "tease", "poke"):
                named = self.mate_named_in(tail)
                if named:
                    return verb, named.name, True
                if not tail or re.match(r"^(?:softly|loudly|quietly|warmly|heartily|again)\b", tail, re.I):
                    return verb, None, True
            tm = re.match(r"^(?:to|at|toward|towards|for|with|on|beside|next to)\s+(?:the\s+)?(.+)$", tail, re.I)
            if tm:
                tgt = tm.group(1).strip()
            elif tail:
                tgt = tail
            if tgt:
                named = self.mate_named_in(tgt)
                if named:
                    tgt = named.name
                else:
                    tgt = tgt.split()[0] if tgt.split() else tgt
            return verb, tgt, False
        # custom /em text: a mate named in it is the target
        named = self.mate_named_in(rest)
        # Retain the player's entire custom text, including actions after an approach.
        gesture = re.search(r"\b(pokes|teases|laughs|bursts out laughing|giggles|chuckles)\b", low)
        verb = "custom"
        if gesture:
            verb = {"pokes": "poke", "teases": "tease"}.get(gesture[1], "laugh")
            named = self.mate_named_in(rest[gesture.end():]) or named
        return verb, (named.name if named else None), True

    def mate_named_in(self, text):
        matches = []
        for m in self.members:
            if self.is_template(m):
                continue
            for a in [m.name] + list(m.aliases):
                if a and len(str(a)) >= 3:
                    hit = re.search(r"\b" + re.escape(str(a)) + r"\b", text, re.I)
                    if hit:
                        matches.append((hit.start(), -len(a), m))
        return min(matches, key=lambda hit: hit[:2])[2] if matches else None

    @staticmethod
    def emote_response(lines):
        """The player's action already happened. Only the responder gets a new action."""
        result = []
        for line in lines or []:
            if isinstance(line, narration.Action) and line.kind == "act_you":
                log("(emote: suppressed model action for player)")
            else:
                result.append(line)
        return result

    def on_emote(self, ev):
        ec = self.ecfg()
        if not ec.get("enabled", True) or not self.enabled:
            return
        if self.party_step_aside():
            log("(step aside: Forever reacts to emotes) %s" % ascii_chat(ev.get("text", ""))[:80])
            return
        text = ascii_chat(re.sub(r"\x7f.", "", ev.get("text", "")))
        parsed = self.parse_emote(text)
        if not parsed:
            return
        verb, tgt_text, custom = parsed
        summoned = self.summoned_mates()
        target, guest_target, why = None, None, ""
        ct = ev.get("target")
        ct_ok = bool(ev.get("target_guest_ok"))
        ct_idx = ev.get("target_idx")
        if tgt_text:
            target = self.mate_by_name(tgt_text, summoned)
            if target is not None:
                why = "named in text"
            else:
                guest_target = self.guests.get(tgt_text.lower())
                if guest_target is None and self.mate_by_name(tgt_text) is None:
                    if ct and ct.lower() == tgt_text.lower() and ct_ok:
                        guest_target = self.add_guest(tgt_text, how="emote", idx=ct_idx, quiet=True, greet=False)
                if guest_target is not None:
                    why = "guest named in text"
                elif self.mate_by_name(tgt_text) is not None:
                    log("(emote aimed at %s, squad mate not summoned) %s" % (tgt_text, text))
                    return
                else:
                    log("(emote aimed at %s, not a summoned squad mate or guest) %s" % (tgt_text, text))
                    return
        else:
            if ct and self.norm_party_name(ct) != self.norm_party_name(self.player):
                target = self.mate_by_name(ct, summoned)
                if target is not None:
                    why = "current target"
                elif self.mate_by_name(ct) is not None:
                    log("(emote target %s is a squad mate but not summoned)" % ct)
                    return
                else:
                    guest_target = self.guests.get(ct.lower())
                    if guest_target is None and ct_ok:
                        guest_target = self.add_guest(ct, how="emote", idx=ct_idx, quiet=True, greet=False)
                    if guest_target is not None:
                        why = "current target guest"
            if target is None and guest_target is None:
                if not summoned:
                    log("(emote: no summoned squad mate) %s" % text)
                    return
                if len(summoned) == 1:
                    target, why = summoned[0], "only summoned mate"
                else:
                    pool = [(m, max(m.talk, 1)) for m in summoned]
                    target, why = self.weighted_pick(pool), "party-wide"

        info = EMOTES.get(verb, EMOTES["custom"])
        fighting = bool(self.in_fight)
        style = str(ec.get("reply_style", "both")).lower()
        if style not in ("text", "emote", "both"):
            style = "both"
        cd = float(ec.get("cooldown_seconds", 3))

        guest = guest_target is not None
        target = guest_target if guest else target
        if guest:
            self._social_turn = None
        if not guest and (self.is_template(target) or not self.is_present(target)):
            return
        prev_t = self.emote_last.get(target.name, 0)
        prev_txt = self.emote_last_text.get(target.name, "")
        directed_hit = guest or why in ("named in text", "current target", "only summoned mate")
        eff_cd = min(cd, 1.5) if (directed_hit and prev_txt and text.lower() != prev_txt) else cd
        if now() - prev_t < eff_cd and not ev.get("test"):
            log("(emote cooldown: %s) %s" % (target.name, text))
            return
        self.emote_last[target.name] = now()
        self.emote_last_text[target.name] = text.lower()
        self._gesture_turn = (target.name, verb, now()) if not guest else None
        self.hold_idle()
        self.touch_player()
        self.mem.add(self.player, text, self.w("w_player_spoke"), True, "player_emote")
        log("emote: %s -> %s (%s, %s)" % (text, target.name, verb, why))
        if not guest:
            self.conv_partner, self.conv_partner_t = target, now()

        # One response path. Generated actions already have their own pacing.
        if style != "emote" and not fighting and self.ai_allowed():
            directed = "at you" if directed_hit or tgt_text else "toward the party"
            if custom:
                situation = "[%s] (%s gestures %s.) %s React naturally to what they did in one short line." % (
                    text, self.player, directed, info["tone"])
            else:
                situation = "[%s %s %s] %s Reply with one short line in character." % (self.player, info["does"], directed, info["tone"])
            situation += (" %s has already acted. Show only %s's own response. Keep the feeling of the last exchange."
                          % (self.player, target.name))
            if guest:
                lines = self.guest_say(target, situation, player_involved=True, emote=True)
            else:
                lines = self.ai_reply(target, situation, self.w("w_reply_to_player"), True, text, speak=False)
                lines = self.emote_response(lines)
                for i, line in enumerate(lines or []):
                    gap = self.beat_gap(lines, i, self.cfg["reply_delay_seconds"] + (1.5 if i else 0.0))
                    self.speak(target.name, line, gap=gap)
                    self.mem.add(target.name, line, self.w("w_reply_to_player"), True, "squad")
            if lines:
                log("(emote: generated response, skipped canned reaction)")
                return

        # Honor emote-only mode. In both mode the chance selects one fallback,
        # never an extra timer racing the generated line into the chat window.
        want_emote = style == "emote" or (style == "both" and not fighting and
                      self.rng.random() * 100 < float(ec.get("emote_line_chance", 60)))
        if want_emote:
            line = "%s %s" % (target.name, info["back"])
            self.schedule(self.cfg["reply_delay_seconds"], lambda: self.raw_emit("emote", target.name, line))
            self.mem.add(target.name, line, self.w("w_ambient"), False, "guest_emote" if guest else "squad_emote")
            log("(emote: gesture fallback for %s)" % verb)
        elif not guest or (not fighting and self.ai_allowed()):
            line = self.emote_canned(target, verb)
            self.speak(target.name, line, gap=self.cfg["reply_delay_seconds"], is_member=not guest)
            self.mem.add(target.name, line, self.w("w_ambient"), False, "guest_emote" if guest else "squad_emote")
            log("(emote: spoken fallback for %s)" % verb)

    def emote_canned(self, m, verb):
        info = EMOTES.get(verb, EMOTES["custom"])
        custom = (m.data.get("emote_replies") or {}) if isinstance(m.data.get("emote_replies"), dict) else {}
        opts = custom.get(verb) or info["canned"]
        if isinstance(opts, str):
            opts = [opts]
        line = self.rng.choice(list(opts))
        return line.replace("{player}", self.player)

    # ---- v3.3 implicit addressing
    @staticmethod
    def _gesture_mood(text):
        hit = re.search(r"\b(playful|teasing|tease|grumpy|flustered|blushing|ticklish|giggling|laughing)\b", text, re.I)
        if hit:
            mood = hit[1].lower()
            return {"teasing": "playful", "tease": "playful", "giggling": "amused",
                    "laughing": "amused", "blushing": "flustered"}.get(mood, mood)

    def gesture_followup(self, mate, text):
        """Only extend a recent playful interaction for a matching follow-up."""
        turn = getattr(self, "_gesture_turn", None)
        if not turn or not mate or turn[0] != mate.name or turn[1] not in ("poke", "tease", "laugh"):
            return False
        if now() - turn[2] > 90 or float(self.icfg().get("followup_seconds", 45)) <= 0:
            return False
        if not self._gesture_mood(text) or re.search(
                r"\b(?:he|she|they|him|her|them|everyone|everybody|i'm|i am|i feel|we're|we are)\b", text, re.I):
            return False
        named = self.mate_named_in(text)
        return named is None or named is mate

    def implicit_address(self, text, channel):
        ic = self.icfg()
        if not ic.get("enabled", True):
            return None
        if channel not in (None, "party", "say"):
            return None
        t = text.strip()
        if t.startswith("!") or t.startswith("/"):
            return None
        mates = self.summoned_mates()
        if not mates:
            return None
        # follow-up to the mate you just talked to
        cp = self.conv_partner
        if cp is not None and cp in mates and self.gesture_followup(cp, t):
            return ([cp], "gesture follow-up")
        if cp is not None and cp in mates and now() - self.conv_partner_t <= float(ic.get("followup_seconds", 45)):
            return ([cp], "follow-up")
        if len(mates) == 1:
            return ([mates[0]], "only mate")
        if self.is_conversational(t):
            pool = [(m, max(m.talk, 1) * m.interest_factor(t, self.cfg)) for m in mates if m.talk > 0] or [(m, 1) for m in mates]
            first = self.weighted_pick(pool)
            picks = [first]
            rest = [(m, p) for m, p in pool if m is not first]
            if rest and self.rng.random() * 100 < float(ic.get("group_second_reply_chance", 40)):
                picks.append(self.weighted_pick(rest))
            return (picks, "group")
        return None

    @staticmethod
    def is_conversational(text):
        low = text.lower().strip()
        if "?" in low:
            return True
        if BROADCAST_WORDS.search(low) or re.search(r"\b(you guys|you two|folks|friends|all|y'all|team)\b", low):
            return True
        return bool(re.match(r"^(hey|hi|hello|yo|hiya|howdy|greetings|good (morning|evening|afternoon|day)|morning|evening|sup|what's up|whats up|well met|thanks|thank you|thx|sorry|ok|okay|ready)\b", low))

    def cmd_narration(self, rest):
        nc = narration.options(self.cfg)
        parts = rest.strip().lower().split()
        v = parts[0] if parts else ""
        if v in ("on", "off"):
            nc["enabled"] = (v == "on")
            self.cfg["narration"] = nc
            self.save_cfg_key("narration", nc)
            self.say_sys("Action narration %s." % ("ON" if v == "on" else "OFF (plain spoken dialogue only)"))
        elif (v == "window" and len(parts) >= 2 and parts[1] in ("party", "log")) or v in ("party", "log"):
            win = parts[1] if v == "window" else v
            nc["other_mode"] = 7 if win == "party" else 121
            self.cfg["narration"] = nc
            self.save_cfg_key("narration", nc)
            self.say_sys("Action narration window: %s (mode %d)." % (win, nc["other_mode"]))
        else:
            win = "party" if nc["other_mode"] == 7 else ("log" if nc["other_mode"] == 121 else "mode %d" % nc["other_mode"])
            self.say_sys("Action narration: %s | window: %s (max_per_reply=%d, you_mode=%d, other_mode=%d). Use /sc narration on|off | window party|log" % (
                "ON" if nc["enabled"] else "OFF", win, nc["max_per_reply"], nc["you_mode"], nc["other_mode"]))

    def cmd_emotes(self, rest):
        ec = self.cfg.setdefault("emotes", dict(DEFAULT_CONFIG["emotes"]))
        v = rest.strip().lower()
        if v in ("on", "off"):
            ec["enabled"] = v == "on"
            self.save_cfg_key("emotes", ec)
            self.say_sys("Emote reactions %s." % ("ON" if v == "on" else "OFF"))
        elif v == "test":
            mates = self.summoned_mates()
            who = mates[0].name if mates else "Kade"
            self.say_sys("Emote test: pretending you waved to %s." % who)
            self.on_emote({"text": "%s waves to %s." % (self.player, who), "test": True})
        else:
            self.say_sys("Emote reactions: %s | style %s | cooldown %ss. Use /sc emotes on | off | test" % (
                "ON" if ec.get("enabled", True) else "OFF", ec.get("reply_style", "both"), ec.get("cooldown_seconds", 8)))

    # ---- v3.4: group addressing and the tale keeper's answer chain
    def group_chain_on(self):
        gc = self.cfg.get("group_chain")
        return bool(tk_mod and isinstance(gc, dict) and gc.get("enabled", True))

    def followup_active(self):
        ic = self.icfg()
        cp = self.conv_partner
        return cp is not None and cp in self.active_members() and now() - self.conv_partner_t <= float(ic.get("followup_seconds", 45))

    def is_group_message(self, text, broadcast, addressed):
        """Group words always win over the follow-up partner rule and the single-mate rule."""
        if not self.group_chain_on():
            return False
        mates = self.active_members()
        if not mates:
            return False
        t = (text or "").strip()
        if t.startswith("!") or t.startswith("/"):
            return False
        if broadcast or tk_mod.is_group_address(t):
            return True
        if len(mates) >= 2 and not addressed and not self.followup_active() and tk_mod.is_bare_greeting(t):
            return True        # a party-wide "good morning" / "hello"
        return False

    def run_group_chain(self, text, named=()):
        present = self.active_members()
        if not present:
            return
        battle = bool(self.in_fight)
        chain, extra = tk_mod.plan_chain(present, text, self.rng, self.cfg, battle, list(named or []))
        if not chain:
            return
        gc = self.cfg.get("group_chain", {})
        order = list(chain) + ([chain[0]] if extra else [])
        log("talekeeper: group chain -> [%s]%s" % (", ".join(m.name for m in chain), (" +1 extra (%s answers back)" % chain[0].name) if extra else ""))
        self.conv_partner = None
        prior = []
        last_speaker = None
        distinct_speakers = set()
        t_said = now()
        lo, hi = float(gc.get("gap_min_seconds", 1.5)), float(gc.get("gap_max_seconds", 4.0))
        for i, m in enumerate(order):
            is_extra = extra and i == len(order) - 1
            if last_speaker is not None and m.name.lower() == last_speaker.lower():
                log("(group chain: skipped %s so the same mate does not speak twice in a row)" % m.name)
                continue
            if is_extra:
                if len(distinct_speakers) < 2 or not prior:
                    log("(group chain: skipped extra exchange — fewer than 2 mates spoke)")
                    continue
                if self.is_question_for_player(prior[-1][1], speaker_name=prior[-1][0]):
                    log("(group chain: skipped extra exchange — %s asked the player a question)" % prior[-1][0])
                    continue
            if i == 0 or not prior:
                sit = '%s says to the whole party: "%s" You answer first.' % (self.player, text)
            elif is_extra:
                sit = ('%s said to the whole party: "%s" Earlier: %s Now answer %s directly in one short line, as a back-and-forth.' % (
                    self.player, text, " ".join('%s said: "%s"' % (n, l) for n, l in prior), prior[-1][0]))
            else:
                sit = ('%s said to the whole party: "%s" So far: %s It is your turn: give your own answer, and where it feels natural react to, '
                       'add to, or gently tease what was just said. Do not repeat it.' % (
                           self.player, text, " ".join('%s said: "%s"' % (n, l) for n, l in prior)))
            listener, message = prior[-1] if is_extra and prior else (self.player, text)
            lines = self.gen_lines(m, sit, needs_speech=True, listener=listener, utterance=message)
            if i == 0 and lines and self.native_answered_since(t_said):
                log("(Forever's AI chat already answered; not repeating)")
                lines = None
            if not lines:
                continue
            for j, l in enumerate(lines):
                gap = (self.cfg["reply_delay_seconds"] + 0.04 * len(l)) if (i == 0 and j == 0) else (self.rng.uniform(lo, hi) if j == 0 else 1.5)
                self.speak(m.name, l, gap=self.beat_gap(lines, j, gap))
                self.mem.add(m.name, l, self.w("w_reply_to_player"), True, "group")
            last_speaker = m.name
            distinct_speakers.add(m.name.lower())
            spoken = " ".join(l for l in lines if not isinstance(l, narration.Action))
            if spoken:
                prior.append((m.name, spoken))

    def is_question_for_player(self, line, speaker_name=""):
        """True when a mate's line ends with a question aimed at the player rather than another squad mate."""
        if not line or "?" not in line:
            return False
        sents = split_sentences(line)
        tail = sents[-1] if sents else line
        if "?" not in tail:
            return False
        # If the question names another present squad mate, it is aimed at that mate.
        for om in self.active_members():
            if speaker_name and om.name.lower() == speaker_name.lower():
                continue
            names = [om.name] + [a for a in getattr(om, "aliases", []) if a and len(str(a)) >= 3]
            for nm in names:
                if re.search(r"\b%s\b" % re.escape(str(nm)), tail, re.I):
                    return False
        if self.player and re.search(r"\b%s\b" % re.escape(self.player), tail, re.I):
            return True
        return bool(re.search(r"\b(?:you|your|yours|you're|you've|you'll|ya|boss|chief|captain|leader)\b", tail, re.I))

    def weighted_pick(self, pool):
        tot = sum(max(p, 0.0001) for _, p in pool)
        r = self.rng.random() * tot
        acc = 0.0
        for m, p in pool:
            acc += max(p, 0.0001)
            if r <= acc:
                return m
        return pool[-1][0]

    def chimes(self, first, line, parent_w, topic_text):
        n = 0
        if self.ambient_deferred():
            return
        others = [m for m in self.active_members() if m is not first and m.talk > 0]
        self.rng.shuffle(others)
        for m in others:
            if n >= int(self.cfg["max_chimes"]):
                break
            p = clamp(self.cfg["chime_chance"] / 100.0 * (m.talk / 50.0) * m.interest_factor(topic_text + " " + line, self.cfg), 0, 0.9)
            if self.rng.random() < p:
                w = max(self.w("w_ambient"), parent_w * self.w("chain_decay"))
                lines = self.ai_reply(m, '%s just said: "%s". Add a very short reaction or reply to %s.' % (first.name, line, first.name),
                                      w, False)
                if lines:
                    n += 1

    def on_event(self, kind, desc, key_text, player_involved, level=None, weight=None):
        self.touch_player() if player_involved else None
        w = self.w("w_player_event") if weight is None else weight
        self.mem.add("EVENT", desc, w, player_involved, "event")
        log("event: " + desc)
        self.nudge(desc + " " + key_text, w if player_involved else 0.0)

        if self.mode() in ("script", "mixed"):
            played = False
            sk = {"zone": "zone", "defeat": "defeat", "level": "level", "item": "item"}.get(kind)
            if sk and not (sk == "level" and level is None):
                arg = str(level) if sk == "level" else key_text
                for sc_ in self.find_scenes(sk, arg):
                    if self.can_play(sc_):
                        self.play_scene(sc_)
                        played = True
            if played:
                return
        if kind == "defeat" and self.tallies_enabled() and getattr(self, "tallies", None) and any(
                t.get("kind") == "kill" and tallies_mod.matches_defeat(t["label"], key_text) for t in self.tallies.tallies):
            return  # no second, model-invented tally on combat events
        if not self.ai_allowed():
            return
        if self.ambient_deferred() or self.in_conversation():
            return
        if now() - self.last_ambient < self.cfg["ambient_cooldown_seconds"]:
            return
        mult = float(self.cfg["event_chance"].get(kind, 1.0))
        pool = [(m, self.ambient_p(m, desc + " " + key_text, mult)) for m in self.active_members()]
        passed = [(m, p) for m, p in pool if p > 0 and self.rng.random() < p]
        if not passed:
            return
        m = self.weighted_pick(passed)
        self.last_ambient = now()
        hint = ""
        if kind == "zone":
            src, hint = self.director_topic(m, force=None)
        lines = self.ai_reply(m, "Event just happened: %s React in character, briefly. %s" % (desc, hint), self.w("w_reaction"), True, topics=(kind == "zone"))
        if lines:
            self.chimes(m, lines[-1], self.w("w_reaction"), desc)

    def idle_tick(self):
        mode = self.mode()
        secs = float(self.cfg["idle_chatter_seconds"])
        if secs <= 0 or mode == "script" or not self.enabled or now() < self.scene_end:
            return
        if self.cs_active:
            return          # v4.2.4: no idle chatter during a cutscene
        if self.ambient_deferred() or self.in_conversation():
            return          # Give the player time to follow up.
        if self.camp_was_inside and self.camp_inside():
            return          # camp_idle sets the pace inside the tent
        if now() - self.last_idle < secs or now() - self.last_player_t > 900:
            return
        self.last_idle = now()
        pool = [(m, self.ambient_p(m, "")) for m in self.active_members() if m.talk > 0]
        passed = [(m, p) for m, p in pool if self.rng.random() < max(p, 0.05) * 2]
        if not passed:
            return
        m = self.weighted_pick(passed)
        src, hint = self.director_topic(m)
        lines = self.ai_reply(m, "A quiet moment on the road in %s. Make brief idle small talk. %s Do not start new plot." % (
            self.zone_name or "the wilds", hint), self.w("w_ambient"), False, topics=True)
        if lines:
            self.last_ambient = now()

    # ---- v4.3.0: camp life in the Mog Tent (camp.py reads the tent's signal; the Tale Keeper decides what is said)
    def camp_opts(self):
        return camp_mod.options(self.cfg)

    def camp_state(self):
        """What is true at camp right now, or None. Safe from any thread: it only reads the file."""
        cp = getattr(self, "camp", None)
        if cp is None or not self.camp_opts()["enabled"]:
            return None
        try:
            s = cp.read(self.player, self.zone_id)
            for x in (s.mates if s else ()):
                m = self.find_member(x["name"])         # the squad sheet's spelling
                x["name"] = m.name if m else x["name"]
            return s
        except Exception as e:
            if not getattr(self, "_camp_err", None):
                self._camp_err = True
                log("!! camp signal ignored: %s" % e)
            return None

    def camp_inside(self):
        s = self.camp_state()
        return s if s and s.inside else None

    def camp_guard(self, need_inside, by_player=True):
        """Checked again when a line is due: still the same undisturbed camp, and the player has not started talking."""
        tok, t0 = self.camp_token, now()

        def still():
            if tok != self.camp_token or self.in_fight or self.cs_active or not self.enabled:
                return False
            if by_player and (self.last_player_t > t0 or self.player_waiting()):
                return False
            return bool(self.camp_inside()) if need_inside else self.camp_opts()["enabled"]
        return still

    def player_waiting(self):
        """The player said something that has not been handled yet."""
        q = getattr(self, "events", None)
        return any(e.get("t") == "chat" and e.get("self") for e in list(q.queue)) if q else False

    def camp_say(self, m, situation, weight, still, most=0, to=None):
        """Generate now, speak later, remember only what was really said."""
        if not still():
            return None
        for ask in (situation, situation + (" Speak to %s directly and say you, not their name." % to if to else " Say something new.")):
            lines = [l for l in self.gen_lines(m, ask, True) or [] if not (camp_mod.stale(str(l), self.camp_said) or camp_mod.claims_work(str(l)))]
            spoken = [l for l in lines if not isinstance(l, narration.Action)]
            if to and any(camp_mod.about_not_to(l, to) for l in spoken):
                spoken = lines = []
            if spoken:
                break
        if not spoken or not still():
            return None         # better quiet than a repeat or a made-up meal
        if most:
            lines = spoken[:most]
        self.camp_said = (self.camp_said + [str(l) for l in lines])[-14:]
        t = max(now(), self.speech_end)
        for i, l in enumerate(lines):
            t += self.beat_gap(lines, i, self.cfg["reply_delay_seconds"] + (0.04 * len(l)) + (1.5 if i else 0.0)) * self.cfg["delay_scale"]

            def go(l=l):
                if still():
                    self.raw_emit(l.kind if isinstance(l, narration.Action) else "party", m.name, l)
                    self.mem.add(m.name, l, weight, False, "squad")
            self.schedule_at(t, go)
        self.speech_end = t
        return lines

    def camp_mates(self, s, seated=True):
        """Mates who may talk at camp: summoned, talkative at all, and really on a cushion."""
        sat = {n.lower() for n in s.seated()}
        return [m for m in self.active_members() if m.talk > 0 and (not seated or m.name.lower() in sat)]

    def camp_scene(self, what, s):
        """A written scene for this moment, when one fits. True when it plays."""
        if self.mode() not in ("script", "mixed") or self.party_step_aside():
            return False
        names = [m.name for m in self.active_members()]
        for sc_ in self.scenes.values():
            if not any(k == "camp" and camp_mod.scene_match(arg, what, s) for k, arg in sc_.triggers):
                continue
            who = camp_mod.cast(s, [x for st in sc_.steps for x in st if isinstance(x, str)], names, self.rng)
            if who is None or not self.can_play(sc_):
                continue
            self.play_scene(sc_, camp=(who, s))
            self.camp_scene_end = self.scene_end
            return True
        return False

    def camp_hush(self, why):
        """Drop every camp line still waiting."""
        self.camp_token += 1
        if self.scene_end == self.camp_scene_end:
            self.scene_end = min(self.scene_end, now())
        log("camp: quiet (%s)" % why)

    def camp_busy(self):
        return (not self.enabled or self.cs_active or self.in_fight or now() < self.scene_end or
                self.ambient_deferred() or self.in_conversation())

    def camp_tick(self):
        if getattr(self, "camp", None) is None or now() - self.camp_polled < 1.0:
            return
        self.camp_polled = now()
        s = self.camp_state()
        was, self.camp_was_inside = self.camp_was_inside, bool(s and s.inside)
        if was and not self.camp_was_inside:
            self.camp_hush("the player left the tent, or trouble")
        elif self.camp_was_inside and not was:
            self.last_idle = now()          # settle in first
        if s is None:
            return
        self.station_lines(s)
        news = self.camp.news(s)
        for what in news:
            log("camp: %s" % what)
            if what in ("entered", "all_seated"):
                self.camp_visited = s.session, s.ends
            elif what in ("packed", "expired") and self.camp_visited == (s.session, s.ends):
                self.camp_visited = None
                self.mem.add("EVENT", "%s and the squad made camp at %s in the %s Mog Tent." % (
                    self.player, self.zone_name or "the wilds", s.style_name), self.w("w_player_event"), True, "event")
        worth = [w for w in news if w in camp_mod.MOMENTS]
        if worth:
            self.camp_moment(worth[-1], s)
        elif s.inside:
            self.camp_idle(s)

    def station_lines(self, s):
        """v4.3.3: keep a few lines ready for the mates who work a station (Mog Tent 0.2.15 and newer).
        Written ahead of time from their sheet and the Tale Keeper's topics. Nothing here is remembered as story."""
        if s.said is None or not s.inside:
            return
        shelf, t = self.shelf, time.time()
        said = shelf.spent(s, t)
        if said:
            self.camp_said = (self.camp_said + said)[-14:]
            self.last_idle = max(self.last_idle, now() - 20.0)      # they just spoke: small talk can wait a little
        shelf.write(P("bridge", shelf.FILE), s.owner, t)
        if t < shelf.next or self.camp_busy() or self.player_waiting() or not self.ai_allowed():
            return
        job = shelf.missing(s, t)
        m = self.find_member(job[2]["name"]) if job else None
        if not m or m not in self.camp_mates(s):
            shelf.next = t + 5.0
            return
        station, kind, mate = job
        hint = self.director_topic(m)[1]
        self._tl.at_station = True
        try:
            got = self.gen_lines(m, camp_mod.work_ask(kind, self.player, hint)) or []
        finally:
            self._tl.at_station = False
        text = camp_mod.work_line([ascii_chat(l) for l in got if not isinstance(l, narration.Action)], self.player, kind,
                                  [x.name for x in self.active_members()])
        ready = [x["text"] for x in shelf.items]
        if text and not camp_mod.stale(text, self.camp_said + ready):
            shelf.add(station, kind, mate, text, time.time())
            log("camp: %s has a line ready at the %s station" % (m.name, station))
            shelf.write(P("bridge", shelf.FILE), s.owner, time.time())
            shelf.next = time.time() + 4.0
        else:
            shelf.next, shelf.rest[(station, kind)] = time.time() + 8.0, time.time() + 90.0

    def camp_moment(self, what, s):
        chance, need_inside, words = camp_mod.MOMENTS[what]
        if self.camp_busy() or (need_inside and not s.inside):
            return
        if what != "last_light" and now() - self.camp_last_moment < float(self.camp_opts()["moment_cooldown_seconds"]):
            return
        settled = what not in ("pitched", "moved")      # a word while setting up must not cost the first one by the fire
        if self.camp_scene(what, s):
            self.last_idle = now()
            self.camp_last_moment = now() if settled else self.camp_last_moment
            return
        if not self.ai_allowed() or self.rng.random() >= chance:
            return
        pool = [(m, m.talk) for m in self.camp_mates(s, seated=need_inside)]
        if not pool:
            return
        self.last_idle = self.last_ambient = now()
        self.camp_last_moment = now() if settled else self.camp_last_moment
        m = self.weighted_pick(pool)
        self.camp_say(m, "%s React in character with one short spoken line. Do not start new plot." % camp_mod.fill(
            words, {}, self.player, s.style_name), self.w("w_ambient"), self.camp_guard(need_inside), most=1)

    def camp_idle(self, s):
        secs = float(self.cfg["idle_chatter_seconds"])
        if secs <= 0 or self.camp_busy():
            return
        if now() - self.last_idle < camp_mod.pace(s, self.camp_opts(), secs, self.camp_roll):
            return
        self.last_idle, self.camp_roll = now(), self.rng.random()
        if self.camp_scene("quiet", s) or not self.ai_allowed():
            return
        pool = [(m, self.ambient_p(m, "")) for m in self.camp_mates(s)]
        passed = [(m, p) for m, p in pool if self.rng.random() < max(p, 0.05) * 2]
        if not passed:
            return
        m = self.weighted_pick(passed)
        self.last_ambient = now()
        src, hint = self.director_topic(m, camp=s)
        still = self.camp_guard(True)
        w = self.w("w_ambient")
        if s.posture == "heal":
            self.camp_say(m, "It is quiet in the tent and %s is resting. Murmur one short, gentle line. %s Do not start new plot." % (
                self.player, hint), w, still, most=1)
            return
        lines = self.camp_say(m, "A quiet moment around the fire. Make easy small talk with the others. %s Do not start new plot." % hint, w, still)
        # Sitting down with them is an invitation: someone answers, and sometimes it goes back once more.
        first, chances = m, ((0.75, 0.35) if s.posture == "sit" else (0.3,))
        others = [x for x in self.camp_mates(s) if x is not m]
        if not lines or not others:
            return
        speaker, answerer = first, None
        for chance in chances:
            said = " ".join(l for l in lines if not isinstance(l, narration.Action))
            if not said or self.rng.random() >= chance:
                return
            who = camp_mod.named(said, [x.name for x in self.camp_mates(s) if x is not speaker])
            answerer = (self.find_member(who) if who else None) or answerer or self.weighted_pick([(x, x.talk) for x in others])
            lines = self.camp_say(answerer, '%s just said by the fire: "%s". Answer %s with one short friendly line, on the same subject. Talk to %s as you.' % (
                speaker.name, said, speaker.name, speaker.name), w, still, most=1, to=speaker.name)
            if not lines:
                return
            speaker, answerer = answerer, speaker

    def cmd_camp(self, rest):
        S = self.say_sys
        v = rest.strip().lower()
        if v in ("on", "off"):
            on = v == "on"
            raw = read_json(P("config.json"), {}) or {}
            mine = raw.get("camp") if isinstance(raw.get("camp"), dict) else {}
            mine["enabled"] = on
            raw["camp"] = mine
            write_json(P("config.json"), raw)
            self.cfg.setdefault("camp", {})["enabled"] = on
            if not on:
                self.camp_hush("turned off")
            S("Camp talk: %s." % v)
            return
        if v:
            S("Usage: /sc camp   |   /sc camp on|off")
            return
        if getattr(self, "camp", None) is None:
            S("Camp talk is not available (see the bridge window).")
            return
        if not self.camp_opts()["enabled"]:
            S("Camp talk is off. /sc camp on turns it back on.")
            return
        s = self.camp_state()
        if s is None or not s.camp:
            S("Camp talk is on. Camp: %s." % (self.camp.why or "no tent standing right now"))
            return
        S("Camp talk is on. %s tent, %s, %s left." % (s.style_name, "trouble outside" if s.trouble else
          "you are inside (%s)" % s.posture if s.inside else "you are outside", camp_mod.time_left(s)))
        if s.mates:
            S("Seats: " + ", ".join("%s: %s%s" % (m["name"], m["station"], "" if m["seated"] else " (on the way)") for m in s.mates))
        if self.party_step_aside():
            S("Forever's own squad chat is on, so the squad does not talk through Squad Chatter. Turn that off for camp talk.")

    def director_topic(self, m, force=None, camp=None):
        """(source, hint) from the Tale Keeper's prioritized blend; logs `talekeeper: topic <- source`."""
        c = self.cfg.get("talekeeper")
        if self.director is None or not (isinstance(c, dict) and c.get("enabled", True)):
            topics = sorted(m.interests, key=lambda i: -i["weight"])[:3]
            return "interest", (("Maybe touch on: %s." % self.rng.choice(topics)["topic"]) if topics else "")
        fire = None
        if camp:
            fire = camp_mod.topics(camp, m.name, [x.name for x in self.active_members()], self.recently_defeated(2700), rng=self.rng)
        src, hint = self.director.choose_topic(self.rng, m, self.zone_name, self.weather_id, self.vtime, force=force, player=self.player,
                                               **({"camp": fire} if fire else {}))
        if src:
            log("talekeeper: topic <- %s" % src)
        return src, hint

    def cmd_story(self, rest):
        S = self.say_sys
        r = rest.strip()
        if r.lower().startswith("add"):
            txt = r[3:].strip()
            if not txt:
                S("Usage: /sc story add <text>   (adds a dated line to story\\player_story.md; the squad treats it as canon)")
                return
            if self.director:
                self.director.ps.add(txt)
                self.mem.add("Story", txt, self.w("w_player_event"), True, "story")
                S("Added to your story (story\\player_story.md). The Tale Keeper will treat it as canon.")
            return
        if self.director is None:
            S("The Tale Keeper director is not available.")
            return
        ents = self.director.ps.entries()[-3:]
        beats = self.director.active_beats()
        S("Story focus (priority order): 1) your own story: %s" % (" | ".join(t for _, t in ents) if ents else "(nothing written yet; /sc story add <text>)"))
        if beats:
            S("   current scene: " + " / ".join(beats[-3:]))
        S("2) mission/quest: %s" % (self.story_log.summary() if self.story_log else "no log"))
        S("3) zone: %s" % (self.director.zone_block(self.zone_name or "", self.weather_id, self.vtime) or "unknown"))
        ch = self.director.last_choice[0]
        S("Last topic chosen: %s" % (ch or "none yet"))

    # ---- commands
    def on_command(self, line, ev):
        parts = line.split(None, 1)
        verb = parts[0].lower() if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        S = self.say_sys
        try:
            if verb in ("on", "off"):
                self.enabled = verb == "on"
                self.reset_nearby()
                S("Tale keeper is now %s." % ("listening" if self.enabled else "paused"))
            elif verb == "say":
                if not rest:
                    S("Usage: /sc say <text>")
                else:
                    if not self.notebook_chat(rest):
                        self.player_says(rest, broadcast=True)
            elif verb == "narration":
                self.cmd_narration(rest)
            elif verb == "emotes":
                self.cmd_emotes(rest)
            elif verb == "story":
                self.cmd_story(rest)
            elif verb == "camp" and camp_mod:
                self.cmd_camp(rest)
            elif verb in ("track", "tally", "untrack", "tallies"):
                if getattr(self, "tallies", None) is None:
                    S("Tallies are not available.")
                    return
                for l in self.tallies.command(verb, rest, self.tally_mates()) or []:
                    S(l)
            elif verb in ("nearby", "mobs"):
                nl = self.nearby_line()
                S(nl or "Nearby mobs: unknown (no reliable recent scan).")
                if nl:
                    for item in getattr(self, "sightings", [])[:10]:
                        if item.landmark or item.check >= 0 or item.attacked or item.estimate:
                            S(item.description(measured=True))
                if getattr(self, "nearby_scan", "") and now() - self.nearby_mobs_t <= self.nearby_ttl():
                    S("Scan: " + self.nearby_scan)
            elif verb == "pronouns":
                want = (rest or "").strip().lower()
                if want in ("auto", "race", ""):
                    if want:
                        self.cfg["player_pronouns"] = ""
                        self.save_cfg_key("player_pronouns", "")
                elif self.normalize_pronouns(want):
                    self.cfg["player_pronouns"] = self.normalize_pronouns(want)
                    self.save_cfg_key("player_pronouns", self.cfg["player_pronouns"])
                else:
                    S("Usage: /sc pronouns he|she|they|auto")
                    return
                S("Player pronouns: %s%s" % (self.player_pronouns() or "unknown", "" if self.cfg.get("player_pronouns") else " (auto from race)"))
                obj = self.objective_line()
                if obj:
                    S(obj)
            elif verb == "status":
                S("Mode %s | model %s | Ollama %s | members: %s" % (
                    self.mode(), self.cfg["ollama"]["model"],
                    {True: "OK", False: "NOT reachable", None: "not tried yet"}[self.llm.up],
                    ", ".join("%s(%d)" % (m.name, m.talk) for m in self.active_members()) or "none enabled"))
                if self.llm.last_error and self.llm.up is not True:
                    S(self.llm.last_error)
                if self.packs:
                    S(self.packs.summary())
                if self.fsync:
                    S(self.fsync.summary())
            elif verb == "who":
                for m in self.members:
                    if m.enabled:
                        S("%s - %s %s (%s), %s %d: %s" % (m.name, m.data.get("race", ""), m.data.get("job", ""), m.data.get("role", ""),
                                                      mood_label(m.talk), m.talk, m.describe_interests()))
                if not self.active_members():
                    S("No enabled members. Set enabled:true in a squad\\*.json sheet and /sc reload.")
            elif verb == "mode":
                v = rest.lower()
                if v not in ("ai", "script", "mixed"):
                    S("Mode is %s. Use /sc mode ai | script | mixed" % self.mode())
                else:
                    self.cfg["mode"] = v
                    self.save_cfg_key("mode", v)
                    S("Mode set to %s. %s" % (v, {"ai": "The local model drives the dialogue.",
                                                  "script": "Only your scripted scenes speak.",
                                                  "mixed": "Scenes play when triggered; AI fills the gaps."}[v]))
            elif verb == "chance":
                try:
                    v = int(clamp(float(rest), 0, 100))
                    self.cfg["chance"] = v
                    self.save_cfg_key("chance", v)
                    S("Ambient chatter chance set to %d%%." % v)
                except ValueError:
                    S("Usage: /sc chance <0-100>  (now %d)" % self.cfg["chance"])
            elif verb == "note":
                if not rest:
                    S("Usage: /sc note <text>")
                else:
                    self.mem.add_note(rest)
                    S("Noted. The squad will remember it.")
            elif verb == "recap":
                if rest.lower().startswith("update"):
                    S(self.mem.summarize(force=True))
                txt = self.mem.recap_text() or "(No recap yet.)"
                notes = self.mem.notes_text(3)
                S("Previously on...")
                for l in self.wrap(txt, 100)[:8]:
                    self.raw_emit("narr", "", l)
                if notes:
                    S("Latest notes:")
                    for l in notes.splitlines():
                        S(l)
            elif verb in ("scenes",) or (verb == "play" and not rest):
                if not self.scenes:
                    S("No scenes found in story\\scripts.")
                for sc_ in self.scenes.values():
                    trig = ", ".join("%s %s" % t for t in sc_.triggers) or "manual"
                    S("%s - %s [%s]%s" % (sc_.name, sc_.title, trig, " (played)" if sc_.name in self.state["played_once"] else ""))
            elif verb == "play":
                sc_ = self.scenes.get(rest.lower().replace(" ", "_"))
                if sc_ is None:
                    S("No scene called '%s'. /sc play lists them." % rest)
                else:
                    self.scene_end = 0
                    self.play_scene(sc_, manual=True)
            elif verb == "sc":
                self.cmd_sc(rest)
            elif verb == "ls":
                if not self.ls:
                    S("The linkshell module is not available (see the bridge window).")
                else:
                    self.ls.command(rest, ev)
            elif verb == "reload":
                self.cfg = self.load_config()
                self.reset_nearby()
                if self.packs:
                    self.packs.set_config(self.cfg.get("packs"))
                    self.packs.refresh()
                self.flush_dirty()
                if self.fsync:
                    self.fsync.configure(self.cfg.get("forever_sync"))
                    self.fsync.sync([])
                self.members = load_members()
                if self.ls:
                    self.ls.flush()
                    self.ls.load()
                self.guest_sheets = load_guest_sheets()
                self.scenes = parse_scripts()
                S("Reloaded config, %d members (%d enabled), %d scenes." % (len(self.members), len(self.active_members()), len(self.scenes)))
            elif verb == "talk":
                a = rest.split()
                if len(a) != 2:
                    S("Usage: /sc talk <name> <0-100|silent|quiet|normal|chatty>")
                else:
                    m, lvl = self.find_member(a[0]), parse_level(a[1])
                    if not m or lvl is None:
                        S("Couldn't find member '%s' or level '%s'." % (a[0], a[1]))
                    else:
                        self.set_talk(m, lvl, "command")
                        S("%s is now %s (%d)." % (m.name, mood_label(lvl), lvl))
                        if self.party_step_aside():
                            S("Saved on this pack's overlay. While Forever's squad chat is on, its mates use the talkativeness on their Forever sheet (launcher Personality), not this number.")
            elif verb == "mood":
                a = rest.split()
                if len(a) != 2 or a[1].lower() not in PRESETS:
                    S("Usage: /sc mood <name> <silent|quiet|normal|chatty>")
                else:
                    m = self.find_member(a[0])
                    if not m:
                        S("No member called '%s'." % a[0])
                    else:
                        self.set_talk(m, PRESETS[a[1].lower()], "mood command")
                        S("%s is feeling %s." % (m.name, a[1].lower()))
            elif verb == "interest":
                a = shlex.split(rest) if rest else []
                if len(a) >= 3:
                    m = self.find_member(a[0])
                    if not m:
                        S("No member called '%s'." % a[0])
                    else:
                        w = self.parse_weight(a[2])
                        kws = a[3].split(",") if len(a) > 3 else None
                        it = m.set_interest(a[1], w, kws)
                        m.save()
                        self.log_nudge("%s interest '%s' set to %.2f (command)" % (m.name, a[1], w))
                        S("%s now rates '%s' at %.2f." % (m.name, a[1], it["weight"]))
                else:
                    m = self.find_member(a[0]) if a else None
                    if m:
                        for i in sorted(m.interests, key=lambda x: -x["weight"]):
                            S("%s: %.2f" % (i["topic"], i["weight"]))
                    else:
                        S('Usage: /sc interest <name> "<topic>" <0-1> [kw1,kw2]   (or /sc interest <name> to list)')
            elif verb == "style":
                a = rest.split()
                if not a:
                    S("Talk style: %s (global). Use /sc style fantasy|mmo|mixed, or /sc style <name> <style>." % norm_style(self.cfg.get("style"), "fantasy"))
                    for m in self.active_members():
                        if norm_style(m.data.get("style")):
                            S("%s: %s (own setting)" % (m.name, m.data["style"]))
                elif len(a) == 1:
                    st = norm_style(a[0])
                    if not st:
                        S("Unknown style '%s'. Use fantasy, mmo or mixed." % a[0])
                    else:
                        self.cfg["style"] = st
                        self.save_cfg_key("style", st)
                        S("Talk style set to %s." % st)
                else:
                    st = norm_style(a[-1])
                    nm = " ".join(a[:-1])
                    m = self.find_member(nm) or self.guests.get(nm.lower())
                    if a[-1].lower() in ("default", "reset", "global") and m:
                        if isinstance(m, Guest):
                            m.style = None
                        else:
                            m.data.pop("style", None); m.save()
                        S("%s now uses the global style." % m.name)
                    elif not m or not st:
                        S("Usage: /sc style <name> <fantasy|mmo|mixed|default>")
                    else:
                        self.set_member_style(m, st, "command")
                        S("%s now talks in the %s style." % (m.name, st))
            elif verb == "guests":
                gs = list(self.guests.values())
                if not self.gcfg()["enabled"]:
                    S("Guests are disabled in config.json (guests.enabled).")
                elif not gs:
                    S("No guests right now. Talk to an NPC, or /sc guest add <name>.")
                for g in gs:
                    S("%s - %s, talk %d, style %s%s%s%s" % (g.name, "generic" if g.generic else "known", g.talk, self.style_for(g),
                                                        ", story" if g.story else "", ", special" if g.special else "",
                                                        (", %.1f yalms" % g.dist) if g.dist is not None else ""))
            elif verb == "guest":
                a = rest.split(None, 1)
                sub = a[0].lower() if a else ""
                if sub == "add_target":
                    self.raw_emit("add_target_guest", "", "")
                    log("requested current target from Lua for guest add")
                elif sub == "add":
                    gname = a[1].strip() if len(a) > 1 else (ev.get("target") or "").strip()
                    if not gname:
                        S("Usage: /sc guest add [name] (or target an NPC/bot in game first)  |  /sc guest drop <name>")
                    else:
                        g = self.add_guest(gname, how="manual", idx=ev.get("target_idx"), manual=True)
                        if g:
                            g.manual = True
                            S("%s joined the chatter as a guest." % g.name)
                        else:
                            S("Couldn't add '%s' as a guest (disabled, a party/squad name, or generic guests are off and it has no sheet)." % gname)
                elif sub in ("drop", "remove") and len(a) == 2:
                    S("Dropped %s." % a[1] if self.drop_guest(a[1], "manual") else "No active guest called '%s'." % a[1])
                else:
                    S("Usage: /sc guest add [name]  |  /sc guest drop <name>  |  /sc guests")
            elif verb in ("enable", "disable"):
                m = self.find_member(rest)
                if not m:
                    S("No member called '%s'." % rest)
                else:
                    m.enabled = verb == "enable"
                    m.save()
                    S("%s is now %s." % (m.name, "enabled" if m.enabled else "disabled"))
            elif verb in ("", "help"):
                S("Type /sc help in game for the command list.")
            else:
                S("Unknown command '%s'. /sc help lists them." % verb)
        except Exception as e:
            log("!! command error: %s\n%s" % (e, traceback.format_exc()))
            S("Oops, that command failed: %s" % e)

    # ---- skillchain callouts
    def save_skillchains_key(self, key, value):
        raw = read_json(P("config.json"), {}) or {}
        sc_ = raw.get("skillchains") if isinstance(raw.get("skillchains"), dict) else {}
        sc_[key] = value
        raw["skillchains"] = sc_
        write_json(P("config.json"), raw)

    def save_callouts_key(self, key, value):
        raw = read_json(P("config.json"), {}) or {}
        co = raw.get("callouts") if isinstance(raw.get("callouts"), dict) else {}
        co[key] = value
        raw["callouts"] = co
        write_json(P("config.json"), raw)

    def cmd_sc(self, rest):
        S = self.say_sys
        if not self.engine:
            S("Skillchain callouts are not available (see the bridge window).")
            return
        a = rest.split()
        v = a[0].lower() if a else ""
        if v in ("off", "minimal", "normal", "full"):
            self.cfg["callouts"]["verbosity"] = v
            self.save_callouts_key("verbosity", v)
            S("Skillchain callouts: %s%s" % (v, {"off": " (silent)", "minimal": " (skillchain + burst lines only)",
                                                 "normal": " (+ TP ready and opening/closing tips)",
                                                 "full": " (+ every weapon skill and burst reminders)"}[v]))
        elif v in ("mute", "unmute", "off_for", "on_for") and len(a) > 1:
            m = self.find_member(a[1])
            if not m:
                S("No member called '%s'." % a[1])
                return
            co = m.data.get("callouts") if isinstance(m.data.get("callouts"), dict) else {}
            co["enabled"] = v in ("unmute", "on_for")
            m.data["callouts"] = co
            m.save()
            S("%s will %s skillchain callouts." % (m.name, "make" if co["enabled"] else "not make"))
        elif v == "player" and len(a) > 1 and a[1].lower() in ("on", "off"):
            on = a[1].lower() == "on"
            self.cfg.setdefault("skillchains", {})["include_player"] = on
            self.save_skillchains_key("include_player", on)
            S("Skillchain suggestions with you: %s." % ("on" if on else "off (you are left out)"))
        elif v == "exclude" and len(a) > 1:
            m = self.find_member(a[1])
            label = m.name if m else a[1]
            sc_ = self.cfg.setdefault("skillchains", {})
            cur = [str(x) for x in (sc_.get("exclude_mates") or [])]
            want_off = (a[2].lower() == "on") if len(a) > 2 and a[2].lower() in ("on", "off") else (label.lower() not in [x.lower() for x in cur])
            cur = [x for x in cur if x.lower() != label.lower()]
            if want_off:
                cur.append(label)
            sc_["exclude_mates"] = cur
            self.save_skillchains_key("exclude_mates", cur)
            S("%s is %s skillchain suggestions.%s" % (label, "left out of" if want_off else "back in",
                                                    (" Excluded: " + ", ".join(cur)) if cur else ""))
        elif v == "casters" and len(a) > 1 and a[1].lower() in ("on", "off"):
            on = a[1].lower() == "on"
            self.cfg.setdefault("skillchains", {})["exclude_caster_jobs"] = on
            self.save_skillchains_key("exclude_caster_jobs", on)
            S("Caster/backline mates %s skillchain suggestions." % ("are left out of" if on else "can be named in"))
        elif v == "weapon" and len(a) >= 2 and a[1].lower() in ("player", "me", "you"):
            if len(a) == 2:
                cur = self.engine.player_weapon_manual or self.engine.player_equipped_weapon or "auto (not detected yet)"
                S("Your weapon: %s. Use /sc sc weapon player <sword|axe|dagger|... | auto>" % cur)
                return
            wraw = " ".join(a[2:]).strip()
            if wraw.lower() in ("auto", "clear", "none", "reset"):
                self.engine.player_weapon_manual = None
                S("Your weapon is back to auto (equipped main hand / weapon skills you use).")
                return
            wnorm = __import__('sc_engine').normalize_weapon(wraw)
            if not wnorm:
                S("Unknown weapon '%s'. Try: sword, great_sword, axe, great_axe, dagger, hand_to_hand, club, staff, scythe, polearm, katana, great_katana, archery, marksmanship." % wraw)
                return
            self.engine.player_weapon_manual = wnorm
            S("Your weapon set to %s for skillchain suggestions." % wnorm)
        elif v == "weapon" and len(a) >= 2:
            m = self.find_member(a[1])
            if not m:
                S("No member called '%s'." % a[1])
                return
            if len(a) == 2:
                cur = self.engine.confirmed_weapon(m.name) or "auto (unconfirmed)"
                S("%s weapon: %s. Use /sc sc weapon %s <sword|axe|dagger|... | auto>" % (m.name, cur, m.name))
                return
            wraw = " ".join(a[2:]).strip()
            co = m.data.get("callouts") if isinstance(m.data.get("callouts"), dict) else {}
            if wraw.lower() in ("auto", "clear", "none", "reset"):
                co.pop("weapon", None)
                co.pop("weapon_manual", None)
                m.data["callouts"] = co
                m.save()
                self.engine.observed_weapon.pop(m.name.lower(), None)
                S("%s weapon reset to auto (will learn from Forever or combat)." % m.name)
                return
            wnorm = __import__('sc_engine').normalize_weapon(wraw)
            if not wnorm:
                S("Unknown weapon '%s'. Try: sword, great_sword, axe, great_axe, dagger, hand_to_hand, club, staff, scythe, polearm, katana, great_katana, archery, marksmanship." % wraw)
                return
            co["weapon"] = wnorm
            co["weapon_manual"] = True
            m.data["callouts"] = co
            m.save()
            self.engine.observed_weapon[m.name.lower()] = wnorm
            S("%s weapon set to %s." % (m.name, wnorm))
        elif v == "test":
            S(self.engine.simulate())
        elif v in ("pool", "ws") and len(a) > 1:
            pool = self.engine.pool(" ".join(a[1:]))
            S("%s: %s" % (" ".join(a[1:]), ", ".join(w["name"] for w in pool) or "no known weapon skills (add callouts.ws to the sheet, or they will be learned as they use them)"))
        elif v == "info" and len(a) > 1:
            t = self.engine.data.info(" ".join(a[1:]))
            S(t or "I do not know a weapon skill called '%s'." % " ".join(a[1:]))
        elif v == "list" and len(a) > 1:
            cat = a[1].lower()
            rows = self.engine.data.list_category(cat) + (self.engine.data.list_category("ergon") if cat == "mythic" else [])
            if not rows:
                S("Categories: relic, mythic, ergon, empyrean, aeonic, joke, later_other, normal")
            else:
                S("%s (%d): %s" % (cat, len(rows), ", ".join("%s (%s)" % (w["name"], " ".join(j.upper() for j in w["jobs"]) or "-") for w in rows)
                                    if cat != "normal" else ", ".join(w["name"] for w in rows[:40]) + " ..."))
        elif v in ("", "status"):
            S(self.engine.status())
            S("Use /sc sc off|minimal|normal|full, /sc sc weapon <name|player> <type|auto>, /sc sc mute <name>, /sc sc player on|off, /sc sc exclude <mate> on|off, /sc sc test, /sc sc pool <name>, /sc sc info <ws>")
        else:
            S("Usage: /sc sc off|minimal|normal|full | mute <name> | unmute <name> | test | pool <name> | info <ws> | list <relic|mythic|empyrean|aeonic>")

    # ---- threads
    def scheduler_loop(self):
        while self.running:
            with self.sched_cv:
                while self.running and (not self.sched or self.sched[0][0] > now()):
                    timeout = 0.5 if not self.sched else max(0.0, min(0.5, self.sched[0][0] - now()))
                    self.sched_cv.wait(timeout)
                if not self.running:
                    return
                _, _, fn = heapq.heappop(self.sched)
            try:
                fn()
            except Exception as e:
                log("!! scheduled item failed: %s" % e)

    def worker_loop(self):
        last_flush = now()
        while self.running:
            try:
                ev = self.events.get(timeout=0.5)
            except queue.Empty:
                ev = None
            try:
                if ev is not None:
                    self.handle(ev)
                if self.enabled and self.events.empty():
                    self.flush_goals()
                self.camp_tick()
                self.idle_tick()
                self.forever_tick()
                self.guest_timeout_tick()
                if self.ls:
                    self.ls.tick()
                if now() - last_flush > 30:
                    last_flush = now()
                    self.flush_dirty()
                if self.mem.since_summary >= int(self.cfg["memory"]["summary_every"]):
                    log(self.mem.summarize())
            except Exception as e:
                log("!! error handling %s: %s\n%s" % (ev, e, traceback.format_exc()))

    def tail_loop(self):
        path = P("bridge", "outbox.jsonl")
        pos = 0
        try:
            pos = os.path.getsize(path)      # ignore stale lines from a previous run
        except OSError:
            pass
        buf = b""
        while self.running:
            try:
                size = os.path.getsize(path)
                if size < pos:
                    pos, buf = 0, b""
                if size > pos:
                    with open(path, "rb") as f:
                        f.seek(pos)
                        chunk = f.read(size - pos)
                    pos += len(chunk)
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            self.events.put(json.loads(line.decode("utf-8", "replace")))
                        except ValueError:
                            log("!! bad outbox line: %r" % line[:80])
            except OSError:
                pass
            time.sleep(0.15)

    def trim_files(self):
        for fn in ("outbox.jsonl", "inbox.txt", "track.txt"):
            path = P("bridge", fn)
            try:
                if fn == "inbox.txt" or os.path.getsize(path) > 2_000_000:
                    open(path, "w").close()
            except OSError:
                open(path, "w").close()

    def stop_requested(self):
        """Squad Chatter (the app) asks the bridge to stop by creating bridge/stop.request: the bridge then shuts down
        the normal way (memory summary and state saved), as with Ctrl+C in a console window."""
        path = P("bridge", "stop.request")
        if not os.path.exists(path):
            return False
        try:
            os.remove(path)
        except OSError:
            pass
        return True

    def run(self):
        os.makedirs(P("bridge"), exist_ok=True)
        self.trim_files()
        self.stop_requested()          # a stale request from an earlier run does not stop this one
        # padding + a 'hi' line: tells an already-running addon to introduce itself again (player name, zone, party)
        with open(P("bridge", "inbox.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write("#" * 120 + "\n")
        self.raw_emit("hi", "", "bridge online")
        log("SquadChatter bridge %s | mode=%s | model=%s | %s" % (VERSION, self.mode(), self.cfg["ollama"]["model"], HOME))
        if self.fsync:
            log(self.fsync.summary())
        if self.packs:
            log(self.packs.summary() + (" | install root: %s" % self.packs.root if self.packs.root else " | install root not found"))
            self.apply_packs()
        log("members: %s | scenes: %s" % (", ".join("%s%s" % (m.name, "" if m.enabled else "(off)") for m in self.members) or "none",
                                         ", ".join(self.scenes) or "none"))
        if self.mode() != "script":
            ok = self.probe_ollama()
            if not ok:
                log("(Ollama not reachable right now - script scenes still work; AI lines will start once it's up.)")
        threading.Thread(target=self.scheduler_loop, daemon=True).start()
        threading.Thread(target=self.worker_loop, daemon=True).start()
        threading.Thread(target=self.tail_loop, daemon=True).start()
        # catch up on summarizing anything left over from last time
        threading.Thread(target=lambda: log(self.mem.summarize()), daemon=True).start()
        if os.environ.get("SQUADCHATTER_APP"):
            log("Ready. Squad Chatter is listening while you play.")
        else:
            log("Ready. Leave this window open while you play. Ctrl+C to stop.")
        try:
            while self.running:
                time.sleep(0.5)
                if self.args.max_seconds and now() - self.t0 > self.args.max_seconds:
                    break
                if self.stop_requested():
                    log("Stop asked for by the Squad Chatter app. Saving and closing.")
                    break
        except KeyboardInterrupt:
            pass
        self.shutdown()

    t0 = now()

    def probe_ollama(self):
        try:
            req = urllib.request.Request(self.cfg["ollama"]["url"].rstrip("/") + "/api/tags")
            with urllib.request.urlopen(req, timeout=4) as r:
                data = json.loads(r.read().decode("utf-8"))
            names = [m.get("name", "") for m in data.get("models", [])]
            self.llm.up = True
            want = self.cfg["ollama"]["model"]
            if names and want not in names and (want + ":latest") not in names:
                log("!! Model '%s' is not installed. Installed: %s" % (want, ", ".join(names)))
                log("   Fix: run  ollama pull %s   or set a model you have in config.json" % want)
            else:
                log("Ollama OK (model %s)." % want)
            return True
        except Exception as e:
            self.llm.up = False
            log("!! Ollama not reachable at %s (%s)" % (self.cfg["ollama"]["url"], getattr(e, "reason", e)))
            return False

    def shutdown(self):
        log("Shutting down...")
        self.running = False
        self.flush_dirty()
        try:
            log(self.mem.summarize())
        except Exception as e:
            log("summary skipped: %s" % e)
        save_state(self.state)


def main():
    global HOME
    ap = argparse.ArgumentParser(description="SquadChatter bridge")
    ap.add_argument("--home", help="folder containing config.json/squad/story/bridge (default: next to this script)")
    ap.add_argument("--model")
    ap.add_argument("--ollama-url")
    ap.add_argument("--mode", choices=["ai", "script", "mixed"])
    ap.add_argument("--fast", action="store_true", help="no delays (testing)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--max-seconds", type=float, default=0, help="exit after N seconds (testing)")
    args = ap.parse_args()
    if args.home:
        HOME = os.path.abspath(args.home)
    # The desktop app and start_bridge scripts must never consume the same outbox twice.
    folder = os.path.join(HOME, "bridge")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "running.lock"), "a+b") as lock:
        if not lock.tell():
            lock.write(b"1")
            lock.flush()
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            import errno
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            print("A bridge is already running for this add-on.")
            return
        Bridge(args).run()


if __name__ == "__main__":
    main()
