"""Offline app update tests. These never start the app, network, model or a game."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "squadchatter"))
import sc_update as u


class TestUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kit = Path(self.tmp.name).resolve()
        self.home = self.kit / "Ashita/addons/squadchatter"
        self.home.mkdir(parents=True)
        self.old = "4.2.0"
        self.new = "4.3.0"
        self.tag = "v" + self.new
        self.name = "SquadChatter-" + self.tag + ".zip"
        self.prefix = self.name[:-4] + "/"
        self.base = "https://github.com/" + u.REPO + "/releases/download/" + self.tag + "/"
        self.manifest = json.loads((Path(__file__).resolve().parents[1] / "launcher/mod.json").read_bytes())
        self.manifest["version"] = self.new
        self.bridge = "squadchatter_bridge.py"
        self.data = ["config.json", "squad/existing.json", "linkshell/members/existing.json", "story/recap.md",
                     "bridge/pending.txt", "app_settings.json"]
        for f in self.data + [self.bridge, "SquadChatter.exe", "squadchatter.lua"]:
            p = self.home / f
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(b'VERSION = "4.2.0"\n' if f == self.bridge else b"original")
        self.contents = {"squadchatter/" + k: b"default" for k in self.data}
        self.contents.update({"squadchatter/" + self.bridge: b'VERSION = "4.3.0"\n',
                              "squadchatter/sc_update.py": b"stub", "squadchatter/SquadChatter.exe": b"MZnew",
                              "squadchatter/squadchatter.lua": b"new", "install.py": b"install"})
        self.make()

    def make(self):
        buf = io.BytesIO()
        manifest = json.dumps(self.manifest).encode()
        with zipfile.ZipFile(buf, "w") as z:
            for k, v in {**self.contents, "mod.json": manifest}.items():
                z.writestr(self.prefix + k, v)
        self.blob = buf.getvalue()
        # ZipFile on Windows rewrites backslashes when creating the fixture.
        self.blob = self.blob.replace(b"back/slash", b"back\\slash")
        assets = {self.name: self.blob, "mod.json": manifest}
        sums = "".join(u.digest(v) + " *" + k + "\n" for k, v in assets.items())
        assets["SHA256SUMS.txt"] = sums.encode()
        self.wire = {self.base + k: v for k, v in assets.items()}
        self.release = dict(tag_name=self.tag, body="New in this version", assets=[
            dict(name=k, digest="sha256:" + u.digest(v), browser_download_url=self.base + k)
            for k, v in assets.items()])

    def info(self, ver=None):
        def get(url, cap):
            if url == u.API:
                return json.dumps(self.release).encode()
            self.assertNotEqual(url, self.base + self.name)
            return self.wire[url]
        return u.latest(ver or self.old, get)

    def install(self, guard=lambda: None):
        return u.apply(self.home, self.kit, self.info(), self.blob, guard)

    def snap(self):
        return {p.relative_to(self.home): p.read_bytes() for p in self.home.rglob("*") if p.is_file()}

    def test_upgrade(self):
        self.assertEqual(self.info()["notes"], self.release["body"])
        self.assertEqual(self.install().read_bytes(), b"MZnew")
        self.assertEqual(u.local_version(self.home), self.new)
        self.assertTrue(all((self.home / f).read_bytes() == b"original" for f in self.data))
        self.assertRaises(u.UpdateError, self.install)

    def test_equal_and_older(self):
        for ver in (self.new, "4.10.0", "5.0.0"):
            self.assertNotIn("checksum", self.info(ver))

    def test_bad_version(self):
        for ver in ("1.2", "1.03.4", "v4.0.0", "4.2.0-rc1", "../"):
            self.assertRaises(u.UpdateError, u.number, ver)

    def test_draft(self):
        self.release["draft"] = True
        self.assertRaises(u.UpdateError, self.info)
        self.release.update(draft=False, prerelease=True)
        self.assertRaises(u.UpdateError, self.info)

    def test_unofficial(self):
        self.release["assets"][0]["browser_download_url"] += ".other"
        self.assertRaises(u.UpdateError, self.info)

    def test_wrong_mod(self):
        for key, value in [("database", True), ("id", "other"), ("install", "unknown.py")]:
            orig = self.manifest[key]
            self.manifest[key] = value
            self.make()
            self.assertRaises(u.UpdateError, self.info)
            self.manifest[key] = orig

    def test_checksums(self):
        for k in ("mod.json", "SHA256SUMS.txt"):
            self.make()
            self.wire[self.base + k] = b"wrong"
            self.assertRaises(u.UpdateError, self.info)
        self.make()
        self.release["assets"][0]["digest"] = "sha256:" + "f" * 64
        self.assertRaises(u.UpdateError, self.info)

    def test_repeated_asset(self):
        self.release["assets"].append(self.release["assets"][0])
        self.assertRaises(u.UpdateError, self.info)

    def test_bad_archive(self):
        before = self.snap()
        self.blob += b"x"
        self.assertRaises(u.UpdateError, self.install)
        self.assertEqual(self.snap(), before)

    def test_bad_paths(self):
        for k in ("../bad", "squadchatter/../bad", "squadchatter/trick.", "SQUADCHATTER/sc_update.PY",
                  "squadchatter/CON", "squadchatter/c:bad", "squadchatter/back\\slash"):
            self.contents[k] = b"x"
            self.make()
            self.assertRaises(u.UpdateError, self.install)
            del self.contents[k]

    def test_busy(self):
        before = self.snap()
        guard = mock.Mock(side_effect=u.UpdateError("busy"))
        self.assertRaisesRegex(u.UpdateError, "busy", self.install, guard)
        self.assertEqual(before, self.snap())

    def test_wrong_registry(self):
        (self.kit / "mods").mkdir()
        registry = self.kit / "mods/mods.json"
        for entry in (dict(enabled=False), dict(enabled=True, installed_version="4.0.0")):
            registry.write_text(json.dumps({"mods":{"squadchatter":entry}}))
            self.assertRaises(u.UpdateError, self.install)

    def test_partial_install_rolls_back(self):
        before = self.snap()
        real = os.replace
        def fail_lua(src, dst):
            if dst.name == "squadchatter.lua":
                raise PermissionError("locked")
            real(src, dst)
        with mock.patch.object(os, "replace", side_effect=fail_lua):
            self.assertRaises(PermissionError, self.install)
        self.assertEqual(self.snap(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
