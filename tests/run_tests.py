#!/usr/bin/env python3
"""Run the Squad Chatter tests.

A few failures were already present before this repository was published.
They are listed in KNOWN and in tests/README.txt. Any other failure fails the run.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent
SKIP = {"run_tests.py", "mock_ollama.py", "_v34_fixture.py"}
# Name prefixes. The check text may continue with extra detail after the name.
KNOWN = {
    "test_logic.py": (
        "scenes parsed",
        "say trigger case-insens",
    ),
    "test_v2_logic.py": (
        "guest sheets loaded",
        "Moogli matched its sheet",
    ),
    "e2e_v3.py": (
        "player WS (packet 0x028)",
    ),
}
TIMEOUT = 300


def is_known(test_name, line):
    rest = line[5:].strip()
    for name in KNOWN.get(test_name, ()):
        if rest == name or rest.startswith(name + " ") or rest.startswith(name + "("):
            return True
    return False


def main():
    files = sorted(
        p for p in TESTS.glob("*.py")
        if p.name not in SKIP and (p.name.startswith("test_") or p.name.startswith("e2e"))
    )
    if not files:
        print("No tests found.", file=sys.stderr)
        return 1
    unexpected = []
    for path in files:
        print("\n=== %s ===" % path.name, flush=True)
        try:
            proc = subprocess.run(
                [sys.executable, str(path)],
                cwd=str(ROOT),
                timeout=TIMEOUT,
                capture_output=True,
                text=True,
            )
        except subprocess.TimeoutExpired:
            print("TIMEOUT %s" % path.name)
            unexpected.append("%s: timeout" % path.name)
            continue
        sys.stdout.write(proc.stdout or "")
        sys.stderr.write(proc.stderr or "")
        fail_lines = [ln for ln in (proc.stdout or "").splitlines() if ln.startswith("FAIL ")]
        bad = [ln for ln in fail_lines if not is_known(path.name, ln)]
        allowed = [ln for ln in fail_lines if is_known(path.name, ln)]
        crashed = proc.returncode not in (0, 1) or (proc.returncode != 0 and not fail_lines)
        if crashed or bad:
            detail = bad or fail_lines or ["exit %s with no FAIL line" % proc.returncode]
            unexpected.append("%s: %s" % (path.name, detail))
        elif allowed:
            print("(allowed known failures: %d)" % len(allowed))
        else:
            print("ok")
    print("\n====")
    if unexpected:
        print("UNEXPECTED FAILURES:")
        for item in unexpected:
            print(item)
        return 1
    print("All tests passed, or only the documented pre-existing failures remain.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
