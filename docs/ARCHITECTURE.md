# Architecture

This is the handoff for integrating Squad Chatter into FFXI Forever. The addon and the bridge are the whole product today. They were written so a native version can keep the same decisions and drop the file pipe.

Squad Chatter was created by **Eric Tapia / 35 Mill Interactive** for Forever, by Hurami. A native port should keep that credit.

Nothing here phones home. The only network call is the bridge talking to Ollama on `localhost`.

## Data flow

```mermaid
flowchart LR
  client["XI Forever client"]
  addon["squadchatter.lua\nAshita v4 addon"]
  outbox["bridge/outbox.jsonl"]
  inbox["bridge/inbox.txt"]
  py["squadchatter_bridge.py"]
  ollama["Ollama\nlocalhost:11434"]
  files["config, squad, story,\nlinkshell, packs, data"]
  forever["Forever squad files\nread-only"]

  client -->|"chat, packets, party"| addon
  addon -->|"one JSON object per line"| outbox
  outbox --> py
  py --> ollama
  ollama --> py
  py --> files
  forever --> py
  py -->|"kind, speaker, text"| inbox
  inbox --> addon
  addon -->|"AddChatMessage"| client
```

The addon never calls Ollama and never opens a socket. The bridge never reads game memory. They share two files in `squadchatter/bridge/`:

- **outbox.jsonl** — the addon appends one JSON object per line. The bridge tails the file from the end at startup, so a previous session's lines are ignored.
- **inbox.txt** — the bridge appends `kind<TAB>speaker<TAB>text`. The addon reads from the offset it last finished and prints the line.

Both sides also tolerate the file being truncated when the other restarts. `bridge/track.txt` is the list of guest NPCs the addon should measure distance for. `bridge/README.txt` is the only bridge file that belongs in source control. The `.jsonl` and other `.txt` files are runtime.

On load, the addon sends `hello` (your name, job, level, zone, party). When the bridge starts, it can send `hi` back, which makes the addon introduce itself again. `track` tells the addon the guest list changed.

### What the addon sends

Every object has `t`:

| `t` | When |
|---|---|
| `hello` | Addon loaded, or the bridge asked for a fresh introduction. Name, job, level, zone id and name, party names, party info. |
| `zone` | Your zone changed. |
| `party` | The party list changed. |
| `chat` | Say, party, tell, or linkshell, in or out. `ch`, `who`, `self`, `text`, optional `target`. |
| `emote` | Your own emote (chat modes 7 and 15), plus the current target's name. |
| `npcsay` | NPC dialogue (chat modes 150 and 151). |
| `npc` | You talked to an NPC (outgoing packet 0x01A, category 0). |
| `guestdist` | Distance to tracked guests, about once a second. |
| `defeat`, `level`, `ko`, `item` | Parsed from system chat lines. |
| `sc` | A `Skillchain: Name` chat line. Used only if no action packet reported a chain just now. |
| `act` | Incoming 0x028 weapon-skill action. Actor name, skill id, skill name, and the raw packet as hex. |
| `tp` | A party member's TP crossed 1000, up or down. |
| `combat` | `engaged` or `idle`, from several signals. See below. |
| `qlog` | Quest/mission log packet 0x056. `ptype` and hex of the payload. Sent only when that packet's bytes changed. |
| `weather` | Packet 0x057. Weather id and Vana'diel time. Re-sent at most about once per Vana'diel hour. |
| `cmd` | A `/sc` command. `line` is the text after `/sc`. For `/sc ls`, `target` is your current target's name. |
| `unload` | The addon is unloading. |

### What the bridge sends back

`kind` is the first field of the inbox line.

| kind | Printed as |
|---|---|
| `party` | `(Name) text` in party chat (mode 13). |
| `say` | `Name : text` in say (mode 9). NPC and guest lines. |
| `emote` | The text itself, in emote color (mode 7). Example: `Kade waves back.` |
| `ls` or `ls14` | The text as the bridge formatted it, in that chat mode. Default 14. |
| `narr` | `~ text ~` as an echo (mode 206). |
| `sys` | A status line from the addon, not in-character chat. |
| `hi` | Not printed. The addon sends `hello` again. |
| `track` | Not printed. The addon refreshes guest tracking. |

Before a `party` or `emote` line is written, the bridge drops it if that squad mate is disabled, still a template, or not in the party. A party line that Forever's own AI chat just said is also dropped.

## Packets

The addon only observes packets the client already has. It does not send any.

| Packet | Direction | Use |
|---|---|---|
| **0x01A** | outgoing | Category 0: you started an NPC talk. The target index is read, and the NPC joins the guest list when the index looks like an NPC. Category 2: engage. Category 4: disengage. Layouts are the community-documented ones. |
| **0x028** | incoming | Action packet (`battle2`). The addon reads the category. Category 3 is a weapon skill finishing. The full packet is hex-encoded and decoded in `sc_engine.py` using the LandSandBoat / Ashita action layout: actor, targets, and the skillchain additional effect. |
| **0x056** | incoming | Quest and mission log. The addon forwards bytes 4..0x23 and the type field, and only when they changed. `talekeeper.py` decodes current and completed missions and quests for the nations, Jeuno, Zilart, Chains of Promathia, and Treasures of Aht Urhgan. Names come from `data/story_names.json` (75-era). Completed entries and the current mission or quest are the only ones used. The next mission in a chain is never inferred. Saved to `story/progress.json`. Chains of Promathia current-mission mapping is best effort. If a private server's layout does not match, `/sc story add` and `/sc note` are the fallback. |
| **0x057** | incoming | Weather id and Vana'diel time, forwarded when the weather changes or about once per Vana'diel hour. |

Combat, for the linkshell's "never talk in a fight" rule, is true if any of these is true: your entity status reads engaged (best effort; the API name is wrapped because it is unverified), you sent an engage packet and have not disengaged, any party member is holding TP, or an action packet by or at a party member arrived in the last few seconds.

Chat mode numbers (say, party, linkshell, emote) come from community Ashita/Windower tables. `/sc debug` prints the modes your client actually uses. That is the first thing to check on a new client build.

## Who decides what is said

`squadchatter_bridge.py` is the session. It loads config, sheets, scenes, and the other modules, tails the outbox, and runs two loops: one prints scheduled lines, one handles events.

| Module | Job |
|---|---|
| `talekeeper.py` | What ambient chat is about, and the order of a group reply. No game access. The bridge feeds it data. |
| `sc_engine.py` | Skillchain state from 0x028 and from TP crossings. Picks a template. No model. |
| `ls_engine.py` | The fake linkshell: recruit, rate limits, the combat ban, canned or model lines. |
| `forever_sync.py` | Read Forever's squad files and refresh sheets. |
| `packs.py` | Decide which content packs are on, and filter world text. |

### Chat modes

`config.json` `mode`:

- **ai** — the model writes squad dialogue. Automatic scene triggers do not fire. `/sc play` still runs a scene.
- **script** — no model calls for dialogue. Scene triggers auto-play, and `/sc play` works. Guests do not speak. Linkshell members use their canned archetype lines.
- **mixed** — scenes auto-play on their triggers. The model handles everything else, and stays quiet for a few seconds after a scene.

`style` (`fantasy`, `mmo`, `mixed`) is a prompt instruction. It does not change scene text.

### Tale Keeper topics

Every prompt is told, in this order, what is true:

1. **Your own story.** `story/player_story.md`, `story/notes.md`, `/sc note`, `/sc story add`, and the beats of the scene that just played. This block is labeled canon. The model is told not to contradict it.
2. **Current and finished missions and quests** from the 0x056 log. Only names in that log. Nothing that "comes next".
3. **The zone**, from `data/zone_flavor.json`, with `story/zone_flavor_custom.json` laid on top if you create it. Weather and time of day are added when 0x057 provided them. Unknown zones fall back to a region keyword, then a generic 75-era default. The flavor file covers the base game, Rise of the Zilart, Chains of Promathia, and Treasures of Aht Urhgan.
4. **That mate's interests.**

Ambient lines then *sample* one source to talk about. If you have written story, `player_story_share` (default 35%, at least 60% during a scene) is the chance the sample is your story. The remainder is split zone 50 / mission 30 / interests 20, and a source with nothing to say is dropped. The choice is logged as `talekeeper: topic <- player_story|mission|zone|interest`.

With the director disabled, ambient topics are just the mate's heaviest interests.

### Presence

A squad mate speaks only while the addon has reported them in the party, unless `require_in_party` is false. The roster Forever sync imported is not presence. Until the first party list arrives, nobody speaks.

Names match loosely: chat color bytes, brackets, case, and a short suffix. Sheet aliases match too. Unfilled templates (`Slot2Name`) never speak.

The prompt lists who is **present** (the only people who can hear you) and who is **not with the party**. An absent mate may be remembered or missed. A sentence that talks *to* an absent mate, or that claims they are standing here, is dropped and the reply is tried once more. Memory lines from someone who is away are tagged that way.

The same check runs again at print time, so a line that was queued before a dismiss does not still come out.

### Group reply chains

A line to the whole group (the words are listed in [COMMANDS.md](COMMANDS.md)) is planned by `plan_chain` in `talekeeper.py`:

- Silent mates are left out unless you also said their name.
- Score is talkativeness times how much the text matches their interests, with a little randomness. Someone you named is first.
- With two or more mates who can answer, at least two speak, except in battle, where the chain is at most two and there is no extra exchange.
- There is at most one extra back-and-forth, and only when `extra_chance` hits.
- Each later speaker is shown what the earlier ones already said.
- Lines are staggered 1.5–4 seconds by default.

The log line is `talekeeper: group chain -> [Name, Name]`.

### Memory

`story/session_log.md` is every line with a weight and a flag for whether you were involved. Player-involved lines keep their weight. Ambient lines halve every `ambient_half_life_minutes` (10). A chime inherits 0.6 of the line it follows.

The prompt keeps high-weight lines. Faded banter is dropped or shown in a separate "flavor, not plot" block. Summaries (`story/recap_auto.md`, every 30 lines, at startup, and on `/sc recap update`) may use at most three banter lines as tone. A session you barely took part in is summarized as a quiet stretch.

Interest and talkativeness move only from player-involved events, by a small step, and they cannot drift past the cap from the values on the sheet. Each nudge is logged in `story/nudge_log.md`.

`story/world.md` is included every time, up to `world_chars`. Sections wrapped in `<!-- pack:NAME:start -->` ... `<!-- pack:NAME:end -->` are included only when that pack is on. The markers themselves are not sent.

`story/recap.md` is yours. Lines that do not start with `#` are the "Previously on..." text.

## Forever sync

`forever_sync.py` reads, and only reads:

- `squad-chat/mates/*.json` for personality. A file of the same name under `mates/mine/` wins.
- `squad-data/squad_greetings_user.json` for greetings.
- The newest `backups/squads/auto/<Character>/*.xisquad` for jobs, levels, and roles. `character: auto` picks the folder whose backup was written last.
- `rates.json` key `squad_chat` for whether Forever's own "living world" AI chat is on.
- Live party-list level and job, when the addon can see them.

There is no database connection in this repository. A Lua file, if you point `forever_sync.path` at one, is parsed as a literal table. It is not executed.

Talkativeness on Forever's 0.2–3.0 scale is multiplied by `talk_scale` (50) and clamped to 0–100. 1.0 becomes 50.

Greeting lines may be spoken on a level-up, a knockout, or being called. `{master}`, `{zone}`, and `{job}` are filled. A brace left over is not shown.

Squad Chatter's own fields (interests, style, callouts, aliases, talkativeness nudges) are stored in `squad/overlay/<name>.json` and applied after every refresh, so a sync cannot wipe them.

When Forever's AI chat is on and `respect_native_ai_chat` is true (both defaults), Squad Chatter does three things: it does not add ambient, idle, or event lines; it does not treat that chat's say lines as you talking; it does not repeat a reply it already gave in the last `native_dedupe_seconds` (25). Replies to you, and skillchain callouts, still happen.

Sync runs at bridge start, on `/sc reload`, when the party list arrives, and about every 15 seconds if the source files changed.

## Linkshell

`ls_engine.py` is a second, quieter conversation. Members are files in `linkshell/members/`. Archetypes in `linkshell/archetypes/` are the templates `/sc ls recruit` copies. Kicked members are moved to `linkshell/archive/` and restored if you recruit that name again.

Hard rules in the module, not just the prompt:

- No linkshell line while you are fighting, and none for `combat_cooldown_seconds` after.
- Unprompted lines are rarer than party lines (`min_gap_seconds`, `max_per_hour`, and a cap of half the party's line count by default).
- Presets `quiet` / `normal` / `chatty` scale the gap and the hourly cap. Chatty is still supposed to be the quieter channel.
- Replies you ask for skip the rate limit. They do not skip the combat ban, mute, or the off switch. A reply that was ready when a fight started is held and delivered later.

Lines are local chat injection, not a server linkshell. `hook_real_ls` defaults off so a real `/l` is not swallowed.

## Content packs

`packs/<id>/pack.json` lists marker paths relative to the XI Forever install. If any path exists, the pack is on. The check does not write anything.

The Altonis pack looks for Guardian / world markers (`server/modules/power_up`, `server/modules/world41`, `power-up-plan/world4`, `Ashita/addons/altoniswin`, and an `Altonis Backups` folder next to the install). If the install root cannot be found, hearing the zone Port Altonis or the names Moogli, Nomadi, or Celcius during play turns it on for the session. `"altonis": "off"` blocks that. `"on"` forces it.

While the pack is off, its guest sheets, its scene, its extra weapon skills, and the Altonis section of `world.md` are not given to the model. A vanilla Forever install does not see them. `/sc status` prints which packs are on and why.

## Suggested integration points

The Python modules are already separated from Ashita. A native Forever version can keep them, or port the same rules, and replace the edges.

1. **Replace the file bridge.** The `t` values above are the API. A server thread or an in-process helper can push those events and receive `(kind, speaker, text)` back. `outbox.jsonl` / `inbox.txt` exist so the addon stays standard Ashita and the bridge stays a normal Python process.

2. **Stop sniffing packets the server already owns.** Zone, party, weather, the quest log, "the player talked to this NPC", and weapon-skill actions are server state. Feeding them directly removes the unverified packet layouts (0x056, 0x057, 0x01A, 0x028) and the chat-mode table. Keep the rule the decoder has now: current and completed log entries only, never the next mission.

3. **Print lines as real chat.** Today the addon calls `AddChatMessage`, so only this client sees them. On a single-player Forever server the squad mate can say the line themselves. Party, say, emote, and linkshell map to the `kind` values above. The presence check (do not emit a line for a mate who is not summoned) should stay on the way out.

4. **Keep Ollama on the player's machine.** The offline promise is the product. `ollama.url` defaults to localhost. A native build should not send party chat to a hosted model. Script mode must keep working with the model absent.

5. **Fold Forever sync into the real roster.** The sync exists because Squad Chatter cannot see Forever's squad tables except through files the launcher already writes. If both live in one process, read the roster in memory. Keep the overlay idea: interests, callout settings, and talkativeness nudges that the player edited should survive a personality refresh. Talkativeness conversion is `clamp(value * 50, 0, 100)` from the 0.2–3.0 scale. Greeting tokens stay `{master}`, `{zone}`, `{job}`.

6. **One chat director, not two.** When Forever's own AI chat is on, this bridge steps back (`native_ambient: defer`). A native integration should have one speaker. The Tale Keeper's priority (player story, then current log, then zone, then interests) is the piece worth keeping either way.

7. **Packs become "which modules are loaded".** The file probes in `pack.json` are a guess from outside the server. The server already knows whether the Altonis module is loaded. Pass that boolean in. Do not load Altonis guests, scenes, or world text on a vanilla install.

8. **Scenes and story can stay files.** `story/` and `story/scripts/` are the user's writing. They do not need a database. If they move server-side, keep them per character and still world-readable as text.

`talekeeper.py` has no game imports, which is why the topic and chain tests can run without Ashita. `sc_engine.py` and `ls_engine.py` are the same idea: the bridge (or a server) pushes events in and gets lines out.

## Roadmap

These are not implemented. They are the shape a native version can grow into. The current linkshell is an unbounded list of local JSON files, not a roster with a size cap.

- **An 18-member linkshell roster per character.** One saved roster of 18 for each character, instead of a folder that grows every time you `/sc ls recruit`. Recruit, kick, and the quiet-channel rules would apply inside that roster.
- **Quest-unlocked linkshell slots.** Some of those 18 seats start locked. A quest you have actually completed (the same "current or done, never the next one" rule the Tale Keeper already uses) opens the seat. A slot you have not earned cannot be recruited.
- **Special Summon alliances.** A summoned group that is not the everyday party: you call them for a fight, they are present for that fight, and presence rules already say only summoned mates speak. When the summon ends, they go back to "not with the party". They can be remembered. They do not keep talking from off-screen.

## What was exercised

The Python tests under `tests/` run the real bridge, and several of them run the real `squadchatter.lua` through LuaJIT, against a fake Ashita API and a fake Ollama. They do not run inside the retail client or a live Forever server. Packet layouts and chat mode numbers are the part most likely to need a look on a new client build. `/sc debug` is there for the chat modes. If 0x056 does not decode, the story commands still work.
