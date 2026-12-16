"""Content packs (v3.1). A pack is a folder packs/<id>/ with a pack.json manifest.

Detection is strictly read-only: it only checks whether files/folders exist (os.path.exists) and, for the
optional runtime fallback, looks at zone names / NPC names the game already reported.
Per pack, config.json  "packs": {"<id>": "auto" | "on" | "off"}  overrides detection.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
MODES = ("auto", "on", "off")
VERSION = "4.2.0"                 # this add-on's version, for a pack's "min_squadchatter"
EXTERNAL_DIR = ("Ashita", "squadchatter-packs")     # packs other mods install (Altonis ships packs/altonis here)


def _vkey(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))) or (0,)


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return None


def _looks_like_root(p):
    try:
        return os.path.isdir(os.path.join(p, "server")) and (
            os.path.isdir(os.path.join(p, "Ashita")) or os.path.isdir(os.path.join(p, "ashita")))
    except Exception:
        return False


def find_install_root(start=HERE, override=""):
    """Walk up from the addon folder looking for the XI Forever root. Returns None if not found."""
    if override:
        o = os.path.abspath(os.path.expandvars(str(override)))
        return o if os.path.isdir(o) else None
    p = os.path.abspath(start)
    for _ in range(8):
        if _looks_like_root(p):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return None


class Pack:
    def __init__(self, folder, manifest):
        self.dir = folder
        self.m = manifest
        self.id = str(manifest.get("id") or os.path.basename(folder)).lower()
        self.name = str(manifest.get("name") or self.id)
        d = manifest.get("detect") if isinstance(manifest.get("detect"), dict) else {}
        self.paths = [str(x) for x in d.get("paths", []) if isinstance(x, str)]
        self.zone_words = [str(x).lower() for x in d.get("runtime_zone_words", [])]
        self.names = [str(x).lower() for x in d.get("runtime_names", [])]
        self.mode = "auto"
        self.file_hit = None          # marker path that matched, or None
        self.root = None
        self.root_found = False
        self.runtime_hit = None       # description of the runtime evidence
        self.active = False
        self.reason = ""

    # ---- file detection
    def detect_files(self, root):
        self.root = root
        self.root_found = root is not None
        self.file_hit = None
        if root is None:
            return None
        for rel in self.paths:
            try:
                p = os.path.normpath(os.path.join(root, rel.replace("\\", "/")))
                if os.path.exists(p):
                    self.file_hit = rel
                    return rel
            except Exception:
                continue
        return None

    def decide(self):
        if self.id == "altonis" and not (self.root and any(
                os.path.isfile(os.path.join(self.root, "server", "modules", *rel))
                for rel in (("kingdom", "time_mage", "shops.lua"), ("world41", "reisenjima_route.lua")))):
            self.active, self.reason = False, "Altonis is not installed in this world"
        elif self.mode == "on":
            self.active, self.reason = True, "forced on in config.json"
        elif self.mode == "off":
            self.active, self.reason = False, "forced off in config.json"
        elif self.file_hit:
            self.active, self.reason = True, "found %s" % self.file_hit
        elif self.runtime_hit:
            self.active, self.reason = True, "seen in game: %s" % self.runtime_hit
        else:
            self.active = False
            self.reason = ("not found" if self.root_found else "install folder not found") + " (vanilla)"
        return self.active

    # ---- content
    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def guest_files(self):
        d = self.path(str(self.m.get("guests_dir") or "guests"))
        if not os.path.isdir(d):
            return []
        return [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith(".json")]

    def scene_files(self):
        out = []
        for f in self.m.get("scenes") or []:
            p = self.path(str(f))
            if os.path.isfile(p):
                out.append(p)
        return out

    def lore_text(self):
        f = self.m.get("lore_file")
        if not f:
            return ""
        try:
            with open(self.path(str(f)), "r", encoding="utf-8-sig") as fh:
                lines = fh.read().splitlines()
        except Exception:
            return ""
        # everything after the 'below this line' marker, ignoring headings/blank lines at the end
        body, started = [], False
        for l in lines:
            if started:
                body.append(l)
            elif "below this line" in l.lower():
                started = True
        return "\n".join(body).strip()

    def ws_extra(self):
        f = self.m.get("ws_extra")
        d = _read_json(self.path(str(f))) if f else None
        ws = d.get("weaponskills") if isinstance(d, dict) else None
        return [w for w in ws if isinstance(w, dict)] if isinstance(ws, list) else []


class PackManager:
    def __init__(self, cfg_packs=None, home=HERE, log=None):
        self.home = home
        self.log = log or (lambda s: None)
        self.cfg = cfg_packs if isinstance(cfg_packs, dict) else {}
        self.packs = {}
        self.load_manifests()
        self.refresh()

    def external_dirs(self):
        """Folders where other mods put their packs: <install root>/Ashita/squadchatter-packs (v4.1)."""
        root = find_install_root(self.home, self.cfg.get("install_root", ""))
        if not root:
            return []
        d = os.path.join(root, *EXTERNAL_DIR)
        return [d] if os.path.isdir(d) else []

    def load_manifests(self):
        """packs/<id> next to the add-on, then the packs other mods installed (external_dirs). When both have the same
        id, the higher pack.json "version" wins (a pack with no version counts as 0). A pack whose "min_squadchatter" is
        newer than this add-on is left out, with the reason kept for /sc status."""
        self.packs = {}
        self.skipped = []
        dirs = [os.path.join(self.home, "packs")] + self.external_dirs()
        for d in dirs:
            if not os.path.isdir(d):
                continue
            for name in sorted(os.listdir(d)):
                folder = os.path.join(d, name)
                man = _read_json(os.path.join(folder, "pack.json"))
                if not isinstance(man, dict):
                    continue
                p = Pack(folder, man)
                # A 4.1 upgrade may leave a local copy. Only the world mod supplies this pack.
                if p.id == "altonis" and d == dirs[0]:
                    continue
                need = man.get("min_squadchatter")
                if need and _vkey(need) > _vkey(VERSION):
                    self.skipped.append("%s needs Squad Chatter %s or newer (this is %s)" % (p.name, need, VERSION))
                    continue
                have = self.packs.get(p.id)
                if have is not None and _vkey(have.m.get("version")) > _vkey(man.get("version")):
                    continue
                self.packs[p.id] = p

    def set_config(self, cfg_packs):
        self.cfg = cfg_packs if isinstance(cfg_packs, dict) else {}

    def refresh(self):
        root = find_install_root(self.home, self.cfg.get("install_root", ""))
        self.root = root
        for p in self.packs.values():
            m = str(self.cfg.get(p.id, "auto")).strip().lower()
            p.mode = m if m in MODES else "auto"
            p.detect_files(root)
            p.decide()

    def active(self, pid):
        p = self.packs.get(pid)
        return bool(p and p.active)

    def active_packs(self):
        return [p for p in self.packs.values() if p.active]

    def runtime_check(self, zone_name=None, npc_name=None):
        """Fallback: returns the list of pack ids that just became active because of what was seen in game."""
        newly = []
        z = (zone_name or "").lower()
        n = (npc_name or "").lower().strip()
        for p in self.packs.values():
            if p.mode != "auto" or p.active or p.runtime_hit:
                continue
            hit = None
            if z and any(w in z for w in p.zone_words):
                hit = "zone '%s'" % zone_name
            elif n and n in p.names:
                hit = "NPC '%s'" % npc_name
            if hit:
                p.runtime_hit = hit
                if p.decide():
                    newly.append(p.id)
        return newly

    def summary(self):
        skipped = getattr(self, "skipped", [])
        if not self.packs:
            return "Packs: none installed" + ("; skipped: " + "; ".join(skipped) if skipped else "")
        return "Packs: " + "; ".join("%s %s (%s)" % (p.name, "ON" if p.active else "off", p.reason) for p in self.packs.values()) +             ("; skipped: " + "; ".join(skipped) if skipped else "")

    # ---- content helpers
    def guest_files(self):
        out = []
        for p in self.active_packs():
            out += p.guest_files()
        return out

    def scene_files(self):
        out = []
        for p in self.active_packs():
            out += p.scene_files()
        return out

    def lore_texts(self):
        return [t for t in (p.lore_text() for p in self.active_packs()) if t]

    def ws_extra(self):
        out = []
        for p in self.active_packs():
            out += p.ws_extra()
        return out

    def pack_of_legacy_guest(self, filename, data):
        """Old installs keep Moogli/Nomadi in squad/guests. Which pack (if any) does this sheet belong to?"""
        if isinstance(data, dict) and data.get("pack"):
            return str(data["pack"]).lower()
        base = os.path.basename(filename).lower()
        for p in self.packs.values():
            if base in {os.path.basename(f).lower() for f in p.guest_files()}:
                return p.id
        return None


_MARK = re.compile(r"<!--\s*pack:([A-Za-z0-9_\-]+):(start|end)\s*-->", re.I)


def filter_world(text, is_active):
    """Remove <!-- pack:X:start --> ... <!-- pack:X:end --> blocks whose pack X is not active; strip the markers of active ones."""
    out, skip_for = [], None
    for line in text.splitlines():
        m = _MARK.search(line)
        if m:
            pid, kind = m.group(1).lower(), m.group(2).lower()
            if kind == "start":
                skip_for = None if is_active(pid) else pid
            elif skip_for == pid:
                skip_for = None
            rest = _MARK.sub("", line).strip()
            if rest and skip_for is None:
                out.append(rest)
            continue
        if skip_for is None:
            out.append(line)
    return "\n".join(out)
