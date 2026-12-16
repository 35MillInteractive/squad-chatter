"""Squad Chatter's install script for the XI: Forever Offline launcher's Mods page (Forever v0.4.27+).

The launcher runs it with its own Python (launcher_mods.run_script -> mod_runner.py), with the servers stopped. The
mod's folder (ctx.mod_dir) is the unpacked release: this file, mod.json and the add-on in squadchatter/.

What it does
- install / update / reapply: puts the add-on in <Ashita>/addons/squadchatter.
  * Code and shipped data (the .lua and .py files, data/, packs/, SquadChatter.exe, icons, start_bridge.bat and start_bridge.sh) go through
    ctx.install_file, so the launcher backs up and can put back whatever was there.
  * The player's own files (config.json, squad/, story/, linkshell/) are copied only when missing, and directly, not
    through ctx: they belong to the player from then on, so turning the mod off or removing it never takes them away.
  * New settings in a newer config.json are added to the player's config.json (their values are kept), with a copy
    of the old file next to it.
- remove: nothing of its own. The launcher then puts back the code files it backed up. The player's files stay.
- detect: the version of a Squad Chatter that was installed before (with its own installer), so the Mods page shows it
  as On without installing again.

It never touches Forever's own files (rates.json, xiforever.txt) or the database. Standard library only."""
import json
import os
import re
import shutil
import subprocess
import time

ADDON = "squadchatter"
PLAYER_FILES = ("config.json",)                         # copied once, then the player's
PLAYER_DIRS = ("squad", "story", "linkshell")           # copied file by file when missing, then the player's
SKIP_DIRS = ("__pycache__",)
SKIP_BRIDGE = True                                       # bridge/ holds runtime files: only its README is shipped


def _src(ctx):
    return os.path.join(ctx.mod_dir, ADDON)


def _dest(ctx):
    if not ctx.ashita_dir:
        ctx.fail("The launcher did not say where Ashita is (ashita_dir), so the add-on has nowhere to go.")
    return os.path.join(ctx.ashita_dir, "addons", ADDON)


def _version_of(folder):
    try:
        with open(os.path.join(folder, "squadchatter_bridge.py"), "r", encoding="utf-8") as f:
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
        return m.group(1) if m else None
    except OSError:
        return None


def _bridge_running():
    """True when a Squad Chatter bridge is running (it would be using the files we replace). Read-only check."""
    if os.name != "nt":
        return False
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_Process | Select-Object -ExpandProperty CommandLine"],
                           capture_output=True, text=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return "squadchatter_bridge.py" in (r.stdout or "").lower()
    except Exception:
        return False


def _merge(user, shipped):
    """Adds the keys of shipped that user lacks (recursively). Returns the number of keys added."""
    added = 0
    for key, value in shipped.items():
        if key not in user:
            user[key] = value
            added += 1
        elif isinstance(value, dict) and isinstance(user[key], dict):
            added += _merge(user[key], value)
    return added


def _player_owned(rel):
    first = rel.replace("\\", "/").split("/")[0]
    return rel in PLAYER_FILES or first in PLAYER_DIRS


def _walk(src):
    for folder, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            full = os.path.join(folder, name)
            rel = os.path.relpath(full, src).replace("\\", "/")
            if SKIP_BRIDGE and rel.startswith("bridge/") and rel != "bridge/README.txt":
                continue
            yield full, rel


def _merge_config(ctx, src, dest):
    mine_path = os.path.join(dest, "config.json")
    try:
        with open(os.path.join(src, "config.json"), "r", encoding="utf-8-sig") as f:
            shipped = json.load(f)
        with open(mine_path, "r", encoding="utf-8-sig") as f:
            mine = json.load(f)
    except (OSError, ValueError) as problem:
        ctx.log("Your config.json could not be read (%s), so new settings were not added. It was left as it is." % problem)
        return
    if not isinstance(mine, dict) or not isinstance(shipped, dict):
        return
    added = _merge(mine, shipped)
    if not added:
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(mine_path, mine_path + ".before-" + stamp)
    tmp = mine_path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(mine, f, indent=2)
        f.write("\n")
    os.replace(tmp, mine_path)
    ctx.log("Added %d new setting%s to your config.json (your own values are kept; the old file is config.json.before-%s)."
            % (added, "" if added == 1 else "s", stamp))


def _first_time_backup(ctx, dest):
    """A whole copy of an add-on the launcher has never managed (installed by hand or by install.ps1), once."""
    if ctx.state.get("adopted") or not os.path.isfile(os.path.join(dest, "squadchatter.lua")):
        return
    target = dest + "-backup-" + time.strftime("%Y%m%d-%H%M%S")
    shutil.copytree(dest, target, ignore=shutil.ignore_patterns("__pycache__"))
    ctx.log("Your Squad Chatter folder was copied to %s first, just in case." % os.path.basename(target))


def _install(ctx):
    src, dest = _src(ctx), _dest(ctx)
    if not os.path.isfile(os.path.join(src, "squadchatter.lua")):
        ctx.fail("This release is missing the add-on (squadchatter/squadchatter.lua).")
    if _bridge_running():
        ctx.fail("Squad Chatter's bridge is running. Close the Squad Chatter window (or the bridge window) and try again.")
    _first_time_backup(ctx, dest)
    placed = kept = new_player = 0
    for full, rel in _walk(src):
        target = os.path.join(dest, *rel.split("/"))
        if _player_owned(rel):
            if os.path.exists(target):
                kept += 1
            else:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copy2(full, target)
                new_player += 1
            continue
        ctx.install_file(full, target)
        placed += 1
    _merge_config(ctx, src, dest)
    os.makedirs(os.path.join(dest, "bridge"), exist_ok=True)
    ctx.state["adopted"] = True
    ctx.state["version"] = ctx.mod_version
    ctx.log("Squad Chatter %s: %d program files placed; %d of your own files kept%s."
            % (ctx.mod_version or "", placed, kept, "; %d new example files added" % new_player if new_player else ""))
    ctx.log("Next: turn on 'squadchatter' on the launcher's Addons page, then open Squad Chatter with the Open button "
            "on the Mods page to start the bridge.")
    ctx.log("For Full Squad Chatter (your mates talk through Squad Chatter): pick Living world and leave "
            "RULES > AI CHAT 'Squad mates talk' off.")


def install(ctx):
    _install(ctx)


def update(ctx):
    _install(ctx)


def reapply(ctx):
    _install(ctx)


def remove(ctx):
    if _bridge_running():
        ctx.fail("Squad Chatter's bridge is running. Close the Squad Chatter window (or the bridge window) and try again.")
    ctx.log("Squad Chatter's program files are taken out. Your squad sheets, stories, linkshell and config.json stay in "
            "Ashita/addons/squadchatter, so turning it back on picks up where you left off.")


def detect(ctx):
    if not ctx.ashita_dir:
        return None
    folder = os.path.join(ctx.ashita_dir, "addons", ADDON)
    if not os.path.isfile(os.path.join(folder, "squadchatter.lua")):
        return None
    return _version_of(folder) or "unknown"
