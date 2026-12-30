# swatplus-bmi's fixes to SWAT+

Where to go when SWAT+ changes. swatplus-bmi builds SWAT+ from a tagged release plus patches, kept in two folders
per release:

- `patches/<tag>/exchange/`: the wrapper's own changes, the exchange hooks. They add pauses, reads and inputs and
  change nothing SWAT+ computes, except 0009, an option (`channel_routing = "hourly"`) that is off unless a run asks.
- `patches/<tag>/fixes/`: fixes to SWAT+ itself, one patch per bug. Each is listed below with the bug, its upstream
  report, how it's turned on, its tests and when it goes.

`build.sh` applies both folders as one sequence, in the order of their numbers (a patch's number says what it
applies on top of), after `patches/<tag>/carried-locals.toml` and the generated reads and state serializer. The stock
build (`--stock`) takes none of them. The fixes are not separable from the exchange: an opt-in fix's flag and its
saved-state handling live in `fortran/bmi_exchange_module.f90`, and several fixes' context lines are earlier patches'
lines (0003's `wet_irrp.f90` hunk sits next to 0001's `exch_irr_take`, 0004's `sd_channel_control3.f90` hunk next to
0001's `use` line, 0006's `ch_rtmusk.f90` hunk next to 0004's), so `fixes/` doesn't apply to stock SWAT+ alone. `patches/<tag>/windows/` is the compiler flags every Windows build takes, stock
included.

The rules for a fix (docs/design.md, Patches that fix SWAT+, and Opt-in fixes for documented SWAT+ bugs): it is tied
to a bug documented in docs/design.md, Found in SWAT+ 62.0.1, with an upstream report drafted; every change in it is
marked `swatplus-bmi`; a fix where stock gives a result a model could use is opt in, with stock (byte for byte) the
default; and it is dropped from the first SWAT+ release that fixes the bug.

## The fixes (SWAT+ 62.0.1)

| Patch | Bug (Found in SWAT+ 62.0.1) | SWAT+ code | On | Upstream report | Tests | Remove when |
|---|---|---|---|---|---|---|
| [`fixes/0002-wallo-withdraw-duty.patch`](patches/62.0.1/fixes/0002-wallo-withdraw-duty.patch) (0.14.0) | Item 21: a place of use's duty is read with a list position and a point of diversion's number, so places of use past the file's first point of diversion withdraw nothing, or a stray value | `wallo_withdraw.f90` | Always: stock reads past the end of an array | [draft](docs/upstream-issue-wallo-withdraw.md), not yet filed | `tests/test_allocation.py` (the two place of use tests) | `wallo_withdraw` reads `pou(pou_num)%pod(pod_num)%duty` |
| [`fixes/0003-irrigate-channel-tot-stor.patch`](patches/62.0.1/fixes/0003-irrigate-channel-tot-stor.patch) (0.14.0) | Item 22: irrigation from a channel cuts `ch_stor`, which the routing overwrites from `tot_stor`, so the channel never loses the water | `actions.f90`, `wet_irrp.f90` | Always: stock makes water | [draft](docs/upstream-issue-irrigate-channel.md), not yet filed | `tests/test_irrigation.py` (`test_the_channel_loses_what_it_gives`, `test_a_paddy_takes_from_its_channel`) | the irrigation's take reaches `tot_stor` |
| [`fixes/0004-muskingum-daily-opt-in.patch`](patches/62.0.1/fixes/0004-muskingum-daily-opt-in.patch) (0.18.0) | Item 29: Muskingum routing (`rte_cha` 1) on a daily step runs one step with a substep's coefficients, about 0.63 day per reach whatever K | `ch_rtmusk.f90`, `sd_channel_control3.f90` | `routing_fix = "muskingum_daily"` | [draft](docs/upstream-issue-muskingum-daily.md), not yet filed | `tests/test_routing_fix.py` | SWAT+ keeps the substeps on a daily step and counts lateral and tile flow once in `tsin` |
| [`fixes/0006-channel-surface-opt-in.patch`](patches/62.0.1/fixes/0006-channel-surface-opt-in.patch) (Unreleased) | Item 33: a channel takes rain and evaporation on its bankfull footprint, which the HRUs already cover, so the footprint's water is counted twice | `sd_channel_sediment3.f90`, `ch_rtmusk.f90` | `channel_surface = "land"` | [draft](docs/upstream-issue-channel-surface.md), not yet filed | `tests/test_channel_surface.py` | SWAT+ counts the footprint once |

An opt-in fix's TOML key is a run setting (`src/swatplus_bmi/settings.py`, `SETTINGS`, with `held_lateral` and
`channel_routing`): passed
to SWAT+ as a start option (`--routing-fix=...`, `--channel-surface=...`), read into a flag in
`fortran/bmi_exchange_module.f90` (`exch_msk_daily`, `exch_cha_land`), and saved with a state twice, in `state.bin`
and in the state folder's `settings.toml`. A branch keeps it. **A load compares the state's settings with the loading
run's config and refuses a difference**, naming each setting and both values, with the model left as it was;
`load_state(path, settings="state")` goes on with the state's. A warm start (`parameters="own"`) keeps this run's
settings, so it refuses any difference. At the saved day SWAT+ checks `state.bin`'s flags against the settings it
was started with and refuses a state run otherwise, so a load never changes a run's settings.

A state saved by 0.22 or before has no `settings.toml` and reads as stock for every setting, with a warning. If it
was in fact run otherwise (`routing_fix` on, saved by 0.18-0.22), SWAT+ refuses it; write a `settings.toml` into its
folder saying what it was run with (`routing_fix = "muskingum_daily"`) and load it again. A record without a key,
saved before the key existed, reads as stock for it.

So a fix reaches a run that starts fresh with it on, or one that loads a state saved with it on. Turning a fix on for
a study that warms up once and loads that state means warming up again with it on; loading the old state into a run
configured with the fix is refused, not silently run without it. `tests/test_state_settings.py` holds this.

**A new opt-in fix** adds its key to `SETTINGS` (stock value first, then each value's start option), its flag to
`fortran/bmi_exchange_module.f90` (the start option, `save_state`, and `read_head`: read into a local, stock for
states saved before it, and compared with the process's flag), a state version (`state_magic`), and a row above.

## Documented, not fixed

The other SWAT+ bugs found are in docs/design.md, [Found in SWAT+ 62.0.1](docs/design.md#found-in-swat-6201) (34
items, each with the code lines and how it was found), with upstream reports drafted in `docs/upstream-issue-*.md`.
Some are pinned by a test that fails when SWAT+ changes them (the aquifer withdrawal, item 3). They stay unfixed
until a study needs one.

## A new SWAT+ release

1. Make `patches/<new tag>/` with the same folders (`./build.sh --tag <new> --patch 62.0.1 --stock` tries the old
   patches on a new release first).
2. Rebase `exchange/` (0001's hooks, 0005, 0007, 0008, 0009), `carried-locals.toml` and `windows/` on the new sources first: the fixes
   sit on them.
3. Then each fix above: read the release for the bug (the code lines in its Found in item, and the upstream report's
   issue if filed). Fixed upstream: drop the patch, keep the TOML key changing nothing, point its tests at stock, and
   move its row here to a "Fixed upstream" list with the release. Not fixed: rebase the patch, in number order.
4. Build with `--stock --check --nosave` and run the whole suite, with `-m full` too: the identity tests (default
   off is stock, byte for byte), the balance tests in each fix's tests, the saved-state and run-settings tests
   (`tests/test_state.py`, `tests/test_state_settings.py`), and `tools/build_parity.py` (every file the patches
   don't touch compiles as stock's). A fix dropped because SWAT+ fixed the bug keeps its key in `SETTINGS`, so
   states recorded with it still load.
5. Read the release for the documented, unfixed bugs: mark the ones it fixes in docs/design.md, and drop their pins.
6. Update this table, COMPATIBILITY.md and the changelog.
