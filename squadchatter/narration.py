"""Named action lines for local replies. Only plain text reaches the speech packer."""
import re

DEFAULTS = {"enabled": True, "max_per_reply": 2, "you_mode": 7, "other_mode": 7}
PRONOUN = re.compile(r"^(?:I|me|my|myself|you|your|we|our|he|she|they|their|his|her|it|its|the|a|an|someone|everyone|narrator|player)$", re.I)
NAME = re.compile(r"[A-Za-z][A-Za-z'-]*(?: [A-Za-z][A-Za-z'-]*){0,3}$")
MOTION = ("nod smile grin laugh chuckle lean wink blink frown shrug reach bow wave blush "
          "sigh glance beam turn kneel pat take watch tilt squint gaze look brush step "
          "grip raise lift shake rest offer walk squeeze sit stand lower bite pull close "
          "open stretch whisper pause place exhale inhale point move tap scratch rub "
          "smirk fold clasp draw stare wince breathe shiver touch give wrap gesture motion "
          "tug shift adjust cross uncross steady brace heave heft clear drop").split()
LEAD = re.compile(r"""(?:,\s*|\s+)(?:and\s+|before\s+|then\s+)?(?:(?:I|he|she|they)\s+)?"""
                  r"""(?:say(?:s|ing)?|said|repl(?:y|ies|ying)|respond(?:s|ing)?|mutter(?:s|ing)?|whisper(?:s|ing)?|ask(?:s|ing)?)"""
                  r"""(?:\s+with)?\s*[,:"-]\s*""", re.I)
BODY = re.compile(r"^(?:hand|eyes?|lips?|arm|shoulder|chin|head|gaze|fingers?|face|movements?)s?\b", re.I)
IRREGULAR_3RD = {
    "am": "is", "are": "is", "is": "is", "be": "is",
    "have": "has", "has": "has",
    "do": "does", "does": "does",
    "go": "goes", "goes": "goes",
    "say": "says", "says": "says",
}
MODALS = {"can", "could", "will", "would", "shall", "should", "may", "might", "must"}
NON_VERB_STARTERS = {
    "a", "an", "the", "this", "that", "these", "those", "some", "any", "no", "not",
    "in", "on", "at", "to", "for", "from", "with", "without", "by", "of", "off",
    "up", "down", "out", "over", "under", "into", "onto", "after", "before", "during",
    "while", "as", "if", "and", "or", "but", "so", "yet", "still", "just", "only",
    "silence", "quiet", "pause", "beat", "moment", "eyes", "hands", "lips", "fingers",
}
THIRD_PERSON_BODY = re.compile(
    r"\b(?:his|her|their)\s+(?:[a-z'-]+\s+){0,2}"
    r"(?:face|eyes?|lips?|mouth|voice|tone|shoulders?|head|hands?|arms?|chin|brow|jaw|chest|back|gaze|expression|smile|grin|smirk|frown|sigh|chuckle|laugh|nod|shrug|gear|weapon|sword|axe|shield)\b",
    re.I,
)
SPEECH_PRONOUNS = re.compile(r"\b(?:I|I'm|I've|I'll|I'd|my|me|we|we're|our|you|you're|you've|you'll|your)\b", re.I)


QUOTE_OPEN = re.compile(r'\s*[,:;]?\s*["\u201c]\s*(?=[A-Za-z0-9])')


def split_quoted_speech(block, speaker):
    """'Kade nods, his eyes still scanning the crowd, "Yeah, ...' -> (action, speech). Returns None if no such quote."""
    for m in QUOTE_OPEN.finditer(block):
        pre = block[:m.start()].strip(" ,:;")
        if len(pre.split()) < 2:
            continue
        if re.search(r"\b(?:say|says|said|saying|ask|asks|asked|asking|repl(?:y|ies|ied)|respond(?:s|ed)?|whisper(?:s|ed)?|add(?:s|ed)?|mutter(?:s|ed)?|answer(?:s|ed)?|call(?:s|ed)?|shout(?:s|ed)?|tell|tells|told)\s*[:,]?$", pre, re.I):
            continue
        first = pre.split()[0].strip(".,'").lower()
        if not (speaker and first == str(speaker).lower()) and first not in ("i", "my"):
            continue
        # A quoted word in ordinary dialogue is emphasis, not an action boundary.
        if first == "i" and pre.split()[1].lower() not in VERBS and not is_first_person_gesture(pre):
            continue
        if first == "my" and not BODY.match(pre[3:]):
            continue
        speech = block[m.end():].strip()
        speech = re.sub(r'["\u201d]\s*$', "", speech).strip()
        if not speech:
            continue
        return pre, speech
    return None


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
            if type(v) is type(default) and (type(v) is bool or (0 if key == "max_per_reply" else 1) <= v <= 255):
                result[key] = v
    return result


def third(verb):
    v = verb.lower()
    if v in IRREGULAR_3RD:
        return IRREGULAR_3RD[v]
    if v in MODALS:
        return v
    if v.endswith(("sh", "ch", "ss", "x", "z", "o")):
        return v + "es"
    if len(v) >= 2 and v.endswith("y") and v[-2] not in "aeiou":
        return v[:-1] + "ies"
    return v + "s"


VERBS = {v: third(v) for v in MOTION}
VERBS.update({v: v for v in list(VERBS.values())})
VERBS.update(IRREGULAR_3RD)


def conjugate_third(word):
    """Conjugate any English verb to 3rd-person singular, preserving already-3rd-person or past-tense forms."""
    w = word.lower()
    if w in VERBS:
        return VERBS[w]
    if w in MODALS:
        return w
    if w in ("took", "shook") or (w.endswith("ed") and len(w) > 3):
        return w
    if w.endswith(("sh", "ch", "ss", "x", "z", "o")):
        return w + "es"
    if len(w) >= 2 and w.endswith("y") and w[-2] not in "aeiou":
        return w[:-1] + "ies"
    if w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 2:
        return w
    return w + "s"


def pronouns(sheet):
    hint = str(sheet.get("pronouns") or sheet.get("gender") or sheet.get("sex") or "").lower()
    if not hint and str(sheet.get("race", "")).lower() == "galka":
        hint = "he"
    if re.match(r"^(?:she|her|female|f)\b", hint):
        return "she", "her"
    if re.match(r"^(?:he|him|male|m)\b", hint):
        return "he", "his"
    return "they", "their"


def _reflexive(who):
    return {"he": "himself", "she": "herself"}.get(who, "themself")


def _object_pronoun(who):
    return {"he": "him", "she": "her"}.get(who, "them")


def _is_narration_fragment(raw, after_action):
    """Detect un-asterisked third-person action fragments like ', a small, gruff smile on his face.'"""
    s = raw.strip()
    if not s or "?" in s or '"' in s:
        return False
    if SPEECH_PRONOUNS.search(s):
        return False
    body = s.lstrip(",;:- ").strip()
    if not body:
        return False
    if re.search(r"\b(?:is|was|are|were|has|have|will|can|should|must)\b", body, re.I):
        return False
    if THIRD_PERSON_BODY.search(body):
        return True
    if after_action and s[0] == "," and re.match(r"^(?:a\s+|an\s+|with\s+|his\s+|her\s+|their\s+|[a-z]+ing\b)", body):
        return True
    return False


FP_GESTURE = re.compile(
    r"^I\s+(?:shoot|shot|give|gave|throw|threw|cast|roll|rolled|raise|raised|narrow|narrowed|fix|fixed|level|leveled)\b"
    r"[^.?!]*\b(?:look|glance|glare|stare|eye|eyes|eyebrow|brow)\b", re.I)


# Require a physical follow-through before treating an unmarked past-tense
# reaction as stage direction. "I laughed when you told me" is conversation.
REACTION_OPEN = re.compile(
    r"^I (?:(?:just|[a-z]+ly) )?(?:rolled my eyes|stumble[ds]?|stagger(?:ed)?|recoil(?:ed)?|flinch(?:ed)?|"
    r"chuckled|laughed|grinned|smiled|winced|gasped|blushed|sighed|winked|"
    r"shook my head|took (?:a |one )?step|stepped|leaned|raised (?:an? |my )?eyebrow)"
    r"(?: (?:back(?:wards?)?|forwards?|away|aside|slightly|softly|quietly|in surprise|a little|in mock outrage)){0,3}"
    r"(?=,|[.!]?$)", re.I)
PHYSICAL_TAIL = re.compile(
    r"^,\s*(?:(?:still |softly |quietly |barely )?(?:laughing|grinning|chuckling|smiling|"
    r"shaking|stifling|wiping|trying to (?:hide|stifle|suppress))|"
    r"(?:as )?(?:my )?(?:eyes?|grin|smile|brows?|eyebrows?|lips|face|shoulders|chest|hands?|cheeks|voice|gaze)"
    r" (?:[a-z'-]+ ){0,2}(?:[a-z]+ing|[a-z]+s)|"
    r"(?:and |then |as )?I (?:raise|lift|shake|meet|cover|catch|steady|wipe|roll|rub|brush|put))\b", re.I)
RECOLLECTION = re.compile(r"\b(?:yesterday|last (?:night|week|month|year)|years? ago|back then|used to|once before)\b", re.I)


# A spoken thought can run directly into a visible reaction without a new
# subject. Require a concrete gesture, not a thought like "can't help but wonder".
SPONTANEOUS = re.compile(
    r"^(?P<speech>I (?:feel|sense) (?:a |an )?(?:[a-z]+ ){0,2}(?:laugh|chuckle|giggle|smile|grin|blush) coming),\s*"
    r"(?:and )?(?:I )?can't help but (?P<action>(?:let out (?:a |an )?(?:[a-z]+ ){0,2}(?:laugh|chuckle|giggle|sigh)|"
    r"chuckle|laugh|giggle|smile|grin|blush|shake my head)\b[^?!\"]*[.!]?)$", re.I)


def descriptive_reaction(s):
    opening = REACTION_OPEN.match(s)
    if not opening or RECOLLECTION.search(s):
        return False
    return bool(PHYSICAL_TAIL.match(s[opening.end():]) or re.match(
        r"^I (?:stumble|stagger|recoil|flinch) (?:back(?:wards?)?|forwards?|away|aside)(?:[.!]|$)", s, re.I))


def is_first_person_gesture(sentence):
    """v4.2.6: un-asterisked first-person action like "I shoot him a look, as if to stop with the grinning, Kade." """
    s = sentence.strip()
    if "?" in s or '"' in s:
        return False
    if re.match(r"^I feel my (?:face|ears|cheeks|neck|chest|heart|pulse|shoulders|grin|smile) "
                r"(?:heat up|grow (?:hot|warm)|flush|burn|warm|redden|tighten|relax|pound|race|quicken|widen|fade)"
                r"(?:,| as | and |[.!]?$)", s, re.I) and not RECOLLECTION.search(s):
        return True
    return bool(descriptive_reaction(s) or FP_GESTURE.match(s) or re.match(
        r"^I (?:(?:crack|flash|give|offer|manage) (?:a |an )?(?:[a-z-]+ ){0,2}(?:smile|grin|wink|chuckle)"
        r"|meet (?:your|his|her|their) (?:eyes|gaze)|(?:gently|slowly|playfully) (?:step back|smile|grin|chuckle|laugh))\b", s, re.I))


def strip_stray_quotes(s):
    """v4.2.6: drop an unpaired straight quote left inside a spoken line."""
    if s.count('"') % 2 == 1:
        s = s.replace('"', "")
    s = s.replace("\u201c", "").replace("\u201d", "") if (s.count("\u201c") + s.count("\u201d")) % 2 == 1 else s
    return re.sub(r"\s{2,}", " ", s).strip()


# Only self-contained gestures are safe as one-word actions. Never guess from
# an arbitrary word ending in "s", which could be emphasized dialogue.
SOLO = set("nod smile grin laugh chuckle wink blink frown shrug bow wave blush sigh beam kneel smirk wince shiver giggle snort gasp pout flinch recoil clap pause".split())
SOLO.update(third(v) for v in list(SOLO))
ONGOING = {"grinning": "grins", "smiling": "smiles", "chuckling": "chuckles", "laughing": "laughs",
           "winking": "winks", "blushing": "blushes", "nodding": "nods", "shrugging": "shrugs"}
PAIRED_VERBS = {**VERBS, "pretend": "pretends", "try": "tries", "feign": "feigns", "hold": "holds", "ruffle": "ruffles", "meet": "meets"}
ATTRIBUTION = re.compile(
    r"""(?P<speech>.+?)[,!?\.]["”]?\s+(?P<actor>[\w'-]+)\s+"""
    r"""(?:says|replies|asks|whispers|murmurs|adds|mutters|answers)"""
    r"""(?P<tail>(?:\s+(?:with|in)\s+|,\s*(?:his |her |their |[a-z]+ing )).*)?[.!?]*$""", re.I)


def split_attribution(raw, speaker, who, player=""):
    """Peel off a trailing speaker tag without eating ordinary reported speech."""
    match = ATTRIBUTION.fullmatch(raw)
    if not match or match["actor"].casefold() not in (speaker.casefold(), who):
        return None
    speech = match["speech"].strip(' "“”')
    if not speech or '"' in speech:
        return None
    punctuation = raw[match.end("speech")]
    if speech[-1] not in ".!?":
        speech += "." if punctuation == "," else punctuation
    tail = (match["tail"] or "").rstrip(".!?")
    if player and NAME.fullmatch(player):
        tail = re.sub(r"\bwhere you (?=poked|tapped|nudged|tickled)", "where " + player + " ", tail, flags=re.I)
    if tail and (SPEECH_PRONOUNS.search(tail) or '"' in tail):
        return None
    action = speaker + " speaks" + tail + "." if tail else ""
    return speech, action


def parts(text, speaker, player, sheet, names, settings, split_sentences, log, scripted=False):
    """Yield str or Action in source order. A multi-actor beat uses one action allowance."""
    valid = {n.lower(): n for n in [speaker, player, *names]
             if isinstance(n, str) and NAME.fullmatch(n) and not PRONOUN.fullmatch(n)}
    allowed = settings["max_per_reply"] if settings["enabled"] else 0
    who, possessive = pronouns(sheet)
    identified = bool(sheet.get("pronouns") or sheet.get("gender") or sheet.get("sex")
                      or str(sheet.get("race", "")).lower() == "galka")
    refl = _reflexive(who)
    obj = _object_pronoun(who)
    keys = sorted(valid, key=len, reverse=True)
    actor = "|".join(map(re.escape, keys + ["you're", "i'm", "your", "my", "i", "you", "she", "he", "they", "his", "her", "their"]))
    actor_pat = re.compile(r"^(" + actor + r")(?:('s))?\s+(.+)$", re.I)
    two = re.compile(r",\s*(?:and|then|but)\s+(?!(?:my|his|her|their|your)\s)(?=(?:" + actor + r")\s+)", re.I)

    def rewrite_body(body):
        body = re.sub(r"\bmyself\b", refl, body, flags=re.I)
        body = re.sub(r"\bmy\b", possessive, body, flags=re.I)
        # Contractions must be resolved before the generic "I + verb" rule.
        body = re.sub(r"\bI'(d|ll)\b", lambda m: who + "'" + m[1], body)
        body = re.sub(r"\bI'm\b", who + (" are" if who == "they" else " is"), body)
        def subordinate(match):
            adverb, verb = match.groups()
            if who == "they" and verb == "was":
                verb = "were"
            elif who != "they" and verb not in ("had", "was", "felt", "saw", "got", "took", "shook", "let") and "'" not in verb:
                verb = conjugate_third(verb)
            return who + " " + (adverb or "") + verb
        body = re.sub(r"\bI ((?:(?:just|still|almost|already|finally|[a-z]+ly) )?)([a-z]+(?:'[a-z]+)?)\b", subordinate, body)
        body = re.sub(r"\bme\b", obj, body, flags=re.I)
        if player and player.lower() in valid:
            body = re.sub(r"\byours\b", player + "'s", body, flags=re.I)
            body = re.sub(r"\byour\b", player + "'s", body, flags=re.I)
            body = re.sub(r"\byou\b", player, body, flags=re.I)
        if re.search(r"\b(?:you|your|yours|my|me|I)\b", body, re.I):
            return None
        body = re.sub(r"\b((?:then|and) (?:[a-z]+ly )?)([a-z]+)", lambda m: m[1] + PAIRED_VERBS.get(m[2], m[2]), body)
        body = re.sub(r",\s*(?:his|her|their|[A-Z][A-Za-z'-]*'s) eyes meeting .*$", "", body)
        return body

    def render(raw, marked):
        clause = raw.strip(' ,"')
        word = clause.rstrip(".!").lower()
        if marked and word in ONGOING and speaker.lower() in valid:
            return speaker + " " + ONGOING[word]
        if word in SOLO and speaker.lower() in valid and (marked or word == conjugate_third(word)):
            return speaker + " " + conjugate_third(word)
        match = actor_pat.match(clause)
        if not match:
            first, _, body = clause.partition(" ")
            # Explicitly scripted proper names or NPC names followed by a verb (e.g. *Moogli waves*)
            if marked and first.istitle() and NAME.fullmatch(first) and not PRONOUN.fullmatch(first) and body:
                second = body.split()[0].strip(".,!?").lower()
                if scripted or (first.lower() not in VERBS and second in VERBS):
                    return clause
            # Verb-first marked actions like *smirks and gently tugs...* or *Watches Player for a beat*
            if marked and speaker and speaker.lower() in valid:
                vm = re.match(r"^([A-Za-z]+)(.*)$", clause)
                if vm:
                    vword, vrest = vm.group(1), vm.group(2)
                    vlow = vword.lower()
                    transitive = vlow == "eyes" and re.match(r"\s+(?:the|an?|his|her|their|your|my)\s+", vrest, re.I)
                    if (transitive or vlow not in NON_VERB_STARTERS) and not PRONOUN.fullmatch(vword) and vrest.strip():
                        # Accept known verbs, 3rd-person -s verbs, or any lowercase-leading verb phrase
                        if vlow in VERBS or vlow.endswith(("s", "es", "ies", "ed")) or not vword[0].isupper():
                            fixed = rewrite_body(conjugate_third(vword) + vrest)
                            if fixed:
                                return valid[speaker.lower()] + " " + fixed
            if marked or re.match(r"^(?:(?:eyes|hands|lips|fingers) (?:meet|brush|reach|tremble)|(?:nods|smiles|laughs|leans|glances|shrugs|winks|blushes)\b)", clause, re.I):
                return ""
            return None
        subject, genitive, body = match.groups()
        key = subject.lower()
        if (not marked and genitive and key == speaker.lower()
                and re.match(r"^(?:voice|tone|expression|gaze|posture|grin|smile) "
                             r"(?:is|sounds|turns|grows|softens|betrays|takes on|shifts|carries|becomes)\b", body, re.I)
                and not SPEECH_PRONOUNS.search(body) and "?" not in body):
            return valid[key] + "'s " + body if key in valid else ""
        if marked and identified and key in (who, possessive):
            # Do not steal a second actor's action in a multi-actor block.
            if any(n not in (speaker.lower(), player.lower()) and re.search(r"\b" + re.escape(n) + r"\b", raw_block, re.I)
                   for n in valid):
                return ""
            key = "my" if key == possessive else "i"
        if key in ("i'm", "you're"):
            body = "is " + body
        if not marked and key in ("his", "her", "their") and re.search(r"\b(?:is|was|are|were|has|have|will|can|should|must)\b", body, re.I):
            return None
        if key in ("my", "your", "her", "his", "their") or genitive:
            if not marked and not BODY.match(body):
                return None
            genitive = "'s"
        else:
            word = re.match(r"[A-Za-z]+", body)
            verb = word[0].lower() if word else ""
            if not marked:
                if verb in ("have", "has", "do", "does", "go", "goes", "say", "says", "be"):
                    return None
                if key in ("i", "you") and re.match(r"(?:laugh|smile|grin|chuckle|wink)\s+(?:like|when|because|if|whenever)\b", body, re.I):
                    return None
                if verb in ("give", "gives") and re.match(r"gives? (?:you )?(?:my|his|her|their) word\b", body, re.I):
                    return None
                if verb in ("take", "takes") and not re.match(r"take[s]? (?:a |one |another )?(?:(?:big|playful|small|quick|slow) )?(?:step|bite|breath|sip|seat|hand)\b", body, re.I):
                    return None
                if verb in ("look", "looks") and re.match(r"looks? (?:forward|like|good|fine|ready|great|nice)\b", body, re.I):
                    return None
                if verb in ("am", "are", "is"):
                    if not re.match(r"(?:am|are|is) (?:quiet|silent|still) (?:for|a (?:moment|beat|second|while|minute)|as|while)\b", body, re.I):
                        return None
                elif verb not in VERBS:
                    return None
            if verb in VERBS:
                body = VERBS[verb] + body[word.end():]
            elif marked and key in ("i", "you") and word:
                if (verb == "just" or verb.endswith("ly")) and re.match(r"^\s+[a-z]+", body[word.end():], re.I):
                    body = re.sub(r"^((?:just|\w+ly)\s+)([a-z]+)", lambda hit: hit[1] + conjugate_third(hit[2]), body, flags=re.I)
                else:
                    body = conjugate_third(verb) + body[word.end():]
            elif key not in valid:
                return ""
        name = speaker if key in ("i", "i'm", "my") else player if key in ("you", "you're", "your") else valid.get(key)
        if not name or name.lower() not in valid:
            return ""
        name = valid[name.lower()]
        fixed = rewrite_body(body)
        if fixed is None and marked and key in ("i", speaker.lower()) and not genitive:
            # Keep an independently recognizable gesture before a trailing aside.
            head = body.partition(",")[0].strip()
            if head != body and (head.split()[0].lower() in SOLO or is_first_person_gesture(clause.partition(",")[0])):
                fixed = rewrite_body(head)
                if fixed:
                    log("(trimmed unresolved narration after gesture) " + raw)
        body = fixed
        if body is None:
            return ""
        return name + (genitive or "") + " " + body

    def fragment(raw):
        # A complete named gesture can also contain a body part ("folds his arms").
        match = actor_pat.match(raw.strip())
        if match and match[1].lower() in valid:
            if match[3].split()[0].lower().rstrip(".,!?") in VERBS or (match[2] and match[1].lower() == speaker.lower()):
                return False
        return _is_narration_fragment(raw, bool(out and isinstance(out[-1], Action)))

    out = []

    def emit(line, source):
        """Apply the same limit and diagnostics to every narration path."""
        if not settings["enabled"]:
            reason = "disabled"
        elif not line:
            reason = "ambiguous actor" if PRONOUN.fullmatch(source.split(" ", 1)[0]) else "unrecognized gesture"
        elif not allowed:
            reason = "action cap"
        elif len(line.rstrip(".!?")) >= 230 or len(line) > 230:
            reason = "over 230 characters"
        else:
            if line[-1] not in ".!?":
                line += "."
            if out and isinstance(out[-1], Action) and out[-1].casefold() == line.casefold():
                reason = "duplicate"
            else:
                mine = player and line.lower().startswith((player.lower() + " ", player.lower() + "'s "))
                if mine and settings.get("responder_only"):
                    log("(emote: suppressed model action for player)")
                    return False
                out.append(Action(line, "act_you" if mine else "act_other"))
                log("(rewrote action) " + source + " -> " + line)
                return True
        log("(dropped action: %s) %s" % (reason, source))
        return False

    pattern = re.split(r"(\*[^*]*(?:\*|$))", text)
    for ix, block in enumerate(pattern):
        marked = ix % 2 == 1 or scripted
        raw_block = block.strip(" *")
        if not raw_block:
            continue
        if not marked and ix > 0:
            # A tag may follow a marked action, even one lost to the action cap.
            raw_block = re.sub(r"^[.!?]+(?:\s+|$)", "", raw_block)
            if not raw_block:
                continue
            raw_block = re.sub(r"^[,;]\s*(?:(?:and|then)\s+)?(?=I\b)", "", raw_block, flags=re.I)
            raw_block = re.sub(r"^(?:and|then)\s+(?=I[' ](?:ve|m|d|ll|have|think|guess|admit)\b)", "", raw_block)
            lead = LEAD.match(" " + raw_block.lstrip(",; "))
            if lead:
                raw_block = lead.string[lead.end():].strip(' "')
                if not raw_block:
                    continue
        if not marked and raw_block.startswith('"') and is_first_person_gesture(raw_block[1:].split(",")[0]):
            raw_block = raw_block.strip('"')
        if (not marked and not scripted and settings["enabled"] and out and isinstance(out[-1], Action)
                and raw_block[:1] in ('"', "\u201c")):
            speech = raw_block[1:].strip()
            speech = re.sub(r'["\u201d]\s*$', "", speech).strip()
            if speech:
                log("(split quoted speech after action) " + speech)
                out.append(speech)
                continue
        quoted = split_quoted_speech(raw_block, speaker) if settings["enabled"] else None
        if quoted and not scripted:
            pre, speech = quoted
            before = len(out)
            for raw in split_sentences(pre):
                emit(render(raw, True), raw)
            if len(out) > before:
                allowed -= 1
            log("(split quoted speech) " + speech)
            out.append(speech)
            continue
        # Catch trailing un-asterisked third-person narration fragments (e.g. "*Watches Player*, a small smile on his face.")
        if (not marked and not ATTRIBUTION.search(raw_block) and len(split_sentences(raw_block)) == 1
                and fragment(raw_block)):
            frag = raw_block.lstrip(",;:- ").strip()
            if out and isinstance(out[-1], Action) and settings["enabled"]:
                prev = out[-1]
                merged = prev.rstrip(".!?") + ", " + frag
                if merged[-1] not in ".!?":
                    merged += "."
                if len(merged) <= 230:
                    log("(merged narration fragment) " + raw_block + " -> " + merged)
                    out[-1] = Action(merged, prev.kind)
                    continue
            log("(dropped narration fragment) " + raw_block)
            continue
        for raw in split_sentences(raw_block):
            if not marked and speaker:
                reaction = SPONTANEOUS.fullmatch(raw)
                if reaction:
                    out.append(reaction["speech"] + ".")
                    if emit(render("I " + reaction["action"], True), raw):
                        allowed -= 1
                    continue
                tagged = split_attribution(raw, speaker, who, player)
                if tagged:
                    speech, action = tagged
                    out.append(speech)
                    log("(separated speech attribution) " + speech)
                    if action and emit(action, raw):
                        allowed -= 1
                    continue
            if not marked and fragment(raw):
                log("(dropped narration fragment) " + raw)
                continue
            lead = LEAD.search(raw)
            base = raw[:lead.start()] if lead else raw
            if not marked and is_first_person_gesture(base):
                # Keep the reaction intact before splitting off any quoted words.
                line = render(base.strip().rstrip(".!"), True)
                if line and len(line.rstrip(".!?")) >= 230 and "," in line:
                    head = line.split(",", 1)[0].strip()
                    if 2 <= len(head.split()) and len(head) < 230:
                        log("(kept opening gesture from long narration) " + head)
                        line = head
                if emit(line, base):
                    allowed -= 1
                if lead:
                    speech = raw[lead.end():].strip(' ,"')
                    if speech:
                        out.append(speech)
                continue
            clauses = two.split(base)
            # Keep a speaker's own linked gesture together. Splitting after
            # "My eyes soften, and" used to send "I meet your gaze" to chat.
            if (len(clauses) > 1 and re.match(r"^(?:my|i) ", clauses[0], re.I)
                    and all(is_first_person_gesture(c) for c in clauses[1:])):
                clauses = [base]
            rendered = [render(c, marked or is_first_person_gesture(c)) for c in clauses]
            if not marked and all(line is None for line in rendered):
                out.append(raw)
                continue
            emitted = False
            for clause, line in zip(clauses, rendered):
                if line is None and not marked:
                    out.append(clause.strip())
                    continue
                if emit(line, clause):
                    emitted = True
            if emitted:
                allowed -= 1
            if lead:
                speech = raw[lead.end():].strip(' ,"')
                if speech:
                    out.append(speech)
    for item in out:
        if not isinstance(item, Action):
            cleaned = strip_stray_quotes(item)
            if cleaned != item:
                log("(removed stray quote) " + item + " -> " + cleaned)
            item = cleaned
            if not item:
                continue
        yield item
