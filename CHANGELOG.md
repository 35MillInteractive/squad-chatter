# SquadChatter changelog

## v4.3.6

- Checked with Forever v0.5.10. Finds a running bridge more reliably on Windows, whatever the system language.

## v4.3.5

- **Linkshell chat stays in the linkshell.** What you or others say in a real linkshell no longer reaches your squad: no replies, no "No enabled squad members" message, and nothing is remembered. Your own Squad Chatter linkshell (`/sc ls`) works as before.

## v4.3.4

- Start the Windows app and bridge on add-on load with an opt-out. Reuse an open window and guard against duplicate bridges.

## v4.3.3

- **Your squad's own words at the Mog Tent stations.** With Mog Tent 0.2.15 or newer, the Tale Keeper prepares a few lines for each mate who works a station, from their personality, their background and your story. The tent shows them when you click a station or get something there. They are ready ahead of time, so nothing waits for the model.
- Prices, items and points always come from the tent itself. Station lines are never written into the squad's memory or story.
- With no model, in script mode, or with `/sc camp off`, the tent uses its own lines.
- Mates now know the stations can be used for Camp Points, instead of saying nobody works there.

## v4.3.2

- **Mog Tent stations stay out of your story.** The Mog Tent's new camp points (Hungry Hearth, Camp Desk, Cook and so on) are furniture. Using one no longer makes it a guest who joins the chat. Real NPCs with the same name still do.
- No other change from 4.3.1.

## v4.3.1

- Forever v0.5: the Mods page offers Squad Chatter on v0.5 as well as v0.4. Squad mates there are characters of their own; the roster, party and camp talk read them the same way.
- No other change from 4.3.0.

## v4.3.0

- **Camp life in the Mog Tent:** with the Mog Tent mod 0.2.6 or newer, the Tale Keeper knows which tent you are in, who sits by which station and whether you are sitting, resting or standing. Fireside talk is lively on `/sit`, calmer while you stand and quiet on `/heal`. Your own story still comes first.
- Mates react once to a few camp moments, such as everyone settling in. Trouble, leaving the tent or you speaking drops lines that were still waiting.
- New `camp` trigger for written scenes, with `{mate}`, `{cook}` and other seat names. Works without AI in script mode.
- `/sc camp` shows what the squad knows. `/sc camp on|off` turns camp talk on or off.
- Without the tent nothing changes.

## v4.2.8

- Squadmates pay closer attention to current party health and nearby enemies. Old warnings clear when conditions change.
- Notebook tallies handle more phrasing and common typos.
- Improved conversation continuity, separation of actions from dialogue, and syncing profile changes from Forever.

## v4.2.7 (2026-12-20)
- **Nearby mob awareness:** the add-on scans living monsters around you (read-only Ashita entity scan, default 35 yalms, nearby_mobs_radius 10-50) and sends the list to the bridge when it changes or every 5 seconds. Prompts get a line such as "Nearby mobs (within 35y): 2x Copper Quadav, 1x Ding Bat" or "Nearby mobs: none visible (safe/clear area)", plus "Just defeated: ...". The list is forgotten on a zone change or after 20 seconds without an update. A new rule tells mates to only mention monsters that are nearby, being fought, or just defeated, and that quest titles such as "Lure of the Wildcat" are not creatures. /sc nearby shows the current list.
- **Squad notebook tallies:** ask a mate in chat, e.g. "Rino, track how many Quadav we kill in your notebook", "keep count of bats we kill", "keep track of how many crystals we find". Kill tallies count up automatically from defeat lines; other tallies change when you talk about them ("add 1 to the crystal count", "mark down 2 more", "that's 4 now", "reset the Quadav count", "stop tracking Quadav"). Tallies are saved in story/tallies.json and shown in the prompt with exact counts, with the speaking mate's own notebook highlighted. Commands: /sc track <label> [mate] [kill|manual], /sc tally <label> [+N|-N|=N], /sc untrack <label>, /sc tallies.
- **Defeat lines now reach the bridge:** defeat lines arrive with a trailing 0x7F marker, so the add-on's "X defeats the Y." match never fired and no defeat events were ever sent. The marker is now stripped, so defeat reactions, linkshell defeat notes and kill tallies work.
- **Smarter skillchain suggestions:** backline mates (WHM, BLM, SMN, BRD, SCH, GEO, or healer/caster/mage roles) are left out of skillchain partner suggestions by default; a sheet can opt in with callouts.skillchain: true. The add-on reads your equipped main-hand weapon (read-only) so chains can be suggested between you and a melee mate. New skillchains settings: include_player (true), exclude_mates ([]), exclude_caster_jobs (true). Commands: /sc sc player on|off, /sc sc exclude <mate> on|off, /sc sc casters on|off, /sc sc weapon player <weapon|auto>.

## v4.2.6 (2026-12-19)
- **Live mission tracking:** the add-on reads the Boarding Permit key item and the player's race from Ashita memory (read-only), alongside the existing quest/mission log packets and chat lines. Progress is saved in `story/progress.json`, and prompts now include an `Active mission / objective:` line.
- **Port Altonis gating:** before the player has the Boarding Permit, Port Altonis is left out of the world notes unless the party is there. The Celcius is only mentioned in or around Selbina, Mhaura or Port Altonis. Mates stay grounded in the current zone and active mission.
- **Player pronouns:** `player_pronouns` in config.json (`""` = auto from race, or `he/him`, `she/her`, `they/them`) and `/sc pronouns he|she|they|auto`. Dialogue and auto-summary prompts state the player's pronouns explicitly.
- **Cleaner auto-summaries:** the summarizer records concrete events, zones and mission/quest progress, and does not invent moods or lasting personality traits.
- **Narration polish:** un-asterisked first-person gestures such as "I shoot him a look..." become action lines, and unpaired quotation marks are removed from spoken lines.

## v4.2.5 (2026-12-18)
- **Steadier replies:** default `ollama.temperature` is now 0.65 (was 0.8). A reply that opens with the same three words as that mate's previous line is retried once in fresh words.
- **No comma splits:** a single sentence stays on one chat line up to `sentence_line_chars` (120) characters, even when `max_reply_chars` is 100. Only a sentence longer than that is split, at a comma or space. Separate sentences still break at sentence ends.
- **Paired action timing:** a spoken line and its action from the same reply now follow each other after `beat_pair_gap_seconds` (0.8 s) instead of about 5-7 s.

## v4.2.4 (2026-12-18)
- **Post-cutscene banter:** detects cutscene start/end from the player's event status, remembers NPC dialogue and mission/quest/key item/rank/title updates, then after a short random delay (`delay_min_seconds` 6 to `delay_max_seconds` 9) one summoned squad mate may react using that context. A new cutscene cancels a pending reaction, so chained scenes get one reaction after the last. Config: `cutscene_banter` (`enabled`, `chance` 0.35, `mission_chance` 0.85, `cooldown_seconds` 100).
- **Quiet during cutscenes:** squad, guest, narration and linkshell lines are not printed while a cutscene is running; NPC dialogue and progress lines are still captured.
- **Quote-split fix:** an action that runs into quoted speech is split before the quote, so the action prints as narration and the quote prints as spoken dialogue without stray quotation marks.

## v4.2.3 (2026-12-18)
- **Stop example-line parroting at the root:** prompts for party, guest and linkshell replies no longer include literal `voice_examples` or `STYLE_EXAMPLES` dialogue (the `voice_examples` field stays in character files for compatibility). The anti-parrot check now also catches partial copies: prefixes, substrings and high word overlap, so "Hmph. That one hits harder than it looks." is caught even when the example ends with "Good.".
- **Direct answers to casual chat:** the prompt now tells mates to answer what the player actually said (greetings and casual questions) instead of drifting into dramatic talk about journeys or the road ahead.
- **No silent action-only replies to player speech:** when a reply to direct player chat (party or group chain) or to a guest's player conversation comes back as only `*actions*`, the model is asked once more for a short spoken reply. Emote reactions can still be action-only.

## v4.2.2 (2026-12-18)
- **Narration fixes:** accept any verb in `*I ...*` rewrites, auto-prepend speaker name on verb-first `*actions*`, bump default `max_per_reply` to 2, catch/merge un-asterisked third-person narration fragments, and retry with plain speech instead of falling back to "Hm?".
- **Main-window narration:** switch default `narration.other_mode` from `121` to `7` (emote colour in main window) and add `/sc narration window party|log`.
- **Stop example parroting:** mark `voice_examples` and `STYLE_EXAMPLES` as tone references only and reject/retry verbatim copies or recent repeats.
- **Emotes & NPC/bot guests:** lower default emote cooldown to 3s, let emotes and `/say` engage & auto-add valid targeted NPCs/bots as guests, make `/sc guest add` use current `<t>` target when no name is given, list guest commands in `/sc help`, and add an **Add target as guest** button in the desktop app.
- **Accurate skillchain weapons:** read equipped main weapons from Forever `.xisquad` + `item_weapon.sql`, auto-lock weapon type from observed combat weapon skills, stop blind job-guessed WS callouts, and add `/sc sc weapon <name> <weapon|auto>`.

## Squad Chatter 4.2.1

- **Narration toggle (`/sc narration on|off`)**: Turning `narration.enabled` off now restores the clean plain-speech prompt (no asterisks or action narration), and `/sc narration on|off` persists the setting to `config.json` immediately without a restart.
- **Better backstories & character sheets**: Forever-synced mate sheets are now split into short, clearly labelled sections (`PERSONALITY`, `QUIRK`, `GOAL`, `FEAR`, `BACKSTORY`, `HOOKS`, `RELATIONSHIPS`), `{player}` placeholders are filled in everywhere, Ollama `num_ctx` defaults to `8192` so long backstories do not overflow the context window, and the Tale Keeper now samples a mate's own hooks, backstory, and relationships for idle/zone topics.
- **No more self-answering**: Group chains never let the same mate speak twice in a row (even if a middle mate fails to reply), skip the extra back-and-forth when the last mate asked the player a question, and trim self-Q&A or stray second-speaker lines inside a single reply.
- **Cleanups**: Stripped FFXI colour/control codes from incoming squad speaker names and lines, cleaned LLM boilerplate out of auto-recaps (`recap_auto.md`), and updated the starter `kade.json` example to `WAR/MNK` (warrior training toward paladin).

## Squad Chatter 4.2.0

- On Windows, open **Updates → Check for updates** to see the next stable release and its notes. Close Forever, the game and servers before using **Install and restart**. Squad Chatter saves the bridge state, checks the download, then reopens. A launcher installation stays managed by Forever. Manual installs keep their files in place.
- Coming from 4.1? Use **Mods → Check for mod updates** in Forever this time, or install the release ZIP if you installed by hand. The new Updates tab is available from 4.2 onward.
- Actions appear on separate lines, each starting with the actor’s name. Use `/sc colors` to preview the chat colours and adjust `narration.you_mode` and `narration.other_mode` as needed.
- Altonis supplies its own guests and story pack. Vanilla Forever stays independent.
- Linux players can start the bridge with `sh squadchatter/start_bridge.sh` from the unpacked release. The desktop app requires Windows.

## v4.1.0 (a Forever Mods-page mod, and the Squad Chatter app)

- **Squad Chatter app** (`SquadChatter.exe`): runs the bridge for you, with no console window. It checks Python, Ollama, the `llama3.2:3b` model (with a Download button), whether the add-on is turned on, who speaks for your squad in party chat, and your content packs. What your squad, guests and linkshell say shows as a chat feed; the raw log is one tab over. Mixed / AI / Written is one click. The desktop shortcut opens it. `start_bridge.bat` still works.
- **Forever's Mods page** (launcher 0.4.27+): add `35MillInteractive/squad-chatter` and the launcher installs and updates Squad Chatter. Its Open button opens the app. Turning it off or removing it keeps your `config.json`, squad sheets, story and linkshell.
- Packs other mods install in `Ashita/squadchatter-packs/` are loaded too. When two packs share an id, the higher `version` wins; a pack that needs a newer Squad Chatter (`min_squadchatter`) is skipped and named in `/sc status`.
- The app has a moogle look (an original mascot whose pom-pom bounces while the bridge listens) and its own theme song, "Mog Tent by the Campfire" by 35Mill_ (`music/`), looped with Play/Pause and a volume slider. Your choices are kept in `app_settings.json`.
- "Hide checklist" folds the left panel away so the conversation fills the window; while it is folded the button says how many checks need you.
- The bridge stops cleanly when the app asks (`bridge/stop.request`), saving its memory and story as with Ctrl+C.

## v4.0.0 (extras pack for Forever 0.4.22)

Squad Chatter no longer tries to be Forever's party chat. Forever 0.4.22 ships that (`squad-chat/squad_chat.py`, default model `gemma4:12b`, `MAX_SLOTS` 18 as roster space, `MAX_ACTIVE` 5). This pack adds what that sidecar does not do.

Kept:

- Linkshell chatter (Moogle Brigade): rarer than party, never in battle.
- Guest NPCs.
- Scripted scenes. While Forever owns party chat, a mate's party line inside a scene is not printed. Narration and NPC lines still are.
- `/sc story` and `/sc story add` for this pack's notes. Forever's own notes are `/p !note` and `squad-chat/story/notes.md`. This pack does not write those files.
- `/sc talk` and the other sheet commands, stored on the overlay. Forever's chat keeps the talkativeness on the launcher sheet.
- `/sc say` only when Forever's squad chat is off. When it is on, the command tells you to talk in party chat instead.
- Altonis content pack, still auto-detected, still no Altonis weapon skills. Relic and mythic callouts stay opt-in via each sheet's `ws` list, and only when this pack is allowed to speak in party.
- The small model `llama3.2:3b`.

Deferred to Forever (not spoken by this pack while `rates.json` `squad_chat` is on, or while `squad_chat.py` is running):

- Party replies, group chains, idle chatter, and chime-ins. Forever already answers party chat, including "hey all".
- Emote reactions. Forever handles `EMOTE`.
- Skillchain and weapon-skill party callouts. Forever's sidecar reacts to weapon skills (`ACT ws`). The patch notes also describe burst callouts. Stacking ours on top would be a second line.
- Tale-keeper topic choice for party ambient. Forever's `talekeeper.py` already uses your story, then the current mission, then the zone, then interests, and refuses a mission you have not reached. Mission names come from the server `STORY` line, not from us.
- Talkativeness that Forever reads. That number lives on Forever's mate sheet. We do not edit it.

`squad_chat_written` (canned lines, no model) is still Forever's party chat. This pack steps aside for that too.

If the switch is off and the sidecar is not running, party lines from this pack come back.

- Two ways to play, from in-game testing. Recommended: turn off Forever's **Squad mates talk** (RULES > AI CHAT) and let Squad Chatter run party replies, chime-ins, emotes, skillchain callouts, and the extras. Or leave Forever's chat on and use this pack for the extras only.
- Installer: the Python check uses `py -3 --version` (no script, no embedded quotes). Windows PowerShell 5.1 was stripping the quotes in `py -3 -c "..."`, Python raised SyntaxError, and the Ollama check and the closing steps never ran. The Ashita startup script gets a comment line, `# SquadChatter (local squad dialogue bridge)`, above `/addon load squadchatter`.

## v3.4.0 (public release)

Public packaging of Squad Chatter v3.4. The Ashita addon still reports version `0.3.4`.
- One-click Windows installer (`Install-SquadChatter.bat`) and uninstaller.
- Shipped defaults are neutral: no character name in `config.json`, no personal story, no session logs.
- Command, config, scene, and integration docs. Screenshots under `docs/images/`.
- GitHub Actions run the Python tests. A `v*` tag builds `SquadChatter-vX.Y.Z.zip`.

## v0.3.4 (v3.4)
Fixes from the v3.3 playtest plus the new **Tale Keeper** director.
- **Presence awareness.** Every prompt (system and user) now says who is PRESENT right now (the only people who can hear you) and who is NOT WITH THE PARTY RIGHT NOW. The old "PARTY:" line is gone. Absent mates may be remembered or wished for ("I wish Raimbaud were here") but never spoken to or treated as here. Memory lines from an absent mate are tagged "(away now)". Post-filter: any sentence that talks *to* an absent mate ("Raimbaud, cover me!", "and Raimbaud, you're...", "Raimbaud is right here") is dropped and the reply is regenerated once with a reminder; if it happens again that sentence is dropped.
- **No more trailing off.** Root cause: `num_predict` 70 cut the model mid-sentence (Ollama `done_reason: length`) and `clean_reply` hard-cut at 100 characters, which left "...you're..." style endings. Now `num_predict` is 120, the prompt asks for one or two complete sentences, the bridge reads `done_reason`, trims to the last complete sentence (. ! ? ~) or salvages a finished clause, and splits a long reply into at most 2 chat lines at a sentence/clause boundary instead of truncating. A reply that was cut off and unusable is retried once with a larger budget. A reply never ends with "..." mid-thought (a bare "Hmm..." beat is still fine). If you kept your own `config.json`, set `ollama.num_predict` to 120.
- **Group addressing.** y'all, yall, ya'll, you all, all of you, you guys, guys, everyone, everybody, team, party, squad, folks, gang, friends, both of you, you two, you three (and "the rest of you") now always address the whole group, overriding the 45 s follow-up partner rule and the single-mate rule. A party-wide greeting ("good morning") does the same unless you are mid-conversation with one mate. The Tale Keeper plans a **chain**: which present mates answer (talkativeness, mood, interest in the topic; mates you named go first; silent mates stay out), in what order, and whether the first answers back once. Each later mate sees the earlier replies and may react to them. Lines are staggered 1.5-4 s. Size is capped at the number of present mates plus at most one extra exchange; in battle the chain is shorter (at most 2, no extra). Logged as `talekeeper: group chain -> [Kade, Rinonana]`.
  Config `group_chain`: `enabled` true, `max_extra_exchanges` 1, `extra_chance` 35, `gap_min_seconds` 1.5, `gap_max_seconds` 4.0.
- **Tale Keeper director** (`talekeeper.py`, config `talekeeper`). One place decides what ambient chatter is about. Priority: (1) YOUR OWN WRITTEN STORY (`story\player_story.md`, `story\notes.md` / `/sc note`, current scene beats from scripted scenes): always in every prompt as canon, never contradicted, overrides anything game-derived; (2) your current mission/quest and what you just finished; (3) the zone you are in (with weather and time of day); (4) personal interests/memories. With no story written, ambient topics split zone 50% / story 30% / interests 20%; with a story, `player_story_share` (35%, 60% during a scene) comes from it. Chosen source is logged as `talekeeper: topic <- player_story|mission|zone|interest`.
  New commands: `/sc story` (shows the current focus) and `/sc story add <text>` (adds a dated line to `story\player_story.md`; you can hand-edit that file).
- **Zone flavor**: `data\zone_flavor.json` has flavor for every zone the bridge knows by id plus regional keyword fallbacks and a generic default (base game, Rise of the Zilart, Chains of Promathia, Treasures of Aht Urhgan only). Add or override zones in `story\zone_flavor_custom.json` (same format).
- **Mission/quest awareness without the database**: the addon forwards the client's own quest/mission log packets (0x056) and weather/time packet (0x057); the bridge decodes them with `data\story_names.json` (75-era names). Only completed items and the CURRENT mission/quest are ever used, never what comes next. Saved to `story\progress.json`. If the packets do not decode on your server (unverified), use `/sc story add` and `/sc note` instead. Chains of Promathia current-mission mapping is best effort.
- Fix: emote text arrived as "Cassidy waves to Kade.\x7f1" (a trailing colour code); the junk is now stripped before parsing.
- Addon `0.3.4`: new `ptype` field in the outbox, packet handlers for 0x056/0x057 (deduped), `/sc story` help line. After updating run `/addon reload squadchatter`.

## v0.3.3 (v3.3)
- **Emote reactions**: the addon now catches your emote lines (chat modes 7 and 15) and sends them to the bridge with your current target. `/wave` at a summoned squad mate, an untargeted emote when only one mate is summoned, or a party-wide emote, gets a reaction from that mate: a short in-character reply (the prompt includes e.g. `[Cassidy waves at you]`) and, often, a fake emote line like `Kade waves back.` in emote colour. A direct emote always gets a reaction (8 s cooldown per mate). In battle only a short canned line is used. Unsummoned mates never react (v3.2 presence rules).
  Emote table: wave, bow, cheer, clap, laugh, cry, kneel, salute, poke, slap, hurray, no, yes, thank, point, think, doze, angry, sulk, blush, smile, stagger, jump, praise, welcome, farewell, dance, panic, upset, amazed, surprised, fume, shocked, comfort, sigh, grin, joy, stare, doubt, huh, psych, plus custom `/em` text. A sheet can override canned lines with `"emote_replies": {"wave": ["..."]}`.
  Config `emotes`: `enabled` (true), `reply_style` text|emote|both (both), `cooldown_seconds` (8), `emote_line_chance` (60). Commands: `/sc emotes on|off|test`.
- **Implicit addressing**: with exactly one summoned squad mate, a party (or say) line without a name is treated as said to that mate and always gets a reply. If you talked to a mate within the last 45 s, a follow-up without a name goes to that mate. With 2+ mates, a greeting, a question, or "everyone/guys/team/party" gets 1-2 replies picked by talkativeness and interest; plain statements keep the normal chime-in chance. Lines starting with `!` or `/` (like `!squad ...`) are ignored. A line naming a guest NPC still goes to that guest.
  Config `implicit_address`: `enabled` (true), `followup_seconds` (45), `group_second_reply_chance` (40).

## v0.3.2 (v3.2)
- **Fix: unsummoned squad mates talking.** `require_in_party` now defaults to **true**. A squad mate only speaks (replies, ambient, idle, events, chimes, greetings, skillchain callouts, scene lines) while it is actually in the party list the addon reports. The roster synced from Forever never counts as presence.
- Party names are matched loosely: chat colour bytes, bracket tags, case and a short suffix are ignored; sheet aliases also match.
- If the addon has not reported a party list yet, no squad mate speaks.
- Unfilled placeholder sheets (`Slot2Name`, `Slot2Name (off)`) never speak.
- A final check when a line is printed drops any party line from a squad mate that is not summoned, disabled or still a template. Linkshell lines are unchanged (still never in battle).
- Party changes are logged as `party: [...] | summoned squad: ...`.
- Forever sync fixes (dict-style `.xisquad` tables, 9-column squad_mate rows, vars stored as pairs, personality-only files) and `keep_voice_examples` are included.
- Upgraders: if your `config.json` still has `"require_in_party": false`, set it to `true`.

## v0.3.1 (v3.1)
- **Content packs**: new `packs\` folder. A pack adds guest sheets, scenes, world notes and extra weapon skills, and only loads when its mod is detected.
- **Altonis pack** (`packs\altonis\`): `pack.json` (detection rules), empty `ws_extra.json` (no Altonis weapon skills yet), `lore.md` stub, the Moogli and Nomadi guest sheets and the Port Altonis scene (moved out of `squad\guests\` and `story\scripts\`).
- Detection is read-only. It looks for Altonis Guardian markers in your XI Forever folder, with a fallback that notices "Port Altonis" or the NPCs Moogli/Nomadi in game. Override in `config.json`: `"packs": {"altonis": "auto" | "on" | "off"}`.
- The Kingdom of Altonis section of `story\world.md` is now wrapped in `<!-- pack:altonis:start/end -->` markers and is only given to the squad when the pack is active.
- `/sc status` and the bridge startup line show which packs are on and why.
- Upgraders: old copies of `moogli.json` / `nomadi.json` in `squad\guests\` and `port_altonis.txt` in `story\scripts\` are ignored while the pack is off. If you wrote your own `world.md` without the markers, add them around the Altonis section (or set the pack to `on`).
- **Forever sync** (`forever_sync.py`, on by default): reads XI Forever's own Squad data read-only (never the database) and refreshes squad sheets from it:
  personality from `squad-chat\mates\*.json` (`mates\mine\` copies win), greetings from `squad-data\squad_greetings_user.json`, jobs/levels/roles from the newest launcher backup `backups\squads\auto\<Character>\*.xisquad`, and live party-list levels from the addon when visible.
  Talkativeness (0.2-3.0 scale) becomes 0-100 (x50). Greeting tokens `{master}` `{zone}` `{job}` are filled; raw tokens are never shown.
  Squad Chatter's own extras (interests, style, callouts, talk nudges) are kept in `squad\overlay\`, so re-syncs never wipe them.
  If Forever's own AI chat is on (`rates.json` "squad_chat"), Squad Chatter holds back ambient lines, ignores that chat's say lines, and does not repeat a reply it already gave. Config: `forever_sync` (`enabled`, `character`, `native_ai_chat` auto|on|off, `respect_native_ai_chat`).

## v0.3.0 (v3)
- **Skillchain callouts** (no AI, text only): the addon forwards weapon-skill action packets; `sc_engine.py` works out the chain, window and magic-burst elements from LandSandBoat's own tables
  (`data\skillchain_data.json`) and squad members call it in their own voice (templates per style: `data\callout_templates.json`).
  Events: TP ready, WS used, skillchain landed, burst window. `/sc sc off|minimal|normal|full` (default normal), `/sc sc mute|unmute <name>`, `/sc sc test`, `/sc sc pool <name>`, `/sc sc info <ws>`, `/sc sc list relic|mythic|empyrean|aeonic`.
  Throttled per member and globally; per-sheet `"callouts"` block (opt-out, tone, weapon, `ws` list); unknown weapon skills degrade gracefully. Light memory weight (heavier if you took part).
- **Weapon-skill table**: 226 entries, each with category (normal / relic / mythic / ergon / empyrean / aeonic / joke / later_other), era (75 or later), weapon, jobs, skillchain properties, aftermath note and a confidence flag.
  All 14 Relic WS (16 relic weapons; Aegis and Gjallarhorn have none) and all 22 Mythic/Ergon WS are in, checked against BG-Wiki. Later-era ones are kept so a modded game can still chain them.
- **Linkshell**: recruit LS mates from 6 archetypes (`linkshell\archetypes\*.json`: veteran, joker, min-maxer, storyteller, newbie, leader), each with its own sheet in `linkshell\members\`,
  personality tracking and memories like squad members. `/sc ls recruit|set|talk|kick|list|on|off|mute <min>|quiet|normal|chatty|<text>`.
  LS chatter is rarer than party chatter, **never happens during combat** (plus a short cooldown after), and prints in chat mode 14 as `<Name> text` (configurable). Ships empty (LS name "Moogle Brigade") plus one disabled example.
  Real `/l` interception is optional and off by default (`linkshell.hook_real_ls`).
- `install.bat` update path now also copies `sc_engine.py`, `ls_engine.py`, `data\` and any missing linkshell files (never overwrites your edits).
- Fix: TP-ready tips suggest the member's highest-level weapon skill.
- Backward compatible: v1/v2 configs and sheets work unchanged; every new field is optional.

## v0.2.0 (v2)
- **Talk style**: new `style` setting: `fantasy` (default, same as v1), `mmo` (casual fellow-player banter: pulls, TP, gear, drops, NM camps, leveling spots; lol/gj/brb sparingly), `mixed`.
  Global default in `config.json`, optional `"style"` per squad/guest sheet. `/sc style <style>`, `/sc style <name> <style|default>`. Scene action `@set_style mmo` or `@set_style Kade mmo`.
  Scripted scene lines are written text and are not changed by style.
- **Guest NPCs**: an NPC you talk to (or address by name in /say) joins the chatter and speaks as an NPC "says" line until you leave its range
  (`guests.range_yalms`, default 15) or it times out. Sheets in `squad\guests\`: `moogli.json`, `nomadi.json`, `townsfolk.json` (example), `_generic.json` (fallback for unknown NPCs, can be disabled).
  Guests are low-weight memory unless their sheet says `"story": true`. `/sc guests`, `/sc guest add|drop <name>`.
- **Native Squad line filter**: `native_squad_ignore` in `config.json`, a list of regex patterns of native Squad lines to ignore as input. Empty by default. Use `/sc debug` to collect examples.
- **Thinking models**: new `ollama.think` (default false) is sent to Ollama `/api/chat`; `<think>...</think>` blocks are stripped from replies as a fallback (fixes empty replies from qwen3).
- Default model in a fresh `config.json` is now `llama3.2:3b`. Your existing config keeps its own model.
- Unknown speakers' chat lines are now logged at low weight (flavor only) instead of being ignored.
- `install.bat` on an existing install now also copies the new `squad\guests\` sheets (never overwrites ones you have).

## v0.1.0 (v1)
- First release: Ashita addon + Python bridge, AI / script / mixed modes, talkativeness, interests, memory weighting.
