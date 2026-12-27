# SWAT+ versions

swatplus-bmi patches a specific SWAT+ release. A version is supported only if
it has a folder in `patches/` and passes the full test suite. `build.sh`
refuses any other version.

| SWAT+ | Released | Status | Tested on |
|---|---|---|---|
| 62.0.1 | 2026-10-19 | **Supported** | CI on every push: Ubuntu (gfortran from apt), macOS 15 (Homebrew gcc) and Windows (MSYS2 UCRT64 gfortran; every build with `patches/62.0.1/windows/`). Locally: macOS 14 arm64, gfortran 16.1. |
| main | rolling | Watched: built and tested nightly with the 62.0.1 patch, as an early warning. Not supported. | nightly build |
| 62.0.0 | 2026-06-18 | Not supported: the patch doesn't apply (`time_control.f90` differs) | — |
| 61.x and earlier | 2024–2026 | Not supported: no water allocation places of use, and the patch doesn't apply | — |

Checked Nov 4, 2026: the patch applies unchanged to SWAT+ main as of commit
6f51536 (Oct 16, 2026). `time_control.f90`, `command.f90` and `main.f90.in`
are identical to 62.0.1 there. Checked again Nov 6 with the `hru_control.f90`
hook (0.4.0): it applies there too. Checked again Nov 7 with the two chemistry hooks (0.5.0), and Nov 9 with the
groundwater-into-soil hooks in `swr_percmain`, `nut_nlch` and `nut_solp` (0.7.0). Nov 24 (0.14.0): the
`actions.f90` and `wet_irrp.f90` hooks, the place of use fix (`0002-wallo-withdraw-duty.patch`) and the channel
irrigation fix (`0003-irrigate-channel-tot-stor.patch`) apply there too; 6f51536 is the commit 62.0.1 is tagged on.
Nov 25 (0.15.0): the second `hru_control.f90` hook (irrigation applied from outside), checked against 62.0.1.
Nov 27 (0.16.0): the `et_act.f90` hook (the soil cover of soil evaporation), checked against 62.0.1.
Nov 27 (0.17.0): the `swr_satexcess.f90` hook (the saturation excess), the held-layer hook in `swr_percmain.f90`'s layer loop, and the groundwater inflow moved to `hru_control.f90`, checked against 62.0.1.
Nov 27 (0.18.0): the opt-in routing fix (`0004-muskingum-daily-opt-in.patch`, in `ch_rtmusk.f90` and `sd_channel_control3.f90`), checked against 62.0.1.

## How SWAT+ versions work

SWAT+ numbers its releases by model revision (the "Revision" line in
`simulation.out`), not semantic versioning: the 60.x series came before 61.x,
and 62 is the current series. Full releases are infrequent: 61.0.1 (Jul 2024),
61.0.2 (Aug 2024), 62.0.0 (Jun 2026), 62.0.1 (Oct 2026). Between them the
SWAT+ team tags prereleases (twelve 61.0.2.x tags, Nov 2024 to Jan 2026),
and the main branch takes merged pull requests continuously.

## Policy

- Each supported release gets its own `patches/<tag>/` folder. A new SWAT+
  release is added when the patch is moved onto it and the full suite
  passes, including the byte-for-byte comparisons with stock SWAT+.
- Only full releases are supported, not prereleases or main.
- The nightly build tests main with the newest supported patch. When it
  fails, a new SWAT+ release is likely to need a new patch.
- An older release stays supported as long as its patch still builds and
  passes. It isn't fixed for new features.
- If the exchange mode is merged into SWAT+ itself, the patch is no longer
  needed from that release on, and this table records which SWAT+ release
  has it built in.

## What has been proven, and on which projects

`tests/test_faithful.py` and the rest of the suite (docs/design.md, What the tests prove). With
nothing set, every output file must match a stock run byte for byte however the run is driven:
stepped while reading every variable every day, in uneven chunks, branched partway through a
year, and saved and loaded there. One column is left out: `cons_bmix` in `hru_carbvars.txt`,
which stock SWAT+ 62.0.1 prints from memory it never sets for layers below the mixing depth
(docs/design.md, Found in SWAT+ 62.0.1, item 16); `tests/test_unset_memory.py` shows it's the
only output on the test projects that does. Two SWAT+ bugs are patched (0.14.0), so a project they touch
differs from stock 62.0.1: places of use on several channels, or several on one, and irrigation from a channel
(docs/design.md, Patches that fix SWAT+). The test projects as shipped have at most one place of use, on the
first point of diversion, and irrigate from no channel, so the fixes leave them as they were.

| Project | What it has | Checked (SWAT+ 62.0.1, macOS 14 arm64, Nov 6, 2026) |
|---|---|---|
| Osu_1hru (SWAT+ refdata) | 1 HRU, 1 channel, 1 aquifer, 2010–2023 | every mode, daily printing; also with a daily point source (with nitrate and phosphorus), a water allocation user, and outputs in an `out_path` folder; setting SWAT+'s own point source flow and loads, demand and soil layer temperatures back every day; weather records set as a series, day by day, again before they're read, and across a branch, a save and a load, each byte for byte the run on rewritten weather files; groundwater set into the soil layers, read back, printed as `gwsoilq` and closing over the run, and carried across a branch, a save and a load; every refusal; every kind of set on the bounds-checked build; places of use sharing a point of diversion and on a later one (the place of use fix, 0.14.0); its paddy irrigated from its channel, by a decision table and by a scheduled `irrp`, the channel losing what it gives (the channel irrigation fix), read every day and byte for byte with the exchange build run as a program; and from a reservoir, byte for byte with stock (0.14.0); made upland (no paddy, the agrl land use), two years, irrigation applied from outside: nothing or 0 set byte for byte with stock, water, runoff, nitrate and P read back, printed and closing, added to a decision table's on its days, a paddy refused, every refusal, on the bounds-checked build, and across a branch, a save and a load (0.15.0); made an evergreen forest growing from the start, two years, the soil cover: nothing set and SWAT+'s own cover set back every day byte for byte with stock, the cover rebuilt to the bit from the reads, a set on one day, under snow, and a leaves-and-residue rule every day with the water balance closing, every refusal, on the bounds-checked build, and across a branch, a save and a load (0.16.0); the same forest, two years, a water table: nothing held or flags of 0 every day byte for byte with stock, the groundwater inflow before the day's curve number, held layers not draining, filled by the inflow first and recharging only when full, a whole held profile running off as saturation excess, a release draining, `held_lateral` both ways, the water balance closing every day, every refusal, on the bounds-checked build, and across a branch, a save and a load (0.17.0); with Muskingum routing (`rte_cha` 1), the routing fix off byte for byte with stock, stepped, branched, saved and loaded, and on with `rte_cha` 0 or an hourly step byte for byte with stock; on, a day's pulse delayed by the channel's K (doubling with Manning's n), the channel's water balance closing, and the setting carried across a branch, a save and a load (0.18.0); a share of the channel's outflow taken (0, 0.5, 1): taken as set, the outflow short by exactly that, SWAT+'s printed channel balance closing with it as seepage, a groundwater loss coming from what is left, nitrate, phosphorus and salt taken in the same share, 0 every day byte for byte with stock, every refusal, on the bounds-checked build, and across a save and a load (0.21.0); the point source carrying every field of its daily record, the rest of the record (sediment and its size classes, organic N and P, ammonium, nitrite, chlorophyll a, CBOD, dissolved oxygen) read against the recall file and `recall_day.txt`, a set on one day printed in `recall_day.txt` and reaching the channel's inflow (`<field>_in` in `channel_sd_day.txt`) that day only, nothing set and SWAT+'s own set back every day byte for byte with stock, every refusal, on the bounds-checked build, and across a save and a load, with a 0.21 state loading (0.22.0); a land use change (`rice140_lum` to `gras_lum`) and an HRU area change (`hru_fr_update`, basin fraction 1 to 0.4) scheduled on dates in `scen_lu.dtl`: the HRU's area read every day following the change, the output changed only from the land use change on, and a state saved before both and loaded carrying on through them byte for byte with the unbroken run and stock (0.22.0); a channel's sediment budget with a sediment point source, as it is and routed by Muskingum with slow seepage, and with an outflow share and a loss set: closing every day, against `sd_chanbud_day.txt` and `channel_sdmorph_day.txt`, read byte for byte with stock, across a save and a load, and on the bounds-checked build (0.22.0); its channel seeping 0.05 mm/hr with a month's dry spell before a 180 mm storm, the channel surface fix: off (unset or `"swat"`) byte for byte with stock with `rte_cha` 0 and 1, stock's printed balance finding the channel's rain made on the days a dry channel fills, on (with `rte_cha` 1, routing fix off and on, and 0) every day's channel and floodplain balance closing with no rain or evaporation, the HRUs and aquifer as stock, and the setting carried across a branch, a save and a load, with a 0.22 state loading as stock (0.23.0); made an evergreen forest again, two years, the daily curve number: nothing set and SWAT+'s own set back every day byte for byte with stock, the read the printed `cn` and bounded by `smx`, a set taken for that day's runoff and after it carrying on only through the soil, on a dry day changing only the printed `cn`, the water balance closing with a set every day, the effective precipitation the water the curve number splits, the paddy as it ships changing nothing, every refusal and a set lasting one day, a set refused under Green-Ampt, a set every day on the bounds-checked build, and a set carried across a branch, a save and a load, with a 0.23 state loading with none set (0.24.0); a withdrawal that keeps a pass-by flow: the volume an untouched copy's flow the same day allows, every day, at five settings, after a share and a loss, SWAT+'s printed channel balance and the sediment and salt budgets closing with it, nitrate and phosphorus taken in the same part as the water, two intakes on one river with a second channel added below the first (also with land draining to it), nothing withdrawn byte for byte with stock, every refusal, on the bounds-checked build, and across a save and a load, with a 0.27 state loading with nothing set (0.28.0) |
| Osu_1hru with salts (`tests/salts.py`) | the eight salt ions and a placeholder pesticide, no aquifer and no point source (what stock 62.0.1's salt module can run) | every mode; saved locals; salt reads against `channel_salt_day.txt`; a gain's salt and a loss's, with the channel's salt balance closing every day (Nov 7, 2026) |
| Ames_sub1 (SWAT+ refdata) | 12 HRUs, crop management, 1975–2020 | stepped and reading everything, save and load, saved locals (`-m full`); HRU water read against `hru_wb_day.txt` HRU by HRU, and groundwater set into one layer of one HRU changing only that HRU's output (1975) |
| A study's basin build (on the NextGen hydrofabric) | 2,371 HRUs (11,383 soil layers), 35 channels, 35 aquifers, 3 reservoirs, 2001–2005 | every mode, reading every variable every day (`$SWATPLUS_BMI_PROJECTS`), again with 0.5.0's chemistry variables on Nov 7; a soil-temperature hold, run by the study |

Not yet covered by any project: gwflow (refused for branching and saving when it reads a file a
day at a time), salts with aquifers or point sources (stock 62.0.1 can't run them), other
constituents, pesticide applications, sub-daily routing, and saved states
moved between platforms. Run a project of your own through the same checks with
`SWATPLUS_BMI_PROJECTS=/path/to/TxtInOut uv run pytest tests/test_faithful.py`.
