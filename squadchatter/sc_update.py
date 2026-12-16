"""Official release check and explicit desktop handoff. No world or database edits."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

REPO = "35MillInteractive/squad-chatter"
API = "https://api.github.com/repos/" + REPO + "/releases/latest"
CAP = 80 * 1024 * 1024
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PROTECTED = {"squad", "story", "linkshell", "bridge", "config.json", "app_settings.json"}


class UpdateError(Exception):
    pass


def require(ok, why):
    if not ok:
        raise UpdateError(why)


def number(value):
    require(isinstance(value, str) and re.fullmatch(r"(?:0|[1-9]\d{0,6})(?:\.(?:0|[1-9]\d{0,6})){2}", value, re.ASCII),
            "Only stable releases with three version numbers are supported.")
    return tuple(map(int, value.split(".")))


def local_version(home):
    text = (home / "squadchatter_bridge.py").read_text(encoding="utf-8-sig")
    result = re.search(r'^VERSION\s*=\s*"([^"]+)"', text, re.M)
    require(result, "Could not read the installed Squad Chatter version.")
    number(result[1])
    return result[1]


def digest(buf):
    return hashlib.sha256(buf).hexdigest()


def fetch(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": "SquadChatter-Updater",
                                                   "Accept": "application/vnd.github+json" if url == API else "*/*"})
    with urllib.request.urlopen(request, timeout=25) as response:
        require(response.geturl().startswith("https://"), "Insecure download refused.")
        data = response.read(limit + 1)
    require(0 < len(data) <= limit, "The update download is empty or too large.")
    return data


def latest(current, get=fetch):
    release = json.loads(get(API, 1024 * 1024))
    tag = release["tag_name"]
    require(not release.get("draft") and not release.get("prerelease") and tag.startswith("v"),
            "The release is not a public stable version.")
    version = tag[1:]
    if number(version) <= number(current):
        return {"current": current, "version": current}
    name = "SquadChatter-" + tag + ".zip"
    base = "https://github.com/" + REPO + "/releases/download/" + tag + "/"
    assets = {}
    for key in (name, "mod.json", "SHA256SUMS.txt"):
        hits = [a for a in release["assets"] if a["name"] == key]
        require(len(hits) == 1 and hits[0]["browser_download_url"] == base + key,
                "The official release is incomplete. Try again later.")
        assets[key] = hits[0]
    sums = get(base + "SHA256SUMS.txt", 32768)
    manifest = get(base + "mod.json", 128 * 1024)
    pinned = {}
    for key in (name, "mod.json"):
        hits = re.findall(r"^([a-fA-F0-9]{64}) [ *]" + re.escape(key) + r"\r?$", sums.decode("ascii"), re.M)
        require(len(hits) == 1, "The release checksums are missing or ambiguous.")
        pinned[key] = hits[0].lower()
        sha = assets[key].get("digest")
        require(not sha or sha == "sha256:" + pinned[key], "The GitHub and published checksums disagree.")
    require(digest(manifest) == pinned["mod.json"], "The manifest checksum is incorrect.")
    data = json.loads(manifest)
    require(data.get("version") == version and data.get("id") == "squadchatter" and
            data.get("database") is False and data.get("install") == "install.py" and
            data.get("update", {}).get("github") == REPO and
            data["update"].get("asset", "").lower() == "squadchatter-*.zip",
            "This release is not a compatible Squad Chatter package.")
    return dict(current=current, version=version, checksum=pinned[name], name=name, base=base,
                sums=sums, manifest=manifest, notes=(release.get("body") or "")[:2400])


def inspect_zip(info, blob):
    require(len(blob) <= CAP and digest(blob) == info["checksum"], "The ZIP failed its checksum. Nothing installed.")
    prefix = info["name"][:-4] + "/"
    contents, seen, total = {}, set(), 0
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        require(len(archive.infolist()) <= 3000, "Too many files in the update.")
        for item in archive.infolist():
            full = item.orig_filename
            require(full == item.filename, "Ambiguous update path.")
            parts = full.rstrip("/").split("/")
            require(full.startswith(prefix) and full.casefold() not in seen and
                    all(k and not k.endswith((" ", ".")) and not re.search(r'[\\:*?"<>|\x00-\x1f]', k)
                        and not re.fullmatch(r"(?:AUX|CON|PRN|NUL|COM\d|LPT\d)(?:\..*)?", k, re.I)
                        for k in parts) and not stat.S_ISLNK(item.external_attr >> 16), "Unsafe update path.")
            seen.add(full.casefold())
            total += item.file_size
            require(total <= 3 * CAP, "Update expands beyond the allowed size.")
            if not item.is_dir():
                contents[full[len(prefix):]] = archive.read(item)
    require(contents.get("mod.json") == info["manifest"] and all(contents.get(k) for k in (
        "install.py", "squadchatter/sc_update.py", "squadchatter/SquadChatter.exe",
        "squadchatter/squadchatter_bridge.py", "squadchatter/squadchatter.lua")),
        "The archive is incomplete or its manifest differs.")
    match = re.search(br'^VERSION\s*=\s*"([^"]+)"', contents["squadchatter/squadchatter_bridge.py"], re.M)
    require(match and match[1].decode() == info["version"], "The bridge has a different version.")
    return contents


def regular(path):
    for p in (*reversed(path.parents), path):
        try:
            rec = p.lstat()
        except FileNotFoundError:
            break
        require(not (stat.S_ISLNK(rec.st_mode) or getattr(rec, "st_file_attributes", 0) & 1024 or
                     (stat.S_ISREG(rec.st_mode) and rec.st_nlink != 1)), "A linked file needs manual review.")


def idle():
    # Names only in the result. No command lines go to logs, files or the network.
    command = r"""
$ErrorActionPreference='Stop'
if(Get-Process -Name xiloader,pol,xi_map,xi_connect,xi_world,xi_search,xi_profile,SquadChatter -ErrorAction SilentlyContinue){exit 4}
$other = Get-CimInstance Win32_Process | Where-Object {
 $_.Name -match '^(pythonw?|py|python3|XI Forever Offline|XIForeverOffline)\.exe$' -and
 ($_.Name -like 'XI*' -or $_.CommandLine -match '(?i)(squadchatter_bridge|launcher|mod_runner|launcher_gui)\.pyw?\b')
}
if($other){exit 4}
"""
    rc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                        capture_output=True, timeout=25, creationflags=NO_WINDOW).returncode
    require(rc == 0, "Close Forever, the game, its servers and other bridges before updating.")


def manual(home, contents, guard=idle):
    """Only replace shipped program files. Stage beside the add-on on the same volume."""
    regular(home)
    with tempfile.TemporaryDirectory(prefix=".sc-stage-", dir=home.parent) as where:
        stage = Path(where)
        files = []
        for index, (key, raw) in enumerate(contents.items()):
            if not key.startswith("squadchatter/"):
                continue
            rel = Path(key.split("/", 1)[1])
            target = home / rel
            regular(target)
            if rel.parts[0].casefold() in PROTECTED and (target.exists() or
                    rel.parts[0].casefold() in {"app_settings.json", "bridge"}):
                continue
            if target.exists() and target.read_bytes() == raw:
                continue
            temp = stage / str(index)
            temp.write_bytes(raw)
            files.append((target, temp))
        guard()
        changed = []
        try:
            for target, temp in files:
                target.parent.mkdir(exist_ok=True, parents=True)
                regular(target)
                saved = None
                if target.exists():
                    saved = temp.with_suffix(".old")
                    shutil.copy2(target, saved)
                os.replace(temp, target)
                changed.append((target, saved))
        except Exception:
            for target, saved in reversed(changed):
                if saved is None:
                    target.unlink()
                else:
                    os.replace(saved, target)
            raise


def apply(home, kit, info, blob, guard=idle):
    files = inspect_zip(info, blob)
    regular(home)
    require(home.name.lower() == "squadchatter" and home.parent.name.lower() == "addons"
            and home.parent.parent.name.lower() == "ashita", "Open your installed add-on before updating.")
    require(local_version(home) == info["current"] and number(info["version"]) > number(info["current"]),
            "The installed version changed. Check for updates again.")
    kit = kit or home.parents[2]
    regular(kit)
    config = kit / "config.json"
    registry = kit / "mods/mods.json"
    for path in (config, registry, kit / "mods/squadchatter"):
        regular(path)
    require(kit == home.parents[2] or config.exists(), "Check the selected Forever folder.")
    entry = json.loads(registry.read_bytes())["mods"].get("squadchatter") if registry.is_file() else None
    if entry is None and not (kit / "mods/squadchatter").exists():
        require(kit == home.parents[2], "Use the Mods page for a moved add-on.")
        manual(home, files, guard)
        return home / "SquadChatter.exe"
    require(entry and entry.get("enabled") and entry.get("installed_version") == info["current"],
            "Squad Chatter is off or pending in Forever. Use the Mods page to finish that change.")
    cfg = json.loads(config.read_bytes())
    require(Path(cfg.get("ashita_dir") or kit / "Ashita") == home.parent.parent, "The selected Forever world differs.")
    for rel in ("launcher_mods.py", "mod_runner.py", "launcher_thirdparty.py", "launcher_core.py"):
        regular(kit / rel)
    for rel in ("mods/.old/squadchatter", "mods/.staging/squadchatter", "mods/.backups/squadchatter",
                "downloads/mods/" + info["name"]):
        regular(kit / rel)
    # Let Forever own both its file journal and its registry. No SQL or preset changes.
    sys.path.insert(0, str(kit))
    try:
        import launcher_mods as mods
        require(Path(mods.__file__).resolve() == kit / "launcher_mods.py", "Wrong launcher selected.")
        manifest = json.loads(info["manifest"])
        require(not mods.check_manifest(manifest) and mods.supports(manifest, mods.forever_version(str(kit), cfg["server_dir"])),
                "This update needs a different Forever version. Check the Mods page.")
        assets = {info["name"]: blob, "mod.json": info["manifest"], "SHA256SUMS.txt": info["sums"]}
        release = {"tag_name": "v" + info["version"], "assets": [
            {"name": name, "browser_download_url": name} for name in assets]}
        guard()
        mods.install_release(str(kit), cfg, release, manifest, assets.__getitem__, log=lambda *a: None)
    finally:
        sys.path.pop(0)
    return kit / "mods/squadchatter/squadchatter/SquadChatter.exe"


def handoff(pid):
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x100000, False, pid)
    if not handle:
        require(ctypes.get_last_error() == 87, "Unable to confirm the old app closed.")
        return
    try:
        require(kernel.WaitForSingleObject(ctypes.c_void_p(handle), 25000) == 0, "Close Squad Chatter first.")
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def main(args):
    import argparse
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--apply", nargs=3, metavar=("VERSION", "SHA256", "PID"))
    cli.add_argument("--kit", type=Path)
    a = cli.parse_args(args)
    home = Path(__file__).absolute().parent
    require(a.check != bool(a.apply), "Choose one action.")
    try:
        current = local_version(home)
        if a.check:
            info = latest(current)
            print(json.dumps({k: info[k] for k in ("current", "version", "checksum", "notes") if k in info}))
            return
        version, sha, pid = a.apply
        handoff(int(pid))
        idle()
        info = latest(current)
        require(info["version"] == version and info.get("checksum") == sha,
                "The available release changed. Please check again.")
        blob = fetch(info["base"] + info["name"], CAP)
        exe = apply(home, a.kit, info, blob)
        require(exe.is_file() and local_version(home) == version, "Check your installed version in Forever.")
        command = [str(exe), "--addon", str(home)]
        if a.kit:
            command += ["--kit", str(a.kit)]
        subprocess.Popen(command, cwd=exe.parent)
    except Exception as exc:
        if isinstance(exc, UpdateError):
            msg = str(exc)
        elif isinstance(exc, OSError):
            msg = "Check your connection, disk space and folder permissions, then try again."
        else:
            msg = "The update was interrupted. Check Squad Chatter in Forever’s Mods page."
        if a.check:
            print(json.dumps({"error": msg}))
        else:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg, "Squad Chatter update", 0x30)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
