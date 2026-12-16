"""Build both install paths from one reviewed list. Never walk a player's add-on."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]


def build(out):
    source = ROOT / "launcher/mod.json"
    manifest = json.loads(source.read_bytes())
    version = manifest["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Not a stable version")
    for script in ("packs.py", "squadchatter_bridge.py"):
        if not re.search(r'^VERSION\s*=\s*"' + re.escape(version) + '"', (ROOT / "squadchatter" / script).read_text("utf8"), re.M):
            raise ValueError("Check version of " + script)
    stage = "SquadChatter-v" + version
    paths = (ROOT / "tools/release-files.txt").read_text("utf8").splitlines()
    if len(set(p.casefold() for p in paths)) != len(paths):
        raise ValueError("Duplicate package path")
    out.mkdir(exist_ok=True, parents=True)
    target = out / (stage + ".zip")
    with ZipFile(target, "w") as archive:
        for key in paths:
            file = ROOT / key
            if not file.is_file() or file.resolve() != file or not file.is_relative_to(ROOT) or ".." in file.parts:
                raise ValueError("Check release input " + key)
            name = key.removeprefix("launcher/")
            if name.lower().endswith((".dat", ".pyc", "app_settings.json")) or "/packs/altonis/" in name:
                raise ValueError("Excluded file " + name)
            raw = file.read_bytes()
            if name.endswith(".sh"):
                raw = raw.replace(b"\r\n", b"\n")
            if name.endswith(".py"):
                compile(raw, name, "exec")
            if name.endswith(".exe") and not raw.startswith(b"MZ"):
                raise ValueError("Rebuild the desktop app first.")
            z = ZipInfo(stage + "/" + name, (2026, 12, 16, 0, 0, 0))
            z.create_system = 3
            z.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
            archive.writestr(z, raw, compress_type=ZIP_DEFLATED, compresslevel=9)
    sidecar = out / "mod.json"
    sidecar.write_bytes(source.read_bytes())
    checksums = "".join(hashlib.sha256(p.read_bytes()).hexdigest() + " *" + p.name + "\n" for p in (target, sidecar))
    (out / "SHA256SUMS.txt").write_bytes(checksums.encode("ascii"))
    print(checksums, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    build(parser.parse_args().out)
