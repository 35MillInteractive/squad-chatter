"""v4.3.0 end-to-end: the real bridge program, a mock model, and a live Mog Tent signal in an XI Forever style folder."""
import json, os, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mock_ollama

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "squadchatter")
fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)[-600:]))
    if not ok:
        fails.append(name)


PACK = {"id": "mogtent", "name": "Mog Tent", "version": "0.2.6", "min_squadchatter": "4.3.0",
        "detect": {"paths": ["Ashita/squadchatter-packs/mogtent/pack.json"]}, "scenes": ["camp.txt"]}
SCENE = "== settled\nwhen: camp all_seated\n{mate}: Boots off, {player}.\n"


def world(mode, forever_chat=False):
    tmp = tempfile.mkdtemp(prefix="sccamp_")
    dst = os.path.join(tmp, "Ashita", "addons", "squadchatter")
    shutil.copytree(SRC, dst, ignore=shutil.ignore_patterns("music", "*.exe", "__pycache__"))
    os.makedirs(os.path.join(tmp, "server", "log"))
    pk = os.path.join(tmp, "Ashita", "squadchatter-packs", "mogtent")
    os.makedirs(pk)
    json.dump(PACK, open(os.path.join(pk, "pack.json"), "w"))
    open(os.path.join(pk, "camp.txt"), "w").write(SCENE)
    srv = mock_ollama.start()
    cp = os.path.join(dst, "config.json")
    cfg = json.load(open(cp, encoding="utf-8"))
    cfg["ollama"]["url"] = "http://127.0.0.1:%d" % srv.server_address[1]
    cfg.update(mode=mode, chance=100, reply_delay_seconds=0.05, scene_line_gap_seconds=0.1)
    if forever_chat:
        cfg.setdefault("forever_sync", {})["native_ai_chat"] = "on"
    json.dump(cfg, open(cp, "w"))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.Popen([sys.executable, "squadchatter_bridge.py", "--seed", "4"], cwd=dst, env=env,
                         stdout=open(os.path.join(tmp, "out.log"), "w"), stderr=subprocess.STDOUT)
    return tmp, dst, p


def read(*parts):
    try:
        return open(os.path.join(*parts), encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


class Run:
    def __init__(self, mode, forever_chat=False):
        self.tmp, self.dst, self.p = world(mode, forever_chat)
        self.seq, self.moments = 0, []
        self.wait(lambda: "Ready." in read(self.tmp, "out.log"), 15)
        self.send(t="hello", player="Cassidy", job="RDM", level=40, id=107, name="South Gustaberg", party=["Cassidy", "Kade"])
        time.sleep(0.6)

    def send(self, **ev):
        with open(os.path.join(self.dst, "bridge", "outbox.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(ev) + "\n")

    def signal(self, moment=None, **kw):
        self.seq += 1
        if moment:
            self.moments.append({"id": len(self.moments) + 1, "name": moment, "time": int(time.time())})
        d = dict(v=1, session=5, seq=self.seq, time=int(time.time()), source="standalone", tent="0.2.6", owner="Cassidy", camp=True, style="windy",
                 style_name="Windurst", zone=107, ends=int(time.time()) + 3000, owner_inside=True, trouble=False, posture="sit",
                 mates=[dict(name="Kade", seat="watch", station="blacksmith", seated=True)], moments=self.moments, **{})
        d.update(kw, end=True)
        with open(os.path.join(self.tmp, "server", "log", "mogtent-signal.json"), "w") as f:
            f.write(json.dumps(d))

    def chat(self):
        return [l for l in read(self.dst, "bridge", "inbox.txt").splitlines() if l.startswith("party\t")]

    def sys(self):
        return "\n".join(l for l in read(self.dst, "bridge", "inbox.txt").splitlines() if l.startswith("sys\t"))

    def wait(self, fn, secs=6):
        end = time.time() + secs
        while time.time() < end:
            if fn():
                return True
            time.sleep(0.1)
        return False

    def stop(self):
        self.p.terminate()
        self.p.wait(10)
        out = read(self.tmp, "out.log")
        shutil.rmtree(self.tmp, ignore_errors=True)
        return out


from concurrent.futures import ThreadPoolExecutor


def script():
    r = Run("script")
    r.send(t="cmd", line="camp")
    a = r.wait(lambda: "no Mog Tent signal" in r.sys())
    r.signal("all_seated")
    b = r.wait(lambda: r.chat() == ["party\tKade\tBoots off, Cassidy."])
    chat = r.chat()
    r.send(t="cmd", line="camp")
    c = r.wait(lambda: "Windurst tent, you are inside (sit)" in r.sys() and "Kade: blacksmith" in r.sys())
    s = r.sys(); out = r.stop()
    return [("status without a tent", a, s), ("the tent's written scene plays without a model", b, chat), ("status with a tent", c, s),
            ("no errors (script)", "!! error" not in out and "Traceback" not in out, out)]


def ai():
    r = Run("ai")
    # chance .8 per moment: a few separate evenings make one reaction certain enough
    for i in range(8):
        r.moments, r.seq = [], 0
        r.signal("all_seated", session=10 + i)
        if r.wait(lambda: r.chat(), 3):
            break
    said = r.chat()
    q = [x["messages"][-1]["content"] for x in mock_ollama.REQUESTS if "settled on the cushions" in x["messages"][-1]["content"]]
    out = r.stop()
    return [("a mate speaks when everyone is seated", bool(said) and all("\tKade\t" in x for x in said), said),
            ("the model was given the camp facts", bool(q) and "YOU sit by the anvil and brazier" in q[0] and "nobody is cooking" in q[0], q),
            ("no errors (ai)", "!! error" not in out and "Traceback" not in out, out)]


def forever():
    r = Run("mixed", forever_chat=True)
    r.signal("all_seated")
    time.sleep(3)
    chat = r.chat(); r.send(t="cmd", line="camp")
    c = r.wait(lambda: "own squad chat is on" in r.sys())
    s = r.sys(); r.stop()
    return [("nobody talks twice while Forever's squad chat is on", not chat, chat), ("/sc camp explains it", c, s)]


def station():
    """v4.3.3: a line waits for the mate's station, in the file the tent reads, and never in chat or memory."""
    r = Run("ai")
    f = lambda: read(r.dst, "bridge", "mogtent-lines.txt")
    end = time.time() + 20
    while time.time() < end and "|blacksmith|hello|Kade|" not in f():
        r.signal(posture="stand", said=[])
        time.sleep(1)
    text = f()
    q = [x["messages"][-1]["content"] for x in mock_ollama.REQUESTS if "walked up to your station" in x["messages"][-1]["content"]]
    chat, mem = r.chat(), read(r.dst, "memory", "log.jsonl") + read(r.dst, "memory", "memory.json")
    out = r.stop()
    return [("a station line is ready", text.startswith("SC-STATION 1 ") and " Cassidy\n" in text and "|blacksmith|hello|Kade|" in text and text.endswith("\nend\n"), text),
            ("the model knew the station", bool(q) and "You work the anvil" in q[0] and "nobody is cooking" not in q[0], q),
            ("it is not said in chat by the add-on", not chat, chat), ("nor remembered", "handle it" not in mem, mem),
            ("no errors (station)", "!! error" not in out and "Traceback" not in out, out)]


with ThreadPoolExecutor(4) as ex:
    for f in [ex.submit(x) for x in (script, ai, forever, station)]:
        for row in f.result():
            check(*row)
sys.exit(1 if fails else 0)
