"""Windows app smoke test. Uses a private add-on and stub Python workers, no game or model."""
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

def wait_for(predicate):
    for _ in range(150):
        if predicate():
            return
        time.sleep(.1)
    raise AssertionError("Timed out waiting for " + predicate.__name__)

def run(manual):
    with tempfile.TemporaryDirectory(prefix="Squad Chatter PLAY ") as tmp:
        home = Path(tmp) / "addons" / "squadchatter"
        (home / "bridge").mkdir(parents=True)
        exe = home / "SquadChatter.exe"
        shutil.copyfile(Path(__file__).resolve().parents[1] / "squadchatter" / exe.name, exe)
        (home / "squadchatter.lua").touch()
        (home / "app_status.py").write_text("print('{}')")
        (home / "squadchatter_bridge.py").write_text("""
import time, os
from pathlib import Path
with open('started','a') as f: print(os.getpid(),file=f)
for i in range(200):
    if Path('stop').exists():
        Path('stop').unlink()
        break
    time.sleep(.1)
Path('ended').touch()
""")
        def count():
            f = home / "started"
            return len(f.read_text().splitlines()) if f.exists() else 0
        def play():
            subprocess.run([exe, "--play"], timeout=5, check=True)
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = 7
        app = subprocess.Popen([exe, "--kit", tmp, "--addon", home] if manual else [exe, "--play"], startupinfo=info)

        try:
            if manual:
                time.sleep(2)
                assert count() == 0
                play()
            wait_for(lambda: count() == 1)
            play()
            play()
            time.sleep(2)
            assert count() == 1 and app.poll() is None
            (home / "stop").touch()
            wait_for(lambda: (home / "ended").exists())
            time.sleep(.5)
            (home / "ended").unlink()
            play()
            wait_for(lambda: count() == 2)
            (home / "stop").touch()
            wait_for(lambda: (home / "ended").exists())
            time.sleep(.5)
            import msvcrt
            with open(home / "bridge" / "running.lock", "w+b") as f:
                f.write(b"1")
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                play()
                time.sleep(2)
                assert count() == 2
            print("PASS cold PLAY, repeated PLAY, stopped bridge, external bridge")
        finally:
            (home / "stop").touch()
            time.sleep(.5)
            if app.poll() is None:
                app.terminate()
            app.wait(timeout=5)

if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("Windows only")
    run(False)
    run(True)
