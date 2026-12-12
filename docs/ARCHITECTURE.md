# Architecture

Squad Chatter 4.0 is an extras pack. XI Forever Offline 0.4.22 already has squad chat: `squad-chat/squad_chat.py` plus `talekeeper.py` (that file credits Eric Tapia / 35 Mill Interactive). The sidecar's default model is `gemma4:12b`. `MAX_SLOTS` is 18 and is roster space, not how many speak at once. `MAX_ACTIVE` is 5. The launcher switches are `rates.json` `squad_chat` (default true) and `squad_chat_written` (default false). Mates speak in **party** chat. The server writes `SAY` lines from the sidecar into that channel.

This pack does not edit Forever's files, does not patch the server, and does not replace that tale keeper while it is running.

## What Forever already does (this pack steps aside)

Verified against the 0.4.22 kit snapshot (`squad_chat.py`, `talekeeper.py`, `launcher_core.py`, `launcher_settings.py`):

| Forever already | Where |
|---|---|
| Party answers, including a line that names a mate, a question, and "hey all" chains | `handle_chat`, `talekeeper.plan_chain` |
| Only summoned mates speak; a reply that talks to someone who is away is refused | `active_profiles`, `addresses_absent` |
| Topic order: your notes, then the current mission, then the zone, then interests. Never a mission you have not reached | `talekeeper.pick_topic`, `spoiled`. Missions arrive on the server `STORY` line |
| Emote reactions | `EMOTE` line, `emote_event` |
| Weapon-skill reactions in a fight | `ACT` kind `ws` (a short reaction, not this pack's template engine) |
| Talkativeness on the mate sheet, scale 0.2–3.0 | `talkativeness()` |
| Idle lines, crosstalk, journal, `/p !note` | `squad_chat.py` |
| Written lines with no model | `squad_chat_written` starts the sidecar with `--stub` |

Not in that sidecar, so this pack keeps them: scripted scene files, guest NPCs, the fake linkshell, a client `/sc story` panel (Forever's `STORY` line is missions, not the quest bitfield), and `/sc talk` as an overlay value. There is no `/sc say` on the server. Talking in party chat is how you address Forever's mates. `/sc say` here only speaks when Forever's chat is off.

## How double talk is prevented

`forever_sync.owns_party()` is true when any of these is true:

1. `forever_sync.native_ai_chat` is `on` (a manual override), or
2. `squad_chat.py` is running, or
3. `rates.json` `squad_chat` is true (AI or written lines), or
4. the Forever layout is present and `rates.json` has no opinion. 0.4.22 defaults the switch to on.

It is false when the override is `off`, or when `squad_chat` is false **and** the sidecar is not running.

While it is true, `raw_emit` drops `party` and `emote` lines, `on_emote` does not ask the model, and a party line you type does not get a mate reply from this pack. `say` (guests and NPC scene lines), `narr`, and `ls14` still go out. Incoming party lines from a mate are remembered and are not treated as you speaking. The same check used to look only at say chat, which missed Forever, because Forever speaks in party.

This pack never writes `rates.json`, `squad-chat/mates`, or `squad-chat/story/notes.md`.

The addon is a thin client for the extras. The decisions live in plain Python next to it, on the player's machine. There is no account, no socket between the addon and the bridge, and no database read.

Created by Eric Tapia / 35 Mill Interactive. The squad roster, the client, and the launcher files belong to Forever (Hurami).

## Data flow

```
FFXI client (XI Forever Offline)
        |
        | chat, party, zone, packets
        v
Ashita v4 addon  squadchatter.lua
        |
        | appends one JSON object per line
        v
bridge/outbox.jsonl
        |
        | tail
        v
Python bridge  squadchatter_bridge.py
        |-- talekeeper.py      topic + who answers
        |-- forever_sync.py    read launcher squad files
        |-- packs.py           optional mod content
        |-- sc_engine.py       skillchain callouts (no model)
        |-- ls_engine.py       fake linkshell
        |
        | HTTP POST /api/chat   (only for AI lines)
        v
Ollama at 127.0.0.1:11434
        |
        v
bridge/inbox.txt     kind <TAB> speaker <TAB> text
        |
        | tail, rate-limited
        v
AddChatMessage in the client
```

The addon polls the inbox about four times a second and flushes the outbox about five times a second, from the frame callback, not from the chat callback. Lines it prints are remembered so it does not ingest its own output.

Inbox kinds:

| kind | What the player sees |
|---|---|
| `party` | `(Name) text` in party chat (mode 13) |
| `say` | `Name : text` in say (mode 9). NPC and guest lines. |
| `emote` | The text as-is, emote colour (mode 7). Example: `Kade waves back.` |
| `ls14` | The text as-is, in that chat mode. The number is `linkshell.chat_mode`. Default `<Name> text` in mode 14. |
| `narr` | `~ text ~` in echo (mode 206) |
| `sys` | A status line in the addon header |
| `hi` | Not printed. Tells a running addon to send `hello` again. |
| `track` | Not printed. The guest list changed. The addon re-reads `bridge/track.txt`. |

Outbox `t` values the bridge handles: `hello`, `chat`, `emote`, `party`, `zone`, `npc`, `npcsay`, `guestdist`, `defeat`, `level`, `ko`, `item`, `act`, `tp`, `sc`, `qlog`, `weather`, `combat`, `cmd`, `unload`.

`hello` carries the player name, job, level, zone id and name, and the party list. That is how an empty `player_name` gets filled.

## Packets

All of these are packets the server already sends or the client already sends. The addon does not invent them and does not query a database.

| Packet | Direction | What the addon uses |
|---|---|---|
| `0x01A` | out | Action packet. Category 0, target index at offset `0x08`, and the index is an NPC (`>= 0x400`): you talked to that NPC. Category 2: engage. Category 4: disengage. Categories are the community-documented layout. |
| `0x028` | in | Battle action (`battle2`). Category 3 is a weapon skill finishing. The addon reads the actor id and the weapon-skill id, resolves the name, and forwards the whole packet as hex. `sc_engine.py` decodes the skillchain add-effect from the LandSandBoat / Ashita action layout. A text line `Skillchain: Fragmentation` is only a fallback if no packet just reported one. |
| `0x056` | in | Quest and mission log. The addon forwards a type word and 32 payload bytes starting at offset `0x04`, and only when that slice changed. `talekeeper.StoryLog` decodes it with `data/story_names.json` (75-era names). |
| `0x057` | in | Weather id and Vana'diel time. Re-sent about once per Vana'diel hour. |

Combat, for the linkshell's "never talk in a fight" rule, is any of: the player entity status engaged (best effort; the API name is wrapped because it is unverified), an engage packet we sent, a party member holding TP, or an action packet by or at a party member in the last few seconds.

Chat the addon understands (`text_in`, low byte of the mode):

| Mode | Channel | Direction |
|---|---|---|
| 1, 2 | say | outgoing |
| 9, 10 | say | incoming |
| 4 | tell | outgoing |
| 12 | tell | incoming |
| 5 | party | outgoing |
| 13 | party | incoming |
| 6 | linkshell | outgoing |
| 14 | linkshell | incoming |
| 7 | emote | outgoing, no target |
| 15 | emote | outgoing, with a target |
| 150, 151 | NPC dialogue | incoming. Speaker is taken from `Name : text` when the client prints one. |

Those numbers come from community Ashita and Windower tables. `/sc debug` prints the last 20 lines with the mode the client actually used. System lines (defeat, level up, KO, item, `Skillchain:`) are matched on the text, not on a mode.

## Tale Keeper

`talekeeper.py` does not read the game. The bridge hands it zone, weather, mission state, and the player's notes, and asks two questions: what should ambient chat be about, and who answers a group line.

Topic priority, highest first:

1. **Your own story.** `story/player_story.md`, `story/notes.md` (`/sc note` and `/sc story add`), and the current scene beat. This block is in every prompt as canon. If it disagrees with a mission or a zone, the story wins.
2. **Current mission or quest, and what you just finished.** Decoded from `0x056`. Only names in the completed set or the current id are ever used. The sampler has an allow-list (`allowed_names`) so a line cannot wander into the next mission.
3. **The zone.** `data/zone_flavor.json`, plus `story/zone_flavor_custom.json` if you add one. Weather and time of day are appended when the packet has them.
4. **That mate's interests.**

When you have written story, `player_story_share` (default 35%, at least 60% during a scene) of ambient topics come from it. The remainder is split zone 50 / mission 30 / interest 20, dropping any source that is empty. With nothing written, that 50 / 30 / 20 split is the whole roll. The choice is logged as `talekeeper: topic <- player_story|mission|zone|interest`.

Chains of Promathia current-mission mapping is best effort. If `0x056` does not decode on a given server, `/sc story add` and `/sc note` are the path that still works.

## Presence

`require_in_party` defaults to true. A squad mate speaks (reply, ambient, idle, event, chime, greeting, callout, scene line) only while their name is on the party list the addon last reported. The roster synced from Forever is not presence. If the addon has not reported a party yet, nobody speaks. Placeholder sheets (`Slot2Name`) never speak.

The prompt lists `PRESENT RIGHT NOW` and `NOT WITH THE PARTY RIGHT NOW`. An absent mate may be remembered or missed ("I wish they were here"). A sentence that talks *to* them, or that places them in the room, is dropped and the reply is generated once more. Memory lines from someone who is away are tagged `(away now)`.

Linkshell members are not in the party. They use the linkshell rules instead. They still never speak during a fight.

## Group replies

A group word (y'all, ya'll, you all, you guys, everyone, everybody, team, party, squad, folks, gang, friends, both of you, you two, you three, and the rest of `GROUP_RE` in `talekeeper.py`) addresses every summoned mate. It overrides the 45-second follow-up partner and the single-mate rule. A bare greeting ("good morning") does the same when two or more mates are out, unless you are already mid-conversation with one of them.

`plan_chain` orders speakers by talkativeness and interest. Someone you also named goes first. Silent mates stay out. Later speakers see the earlier lines and may react to them. Lines are staggered 1.5 to 4 seconds. The chain is at most the present mates, plus at most one extra back-and-forth (`group_chain.max_extra_exchanges`, 35% chance). In battle it is at most two speakers and there is no extra exchange. If Forever's AI chat already answered before the first line, the bridge does not repeat it.

## Memory

Every logged line has a weight. You speaking is 1.0. Your events are 0.7. Scene lines and replies to you are 0.8. Reactions are 0.6. Squad-only banter is 0.2 and fades with a 10-minute half-life. A chime-in inherits 0.6 of the line it follows. The numbers are the `memory` block in [CONFIG.md](CONFIG.md).

The prompt keeps high-weight lines. Faded banter is dropped or shown as flavor, not plot. Summaries may use at most three banter lines as tone. A stretch where you barely took part (under `session_min_ratio`, 15%) is summarized as a quiet stretch. Interest and talkativeness move only from player-involved lines at weight 0.6 or more, a small step at a time, and they cannot drift past the original value by more than 0.25 (interest) or 15 (talkativeness).

## Forever sync

On a timer (default 15 seconds) `forever_sync.py` re-reads, read-only:

- `squad-chat/mates/*.json`, with `mates/mine/` overriding
- `squad-data/squad_greetings_user.json`
- the newest `backups/squads/auto/<Character>/*.xisquad` (jobs, levels, roles). Empty `character` or `auto` picks the newest folder
- `rates.json` key `squad_chat` for Forever's own AI chat

Talkativeness on Forever's 0.2–3.0 scale is multiplied by `talk_scale` (50) and clamped to 0–100. Greeting tokens `{master}`, `{zone}`, and `{job}` are filled. Raw `{...}` tokens are never shown.

Sheets the sync writes are marked `source: forever`. Squad Chatter's own fields stay in `squad/overlay/<name>.json` and are laid back on after every refresh, so a re-sync cannot wipe interests, style, callouts, or a talk nudge.

When `rates.json` says squad chat is on (and `respect_native_ai_chat` is true, and `native_ambient` is `defer`):

- ambient, idle, and event lines are held
- a say line from a squad mate is remembered and not treated as the player talking
- a party line that repeats what Forever just said, from the same speaker, inside `native_dedupe_seconds` (25), is not printed

Replies you asked for, and skillchain callouts, still go out.

There is no `!squad sync` command here. Lines that start with `!` or `/` are ignored so Forever's own `!squad` commands are not dialogue. Sync is the file poll above.

## Linkshell

Entirely local. Six archetypes in `linkshell/archetypes/` (`veteran`, `joker`, `minmaxer`, `storyteller`, `newbie`, `leader`). `/sc ls recruit` writes `linkshell/members/<name>.json`. `/sc ls kick` moves that file to `linkshell/archive/` instead of deleting it, and a later recruit of the same name restores it.

Lines print in chat mode 14 as `<Name> text`. They are rarer than party lines (`min_gap_seconds` 300, `max_per_hour` 6, and never more than half the party's line count). They do not happen in combat, nor for 30 seconds after. There is no roster cap in this version. The roadmap below is the cap we want Forever to own.

`hook_real_ls` is false. A real `/l` line is not stolen unless a player turns that on.

## Content packs

`packs/<id>/` can add guest sheets, scenes, a slice of `story/world.md`, lore, and extra weapon skills. A pack loads only when `pack.json` says the mod is present, or `config.json` forces `on`. The check is "does this path exist". It does not copy or edit Forever's files.

Altonis looks for Guardian markers (`server/modules/power_up`, `server/modules/world41`, `Ashita/addons/altoniswin`, and the others in `packs/altonis/pack.json`). A vanilla XI Forever Offline install does not have them, so Moogli, Nomadi, and the Port Altonis scene stay unloaded. The world-notes section between `<!-- pack:altonis:start -->` and `<!-- pack:altonis:end -->` is removed from the prompt in that case.

`/sc status` and the bridge startup line say which packs are on and why.

## Where this can live inside Forever

The split is deliberate. Anything that needs the client stays in the addon. Anything that decides *what is said* does not.

Worth keeping as a library, called by whatever Forever already uses for squad chat:

- `talekeeper.py` — topic order, the "never the next mission" allow-list, and `plan_chain`. No game I/O.
- The memory weights and the presence filter (present vs away, drop a line that addresses someone who is not here).
- The talkativeness scale (0.2–3.0 times 50) so Forever's personality files and this director agree.
- Content packs as data: `pack.json` plus guests, scenes, and world markers. Altonis stays data, not a code fork.

Worth replacing rather than wrapping:

- **The file bridge.** It exists because Ashita and Python cannot share a call stack, and because the stock client is not ours. If Forever owns the client, party lines can be emitted where native squad chat already is. The JSONL inbox and outbox go away. The message types (`party`, `say`, `emote`, `ls`, `narr`) are the contract to keep.
- **`forever_sync.py`'s directory walk.** Forever already has the squad in memory: mates, jobs, `rates.json` / the squad-chat flag, greetings. Pass that struct in. Do not poll `backups/squads/auto`. Keep the overlay idea: Squad Chatter fields must survive a personality reload.
- **Quest state.** The server knows the current mission. Feeding `StoryLog` from that, instead of sniffing `0x056`, removes the best-effort Chains of Promathia mapping. Still pass only current and completed names.
- **Skillchain callouts.** `sc_engine.py` plus `data/skillchain_data.json` can become a server battle message or stay client-side. The packet decode is the fragile part. The template files are the part worth keeping.
- **The linkshell.** Today it is fiction printed into chat mode 14. A native linkshell would be real LS packets, a roster Forever stores per character, and the same archetype sheets as seed data. The quiet-during-combat rule should stay.

Ollama stays on the player's PC. A native port should still have a `script` mode that never calls it, and should still run with no network.

If any of this ships inside Forever, credit Eric Tapia / 35 Mill Interactive.

## What was verified

The Python tests under `tests/` run the real bridge and, where noted, the real `squadchatter.lua` under a mocked Ashita API (`lupa`) and a mock Ollama. They do not boot the game. Packet layouts follow the community Ashita / LandSandBoat notes cited in the addon. Chat mode numbers and the NPC talk category should be confirmed once with `/sc debug` on a live Forever client.

Known failures that predate this packaging, left as-is:

- `test_logic.py`: `scenes parsed`, `say trigger case-insens` (the Port Altonis scene now loads only with the Altonis pack)
- `test_v2_logic.py`: `guest sheets loaded`, `Moogli matched its sheet` (Moogli and Nomadi moved into that pack)
- `e2e_v3.py`: `player WS (packet 0x028)` callout assertion

## Roadmap

Not built. These are the shapes a native Forever integration would add. They are not commands and not config keys today.

- **18-member linkshell roster, per character.** The fake LS has no cap. A native roster should store up to 18 members on the character, with the same sheet format (`linkshell/members/*.json`: archetype, style, talkativeness, notes).
- **Quest-unlocked member slots.** New roster slots open when a quest is complete, using the same current-or-completed mission rule the Tale Keeper already enforces. A slot that is not unlocked cannot be recruited.
- **Special Summon alliances.** A summoned alliance is a second presence list: those mates can speak, the same way a party member can, and mates who were not summoned stay in the "away" list. The director and the presence filter do not need a new topic system for that. They need a longer present-set than the six party slots.
