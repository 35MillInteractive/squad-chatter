"""Read-only observations. The check belongs to one spawn, never the whole species."""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

CHECKS = ("Too Weak", "Incredibly Easy Prey", "Easy Prey", "Decent Challenge",
          "Even Match", "Tough", "Very Tough", "Incredibly Tough", "Impossible to Gauge")
WYRMS = {17408018: "Fafnir", 17408019: "Nidhogg"}
TOPIC = re.compile(r"\b(nearby|around us|around here|where are we|where am i|landmarks?|anything close|"
                   r"how far|how close|can (?:you|u) see anything|what (?:do|can) (?:you|u) see|what's here|surroundings|yalms?|mobs?|monsters?|"
                   r"aggro|dangerous|safe here|tactics?|strategy|pull|engage|checks? (?:as|to)|how tough|fafnir|nidhogg)\b", re.I)


# Use the same bands for speech and rolls. Only diagnostics need the actual range.
DISTANCE_WORDS = (
    ("close by", "right here", "very close", "just across the way"),
    ("nearby", "not far from us", "not far off"),
    ("a little way off", "a short way off", "a little farther out"),
    ("off in the distance", "a fair way off", "way out there"),
)
MEASUREMENT = re.compile(r"\byalms?\b|\b\d+(?:\.\d+)?\s*(?:y|yalms?|yds?|yards?|met(?:er|re)s?|feet|ft|paces?)\b", re.I)


def distance_band(distance):
    return 0 if distance <= 10 else 1 if distance <= 18 else 2 if distance <= 25 else 3


def distance_words(distance):
    return DISTANCE_WORDS[distance_band(distance)][0]


def normalized(value):
    return re.sub("[^a-z0-9]", "", value.lower())


@lru_cache(maxsize=8)
def level_ranges(root, zone):
    """Optional Forever spawn ranges. Read only simple template/level pairs, never execute YAML."""
    if not root or not zone:
        return {}
    base = Path(root) / "server" / "data" / "zones"
    try:
        folder = next(d for d in base.iterdir() if normalized(d.name) == normalized(zone))
        data = (folder / "mobs.yaml").read_text(encoding="utf-8")
    except (OSError, UnicodeError, StopIteration):
        return {}
    templates, _, spawns = data.partition("\nspawns:")
    excluded = set()
    for key, body in re.findall(r"^  (\w+):\n(.*?)(?=^  \w+:|\Z)", templates, re.M | re.S):
        if re.search(r"\b(?:notorious|battlefield|event)\b", body):
            excluded.add(key)
    result = {}
    for sid, body in re.findall(r"^  (\d{7,9}):\n(.*?)(?=^  \d+:|\Z)", spawns, re.M | re.S):
        name = re.search(r"^    template: +(\w+)\s*$", body, re.M)
        levels = re.search(r"^    level: +\[(\d+), *(\d+)\]", body, re.M)
        if name and levels and name[1] not in excluded:
            result[int(sid)] = normalized(name[1]), int(levels[1]), int(levels[2])
    return result


@dataclass(frozen=True)
class Sighting:
    sid: int
    name: str
    distance: float
    check: int = -1
    attacked: bool = False
    landmark: bool = False
    estimate: str = ""

    @property
    def boss(self):
        return WYRMS.get(self.sid) == self.name

    @property
    def danger(self):
        if self.boss or self.check in (6, 7):
            return "high"
        if self.check == -1:
            return self.estimate or "unknown"
        if self.check < 4:
            return "low"
        return {4: "even", 5: "tough", 8: "unknown"}[self.check]

    @property
    def urgent(self):
        return self.attacked and self.danger == "high"

    @property
    def band(self):
        return distance_band(self.distance)

    @property
    def where(self):
        return distance_words(self.distance)

    def description(self, measured=False):
        parts = [self.name, "%g yalms" % self.distance if measured else self.where]
        if self.check >= 0:
            parts.append("checks " + CHECKS[self.check])
        elif self.estimate:
            parts.append("likely %s, unchecked" % ("weaker" if self.estimate == "low" else "dangerous"))
        if self.attacked:
            parts.append("just attacked our party")
        return ", ".join(parts)

    def probability(self, base):
        # One party roll. Distance still matters if the attacker is at range.
        weight = {"low": .18, "even": .85, "tough": 1.25, "high": 1.9, "unknown": .55}[self.danger]
        if self.landmark:
            weight = .65
        if self.urgent:
            weight = 3.0
        return min(1., max(0., base * weight)) * (1., .72, .36, .10)[self.band]


def read_sightings(ev, zone_id, radius, ranges, level):
    found = {}
    for key in ("mobs", "landmarks"):
        rows = ev.get(key, [])
        if not isinstance(rows, list):
            continue
        for raw in rows:
            try:
                if key == "landmarks":
                    name, dist, sid = raw.split("|")
                    con, hit = -1, "0"
                else:
                    name, count, dist, sid, con, hit = raw.split("|")
                    if count != "1" or hit not in ("0", "1"):
                        continue
                dist, sid, con = float(dist), int(sid), int(con)
                if (not 0 <= dist <= radius or not -1 <= con <= 8 or sid >> 12 != 4096 + zone_id
                        or not re.fullmatch(r"[ -~]{1,64}", name) or not name.strip()):
                    continue
            except (ValueError, TypeError, AttributeError, OverflowError):
                continue
            estimate = ""
            if con == -1 and key == "mobs" and level and sid in ranges:
                template, lo, hi = ranges[sid]
                if normalized(name) == template and 0 < lo <= hi:
                    # Only a broad impression when the entire range is on one side.
                    estimate = "low" if hi < level else "high" if lo >= level + 8 else ""
            found[sid] = Sighting(sid, name, dist, con, hit == "1", key == "landmarks", estimate)
    return sorted(found.values(), key=lambda x: x.distance)


class Encounters:
    """An approach or escalation gets one roll. Heartbeats, jitter and brief gaps do not."""
    def __init__(self):
        self.seen = {}

    def update(self, sightings, now):
        self.seen = {k: v for k, v in self.seen.items() if now - v[0] < 25}
        candidates = []
        for item in sightings:
            last, nearest, danger, attacked = self.seen.get(item.sid, (0, 4, "", False))
            if (item.band < nearest or (item.attacked and not attacked)
                    or (item.danger in ("high", "tough") and item.danger != danger)):
                candidates.append(item)
            self.seen[item.sid] = now, min(nearest, item.band), item.danger, attacked or item.attacked
        return candidates


def role(member):
    data = member.data
    job = str(data.get("job", "")).split("/")[0].upper()
    text = str(data.get("role", "")).lower()
    if "tank" in text or job in ("PLD", "RUN"):
        return "tank"
    if "heal" in text or job == "WHM":
        return "healer"
    if "mage" in text or job in ("RDM", "BLM", "SCH"):
        return "mage"
    return "other"


def tactics(member, mob):
    if not mob.boss:
        return ""
    # Forever server/scripts/zones/Dragons_Aery/mobs/{Fafnir,Nidhogg}.lua
    advice = {
        "tank": ("Hold the fight near the middle. Taking the target too far into the corners can cause draw-in."
                 if mob.name == "Fafnir" else "Be ready for Nidhogg to buff himself early in the fight."),
        "healer": "Keep healing in reserve for the final quarter as abilities pick up.",
        "mage": "Petrification and terror won't work. Save the casting time.",
        "other": "Keep damage steady. Rage sets in after an hour of fighting.",
    }
    return advice[role(member)]


def callout(member, item, rng):
    """Immediate, bounded speech. No model wait, combat commands or writes to story memory."""
    name, where = item.name, rng.choice(DISTANCE_WORDS[item.band])
    if item.landmark:
        if name.startswith(("Door:", "Gate:")):
            name = "the entrance to " + name.split(":", 1)[1].strip()
        if name == "Metalworks lift":
            name = "the Metalworks lift"
        return rng.choice(("I can see %s %s.", "There's %s %s. A good landmark.")) % (name, where)
    focus = role(member)
    subject = name if item.boss else "That " + name
    # Custom lines use the same qualitative range as built-in remarks.
    situation = ("urgent" if item.urgent else "attack" if item.attacked else item.danger)
    custom = member.data.get("nearby_lines")
    options = custom.get(situation) if isinstance(custom, dict) else None
    if isinstance(options, list):
        options = [s for s in options if isinstance(s, str) and "{name}" in s and "{where}" in s
                   and len(s) <= 130 and not MEASUREMENT.search(s) and not any(c in s for c in "\r\n\t")]
        if options:
            return rng.choice(options).replace("{name}", name).replace("{where}", where)
    if item.attacked:
        if item.urgent:
            return "%s %s just attacked us! %s" % (subject, where, {
                "tank": "Stay behind me!", "healer": "Stay in range of my cures!",
                "mage": "Watch for another one!", "other": "Eyes up, this one's dangerous!"}[focus])
        return "%s %s just attacked us." % (subject, where)
    if item.danger == "high":
        return "%s %s looks dangerous. %s" % (subject, where, {
            "tank": "Let me get in front if we take it.",
            "healer": "Give me time to get ready before we pull.",
            "mage": "Let's plan our opening before we pull.",
            "other": "Let's be ready if we pick that fight."}[focus])
    if item.danger == "low":
        return rng.choice(("%s %s doesn't look like much trouble.", "%s %s? We can leave it be.")) % (subject, where)
    if item.danger == "tough":
        return "That %s %s looks like a decent fight." % (name, where)
    article = "an" if name[0].lower() in "aeiou" else "a"
    return rng.choice(("I spotted %s %s %s.", "There's %s %s %s.")) % (article, name, where)


_UNMEASURED = re.compile(r"\b(?:north|east|west|south|northeast|northwest|southeast|southwest|hp|aura|"
                         r"flames?|breath|poison|fireball|closing in|sizing us up|gearing up for trouble|getting closer|wounded)\b", re.I)


def correction(member, question, speech, items, fresh):
    """Ground explicit scouting questions after narration and length filtering."""
    named = [x for x in items if x.name.lower() in question.lower()]
    places = re.search(r"\blandmarks?\b", question, re.I)
    survey = re.search(r"\b(?:can (?:you|u) see anything|what (?:do|can) (?:you|u) see|any mobs|what.s (?:around us|nearby)|"
                       r"any monsters|what mobs|what monsters|anything close)\b", question, re.I)
    strategy = re.search(r"\b(?:plan|tactics?|strategy|handle|fight|beat|pull)\b", question, re.I)
    boss = next((x for x in (named or items) if x.boss and x.name.lower() in question.lower()), None)
    asking_check = re.search(r"\b(?:checks? (?:as|to)|how tough|what (?:does|do).{1,48}check)\b", question, re.I)
    if asking_check:
        mobs = [x for x in named or items if not x.landmark]
        if not mobs:
            return "I can't tell from here."
        mob = mobs[0]
        if mob.check < 0:
            return "I don't have a check on that %s." % mob.name
        subject = mob.name if mob.boss else "That " + mob.name
        return "%s %s checks as %s." % (subject, mob.where, CHECKS[mob.check])
    measured = MEASUREMENT.search(speech)
    if strategy and boss:
        cues = {"tank": r"middle|center|corner|draw.in" if boss.name == "Fafnir" else "buff",
                "healer": "reserve|final quarter|last quarter|save.*heal",
                "mage": "petrif|terror", "other": "rage|hour"}
        if (measured or _UNMEASURED.search(speech) or not re.search(cues[role(member)], speech, re.I)
                or re.search(r"\b(?:pillars?|healing on him|heal (?:him|fafnir|nidhogg))\b", speech, re.I)):
            return tactics(member, boss)
        return None
    if strategy and not boss and re.search(r"\b(?:fafnir|nidhogg)\b", question, re.I):
        return "I can't confirm that fight from here."
    distance_question = re.search(r"\b(?:how far|how close|how many yalms?)\b", question, re.I)
    if not (places or survey or distance_question or measured):
        return None
    if not fresh:
        return "I can't get a good look from here."
    if not named and measured:
        named = [x for x in items if x.name.lower() in speech.lower()]
    choices = named or [x for x in items if x.landmark == bool(places)]
    if not choices and not places and items and not re.search(r"\b(?:mobs?|monsters?)\b", question, re.I):
        choices = items
    if not choices:
        if places:
            return "I don't recognize any landmarks nearby."
        return "I haven't spotted any monsters nearby."
    focus = choices[0] if distance_question else next((x for x in choices if x.urgent), choices[0])
    if (not measured and focus.name.lower() in speech.lower() and not _UNMEASURED.search(speech)
            and any(word in speech.lower() for word in DISTANCE_WORDS[focus.band])
            and (focus.attacked or not re.search(r"\b(?:aggro|attack\w*|charging)\b", speech, re.I))
            and (focus.danger != "low" or not re.search(r"danger|threat|warning|careful", speech, re.I))):
        return None
    subject = focus.name if focus.boss or focus.landmark else "That " + focus.name
    line = "%s is %s." % (subject, focus.where)
    if focus.attacked:
        return line + " It just attacked us!"
    if focus.danger == "high":
        return line + " Let's get ready before we pull."
    return line


# Transient observations are kept outside the story notebook. A sampled low
# resets only on verified recovery; signal loss is not evidence of recovery.
RESOURCE = re.compile(r"\b(hp|health|hit points|mp|mana|magic points|magic reserves)\b", re.I)
LOW = re.compile(r"\b(low|depleted|empty|exhausted|drained|running out|out of|short on|nearly gone|dangerously|hurting|injured|wounded|pale|need(?:s)? (?:a )?(?:cure|healing))\b", re.I)
RECOVERY = re.compile(
    r"\b(?:rest and recover\w*|prioritize rest|(?:we|you|i) (?:still )?(?:need|should|must|ought) "
    r"(?:some time to |to |a |some |more |really )*(?:rest|recover|take it easy)|"
    r"(?:still |feel(?:ing)? (?:a (?:bit|little) )?)(?:drained|exhausted|weak|pale)|"
    r"(?:after|from|off|finished|survived|surviving|following|reeling from) (?:that |the |a |our |your |their )*"
    r"(?:(?:recent|last|tough|challenging|rough|hard|previous) )+(?:run|wipe|battle|fight|expedition)|"
    r"(?:glad|relieved) (?:to see |that )?you(?:'re| are) feeling better|"
    r"i (?:was|am) (?:starting to get )?(?:a bit )?worried about you|"
    r"worried about (?:your|our|his|her|their) health|concern over .{1,24}health)\b", re.I)
REASSURE = re.compile(
    r"\b(?:(?:we|i|you)(?:'re|'m| are| am|re|m)? (?:all |doing |feeling )?(?:okay|ok|fine|alright|better|good|safe|rested)"
    r"|it'?s (?:okay|ok|fine)|we got ?this|don'?t worry|no worries|already rested|back to full|"
    r"let'?s (?:just )?(?:rest|take it easy)|you make sense|u make sen[sc]e)\b", re.I)


def past_only(text):
    """Trim transient condition sentences from prompt history, leaving original files intact."""
    text = re.sub(r"\bAfter surviving (?:a |the )?(?:tough|rough|challenging) run in ([^,.\n]+) and taking a breather [^,\n]+, ", r"After visiting \1, ", text, flags=re.I)
    return "\n".join(" ".join(piece for piece in re.split(r"(?<=[.!?])\s+", line)
                              if not (RECOVERY.search(piece) or
                                      (LOW.search(piece) and RESOURCE.search(piece))))
                     for line in text.splitlines()
                     if not line.startswith(("Edit this by hand any time.", "A quiet stretch;"))).strip()


def condition_keys(text, speaker, player, roster):
    """Identify present-tense warnings, including who the claim is about."""
    keys = set()
    for part in re.split(r"[.!?;\n]", text.lower()):
        if not LOW.search(part):
            continue
        names = [n for n in roster if re.search(r"\b" + re.escape(n.lower()) + r"\b", part)]
        if re.search(r"\b(?:our|we|everyone|party|all of us)\b", part):
            names = list(roster)
        elif re.search(r"\b(?:my|i'm|i am)\b", part):
            names = [speaker]
        elif re.search(r"\b(?:your|you're|you are)\b", part):
            names = [player]
        if not names:
            names = [speaker]
        resources = {"mp" if m.group().lower() in ("mp", "mana", "magic points", "magic reserves")
                     else "hp" for m in RESOURCE.finditer(part)}
        if not resources and re.search(r"\b(?:injured|wounded|pale|need(?:s)? (?:a )?(?:cure|healing))\b", part):
            resources = {"hp"}
        for r in resources:
            keys.update((n, r) for n in names)
    return keys


class PartyVitals:
    def __init__(self):
        self.at = None
        self.values = {}
        self.warned = set()
        self.reassured_until = 0

    def update(self, event, zone, roster, now):
        stamp = event.get("ts")
        if (not zone or event.get("zone") != zone or not isinstance(stamp, (float, int))
                or not -1 <= now - stamp <= 10 or (self.at is not None and stamp < self.at)):
            return
        values = {}
        rows = event.get("list")
        for row in rows if isinstance(rows, list) else ():
            try:
                name, hp, mp = row.split("|")
                hp, mp = int(hp), int(mp)
            except (AttributeError, ValueError, TypeError):
                continue
            if name not in roster or not 0 <= hp <= 100 or not -1 <= mp <= 100:
                continue
            values[name, "hp"] = hp
            if mp >= 0:
                values[name, "mp"] = mp
        for key, value in values.items():
            if value >= 40:
                self.warned.discard(key)
            elif value <= 25 and self.values.get(key, 0) >= 40:
                self.reassured_until = 0
        self.at, self.values = stamp, values

    def current(self, now):
        return self.values if self.at is not None and -1 <= now - self.at <= 10 else {}

    def prompt(self, now):
        current = self.current(now)
        lines = ["Party condition now (percent): " + (", ".join(
            f"{n} {r.upper()} {v}%" for (n, r), v in current.items()) or "unknown") + ".",
            "Past fights are history. Never infer illness, exhaustion or low resources from the story. "
            "Stay with the player's current plans. Only mention a low reading at 25% or below for that individual. "
            "Leave unknown values unstated. Don't volunteer numbers."]
        if self.warned or now < self.reassured_until:
            lines.append("The earlier concern has been heard. Accept reassurance and move on with the new topic. "
                         "Don't repeat warnings without a new problem.")
        return "\n".join(lines)

    def reject(self, text, speaker, player, roster, question, now):
        current = self.current(now)
        claims = condition_keys(text, speaker, player, roster)
        if any(current.get(key, 101) > 25 for key in claims):
            return True
        asked = RESOURCE.search(question)
        if claims and not asked and (claims <= self.warned or now < self.reassured_until):
            return True
        if RECOVERY.search(text) and not claims and not asked and not re.search(
                r"\b(rest|recover\w*|tired|exhausted|sleep|wip\w*|drained)\b", question, re.I):
            return True
        if now < self.reassured_until and not claims and not asked and re.search(
                r"\b(?:worried about you|feeling better|take it easy|are you sure you|you look pale)\b", text, re.I):
            return True
        return False
