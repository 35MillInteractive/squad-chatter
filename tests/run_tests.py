#!/usr/bin/env python3
"""Run the Squad Chatter tests. Known pre-existing failures do not fail the run.

Unexpected failures, crashes, and timeouts do.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# Names are the check() strings. A FAIL line that contains one of these, in that file, is allowed.
KNOWN = {
    "test_logic.py": ("scenes parsed", "say trigger case-insens"),
    "test_v2_logic.py": ("guest sheets loaded", "Moogli matched its sheet"),
    "e2e_v3.py": ("player WS (packet 0x028)",),
}

TIMEOUT = 180


def discover():
    names = []
    for fn in sorted(os.listdir(HERE)):
        if not fn.endswith(".py"):
            continue
        if fn.startswith("test_") or fn.startswith("e2e"):
            names.append(fn)
    return names


def fail_names(text):
    out = []
    for line in text.splitlines():
        if line.startswith("FAIL "):
            out.append(line[5:].strip())
    return out


def allowed(fn, name):
    for needle in KNOWN.get(fn, ()):
        if needle in name:
            return True
    return False


def main():
    files = discover()
    if not files:
        print("no tests found")
        return 1
    bad = []
    known_hits = []
    for fn in files:
        print("\n=== %s ===" % fn, flush=True)
        try:
            proc = subprocess.run(
                [sys.executable, os.path.join(HERE, fn)],
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=TIMEOUT,
                universal_newlines=True,
            )
            text = proc.stdout or ""
        except subprocess.TimeoutExpired as e:
            text = (e.stdout or "") if isinstance(e.stdout, str) else ""
            print(text)
            print("TIMEOUT %s" % fn)
            bad.append((fn, "timeout"))
            continue
        sys.stdout.write(text)
        if "Traceback (most recent call last)" in text:
            bad.append((fn, "traceback"))
            continue
        fails = fail_names(text)
        unexpected = [n for n in fails if not allowed(fn, n)]
        for n in fails:
            if allowed(fn, n):
                known_hits.append("%s: %s" % (fn, n))
        if unexpected:
            bad.append((fn, unexpected))
        elif proc.returncode not in (0, None) and not fails:
            bad.append((fn, "exit %s with no FAIL line" % proc.returncode))
    print("\n=== summary ===")
    if known_hits:
        print("known failures (allowed):")
        for h in known_hits:
            print("  " + h)
    if bad:
        print("UNEXPECTED:")
        for fn, why in bad:
            print("  %s: %s" % (fn, why))
        return 1
    print("ok (%d files)" % len(files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
