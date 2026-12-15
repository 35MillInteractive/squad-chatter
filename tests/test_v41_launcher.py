"""4.1: the launcher mod (launcher/install.py), packs other mods install (Ashita/squadchatter-packs), app_status.py and the
bridge's stop request. No game, no Ollama, no Forever code: a stand-in for the launcher's ModContext."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ADDON = os.path.join(REPO, "squadchatter")
sys.path.insert(0, ADDON)

fails = 0


def check(cond, what):
    global fails
    print(("PASS " if cond else "FAIL ") + what)
    fails += 0 if cond else 1


def load_install():
    spec = importlib.util.spec_from_file_location("sc_install", os.path.join(REPO, "launcher", "install.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod._bridge_running = lambda: False          # never look at the real machine's processes in tests
    return mod


class Ctx:
    """Just what install.py uses of mod_runner.ModContext; install_file records what the launcher would journal."""
    def __init__(self, mod_dir, ashita):
        self.mod_dir, self.ashita_dir, self.mod_version = mod_dir, ashita, "4.1.0"
        self.state, self.placed, self.lines = {}, [], []

    def install_file(self, src, dest):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(src, dest)
        self.placed.append(dest)

    def log(self, text):
        self.lines.append(text)

    def fail(self, text):
        raise RuntimeError(text)


ignore = shutil.ignore_patterns("__pycache__", "*.jsonl", "inbox.txt", "track.txt", "stop.request", "app_settings.json")
tmp = tempfile.mkdtemp(prefix="sc41-")
try:
    root = os.path.join(tmp, "world")
    ashita = os.path.join(root, "Ashita")
    os.makedirs(os.path.join(root, "server"))
    os.makedirs(os.path.join(ashita, "scripts"))
    mod_dir = os.path.join(tmp, "mods", "squadchatter")
    shutil.copytree(ADDON, os.path.join(mod_dir, "squadchatter"), ignore=ignore)
    inst = load_install()

    # ---- detect / install / player files
    ctx = Ctx(mod_dir, ashita)
    check(inst.detect(ctx) is None, "detect: nothing installed")
    inst.install(ctx)
    dest = os.path.join(ashita, "addons", "squadchatter")
    check(os.path.isfile(os.path.join(dest, "squadchatter.lua")), "install places the add-on")
    check(not any(p.endswith("config.json") or os.sep + "squad" + os.sep in p for p in ctx.placed),
          "player files are not journaled (removal never takes them)")
    check(any(p.endswith("squadchatter_bridge.py") for p in ctx.placed), "code goes through install_file")
    check(inst.detect(ctx) == open(os.path.join(dest, "squadchatter_bridge.py")).read().split('VERSION = "')[1].split('"')[0],
          "detect reads the installed version")

    cfg_path = os.path.join(dest, "config.json")
    cfg = json.load(open(cfg_path, encoding="utf-8-sig"))
    cfg["mode"] = "script"
    del cfg["style"]
    json.dump(cfg, open(cfg_path, "w"), indent=2)
    inst.update(Ctx(mod_dir, ashita))
    cfg = json.load(open(cfg_path, encoding="utf-8-sig"))
    check(cfg["mode"] == "script" and "style" in cfg, "update keeps the player's values and adds new settings")
    check(cfg["ollama"]["model"] == "llama3.2:3b", "model stays llama3.2:3b")

    # ---- packs other mods install
    import packs
    ext = os.path.join(ashita, "squadchatter-packs")
    shutil.copytree(os.path.join(dest, "packs", "altonis"), os.path.join(ext, "altonis"))
    pj = os.path.join(ext, "altonis", "pack.json")
    man = json.load(open(pj, encoding="utf-8-sig"))
    man["version"] = "6.0.0"
    json.dump(man, open(pj, "w"), indent=2)
    shutil.copytree(os.path.join(dest, "packs", "altonis"), os.path.join(ext, "future"))
    fj = os.path.join(ext, "future", "pack.json")
    fman = json.load(open(fj, encoding="utf-8-sig"))
    fman.update(id="future", name="Future pack", min_squadchatter="99.0")
    json.dump(fman, open(fj, "w"), indent=2)
    pm = packs.PackManager({}, dest, lambda *_: None)
    alt = pm.packs.get("altonis")
    check(alt is not None and os.path.normcase(alt.dir).startswith(os.path.normcase(ext)), "an installed pack with a higher version wins")
    check("future" not in pm.packs and any("99.0" in s for s in pm.skipped), "a pack needing a newer Squad Chatter is skipped")

    # ---- app_status.py
    with open(os.path.join(ashita, "scripts", "xiforever.txt"), "w") as f:
        f.write("/addon load squadchatter\n")
    with open(os.path.join(root, "rates.json"), "w") as f:
        json.dump({"squad_chat": True}, f)
    out = subprocess.run([sys.executable, "-B", os.path.join(dest, "app_status.py"), "--home", dest, "--no-ollama"],
                         capture_output=True, text=True, timeout=60)
    st = json.loads(out.stdout.strip().splitlines()[-1])
    check(st["addon_turned_on"] is True, "app_status: add-on turned on")
    check(st["party_chat"]["owner"] == "forever", "app_status: Forever owns party chat when squad_chat is on")
    check(any(p["id"] == "altonis" and p["version"] == "6.0.0" for p in st["packs"]), "app_status lists the installed pack")

    # ---- remove keeps everything of the player's
    inst.remove(Ctx(mod_dir, ashita))
    check(os.path.isfile(cfg_path), "remove leaves config.json")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---- the bridge's stop request (run() leaves its loop on bridge/stop.request)
src = open(os.path.join(ADDON, "squadchatter_bridge.py"), encoding="utf-8").read()
check('"stop.request"' in src and "self.stop_requested()" in src, "bridge checks bridge/stop.request")

print("RESULT: " + ("ALL PASS" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
