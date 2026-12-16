"""Named action lines for local replies. Only plain text reaches the speech packer."""
import re

DEFAULTS = {"enabled": True, "max_per_reply": 1, "you_mode": 7, "other_mode": 121}
PRONOUN = re.compile(r"^(?:I|me|my|myself|you|your|we|our|he|she|they|their|his|her|it|its|the|a|an|someone|everyone|narrator|player)$", re.I)
NAME = re.compile(r"[A-Za-z][A-Za-z'-]*(?: [A-Za-z][A-Za-z'-]*){0,3}$")
MOTION = ("nod smile grin laugh chuckle lean wink blink frown shrug reach bow wave blush "
          "sigh glance beam turn kneel pat take watch tilt squint gaze look brush step "
          "grip raise lift shake rest offer walk squeeze sit stand lower bite pull close "
          "open stretch whisper pause place exhale inhale point move tap scratch rub glance "
          "smirk fold clasp draw stare wince breathe shiver touch").split()
LEAD = re.compile(r"""(?:,\s*|\s+)(?:and\s+|before\s+|then\s+)?(?:(?:I|he|she|they)\s+)?"""
                  r"""(?:say(?:s|ing)?|said|repl(?:y|ies|ying)|respond(?:s|ing)?|whisper(?:s|ing)?|ask(?:s|ing)?)"""
                  r"""(?:\s+with)?\s*[,:"-]\s*""", re.I)
BODY = re.compile(r"^(?:hand|eyes?|lips?|arm|shoulder|chin|head|gaze|fingers?|face|movements?)s?\b",re.I)


class Action(str):
    """Keep compatibility with pacing, length limits and lists of reply lines."""
    def __new__(cls, text, kind):
        line = str.__new__(cls, text)
        line.kind = kind
        return line


def options(cfg):
    custom = cfg.get("narration")
    result = DEFAULTS.copy()
    if isinstance(custom, dict):
        for key, default in DEFAULTS.items():
            v = custom.get(key)
            if type(v) is type(default) and (type(v) is bool or (0 if key=="max_per_reply" else 1) <= v <= 255):
                result[key] = v
    return result


def third(verb):
    if verb.endswith(("sh", "ch", "ss", "x", "o")):
        return verb+"es"
    if verb.endswith("y") and verb[-2] not in "aeiou":
        return verb[:-1]+"ies"
    return verb+"s"


VERBS = {v: third(v) for v in MOTION}
VERBS.update({v:v for v in list(VERBS.values())})
VERBS.update({"am":"is", "are":"is", "is":"is"})
def pronouns(sheet):
    hint = str(sheet.get("pronouns") or sheet.get("gender") or sheet.get("sex") or "").lower()
    if not hint and str(sheet.get("race","")).lower()=="galka":
        hint = "he"
    if re.match(r"^(?:she|her|female|f)\b",hint):
        return "she", "her"
    if re.match(r"^(?:he|him|male|m)\b",hint):
        return "he", "his"
    return "they", "their"


def parts(text, speaker, player, sheet, names, settings, split_sentences, log, scripted=False):
    """Yield str or Action in source order. A multi-actor beat uses one action allowance."""
    valid = {n.lower():n for n in [speaker, player, *names]
             if isinstance(n,str) and NAME.fullmatch(n) and not PRONOUN.fullmatch(n)}
    allowed = settings["max_per_reply"] if settings["enabled"] else 0
    who, possessive = pronouns(sheet)
    keys = sorted(valid, key=len, reverse=True)
    actor = "|".join(map(re.escape,keys+["you're","i'm","your","my","i","you","she","he","they","his","her","their"]))
    actor_pat = re.compile(r"^("+actor+r")(?:('s))?\s+(.+)$", re.I)
    two = re.compile(r",\s*(?:and|then|but)\s+(?!(?:my|his|her|their|your)\s)(?=(?:"+actor+r")\s+)",re.I)

    def render(raw, marked):
        clause = raw.strip(' ,"')
        match = actor_pat.match(clause)
        if not match:
            # Explicitly scripted proper names can also describe an NPC or a place.
            first, _, body = clause.partition(" ")
            if marked and first.istitle() and NAME.fullmatch(first) and not PRONOUN.fullmatch(first) and body and (scripted or body.split()[0].strip(".,") in VERBS):
                return clause
            if marked or re.match(r"^(?:(?:eyes|hands|lips|fingers) (?:meet|brush|reach|tremble)|(?:nods|smiles|laughs|leans|glances|shrugs|winks|blushes)\b)",clause,re.I):
                return ""
            return None
        subject, genitive, body = match.groups()
        key = subject.lower()
        if key in ("i'm","you're"):
            body = "is "+body
        if key in ("my","your","her","his","their") or genitive:
            if not marked and not BODY.match(body):
                return None
            genitive = "'s"
        else:
            word = re.match(r"[A-Za-z]+",body)
            verb = word[0].lower() if word else ""
            if not marked:
                if verb in ("take","takes") and not re.match(r"take[s]? (?:a |one |another )?(?:big )?(?:step|bite|breath|sip|seat|hand)\b", body,re.I):
                    return None
                if verb in ("look","looks") and re.match(r"looks? (?:forward|like|good|fine|ready|great|nice)\b",body,re.I):
                    return None
                if verb in ("am","are","is"):
                    if not re.match(r"(?:am|are|is) (?:quiet|silent|still) (?:for|a|as|while)\b",body,re.I):
                        return None
                elif verb not in VERBS:
                    return None
            if verb in VERBS:
                body = VERBS[verb]+body[word.end():]
            elif key not in valid:
                return ""
        name = speaker if key in ("i","i'm","my") else player if key in ("you","you're","your") else valid.get(key)
        if not name or name.lower() not in valid:
            return ""
        name = valid[name.lower()]
        body = re.sub(r"\bmy\b",possessive,body,flags=re.I)
        body = re.sub(r"\bI\s+([a-z]+)\b",lambda m:who+" "+(VERBS.get(m[1],m[1]) if who!="they" else m[1]),body)
        body = re.sub(r"\bme\b",speaker,body,flags=re.I)
        if player and player.lower() in valid:
            body = re.sub(r"\byours\b",player+"'s",body,flags=re.I)
            body = re.sub(r"\byour\b",player+"'s",body,flags=re.I)
            body = re.sub(r"\byou\b",player,body,flags=re.I)
        if re.search(r"\b(?:you|your|yours|my|me|I)\b",body,re.I):
            return ""
        body = re.sub(r"\b(then|and) ([a-z]+)",lambda m:m[1]+" "+VERBS.get(m[2],m[2]),body)
        body = re.sub(r",\s*(?:his|her|their|[A-Z][A-Za-z'-]*'s) eyes meeting .*$","",body)
        return name+(genitive or "")+" "+body

    pattern = re.split(r"(\*[^*]*(?:\*|$))",text)
    for ix, block in enumerate(pattern):
        marked = ix%2==1 or scripted
        block = block.strip(' *')
        if not block:
            continue
        for raw in split_sentences(block):
            lead = LEAD.search(raw)
            base = raw[:lead.start()] if lead else raw
            clauses = two.split(base)
            rendered = [render(clause,marked) for clause in clauses]
            if not marked and all(line is None for line in rendered):
                yield raw
                continue
            emitted = False
            for clause,line in zip(clauses,rendered):
                if line is None and not marked:
                    yield clause.strip()
                    continue
                if not line or not allowed:
                    log("(dropped action) "+clause)
                    continue
                if line[-1] not in ".!?":
                    line += "."
                if len(line)>230:
                    log("(dropped long action) "+clause)
                    continue
                log("(rewrote action) "+clause+" -> "+line)
                mine = player and line.lower().startswith((player.lower()+" ",player.lower()+"'s "))
                yield Action(line, "act_you" if mine else "act_other")
                emitted = True
            if emitted:
                allowed -= 1
            if lead:
                speech=raw[lead.end():].strip(' ,"')
                if speech:
                    yield speech
