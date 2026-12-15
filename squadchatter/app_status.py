#!/usr/bin/env python3
"""Squad Chatter status for the Squad Chatter app (SquadChatter.exe). Prints one JSON object and exits.

Read-only: it looks at files and asks Ollama which models it has. It never writes anything, and never touches the
game, Forever's files or the database. The app runs it with the same Python it uses for the bridge:
    python app_status.py [--home <addon folder>]
"""
import argparse
import json
import os
import re
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))

WORLDS = {      # launcher_core.WORLD_SWITCHES (Forever 0.4.22+)
    "quiet": {"crowds": False, "crowds_chat": False, "crowds_chat_ai": False, "crowds_field": False, "bots": False, "squad_chat": False},
    "living": {"crowds": True, "crowds_chat": True, "crowds_chat_ai": False, "crowds_field": True, "bots": True, "squad_chat": False},
    "living_ai": {"crowds": True, "crowds_chat": True, "crowds_chat_ai": True, "crowds_field": True, "bots": True, "squad_chat": True},
}
LOAD_RE = re.compile(r"^\s*/(?:addon\s+load|load)\s+squadchatter\b", re.I)


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def version(home):
    try:
        with open(os.path.join(home, "squadchatter_bridge.py"), "r", encoding="utf-8") as f:
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
        return m.group(1) if m else None
    except OSError:
        return None


def addon_turned_on(root):
    """True when an Ashita script loads the add-on (the launcher's Addons page writes xiforever.txt)."""
    if not root:
        return None
    folder = os.path.join(root, "Ashita", "scripts")
    try:
        names = [n for n in os.listdir(folder) if n.lower().endswith(".txt")]
    except OSError:
        return None
    for name in names:
        try:
            with open(os.path.join(folder, name), "r", encoding="utf-8-sig", errors="replace") as f:
                if any(LOAD_RE.match(line) for line in f):
                    return True
        except OSError:
            continue
    return False


def ollama(cfg):
    o = cfg.get("ollama") if isinstance(cfg.get("ollama"), dict) else {}
    url = str(o.get("url") or "http://127.0.0.1:11434").rstrip("/")
    model = str(o.get("model") or "llama3.2:3b")
    out = {"url": url, "model": model, "reachable": False, "models": [], "model_ready": False}
    try:
        with urllib.request.urlopen(url + "/api/tags", timeout=3) as r:
            data = json.loads(r.read().decode("utf-8"))
        names = [str(m.get("name", "")) for m in data.get("models", []) if isinstance(m, dict)]
        out["reachable"] = True
        out["models"] = names
        want = model if ":" in model else model + ":latest"
        out["model_ready"] = any(n == model or n == want for n in names)
    except Exception as e:
        out["error"] = str(e)[:160]
    return out


def world_of(rates):
    for name, switches in WORLDS.items():
        if all(bool(rates.get(k, True)) == v for k, v in switches.items()):
            return name
    return "custom"


def party_chat(home, cfg, root):
    """Who speaks for squad mates in party chat, the same way the bridge decides it (forever_sync.owns_party)."""
    sys.path.insert(0, home)
    try:
        import forever_sync as fs
    except Exception as e:
        return {"owner": "unknown", "why": "forever_sync could not be loaded (%s)" % e}

    class _Bridge:
        def path(self, *parts):
            return os.path.join(home, *parts)

    sync = fs.ForeverSync(_Bridge(), cfg.get("forever_sync"), lambda: root, lambda *_: None)
    sync.real = bool(root) and fs.detect_real_layout(root)
    flag = fs.read_squad_rates(root, sync.cfg.get("rates_file", "rates.json")).get("squad_chat") if root else None
    sync._apply_native(flag)
    return {"owner": "forever" if sync.owns_party() else "squadchatter", "why": sync.native_why}


def packs(home, cfg):
    sys.path.insert(0, home)
    try:
        import packs as pk
        mgr = pk.PackManager(cfg.get("packs"), home, lambda *_: None)
        extra = getattr(mgr, "external_dirs", lambda: [])()
        return {"root": mgr.root, "external": extra,
                "packs": [{"id": p.id, "name": p.name, "active": bool(p.active), "reason": p.reason,
                           "version": str(p.m.get("version") or ""), "folder": p.dir} for p in mgr.packs.values()]}
    except Exception as e:
        return {"root": None, "packs": [], "error": str(e)[:200]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Squad Chatter status (JSON)")
    ap.add_argument("--home", default=HERE)
    ap.add_argument("--no-ollama", action="store_true", help="skip the Ollama check (tests)")
    args = ap.parse_args(argv)
    home = os.path.abspath(args.home)
    cfg = read_json(os.path.join(home, "config.json"), {}) or {}
    pk = packs(home, cfg)
    root = pk.get("root")
    rates = read_json(os.path.join(root, "rates.json"), None) if root else None
    out = {
        "app_status": 1,
        "home": home,
        "version": version(home),
        "python": sys.version.split()[0],
        "python_exe": sys.executable,
        "install_root": root,
        "addon_turned_on": addon_turned_on(root),
        "mode": str(cfg.get("mode") or "mixed"),
        "style": str(cfg.get("style") or "fantasy"),
        "ollama": {"skipped": True} if args.no_ollama else ollama(cfg),
        "party_chat": party_chat(home, cfg, root),
        "world": world_of(rates) if isinstance(rates, dict) else None,
        "packs": pk.get("packs", []),
    }
    sys.stdout.write(json.dumps(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
