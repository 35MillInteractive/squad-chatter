# config.json

`squadchatter/config.json` is the bridge settings file. Keys that start with `_` are comments. The bridge ignores them. Edit it in any text editor, then `/sc reload` (or restart the bridge). `/sc mode`, `/sc chance`, `/sc style`, `/sc emotes`, `/sc sc`, and `/sc ls` also write the keys they change.

Missing keys are filled from the defaults inside `squadchatter_bridge.py` (`DEFAULT_CONFIG`), `ls_engine.py`, and `forever_sync.py`. An old config keeps working.

A fresh file ships with `player_name` and `forever_sync.character` empty. The addon reads your character name from the game. Forever sync uses the newest launcher backup unless you pin a name.

## Top level

| Key | Default | Meaning |
|---|---|---|
| `mode` | `mixed` | `ai`, `script`, or `mixed`. See [COMMANDS.md](COMMANDS.md). |
| `style` | `fantasy` | Global talk style: `fantasy`, `mmo`, or `mixed`. A sheet can override it. |
| `player_name` | `""` | Fallback only. Leave empty. |
| `player_desc` | `""` | Short description of your character, sent with the prompt when the game has not reported a job yet. |
| `chance` | `35` | Ambient chatter percent for a mate at talkativeness 50. |
| `chime_chance` | `25` | Chance another mate adds a short reply after someone speaks. Scaled by talkativeness and interest. |
| `max_chimes` | `1` | How many of those extra replies. |
| `ambient_cooldown_seconds` | `8` | Minimum gap between ambient event lines. |
| `idle_chatter_seconds` | `300` | Quiet-time small talk. `0` turns it off. |
| `max_reply_chars` | `100` | Soft cap per chat line. |
| `max_reply_lines` | `2` | A reply is at most this many chat lines, split on a sentence. |
| `reply_delay_seconds` | `1.0` | Pause before the first line of a reply. |
| `scene_line_gap_seconds` | `2.5` | Pause between scripted lines. |
| `scene_quiet_seconds` | `8` | In `mixed` mode the model stays quiet this long after a scene. |
| `require_in_party` | `true` | A squad mate speaks only while summoned. `false` is the old behaviour (every enabled sheet may speak). |
| `delay_scale` | `1.0` | Multiplies reply, scene, and linkshell delays. The tests set this to `0`. |
| `native_squad_ignore` | `[]` | Python regexes, case-insensitive. A native Squad line that matches is not fed to the model. Checked against the message and against the full `(Name) message` line. Collect samples with `/sc debug`. |

## ollama

Local model. Nothing here is an account or a remote key.

| Key | Default | Meaning |
|---|---|---|
| `url` | `http://localhost:11434` | Ollama's own API. |
| `model` | `llama3.2:3b` | Kept on the small model on purpose. Forever's sidecar uses `gemma4:12b` (about 8 GB). This pack's linkshell, guest, and scene lines should not load a second large model. |
| `keep_alive` | `30m` | How long Ollama keeps the model loaded. |
| `num_predict` | `120` | Max tokens for one reply. 120 is enough for one or two sentences. |
| `num_ctx` | `8192` | Context window size passed to Ollama so long backstories do not clip the character sheet. |
| `temperature` | `0.65` | Higher is more varied. |
| `timeout_seconds` | `60` | Give up on a request after this. |
| `think` | `false` | Sent to Ollama. Leave false for thinking models such as qwen3, or the reply can come back empty. `<think>...</think>` blocks are stripped either way. |

## callouts

Skillchain lines. Templates in `data/callout_templates.json`. No model.

| Key | Default | Meaning |
|---|---|---|
| `verbosity` | `normal` | `off`, `minimal`, `normal`, `full`. Changed by `/sc sc`. |
| `min_gap_seconds` | `3` | Between any two callouts that are not a skillchain or a burst. |
| `member_gap_seconds` | `12` | Per mate, for those same lines. |
| `tp_gap_seconds` | `30` | Per mate, between "TP ready" lines. |
| `max_per_minute` | `8` | Rolling cap for the non-skillchain lines. Skillchain and burst lines are not held by these gaps. |
| `window_close` | `10` | Seconds the engine treats a skillchain window as open. |
| `speak_delay` | `0.5` | Delay before a callout is printed. |
| `tp_ready_delay` | `1.5` | Delay before a "TP ready" line. |
| `burst_followup_seconds` | `2.5` | Delay before a follow-up burst reminder. |
| `player_ws` | `[]` | Weapon skill names you use, so mates can suggest a chain with them. The bridge also learns names it sees you use. |

The code default also has `window_open` (`3.0`). The engine does not read it. Window length comes from `window_close`.

## linkshell

The fake linkshell. Quieter than the party, and silent in battle.

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | `/sc ls off` sets this false. |
| `name` | `Moogle Brigade` | Shown in status. `/sc ls name`. |
| `preset` | `normal` | `quiet`, `normal`, or `chatty`. |
| `default_style` | `mmo` | Style for a new recruit who has none. |
| `min_gap_seconds` | `300` | Minimum gap between unprompted lines, before the preset scale. |
| `max_per_hour` | `6` | Hard cap on unprompted lines, before the preset scale. |
| `max_ratio_to_party` | `0.5` | The linkshell may not say more than this fraction of the party's line count. |
| `event_min_gap_seconds` | `90` | Gap between event lines (level, defeat, a new member). |
| `event_chance` | `0.35` | Chance an event becomes a line. |
| `combat_cooldown_seconds` | `30` | Stay quiet this long after a fight. |
| `combat_hold_seconds` | `12` | A reply you triggered during a fight waits about this long, then goes out once combat has ended. |
| `reply_chance` | `0.9` | Chance someone answers `/sc ls <text>`. |
| `use_ai` | `true` | Model writes LS lines in `ai` and `mixed`. Canned archetype lines are the fallback, and the only lines in `script` mode. |
| `chat_mode` | `14` | Chat mode the addon prints with. 14 is linkshell on a stock client. |
| `format` | `<{speaker}> {text}` | How a line is built. `{speaker}` and `{text}`. |
| `hook_real_ls` | `false` | `true` sends a real `/l` line you type into this fake linkshell, and not to the squad. Leave false and use `/sc ls`. |

These keys are not in the shipped file. They apply from `ls_engine.DEFAULTS` when missing:

| Key | Default | Meaning |
|---|---|---|
| `presets` | quiet gap 2.5 / hour 0.4; normal 1.0 / 1.0; chatty 0.5 / 1.75 | Multipliers on `min_gap_seconds` and `max_per_hour`. |
| `reply_delay_seconds` | `[3, 8]` | Random wait before an LS reply. |
| `event_delay_seconds` | `[8, 25]` | Random wait before an event line. |
| `event_expire_seconds` | `240` | Drop a queued event line after this. |
| `max_replies_per_hour` | `40` | Cap on replies to you, separate from the idle cap. |
| `context_lines` | `8` | How much LS history the model sees. |
| `notes_max` | `10` | Notes kept on a member sheet. |

## event_chance

Multiplier on the ambient chance for each game event: `zone` 1.0, `level` 1.0, `ko` 1.0, `sc` 0.8, `defeat` 0.5, `item` 0.3.

## interest

How topics change who speaks, and how far the Tale Keeper may drift a sheet.

| Key | Default | Meaning |
|---|---|---|
| `boost` | `1.0` | Scales how much a loved topic raises the chance to speak. |
| `offtopic_factor` | `0.85` | Scales the chance when the line misses their topics. |
| `nudge_step` | `0.02` | How far one nudge moves an interest weight. |
| `max_drift` | `0.25` | Interests stay within this of the original weight. |
| `talk_nudge` | `1` | Talkativeness moves by this many points when you address them. |
| `talk_max_drift` | `15` | Talkativeness stays within this of the original value. |
| `nudge_min_weight` | `0.6` | Nudges happen only from player-involved lines at or above this weight. |

Every nudge is appended to `story/nudge_log.md`.

## memory

What is worth remembering. 1.0 is "you said it". 0.2 is squad-only banter.

| Key | Default | Meaning |
|---|---|---|
| `w_player_spoke` | `1.0` | You spoke. |
| `w_player_event` | `0.7` | Your level, a kill, a zone change, a story note. |
| `w_script_line` | `0.8` | A scene line. |
| `w_reply_to_player` | `0.8` | A mate answering you. |
| `w_reaction` | `0.6` | A reaction to an event. |
| `w_ambient` | `0.2` | Squad-only chatter. |
| `chain_decay` | `0.6` | A chime-in inherits this fraction of the line it follows. |
| `ambient_half_life_minutes` | `10` | Banter fades. High-weight lines do not. |
| `context_lines` | `14` | Recent lines kept for the prompt. |
| `context_min_weight` | `0.35` | Below this, a line is flavor, not context, unless it is one of the last `context_always_last` lines. |
| `context_always_last` | `2` | This many newest lines stay even if they are light. |
| `summary_min_weight` | `0.5` | Summaries treat lines at or above this as facts. |
| `summary_ambient_max` | `3` | At most this many banter lines may color a summary. |
| `session_min_ratio` | `0.15` | If you were in less of the log than this, the summary is "a quiet stretch". |
| `summary_every` | `30` | Write an auto-summary after this many new log lines. |
| `recap_chars` | `1600` | Budget for `/sc recap`. |
| `world_chars` | `2600` | How much of `story/world.md` is sent. |
| `w_unknown_speaker` | `0.15` | Someone the bridge does not know. Flavor only. |

## guests

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Master switch. |
| `range_yalms` | `15` | A guest leaves when they are farther than this. |
| `timeout_seconds` | `300` | A guest added by name, with no distance, leaves after this much silence. `0` never. |
| `max_active` | `3` | Cap on guests at once. |
| `generic_enabled` | `true` | Unknown NPCs use `squad/guests/_generic.json`. |
| `greet_on_join` | `true` | A special guest may greet you when they join. |
| `chime_chance` | `30` | Guest chime-in chance. |
| `w_guest` | `0.2` | Memory weight of a guest line. |
| `w_guest_with_player` | `0.35` | Weight when you took part, unless the sheet has `"story": true` (then it weighs like a reply to you). |

## packs

| Key | Default | Meaning |
|---|---|---|
| `altonis` | `auto` | `auto` detects the Kingdom of Altonis mod, `on` always loads the pack, `off` never loads it. |
| `install_root` | `""` | Your XI Forever folder. Empty: walk up from the addon until a folder contains both `server` and `Ashita`. |

Detection reads files. It does not write them. Markers are listed in `packs/altonis/pack.json`. If the folder cannot be found, seeing "Port Altonis" or talking to Moogli or Nomadi turns the pack on for that session. `off` blocks that fallback.

## forever_sync

Reads XI Forever's launcher files. It does not open the database and it does not write those files. Your extra fields (interests, style, callouts, talk nudges) live in `squad/overlay/` and are put back on top after every sync.

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | `false` stops sync. |
| `character` | `""` | Empty or `auto`: the newest `backups/squads/auto/<Name>/*.xisquad`. A name pins that character's folder. |
| `path` | `""` | Optional file or folder of generic JSON or Lua, instead of the real layout. Empty uses auto-detect. |
| `native_ai_chat` | `auto` | `auto` reads `rates.json` `squad_chat` (and notices `squad_chat.py`). `on` or `off` forces it. `squad_chat_written` true does not turn this off: canned lines are still Forever's party chat. |
| `respect_native_ai_chat` | `true` | When Forever owns party chat, this pack does not put a squad mate in party (replies, idle, emotes, skillchain callouts, scene lines from mates). Guest say-lines, narration, and the linkshell still go out. A mate's party or say line is remembered and not treated as you talking. |
| `talk_scale` | `50` | Forever stores talkativeness as about 0.2 to 3.0. The bridge does `value * talk_scale`, clamped to 0-100. 1.0 becomes 50. 0.2 becomes 10. 3.0 becomes 100. |

Not in the shipped file, applied when missing:

| Key | Default | Meaning |
|---|---|---|
| `mates_dir` | `squad-chat/mates` | Personality JSON. Files in `mates/mine/` win. |
| `greetings_file` | `squad-data/squad_greetings_user.json` | Greeting lines. Tokens `{master}` `{zone}` `{job}` are filled. Anything still in braces is removed. |
| `backup_dir` | `backups/squads/auto` | Launcher squad backups. |
| `rates_file` | `rates.json` | `squad_chat` true/false is Forever's own AI chat. |
| `poll_seconds` | `15` | How often to notice a changed file. |
| `native_dedupe_seconds` | `25` | Window for "Forever already said this". |
| `native_ambient` | `defer` | `defer` holds ambient, idle, and event lines while native chat is on. Replies and callouts still happen. |
| `native_process` | `squad_chat.py` | Optional process name, best-effort, read-only. |
| `create_missing` | `true` | A mate who exists in Forever but not as a sheet gets one. |
| `greetings_as_lines` | `true` | Use Forever's greeting text for level, KO, and called. |
| `auto_detect` | `true` | Search the install for the files above. |
| `mapping` | `{}` | Extra key names for a generic JSON or Lua dump. See `DEFAULT_MAPPING` in `forever_sync.py`. |

## emotes

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | `/sc emotes on` and `off`. |
| `reply_style` | `both` | `text` (a spoken line), `emote` (a fake emote such as `Kade waves back.`), or `both`. |
| `cooldown_seconds` | `8` | Per mate. |
| `emote_line_chance` | `60` | When style is `both`, the percent chance of the extra emote line. |

## implicit_address

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | One summoned mate: a party or say line with no name is said to them. |
| `followup_seconds` | `45` | A nameless line soon after you talked to a mate still goes to that mate. |
| `group_second_reply_chance` | `40` | With two or more mates, a greeting or a question can get a second reply. |

Group words (y'all, everyone, you two, and the rest of the list in `talekeeper.py`) skip this and use `group_chain` instead. Lines that start with `!` or `/` are ignored.

## group_chain

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | The Tale Keeper plans who answers a group line, and in what order. |
| `max_extra_exchanges` | `1` | After the first round, the first speaker may answer the last one this many extra times. `0` disables that. |
| `extra_chance` | `35` | Percent chance of that extra exchange. Not used in battle. |
| `gap_min_seconds` | `1.5` | Shortest pause between chain lines. |
| `gap_max_seconds` | `4.0` | Longest pause. |

In battle the chain is at most two speakers and there is no extra exchange.

## camp

Talk inside the Mog Tent (Mog Tent mod 0.2.6 or newer).

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Camp talk on or off. Same as `/sc camp on|off`. |
| `sit_seconds` | `[60, 90]` | Seconds between small talk while you `/sit`. |
| `stand_seconds` | `[120, 180]` | The same while you stand inside. |
| `heal_seconds` | `[280, 320]` | The same while you `/heal`. One quiet line at a time. |
| `moment_cooldown_seconds` | `45` | Least time between remarks on camp moments. |

The three ranges scale with `idle_chatter_seconds` (300 = as written, 600 = half as often). `0` there turns small talk off in the tent too.

## talekeeper

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | The director picks ambient topics. Off: topics fall back to the speaker's interests. |
| `player_story_share` | `0.35` | When you have written story, this fraction of ambient topics comes from it. During a scene the share is at least 0.60. The rest is split zone 50 / mission 30 / interest 20, skipping any source that has nothing to say. |

With no story written, there is no player-story slice. The same 50 / 30 / 20 split is used on its own.
