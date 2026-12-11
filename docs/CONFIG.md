# config.json

`squadchatter/config.json` is the bridge's settings file. Edit it in Notepad. Keys that start with `_` are comments. The bridge ignores them.

`/sc mode`, `/sc chance`, `/sc style`, `/sc emotes on|off`, and the `/sc sc` and `/sc ls` settings commands write the keys they own back to this file. After a hand edit, type `/sc reload` or restart the bridge.

On upgrade, the installer keeps your values and fills in any new keys. It does not overwrite a value you already set.

The block below matches the keys the code actually reads. Defaults are the ones shipped in `config.json` unless a row says otherwise.

## Top level

| Key | Default | Meaning |
|---|---|---|
| `mode` | `mixed` | `ai`, `script`, or `mixed`. See [COMMANDS.md](COMMANDS.md). |
| `style` | `fantasy` | `fantasy`, `mmo`, or `mixed`. A sheet can override with its own `style`. |
| `player_name` | `""` | Fallback only. Leave empty. The addon sends your character name when it loads. |
| `player_desc` | `""` | Fallback description. Leave empty. After you zone in, the addon fills job and level. |
| `chance` | `35` | Ambient speak chance, in percent, for a mate at talkativeness 50. Scaled by `talk / 50` and by interest. Capped at 95%. |
| `chime_chance` | `25` | Chance, scaled by talkativeness and interest, that another mate adds a short reply after someone speaks. |
| `max_chimes` | `1` | How many of those extra replies. |
| `ambient_cooldown_seconds` | `8` | Minimum gap between unprompted ambient lines. |
| `idle_chatter_seconds` | `300` | Every this many quiet seconds, someone may make small talk. `0` turns that off. |
| `max_reply_chars` | `100` | Target length of one chat line. |
| `max_reply_lines` | `2` | A reply is split into at most this many chat lines, on a sentence boundary. |
| `reply_delay_seconds` | `1.0` | Pause before a reply is printed. |
| `scene_line_gap_seconds` | `2.5` | Pause between lines of a scripted scene. |
| `scene_quiet_seconds` | `8` | In `mixed` mode, the model stays quiet this long after a scene ends. |
| `require_in_party` | `true` | A squad mate speaks only while summoned (present in the party list). `false` is the old behavior: every enabled sheet may speak. |
| `delay_scale` | `1.0` | Multiplies the delays above. The tests set this to 0. |
| `native_squad_ignore` | `[]` | Python regular expressions, case-insensitive. A native Squad line that matches is not fed to the model as your chat. Matched against the full `(Name) message` line and against the message text. Example: `"^\\(Kade\\) (Following\|Engaging)"`. Empty means ignore nothing. Collect samples with `/sc debug`. |

## ollama

| Key | Default | Meaning |
|---|---|---|
| `url` | `http://localhost:11434` | Local Ollama. |
| `model` | `llama3.2:3b` | Any model you have pulled. Smaller is faster. |
| `keep_alive` | `30m` | How long Ollama keeps the model loaded. |
| `num_predict` | `120` | Max tokens for a reply. 120 is enough to finish a sentence. Do not leave an old config at 70. |
| `temperature` | `0.8` | Sent as an Ollama option. `top_p` is fixed at 0.9 in the bridge. |
| `timeout_seconds` | `60` | How long one request may take. |
| `think` | `false` | Ask the model not to spend the reply on hidden reasoning. `<think>...</think>` blocks are stripped either way. Set `true` only if you want a thinking model to reason. |

## callouts

Skillchain lines. No model. Templates are in `data/callout_templates.json`.

| Key | Default | Meaning |
|---|---|---|
| `verbosity` | `normal` | `off`, `minimal`, `normal`, or `full`. Changed by `/sc sc`. |
| `min_gap_seconds` | `3` | Gap between ordinary callouts. Skillchain and burst lines are not held back by the gaps. |
| `member_gap_seconds` | `12` | Per mate. |
| `tp_gap_seconds` | `30` | Per mate, between "TP ready" lines. |
| `max_per_minute` | `8` | Rolling cap on ordinary callouts. |
| `window_close` | `10` | How long a chain window is treated as open, in seconds. |
| `speak_delay` | `0.5` | Delay before a callout is printed. |
| `tp_ready_delay` | `1.5` | Delay before a "TP ready" line. |
| `burst_followup_seconds` | `2.5` | Delay before a burst reminder. |
| `player_ws` | `[]` | Weapon skill names you use, so mates can suggest a chain that closes yours. |

`window_open` sits in the code's default dict (3 seconds) and is not in the shipped file. The engine uses `window_close` for how long a chain window stays open. `window_open` is not consulted.

## linkshell

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | `/sc ls off` sets this false. |
| `name` | `Moogle Brigade` | Shown in status. `/sc ls name` changes it. |
| `preset` | `normal` | `quiet`, `normal`, or `chatty`. Scales the gap and the hourly cap. |
| `default_style` | `mmo` | Style for a recruit when you do not name one. |
| `min_gap_seconds` | `300` | Minimum seconds between unprompted lines, before the preset scale. |
| `max_per_hour` | `6` | Hard cap, before the preset scale. |
| `max_ratio_to_party` | `0.5` | The linkshell may not say more than this fraction of your party's line count. |
| `event_min_gap_seconds` | `90` | Gap for event lines (a level-up, a notable kill). |
| `event_chance` | `0.35` | Chance an event produces a line. |
| `combat_cooldown_seconds` | `30` | Silence after a fight, as well as during it. |
| `combat_hold_seconds` | `12` | How long a "someone is fighting" signal stays hot. |
| `reply_chance` | `0.9` | Chance a member answers you. |
| `use_ai` | `true` | Ollama writes lines when the bridge mode is `ai` or `mixed`. Canned archetype lines are the fallback, and they are what `script` mode uses. |
| `chat_mode` | `14` | Chat mode number for linkshell lines. If the color is wrong, `/sc debug` a real linkshell line and put that number here. |
| `format` | `<{speaker}> {text}` | How a line is built. `{speaker}` and `{text}`. |
| `hook_real_ls` | `false` | When true, your real `/l` lines also go to this linkshell. |

These keys are in the code defaults and apply even if you delete them from the file:

| Key | Default | Meaning |
|---|---|---|
| `presets` | quiet gap 2.5 / hour 0.4, normal 1.0 / 1.0, chatty 0.5 / 1.75 | Multipliers on `min_gap_seconds` and `max_per_hour`. |
| `reply_delay_seconds` | `[3, 8]` | Random delay range for a reply. |
| `event_delay_seconds` | `[8, 25]` | Random delay range for an event line. |
| `event_expire_seconds` | `240` | A queued event line older than this is dropped. |
| `max_replies_per_hour` | `40` | Cap on replies (separate from unprompted lines). |
| `context_lines` | `8` | How much linkshell history is shown to the model. |
| `notes_max` | `10` | Notes kept on a member. |

## guests

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Master switch. |
| `range_yalms` | `15` | A guest leaves when you are farther than this. |
| `timeout_seconds` | `300` | Guests whose distance cannot be measured leave after this many seconds without being talked to. `0` means never. |
| `max_active` | `3` | Oldest guest is dropped past this. |
| `generic_enabled` | `true` | Unknown NPCs use `squad/guests/_generic.json`. `false` means only NPCs with their own sheet. |
| `greet_on_join` | `true` | A new guest may greet you. |
| `chime_chance` | `30` | Chance a guest comments after party chat. |
| `w_guest` | `0.2` | Memory weight of a guest line you were not part of. |
| `w_guest_with_player` | `0.35` | Memory weight when you were part of it. A guest sheet with `"story": true` can weigh like a real reply instead. |

Sheets live in `squad/guests/*.json`, plus the guest sheets of any content pack that is on. Fields: `names`, optional `zone`, `personality`, `style`, `talkativeness`, `interests`, `special` (more active, greets you), `story` (may count as canon), `enabled`.

## emotes

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | `/sc emotes on\|off`. |
| `reply_style` | `both` | `text` (a spoken line), `emote` (a fake emote such as `Kade waves back.`), or `both`. |
| `cooldown_seconds` | `8` | Per mate. Stops one emote from firing a string of replies. |
| `emote_line_chance` | `60` | Percent chance of the extra emote line when `reply_style` is `both`. |

## implicit_address

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | The "you didn't say a name" rules in [COMMANDS.md](COMMANDS.md). |
| `followup_seconds` | `45` | How long a nameless line stays with the mate you just spoke to. |
| `group_second_reply_chance` | `40` | With two or more mates, chance a greeting or question gets a second reply when it is not a full group chain. |

## group_chain

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Plan an ordered chain when you speak to the whole group. |
| `max_extra_exchanges` | `1` | Extra back-and-forth after the first answers. `0` disables that. Battle chains never add one. |
| `extra_chance` | `35` | Percent chance of that extra exchange. |
| `gap_min_seconds` | `1.5` | Shortest stagger between chain lines. |
| `gap_max_seconds` | `4.0` | Longest stagger. |

## talekeeper

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | When false, ambient topics fall back to the speaker's top interests. |
| `player_story_share` | `0.35` | When you have written story or notes, this fraction of ambient topics comes from that story. During a scene it is at least 0.60. The rest is split zone 50% / mission 30% / interests 20%, dropping any source that has nothing to say. |

Your story is still included in every prompt as canon, even on turns that pick another topic. The sampler never adds missions or quests that are not current or already completed.

## memory

Weights are 0–1, assigned when a line is logged. Player-involved lines keep their weight. Ambient lines decay with a half-life.

| Key | Default | Meaning |
|---|---|---|
| `w_player_spoke` | `1.0` | You spoke. |
| `w_player_event` | `0.7` | Your level-up, a kill, a zone change, a story note. |
| `w_script_line` | `0.8` | A scene line. |
| `w_reply_to_player` | `0.8` | A mate answering you. |
| `w_reaction` | `0.6` | A reaction to an event. |
| `w_ambient` | `0.2` | Squad-only banter. |
| `chain_decay` | `0.6` | A chime-in inherits this fraction of the line it follows. |
| `ambient_half_life_minutes` | `10` | Ambient lines lose half their weight this often. Player lines do not decay. |
| `context_lines` | `14` | How many important lines go into a prompt. |
| `context_min_weight` | `0.35` | Below this, a line is dropped or shown as flavor. |
| `context_always_last` | `2` | The newest lines are kept even if they are light. |
| `summary_min_weight` | `0.5` | Summaries treat lines at least this heavy as facts. |
| `summary_ambient_max` | `3` | At most this many banter lines are shown to a summary, as tone only. |
| `session_min_ratio` | `0.15` | If you were part of less than this fraction of the session, the summary is "a quiet stretch". |
| `summary_every` | `30` | Write an auto-summary after this many logged lines. |
| `recap_chars` | `1600` | Budget for `/sc recap`. |
| `world_chars` | `2600` | How much of `story/world.md` is sent. |
| `w_unknown_speaker` | `0.15` | Chat from someone who is not you, a mate, or a guest. Flavor only. |

## interest

Interest weight 0.5 is neutral. The speak-chance factor is `1 + 2 * (weight - 0.5) * boost`, clamped between 0.1 and 2.5. At `boost` 1.0, a weight of 0.9 is 1.8× and a weight of 0.1 is 0.2×. Text that matches nothing uses `offtopic_factor` (0.85).

| Key | Default | Meaning |
|---|---|---|
| `boost` | `1.0` | Scales how much a matching interest changes the chance to speak. |
| `offtopic_factor` | `0.85` | Factor when nothing they care about was mentioned. |
| `nudge_step` | `0.02` | How far one nudge moves an interest weight. |
| `max_drift` | `0.25` | An interest cannot drift farther than this from the value you wrote. |
| `talk_nudge` | `1` | How many talkativeness points one nudge moves. |
| `talk_max_drift` | `15` | Talkativeness cannot drift farther than this from the original. |
| `nudge_min_weight` | `0.6` | Nudges happen only from player-involved events at least this heavy. |

Every nudge is appended to `story/nudge_log.md`.

## event_chance

Multipliers on the ambient chance for a kind of game event. All default to the shipped file: `zone` 1.0, `level` 1.0, `ko` 1.0, `sc` 0.8, `defeat` 0.5, `item` 0.3.

## packs

| Key | Default | Meaning |
|---|---|---|
| `altonis` | `auto` | `auto` detects the Kingdom of Altonis mod, `on` always loads the pack, `off` never loads it. |
| `install_root` | `""` | Your XI Forever folder. Empty means look for it, starting from the addon folder. |

Detection rules are in `packs/altonis/pack.json`. The check is read-only. If the folder cannot be found, seeing the zone "Port Altonis" or the NPCs Moogli or Nomadi during play turns the pack on for that session, unless you set `off`.

## forever_sync

Reads XI Forever's squad files. It never writes them, and it never opens a database.

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | `true`, `"auto"`, or `false`. |
| `character` | `auto` | `auto` uses the newest `backups/squads/auto/<Character>/*.xisquad`. Any other string must match that character's folder name. |
| `path` | `""` | Optional file or folder of generic JSON or Lua, instead of the usual Forever layout. Empty means auto-detect. |
| `native_ai_chat` | `auto` | `auto` reads `rates.json` (`squad_chat`). `on` or `off` forces it. |
| `respect_native_ai_chat` | `true` | When Forever's AI chat is on, defer Squad Chatter's idle lines, ignore that chat's say lines, and do not repeat a reply that was just given. |
| `talk_scale` | `50` | Forever's talkativeness is 0.2–3.0. The bridge does `value * talk_scale`, clamped to 0–100. 1.0 becomes 50 (normal). |

Optional keys (code defaults if you omit them):

| Key | Default | Meaning |
|---|---|---|
| `poll_seconds` | `15` | How often to notice that Forever's files changed. |
| `auto_detect` | `true` | Search the Forever install for the known files. |
| `create_missing` | `true` | Write a sheet for a Forever mate who does not have one yet. |
| `native_ambient` | `defer` | `defer` means no ambient, idle, or event lines from Squad Chatter while Forever's AI chat is on. Replies and callouts still happen. |
| `greetings_as_lines` | `true` | A synced mate may speak their Forever greeting on a level-up, a knockout, or being called. Tokens `{master}`, `{zone}`, and `{job}` are filled. Raw `{token}` text is never shown. |
| `native_dedupe_seconds` | `25` | Window in which a line Forever just said is not said again. |
| `mates_dir` | `squad-chat/mates` | Personalities. A copy under `mates/mine/` wins. |
| `greetings_file` | `squad-data/squad_greetings_user.json` | Greetings. |
| `backup_dir` | `backups/squads/auto` | Launcher squad backups (jobs, levels, roles). |
| `rates_file` | `rates.json` | Where `squad_chat` is read. |
| `native_process` | `squad_chat.py` | Process name used as an extra hint that Forever's chat is running. |
| `mapping` | `{}` | For a custom `path` only. Logical field to a list of keys to try. Dot paths are allowed (`personality.voice`). |

Your own interests, style, callouts, aliases, and talkativeness nudges are stored in `squad/overlay/<name>.json` and laid back on top after every sync. A re-sync does not wipe them.

There is no `!squad sync` command in this project. Change `character` and `/sc reload`, or let `auto` follow the newest backup.
