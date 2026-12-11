Developer tests (optional, not needed to play).

Need Python 3.8+ and, for the tests that load the real addon:

    pip install -r tests/requirements.txt

That installs lupa (LuaJIT inside Python). The bridge itself uses only the Python standard library.

Run everything from the repository root:

    python tests/run_tests.py

Or one file:

    python tests/test_v34_talekeeper.py

Each test copies squadchatter/ into a temp folder. The path is the squadchatter directory next to tests/, or the SQUADCHATTER_HOME environment variable.

Known pre-existing failures (do not treat these as regressions of the public packaging):

  test_logic.py       "scenes parsed", "say trigger case-insens"
                      The Port Altonis scenes now live in the Altonis content pack and stay unloaded on a vanilla install. The test still expects them in the default scene list.
  test_v2_logic.py    "guest sheets loaded", "Moogli matched its sheet"
                      Moogli and Nomadi moved into packs/altonis and are not guest sheets until that pack is on.
  e2e_v3.py           "player WS (packet 0x028) -> callout from Rinne naming Shadowstitch/Fragmentation"

tests/run_tests.py allows exactly those names and fails the run on any other failure.
The data-table build scripts mentioned in older notes are not part of this repository. The JSON files under squadchatter/data are the source of truth.
