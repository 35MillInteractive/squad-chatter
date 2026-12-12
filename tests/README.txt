Developer tests (optional, not needed to play). Need: pip install lupa  (LuaJIT in Python), Python 3.
  e2e.py        runs the REAL squadchatter.lua (mocked Ashita API) + REAL bridge + mock Ollama
  test_logic.py weights, decay, summaries, nudges, scenes, Ollama-down hints
Each test finds the addon at ../squadchatter (next to this folder). Run them all with: python tests/run_tests.py
  test_v2_logic.py / e2e_v2.py   v2 features (styles, guests)
  test_v3_sc.py   skillchain data (relic/mythic table), 0x028 decoding with mock packets, callout engine
  test_v3_ls.py   linkshell archetypes, recruit/kick, rate soak, no-chatter-in-combat rule
  e2e_v3.py       real Lua addon + real bridge: callouts + linkshell end to end
Build helpers for the data tables (v3work/build_sc_data.py, build_archetypes.py) are not shipped; the JSON files are the source of truth for players.
  test_v31_packs.py  content packs: detection, overrides, runtime fallback, pack-only guests/scenes/world
  test_v31_sync.py  Forever sync: real XI Forever layout, overlay, live levels, native AI chat handling
  test_v32_presence.py / test_v33_*.py   presence gating, emotes, implicit addressing
  test_v34_presence_trim.py   v3.4 PRESENT/ABSENT prompt, absent-vocative filter + regen, sentence trimming/splitting, truncation retry
  test_v34_group_chain.py     v3.4 group words override follow-up/single-mate rules, chain planning/order/caps, chain sees earlier replies
  test_v34_talekeeper.py      v3.4 zone injection, 0x056 story sampling, no-future-mission guard, player-story priority, /sc story, topic log
  test_v34_lua_story.py       v3.4 real Lua addon forwards 0x056/0x057 (deduped) and the bridge decodes them
  _v34_fixture.py             shared fixture for the v3.4 tests
Known pre-existing failures (also in v3.3): test_logic 'scenes parsed','say trigger case-insens'; test_v2_logic 'guest sheets loaded','Moogli matched its sheet'; e2e_v3 'player WS (packet 0x028) -> callout ...'.
test_v40_stepaside.py is the 4.0 check that Forever's party chat is not doubled (rates.json squad_chat / squad_chat_written, and a running squad_chat.py).
