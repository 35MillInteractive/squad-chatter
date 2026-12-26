"""forever_sync (v3.1): read XI Forever's own Squad data (read-only) and refresh SquadChatter sheets from it.

The storage format of Forever's squad data is not known yet, so everything is data-driven:
  config.json "forever_sync": {
      "enabled": true,
      "path": "",                 # file or folder holding the squad data; empty = auto-detect under the Forever install root
      "mapping": {...},           # see DEFAULT_MAPPING: logical field -> list of candidate keys (dot paths allowed)
      "respect_native_ai_chat": true,
      "native_ai_chat": "auto"    # auto | on | off
  }
Supported file formats: JSON and Lua tables (a safe literal parser, never executes code).
Squad Chatter's own extras (interests, style, callouts, memories, nudges ...) live in squad/overlay/<name>.json and are
laid over the synced sheet every time members are loaded, so a re-sync can never wipe them.
"""
import json
import os
import re

DEFAULT_MAPPING = {
    # logical field -> candidate keys, first hit wins. Keys may be dot paths ("personality.voice") and are matched
    # case-insensitively, ignoring spaces/underscores.
    "members": ["squad", "squadmates", "squad_members", "members", "mates", "companions", "party"],
    "name": ["name", "character_name", "charname"],
    "race": ["race", "race_name"],
    "face": ["face", "face_id"],
    "main_job": ["main_job", "mainjob", "job", "mjob"],
    "main_level": ["main_level", "mainjob_level", "main_job_level", "level", "mlvl", "job_level"],
    "sub_job": ["sub_job", "subjob", "sjob"],
    "sub_level": ["sub_level", "subjob_level", "sub_job_level", "slvl"],
    "role": ["role", "combat_role"],
    "behavior": ["behavior", "behaviour", "ai_behavior"],
    "personality": ["personality", "personality_text", "personality.description"],
    "preset": ["preset", "personality_preset", "personality.preset"],
    "voice": ["voice", "personality.voice"],
    "quirk": ["quirk", "personality.quirk"],
    "goal": ["goal", "personality.goal"],
    "fear": ["fear", "personality.fear"],
    "backstory": ["backstory", "personality.backstory"],
    "story_hooks": ["story_hooks", "storyhooks", "personality.story_hooks"],
    "voice_lines": ["how_they_sound", "how they sound", "voice_lines", "sample_lines", "lines", "personality.how_they_sound", "personality.lines"],
    "talkativeness": ["talkativeness", "talk", "chattiness", "personality.talkativeness"],
    "greet_called": ["greetings.when_called", "when_called", "greet_called", "greeting_called", "greetings.called"],
    "greet_level": ["greetings.level_up", "level_up", "greet_level", "greetings.levelup"],
    "greet_ko": ["greetings.knocked_out", "knocked_out", "greet_ko", "greetings.ko"],
    "greet_ws": ["greetings.weaponskill", "weaponskill", "greet_ws", "greetings.ws", "greetings.weapon_skill"],
    "native_ai_chat": ["living_world_ai_chat", "ai_chat", "living_world", "squad_ai_chat", "ai_chat_enabled"],
}

DEFAULTS = {
    "enabled": True,
    "path": "",
    "auto_detect": True,
    "poll_seconds": 15,
    "create_missing": True,
    "respect_native_ai_chat": True,
    "native_ai_chat": "auto",
    "native_ambient": "defer",      # defer = no ambient/idle/event lines from Squad Chatter while Forever's AI chat is on
    "greetings_as_lines": True,
    "mapping": {},
}

# keys Squad Chatter owns: kept in the overlay, never taken from Forever
OVERLAY_KEYS = ("interests", "style", "callouts", "aliases", "talkativeness_nudge")

SKIP_DIRS = {"dat", "rom", "rom2", "rom3", "rom4", "rom5", "rom6", "rom7", "rom8", "rom9", "sound", "sound2", "sound3",
             "sound4", "sound5", "sound6", "sound7", "sound8", "sound9", "music", "logs", "log", "screenshots", "addons",
             "plugins", "eras", "era-dats", "dat-backup", "__pycache__", "node_modules", ".git"}


# ------------------------------------------------------------------ Lua literal parser (no execution)
class LuaParseError(ValueError):
    pass


_TOK = re.compile(r"""\s*(?:(--\[\[.*?\]\])|(--[^\n]*)|(\.\.\.)|(\"(?:\\.|[^\"\\])*\")|('(?:\\.|[^'\\])*')|(\[\[.*?\]\])|(-?(?:0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+))|([A-Za-z_][A-Za-z0-9_]*)|(.))""", re.S)


def _tokens(src):
    out = []
    pos = 0
    while pos < len(src):
        m = _TOK.match(src, pos)
        if not m or m.end() == pos:
            break
        pos = m.end()
        if m.group(1) or m.group(2):
            continue
        if m.group(3):
            out.append(("dots", "..."))
        elif m.group(4) or m.group(5) or m.group(6):
            raw = m.group(4) or m.group(5) or m.group(6)
            if raw.startswith("[["):
                val = raw[2:-2]
            else:
                val = raw[1:-1]
                val = re.sub(r"\\(\d{1,3})", lambda k: chr(int(k.group(1))), val)
                val = val.replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"').replace("\\'", "'").replace("\\\\", "\\")
            out.append(("str", val))
        elif m.group(7):
            t = m.group(7)
            try:
                val = int(t, 16) if "x" in t.lower() and not t.lower().startswith("-0x") or t.lower().startswith("-0x") else (float(t) if any(c in t for c in ".eE") else int(t))
            except ValueError:
                val = float(t)
            out.append(("num", val))
        elif m.group(8):
            out.append(("name", m.group(8)))
        else:
            out.append(("sym", m.group(9)))
    return out


class _LuaParser:
    def __init__(self, src):
        self.t = _tokens(src)
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def next(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expect(self, val):
        k, v = self.next()
        if v != val:
            raise LuaParseError("expected %r, got %r" % (val, v))

    def value(self, depth=0):
        if depth > 40:
            raise LuaParseError("too deep")
        k, v = self.next()
        if k == "str" or k == "num":
            return v
        if k == "name":
            if v == "true":
                return True
            if v == "false":
                return False
            if v == "nil":
                return None
            raise LuaParseError("unsupported name %r" % v)
        if v == "{":
            return self.table(depth + 1)
        if v == "-" and self.peek()[0] == "num":
            return -self.next()[1]
        raise LuaParseError("unexpected %r" % (v,))

    def table(self, depth):
        arr, dic = [], {}
        while True:
            k, v = self.peek()
            if v == "}":
                self.next()
                break
            if k is None:
                raise LuaParseError("unterminated table")
            if v == "[":
                self.next()
                key = self.value(depth)
                self.expect("]")
                self.expect("=")
                dic[key] = self.value(depth)
            elif k == "name" and self.i + 1 < len(self.t) and self.t[self.i + 1][1] == "=":
                self.next()
                self.next()
                dic[v] = self.value(depth)
            else:
                arr.append(self.value(depth))
            k, v = self.peek()
            if v in (",", ";"):
                self.next()
        if dic and arr:
            for n, x in enumerate(arr, 1):
                dic.setdefault(n, x)
            return dic
        return dic if dic else arr


def parse_lua(src):
    """Parse Lua data: `return {...}`, `{...}`, or `name = {...}` assignments (collected into a dict)."""
    p = _LuaParser(src)
    assigns = {}
    result = None
    while p.peek()[0] is not None:
        k, v = p.peek()
        if v == "return":
            p.next()
            result = p.value()
        elif v == "{":
            result = p.value()
        elif k == "name":
            p.next()
            if p.peek()[1] == "=":
                p.next()
                assigns[v] = p.value()
            elif p.peek()[1] == "[":
                # name["key"] = value  / name[1] = value  (best effort)
                p.next()
                key = p.value()
                p.expect("]")
                p.expect("=")
                tgt = assigns.get(v)
                if not isinstance(tgt, (dict, list)):
                    tgt = {}
                    assigns[v] = tgt
                val = p.value()
                if isinstance(tgt, list):
                    tgt.append(val)
                else:
                    tgt[key] = val
            else:
                raise LuaParseError("unsupported statement near %r" % v)
        elif v in (";", "\n", "\r"):
            p.next()
        else:
            raise LuaParseError("unexpected %r" % (v,))
    if result is None:
        result = assigns if assigns else None
    elif assigns and isinstance(result, dict):
        for k2, v2 in assigns.items():
            result.setdefault(k2, v2)
    return result


def load_data_file(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        src = f.read()
    s = src.lstrip()
    if s.startswith("{") or s.startswith("["):
        try:
            return json.loads(src)
        except ValueError:
            pass
    return parse_lua(src)


# ------------------------------------------------------------------ mapping helpers
def _norm(k):
    return re.sub(r"[\s_\-]+", "", str(k)).lower()


def _get_ci(d, key):
    if not isinstance(d, dict):
        return None
    if key in d:
        return d[key]
    nk = _norm(key)
    for k, v in d.items():
        if _norm(k) == nk:
            return v
    return None


def lookup(d, path):
    cur = d
    for part in str(path).split("."):
        cur = _get_ci(cur, part)
        if cur is None:
            return None
    return cur


def pick(d, candidates):
    for c in candidates:
        v = lookup(d, c)
        if v not in (None, "", [], {}):
            return v
    return None


def as_lines(v):
    if v is None:
        return []
    if isinstance(v, str):
        return [l.strip() for l in re.split(r"[\r\n|]+", v) if l.strip()]
    if isinstance(v, dict):
        v = list(v.values())
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, str) and x.strip():
                out.append(x.strip())
            elif isinstance(x, dict):
                t = pick(x, ["text", "line", "value"])
                if isinstance(t, str) and t.strip():
                    out.append(t.strip())
        return out
    return []


def as_text(v):
    if v is None:
        return ""
    if isinstance(v, list):
        return "; ".join(str(x) for x in v if x not in (None, ""))
    if isinstance(v, dict):
        return "; ".join("%s: %s" % (k, x) for k, x in v.items())
    return str(v).strip()


JOB_ABBR = {}


def job_str(main, sub):
    m = as_text(main).upper()
    s = as_text(sub).upper()
    if m and s and s not in ("NONE", "NON", "0"):
        return "%s/%s" % (m, s)
    return m


def map_talk(v, scale=50.0):
    """Forever personality talkativeness is on a 0.2-3.0 scale: value*50, clamped to 0-100 (1.0 -> 50 normal)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(round(max(0.0, min(100.0, f * float(scale)))))


def fill_tokens(text, master="", zone="", job=""):
    def sub(m):
        key = m.group(1).lower()
        return {"master": master, "zone": zone, "job": job}.get(key, m.group(0))
    out = re.sub(r"\{(\w+)\}", sub, text or "")
    out = re.sub(r"\{[^}]*\}", "", out)          # never emit raw tokens
    return re.sub(r"\s{2,}", " ", out).strip()


# ------------------------------------------------------------------ finding the data
def _candidate_files(root, max_depth=4, limit=4000):
    out = []
    root = os.path.abspath(root)
    base_depth = root.rstrip(os.sep).count(os.sep)
    seen = 0
    for dp, dns, fns in os.walk(root):
        depth = dp.rstrip(os.sep).count(os.sep) - base_depth
        dns[:] = [d for d in dns if d.lower() not in SKIP_DIRS and not d.lower().startswith("rom")] if depth < max_depth else []
        for fn in fns:
            seen += 1
            if seen > limit:
                return out
            low = fn.lower()
            if "squad" in low and low.endswith((".json", ".lua")) and "squadchatter" not in dp.lower():
                out.append(os.path.join(dp, fn))
    return out


def find_source(cfg, install_root):
    """Returns a list of candidate data files (may be empty). Never writes."""
    p = str(cfg.get("path") or "").strip()
    if p:
        p = os.path.abspath(os.path.expandvars(p))
        if os.path.isfile(p):
            return [p]
        if os.path.isdir(p):
            return sorted(_candidate_files(p)) or sorted(
                os.path.join(p, f) for f in os.listdir(p) if f.lower().endswith((".json", ".lua")))
        return []
    if not cfg.get("auto_detect", True) or not install_root:
        return []
    return sorted(_candidate_files(install_root))


def extract_members(data, mapping):
    """Find the list of squad-mate dicts inside whatever structure the file has."""
    if isinstance(data, list):
        return [m for m in data if isinstance(m, dict)]
    if not isinstance(data, dict):
        return []
    for key in mapping["members"]:
        v = lookup(data, key)
        if isinstance(v, dict):
            vals = [x for x in v.values() if isinstance(x, dict)]
            if vals and any(pick(x, mapping["name"]) for x in vals):
                # dict keyed by name: fill the name from the key if missing
                for k, x in v.items():
                    if isinstance(x, dict) and not pick(x, mapping["name"]) and isinstance(k, str):
                        x.setdefault("name", k)
                return vals
        if isinstance(v, list):
            vals = [x for x in v if isinstance(x, dict)]
            if vals:
                return vals
    # the dict itself may be keyed by member name
    vals = [x for x in data.values() if isinstance(x, dict)]
    if vals and all(pick(x, mapping["name"]) or True for x in vals) and any(
            pick(x, mapping["main_job"]) or pick(x, mapping["personality"]) or pick(x, mapping["race"]) for x in vals):
        for k, x in data.items():
            if isinstance(x, dict) and not pick(x, mapping["name"]) and isinstance(k, str):
                x.setdefault("name", k)
        return vals
    return []


def safe_name(n):
    return re.sub(r"[^A-Za-z0-9_\-]", "_", str(n).strip()) or "member"


class ForeverSync:
    def __init__(self, bridge, cfg, install_root_fn, log):
        self.b = bridge
        self.log = log
        self.root_fn = install_root_fn
        self.cfg = dict(DEFAULTS)
        self.configure(cfg)
        self.files = []
        self.stamp = None
        self.last_poll = 0.0
        self.status = "not run yet"
        self.native_on = False
        self.native_why = "not checked yet"
        self.native_written = False
        self.synced = []
        self.greetings = {}       # lower name -> {called/level/ko/ws: [lines]}
        self.real = False
        self.live = {}            # lower name -> {"level": n, "job": "WAR/MNK"} from the live party list
        self.character = None
        self.proc_cache = (0.0, None)

    def configure(self, cfg):
        c = dict(DEFAULTS)
        if isinstance(cfg, dict):
            c.update({k: v for k, v in cfg.items() if not k.startswith("_")})
        self.cfg = c
        m = {k: list(v) for k, v in DEFAULT_MAPPING.items()}
        user = c.get("mapping") if isinstance(c.get("mapping"), dict) else {}
        for k, v in user.items():
            if k.startswith("_"):
                continue
            m[k] = [v] if isinstance(v, str) else [str(x) for x in v]
        self.mapping = m

    # ---- overlay
    def overlay_dir(self):
        return self.b.path("squad", "overlay")

    def overlay_path(self, name):
        return os.path.join(self.overlay_dir(), safe_name(name).lower() + ".json")

    def read_overlay(self, name):
        try:
            with open(self.overlay_path(name), "r", encoding="utf-8-sig") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def write_overlay(self, m):
        """Snapshot Squad Chatter's own fields of a synced member into its overlay (called when the member is saved)."""
        d = m.to_data()
        ov = self.read_overlay(m.name)
        for k in OVERLAY_KEYS:
            if k in d:
                ov[k] = d[k]
        if "talkativeness_base" in d:
            ov["talkativeness_nudge"] = d["talkativeness"] - d["talkativeness_base"]
        os.makedirs(self.overlay_dir(), exist_ok=True)
        tmp = self.overlay_path(m.name) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(ov, f, indent=2)
        os.replace(tmp, self.overlay_path(m.name))

    def apply_overlay(self, data):
        ov = self.read_overlay(data.get("name", ""))
        for k in OVERLAY_KEYS:
            if k in ov and k != "talkativeness_nudge":
                data[k] = ov[k]
        n = ov.get("talkativeness_nudge")
        if isinstance(n, (int, float)) and n and "talkativeness" in data:
            data["talkativeness_base"] = data["talkativeness"]
            data["talkativeness"] = int(max(0, min(100, round(data["talkativeness"] + n))))
        return data

    # ---- reading Forever
    def _stamp(self, files):
        out = []
        for f in files:
            try:
                st = os.stat(f)
                out.append((f, st.st_mtime, st.st_size))
            except OSError:
                pass
        return tuple(out)

    def changed(self):
        try:
            root = self.root_fn()
            if not str(self.cfg.get("path") or "").strip() and detect_real_layout(root):
                old = self.stamp
                self.read_real_layout(root)
                new = self.stamp
                self.stamp = old
                return new != old
            files = find_source(self.cfg, root)
            return self._stamp(files) != self.stamp
        except Exception:
            return False

    def read(self):
        """Returns (members_raw, native_flag or None, files). Read-only."""
        root = self.root_fn()
        if not str(self.cfg.get("path") or "").strip() and detect_real_layout(root):
            return self.read_real_layout(root)
        self.real = False
        files = find_source(self.cfg, self.root_fn())
        self.stamp = self._stamp(files)
        members, native = [], None
        for f in files:
            try:
                data = load_data_file(f)
            except Exception as e:
                self.log("forever_sync: could not read %s (%s)" % (f, e))
                continue
            ms = extract_members(data, self.mapping)
            if isinstance(data, dict):
                nv = pick(data, self.mapping["native_ai_chat"])
                if isinstance(nv, bool):
                    native = nv
                elif isinstance(nv, (int, float)):
                    native = bool(nv)
                elif isinstance(nv, str) and nv.strip().lower() in ("on", "off", "true", "false", "1", "0", "yes", "no"):
                    native = nv.strip().lower() in ("on", "true", "1", "yes")
                elif isinstance(nv, dict):
                    e = pick(nv, ["enabled", "ai_chat", "on"])
                    if isinstance(e, bool):
                        native = e
            members += ms
        return members, native, files

    def read_real_layout(self, root):
        self.real = True
        info = read_real(root, self.cfg)
        files = list(info["files"])
        md = os.path.join(root, self.cfg.get("mates_dir", "squad-chat/mates"))
        for sub in ("", "mine"):
            d = os.path.join(md, sub) if sub else md
            if os.path.isdir(d):
                files += [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith(".json")]
        gf = os.path.join(root, self.cfg.get("greetings_file", "squad-data/squad_greetings_user.json"))
        if os.path.isfile(gf):
            files.append(gf)
        rf = os.path.join(root, self.cfg.get("rates_file", "rates.json"))
        if os.path.isfile(rf):
            files.append(rf)
        self.stamp = self._stamp(files)
        self.character = info["character"]
        flag = read_rates_flag(root, self.cfg.get("rates_file", "rates.json"))
        return info["members"], flag, files

    def build_sheet_real(self, raw, existing):
        name = str(raw.get("name") or "").strip()
        if not name:
            return None
        d = dict(existing or {})
        d["name"] = name
        d.setdefault("enabled", True)
        for k in ("race", "face", "role", "slot"):
            if raw.get(k) is not None:
                d[k] = raw[k]
        job = job_str(raw.get("main_job"), raw.get("sub_job"))
        live = self.live.get(name.lower()) if hasattr(self, "live") else None
        if job:
            d["job"] = job
        if raw.get("main_level") is not None:
            d["level"] = raw["main_level"]
        if raw.get("sub_level") is not None:
            d["sub_level"] = raw["sub_level"]
        if live:   # party list beats the backup
            if live.get("level"):
                d["level"] = live["level"]
            if live.get("job"):
                d["job"] = live["job"]
        p = raw.get("_personality") or {}
        if p.get("race") and not raw.get("race"):
            d["race"] = p["race"]
        if p.get("personality"):
            d["personality"] = as_text(p["personality"])
        for key in ("quirk", "goal", "fear", "backstory"):
            val = as_text(p.get(key))
            if val:
                d[key] = val
            else:
                d.pop(key, None)
        # Keep the active Forever profile authoritative, including explicit clears.
        if "alignment" in p:
            d["alignment"] = as_text(p["alignment"])
        hooks = as_lines(p.get("hooks", p.get("story_hooks")))
        if "hooks" in p or "story_hooks" in p:
            d["hooks"] = list(hooks)
        if hooks:
            d["story_hooks"] = hooks
        else:
            d.pop("story_hooks", None)
        rels_raw = p.get("relationships")
        if isinstance(rels_raw, dict):
            rels = ["%s: %s" % (k, as_text(v)) for k, v in rels_raw.items() if as_text(v)]
        else:
            rels = as_lines(rels_raw)
        if rels:
            d["relationships"] = rels
        else:
            d.pop("relationships", None)
        if p.get("voice"):
            d["speech_style"] = as_text(p["voice"])
        ex = as_lines(p.get("chat_examples"))
        # keep voice examples already chosen on an existing sheet (e.g. Kade's Squad Chatter lines)
        if ex and not (existing and existing.get("keep_voice_examples") and existing.get("voice_examples")):
            d["voice_examples"] = ex[:8]
        if p.get("talkativeness") is not None:
            t = map_talk(p["talkativeness"], self.cfg.get("talk_scale", 50.0))
            if t is not None:
                d["talkativeness"] = t
                d.pop("talkativeness_base", None)
        g = raw.get("_greetings") or {}
        greet = {}
        for k, src in (("called", "spawn"), ("level", "levelup"), ("ko", "death"), ("ws", "weaponskill")):
            ls = as_lines(_get_ci(g, src))
            if ls:
                greet[k] = ls
        if greet:
            d["greetings"] = greet
        if raw.get("weapon"):
            co = d.get("callouts") if isinstance(d.get("callouts"), dict) else {}
            if not co.get("weapon_manual"):
                co = dict(co)
                co["weapon"] = raw["weapon"]
                d["callouts"] = co
        d["source"] = "forever"
        d.setdefault("interests", [])
        d["_help"] = "Synced from XI Forever's Squad data (forever_sync): roster/jobs from the newest launcher squad backup, personality from squad-chat\\mates, greetings from squad-data. Your own extras (interests, style, callouts, nudges) are kept in squad\\overlay\\."
        return d

    def build_sheet(self, raw, existing):
        if getattr(self, "real", False):
            return self.build_sheet_real(raw, existing)
        M = self.mapping
        name = as_text(pick(raw, M["name"]))
        if not name:
            return None
        d = dict(existing or {})
        d["name"] = name
        d.setdefault("enabled", True)
        race = as_text(pick(raw, M["race"]))
        if race:
            d["race"] = race
        face = pick(raw, M["face"])
        if face is not None:
            d["face"] = face
        job = job_str(pick(raw, M["main_job"]), pick(raw, M["sub_job"]))
        if job:
            d["job"] = job
        for key, src in (("level", "main_level"), ("sub_level", "sub_level")):
            v = pick(raw, M[src])
            if v is not None:
                try:
                    d[key] = int(v)
                except (TypeError, ValueError):
                    pass
        role = as_text(pick(raw, M["role"]))
        if role:
            d["role"] = role
        beh = as_text(pick(raw, M["behavior"]))
        if beh:
            d["behavior"] = beh
        # personality: combine the Forever fields into one description
        parts = []
        base = as_text(pick(raw, M["personality"]))
        if base:
            parts.append(base)
        for label, key in (("Quirk", "quirk"), ("Goal", "goal"), ("Fear", "fear"), ("Backstory", "backstory"), ("Story hooks", "story_hooks")):
            t = as_text(pick(raw, M[key]))
            if t:
                parts.append("%s: %s" % (label, t))
        if parts:
            d["personality"] = " ".join(parts)
        voice = as_text(pick(raw, M["voice"]))
        if voice:
            d["speech_style"] = voice
        preset = as_text(pick(raw, M["preset"]))
        if preset:
            d["personality_preset"] = preset
        lines = as_lines(pick(raw, M["voice_lines"]))
        if lines:
            d["voice_examples"] = lines[:8]
        tv = pick(raw, M["talkativeness"])
        t = map_talk(tv) if tv is not None else None
        if t is not None:
            d["talkativeness"] = t
            d.pop("talkativeness_base", None)
        greet = {}
        for k, src in (("called", "greet_called"), ("level", "greet_level"), ("ko", "greet_ko"), ("ws", "greet_ws")):
            ls = as_lines(pick(raw, M[src]))
            if ls:
                greet[k] = ls
        if greet:
            d["greetings"] = greet
        d["source"] = "forever"
        d.setdefault("interests", [])
        d["_help"] = "Synced from XI Forever's Squad data (forever_sync). Identity, job/level, personality, voice, lines, talkativeness and greetings come from Forever and are refreshed. Your own extras (interests, style, callouts, nudges) are kept in squad\\overlay\\."
        return d

    def sync(self, members):
        """Refresh sheets. `members` = current Member list. Returns True if sheets changed."""
        if not self.cfg.get("enabled", True):
            self.status = "off"
            return False
        try:
            raw, native, files = self.read()
        except Exception as e:
            self.status = "error (%s)" % e
            return False
        self.files = files
        self._apply_native(native)
        if not files:
            self.status = "no Forever squad data found"
            return False
        if not raw:
            self.status = "found %d file(s) but no squad members in them" % len(files)
            return False
        by_name = {m.name.lower(): m for m in members}
        changed = False
        self.synced = []
        sdir = self.b.path("squad")
        for r in raw:
            nm = as_text(pick(r, self.mapping["name"]))
            if not nm:
                continue
            cur = by_name.get(nm.lower())
            path = cur.path if cur else os.path.join(sdir, safe_name(nm).lower() + ".json")
            existing = None
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    existing = json.load(f)
            except Exception:
                existing = None
            if existing is None and cur is None and not self.cfg.get("create_missing", True):
                continue
            # snapshot SC extras of an existing synced/unsynced sheet before overwriting (first sync only)
            if existing and existing.get("source") != "forever" and not os.path.exists(self.overlay_path(nm)):
                ov = {k: existing[k] for k in OVERLAY_KEYS if k in existing}
                if ov:
                    os.makedirs(self.overlay_dir(), exist_ok=True)
                    with open(self.overlay_path(nm), "w", encoding="utf-8") as f:
                        json.dump(ov, f, indent=2)
            sheet = self.build_sheet(r, existing)
            if sheet is None:
                continue
            if sheet != existing:
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(sheet, f, indent=2)
                os.replace(tmp, path)
                changed = True
            self.synced.append(nm)
            if sheet.get("greetings"):
                self.greetings[nm.lower()] = sheet["greetings"]
        self.status = "synced %d member(s) from %s" % (len(self.synced), ", ".join(os.path.basename(f) for f in files))
        return changed

    def sync_into_sheets(self):
        """Bridge start: sync before members are loaded (no Member objects needed)."""
        return self.sync([])

    # ---- native AI chat
    def process_state(self):
        import time
        t = time.time()
        if t - self.proc_cache[0] > 60:
            self.proc_cache = (t, process_running(str(self.cfg.get("native_process", "squad_chat.py"))))
        return self.proc_cache[1]

    def _apply_native(self, rates_flag):
        """Who owns party chat. Forever 0.4.22's sidecar (squad_chat.py) speaks for mates in party.

        Step aside when the switch is on, or when that process is actually running.
        squad_chat_written still counts as Forever's chat: those are canned party lines, not ours.
        An explicit forever_sync.native_ai_chat of on or off overrides the files (used by tests).
        """
        mode = str(self.cfg.get("native_ai_chat", "auto")).lower()
        proc = self.process_state() if mode == "auto" else None
        written = None
        if mode == "auto" and getattr(self, "real", False):
            root = self.root_fn() if self.root_fn else None
            if root:
                written = read_squad_rates(root, self.cfg.get("rates_file", "rates.json")).get("squad_chat_written")
        self.native_written = bool(written)
        if mode == "on":
            self.native_on = True
            self.native_why = "forever_sync.native_ai_chat is on"
        elif mode == "off":
            self.native_on = False
            self.native_why = "forever_sync.native_ai_chat is off"
        elif proc is True:
            self.native_on = True
            self.native_why = "squad_chat.py is running"
        elif rates_flag is True:
            self.native_on = True
            self.native_why = "rates.json squad_chat is on (%s)" % ("written lines" if written else "AI")
        elif rates_flag is False:
            self.native_on = False
            self.native_why = "rates.json squad_chat is off"
        elif proc is False:
            self.native_on = False
            self.native_why = "no squad_chat setting and the sidecar is not running"
        elif self.real:
            # Forever 0.4.22 defaults the switch to true when rates.json has no opinion.
            self.native_on = True
            self.native_why = "Forever layout found; squad_chat defaults on"
        else:
            self.native_on = bool(rates_flag)
            self.native_why = "generic squad data"

    def owns_party(self):
        """Forever's mates are the ones who speak in party chat."""
        return bool(self.native_on)

    def defer_ambient(self):
        return bool(self.cfg.get("respect_native_ai_chat", True)) and self.owns_party() and \
            str(self.cfg.get("native_ambient", "defer")).lower() == "defer"

    def summary(self):
        s = "Forever sync: %s" % self.status
        if self.owns_party():
            s += " | Forever squad chat ON (%s); this pack does not speak in party" % self.native_why
        else:
            s += " | Forever squad chat off; this pack may speak in party"
        return s


# ================================================================== real XI Forever layout (read-only files)
JOBS = {1: "WAR", 2: "MNK", 3: "WHM", 4: "BLM", 5: "RDM", 6: "THF", 7: "PLD", 8: "DRK", 9: "BST", 10: "BRD", 11: "RNG",
        12: "SAM", 13: "NIN", 14: "DRG", 15: "SMN", 16: "BLU", 17: "COR", 18: "PUP", 19: "DNC", 20: "SCH", 21: "GEO", 22: "RUN"}
RACES = {1: "Hume", 2: "Hume", 3: "Elvaan", 4: "Elvaan", 5: "Tarutaru", 6: "Tarutaru", 7: "Mithra", 8: "Galka"}
ROLES = {1: "tank", 2: "melee", 3: "mage", 4: "ranged", 5: "healer"}
MATE_COLS = ["id", "charid", "slot", "name", "race", "face", "nation", "mjob", "sjob", "template"]
JOB_COLS = ["squad_id", "job", "level", "exp"]
EQUIP_COLS = ["squad_id", "job", "slot", "itemid"]
WEAPON_SKILLS = {
    1: "hand_to_hand", 2: "dagger", 3: "sword", 4: "great_sword",
    5: "axe", 6: "great_axe", 7: "scythe", 8: "polearm",
    9: "katana", 10: "great_katana", 11: "club", 12: "staff",
    25: "archery", 26: "marksmanship", 27: "throwing",
}
_WEAPON_CACHE = {}


def read_weapon_skills(root):
    """Read itemid -> weapon skill from server/sql/item_weapon.sql (read-only, cached by mtime)."""
    if not root:
        return {}
    path = os.path.join(root, "server", "sql", "item_weapon.sql")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return {}
    cached = _WEAPON_CACHE.get(path)
    if cached and cached[0] == mt:
        return cached[1]
    out = {}
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for m in re.finditer(r"\((\d+)\s*,\s*'[^']*'\s*,\s*(\d+)\s*,", f.read()):
                sk = WEAPON_SKILLS.get(int(m.group(2)))
                if sk:
                    out[int(m.group(1))] = sk
    except OSError:
        return {}
    _WEAPON_CACHE[path] = (mt, out)
    return out

REAL_DEFAULTS = {
    "character": "auto",          # which character's squad backup to use; auto = the most recently written backup folder
    "mates_dir": "squad-chat/mates",
    "greetings_file": "squad-data/squad_greetings_user.json",
    "backup_dir": "backups/squads/auto",
    "rates_file": "rates.json",
    "talk_scale": 50.0,
    "native_dedupe_seconds": 25,
}
for _k, _v in REAL_DEFAULTS.items():
    DEFAULTS.setdefault(_k, _v)


def _rj(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return None


def _rows(rows, cols):
    """Rows may be lists (positional) or dicts. A table may also be {"cols": [...], "rows": [...]}
    (XI Forever launcher .xisquad backups store squad_mate/squad_job that way; their squad_mate has
    no charid column: id, slot, name, race, face, nation, mjob, sjob, template)."""
    out = []
    names = None
    if isinstance(rows, dict):
        names = rows.get("cols") if isinstance(rows.get("cols"), list) else None
        rows = rows.get("rows")
    for r in rows or []:
        if isinstance(r, dict):
            out.append({c: _get_ci(r, c) for c in cols})
        elif isinstance(r, list):
            vals = list(r)
            if names and len(names) == len(vals):
                by = {str(n).lower(): v for n, v in zip(names, vals)}
                out.append({c: by.get(c.lower()) for c in cols})
                continue
            if cols is MATE_COLS and len(vals) == 9 and len(vals) > 2 and isinstance(vals[2], str):
                # backup layout without charid: id, slot, name, ... -> line it up with MATE_COLS (id, charid, slot, name, ...)
                vals = [vals[0], None] + vals[1:]
            out.append({c: (vals[i] if i < len(vals) else None) for i, c in enumerate(cols)})
    return out


def find_backup(root, backup_dir, character="auto"):
    """Newest *.xisquad backup. Returns (path, character) or (None, None)."""
    base = os.path.join(root, backup_dir)
    if not os.path.isdir(base):
        return None, None
    best = None
    try:
        folders = [d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d))]
    except OSError:
        return None, None
    if character and str(character).lower() != "auto":
        folders = [d for d in folders if d.lower() == str(character).lower()]
    for d in folders:
        fd = os.path.join(base, d)
        try:
            for fn in os.listdir(fd):
                if fn.lower().endswith(".xisquad"):
                    p = os.path.join(fd, fn)
                    mt = os.path.getmtime(p)
                    if best is None or mt > best[0]:
                        best = (mt, p, d)
        except OSError:
            continue
    return (best[1], best[2]) if best else (None, None)


def detect_real_layout(root):
    if not root:
        return False
    return any(os.path.exists(os.path.join(root, p)) for p in
               ("squad-chat/mates", "squad-data/squad_greetings_user.json", "backups/squads/auto"))


def read_personalities(root, mates_dir):
    """name.lower() -> personality dict. Files in mates/mine/ override the ones in mates/."""
    out = {}
    base = os.path.join(root, mates_dir)
    for sub in ("", "mine"):
        d = os.path.join(base, sub) if sub else base
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.lower().endswith(".json"):
                continue
            j = _rj(os.path.join(d, fn))
            if isinstance(j, dict):
                nm = str(j.get("name") or os.path.splitext(fn)[0]).strip()
                if nm:
                    out[nm.lower()] = j
    return out


def read_greetings(root, greetings_file):
    j = _rj(os.path.join(root, greetings_file))
    out = {}
    if isinstance(j, dict):
        for k, v in j.items():
            if isinstance(v, dict):
                out[str(k).lower()] = v
    return out


def _rate_flag(data, key):
    v = _get_ci(data, key) if isinstance(data, dict) else None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "on", "yes")
    return None


def read_squad_rates(root, rates_file):
    """rates.json squad_chat and squad_chat_written. A missing key is None, not a guess."""
    j = _rj(os.path.join(root, rates_file))
    if not isinstance(j, dict):
        return {"squad_chat": None, "squad_chat_written": None}
    return {"squad_chat": _rate_flag(j, "squad_chat"), "squad_chat_written": _rate_flag(j, "squad_chat_written")}


def read_rates_flag(root, rates_file):
    """rates.json 'squad_chat': True/False, or None if unknown."""
    return read_squad_rates(root, rates_file)["squad_chat"]


def process_running(needle="squad_chat.py"):
    """Best effort, read-only: is Forever's squad chat process running? None = cannot tell."""
    try:
        if os.name == "nt":
            import subprocess
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Get-CimInstance Win32_Process | Select-Object -ExpandProperty CommandLine"],
                               capture_output=True, text=True, errors="replace", timeout=8,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return needle.lower() in (r.stdout or "").lower()
        hits = 0
        for pid in os.listdir("/proc"):
            if pid.isdigit():
                try:
                    with open("/proc/%s/cmdline" % pid, "rb") as f:
                        if needle.encode() in f.read():
                            hits += 1
                except Exception:
                    pass
        return hits > 0
    except Exception:
        return None


def read_real(root, cfg):
    """Returns dict: members (list of normalized dicts), files (list of paths read), character, native flag."""
    files = []
    pers = read_personalities(root, cfg.get("mates_dir", "squad-chat/mates"))
    greets = read_greetings(root, cfg.get("greetings_file", "squad-data/squad_greetings_user.json"))
    bpath, bchar = find_backup(root, cfg.get("backup_dir", "backups/squads/auto"), cfg.get("character", "auto"))
    roster = []
    if bpath:
        b = _rj(bpath)
        files.append(bpath)
        if isinstance(b, dict):
            sq = b.get("squad") if isinstance(b.get("squad"), dict) else {}
            mates = _rows(sq.get("squad_mate"), MATE_COLS)
            jobs = _rows(sq.get("squad_job"), JOB_COLS)
            equips = _rows(sq.get("squad_equip"), EQUIP_COLS)
            wskills = read_weapon_skills(root) if equips else {}
            vars_ = b.get("vars") if isinstance(b.get("vars"), (dict, list)) else {}
            for mt in mates:
                nm = str(mt.get("name") or "").strip()
                if not nm:
                    continue
                sid = mt.get("id")
                lv = {}
                for jr in jobs:
                    if str(jr.get("squad_id")) == str(sid):
                        try:
                            lv[int(jr["job"])] = int(jr["level"])
                        except (TypeError, ValueError, KeyError):
                            pass
                try:
                    mj, sj = int(mt.get("mjob") or 0), int(mt.get("sjob") or 0)
                except (TypeError, ValueError):
                    mj, sj = 0, 0
                role = None
                rv = None
                key = "SQUAD_PROLE_%s" % sid
                rv = None
                if isinstance(vars_, dict):
                    rv = _get_ci(vars_, key)
                    if isinstance(rv, dict):
                        rv = pick(rv, ["value", "val"])
                elif isinstance(vars_, list):
                    for pair in vars_:
                        if isinstance(pair, (list, tuple)) and len(pair) >= 2 and str(pair[0]).lower() == key.lower():
                            rv = pair[1]
                            break
                        if isinstance(pair, dict) and str(pair.get("varname", pair.get("name", ""))).lower() == key.lower():
                            rv = pair.get("value")
                            break
                if rv is not None:
                    try:
                        role = ROLES.get(int(rv)) if rv is not None else None
                    except (TypeError, ValueError):
                        role = None
                try:
                    race = RACES.get(int(mt.get("race")))
                except (TypeError, ValueError):
                    race = None
                weapon = None
                if equips and wskills:
                    for eq in equips:
                        try:
                            if str(eq.get("squad_id")) == str(sid) and int(eq.get("job") or 0) == mj and int(eq.get("slot") if eq.get("slot") is not None else -1) == 0:
                                weapon = wskills.get(int(eq.get("itemid") or 0))
                                if weapon:
                                    break
                        except (TypeError, ValueError):
                            pass
                roster.append({"name": nm, "slot": mt.get("slot"), "race": race, "face": mt.get("face"),
                               "main_job": JOBS.get(mj), "main_level": lv.get(mj), "sub_job": JOBS.get(sj) if sj else None,
                               "sub_level": lv.get(sj) if sj else None, "role": role, "weapon": weapon})
    names = []
    for r in roster:
        names.append(r["name"])
    if not roster:   # no backup: fall back to whoever has a personality sheet
        for k, p in pers.items():
            nm = str(p.get("name") or k)
            if nm.lower() not in {n.lower() for n in names}:
                names.append(nm)
    members = []
    for nm in names:
        m = {"name": nm}
        for r in roster:
            if r["name"].lower() == nm.lower():
                m.update({k: v for k, v in r.items() if v is not None})
        p = pers.get(nm.lower())
        if p:
            m["_personality"] = p
        g = greets.get(nm.lower())
        if g:
            m["_greetings"] = g
        members.append(m)
    return {"members": members, "files": files, "character": bchar, "roster_found": bool(roster)}
