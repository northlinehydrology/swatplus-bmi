# Changelog

Changes that matter to someone using swatplus-bmi. Versions follow semantic versioning; the
SWAT+ releases each version supports are in COMPATIBILITY.md.

## Unreleased

- **Channels routed in hours, on SWAT+'s daily step.** `channel_routing = "hourly"` in the TOML config routes each day's
  water through the channels in 24 one-hour steps and passes it from reach to reach by the hour. On a daily step each
  reach spreads the day's water over the day again, so in a basin whose streams take a day or more to reach the outlet a
  storm's peak comes out too low. Hourly rain (`swatplus_bmi.rain_hours`) says which hours a day's surface runoff
  comes in. The land computes what it did, byte for byte. A groundwater exchange, withdrawals and everything else set
  on a channel work as on a daily step. Off by default, which is stock SWAT+. A new SWAT+ executable; states saved by
  0.13 to 0.30 load.

## 0.30.0 (2026-12-28)

- **Branches and saved states in C++.** `Branch`, `SaveState` and `LoadState` do what `branch`, `save_state` and
  `load_state` do in Python: a branched or loaded run writes every output file as the unbroken run does, byte for byte,
  and a state saved by one wrapper loads in the other. A program that loads the library at run time has them as
  `bmi_model_branch`, `bmi_model_save_state` and `bmi_model_load_state`, and a grid's kind of object (`cha`, `hru`) as
  `bmi_model_grid_name`. A warm start (`parameters="own"`) is the Python wrapper's only, so far. The SWAT+ executable is
  0.28.0's.
- Fixed: `load_state` with a path that isn't a saved state, a mistyped one say, deleted the run folder before it looked for
  the state. Without `run_dir` that is the project folder. It is now refused with nothing touched, and the run goes on.

## 0.29.0 (2026-12-27)

- The C++ library gives a program that loads it at run time the names of a grid's objects (channels, HRUs, aquifers):
  `bmi_model_object_names`, beside `bmi_model_create` and `bmi_model_destroy`. The SWAT+ executable is 0.28.0's.

## 0.28.0 (2026-12-26)

- **A withdrawal that keeps a pass-by flow.** Set `channel_water__withdrawal_volume_flow_rate` for the next day, and with
  it the flow to leave, `channel_water__pass-by_volume_flow_rate`. SWAT+ takes the volume from that day's own outflow,
  no more than keeps it at the pass-by flow, which a caller deciding from the day before's flow can't. Intakes along a
  river each see what the ones above them took. Its sediment, nutrients and salt go with it
  (`channel_water_<sp>__withdrawal_mass_flow_rate`, `channel_water_sediment__withdrawal_mass_flow_rate`). Nothing set
  is stock SWAT+, byte for byte. A new SWAT+ executable; states saved by 0.13 to 0.27 load.
- Fixed: the C++ example, `cpp/examples/passby.cxx`, took more water than it was asked to. It set a share of the reach's
  outflow from the day before's flow, so on a rising river the share came to more than the demand: 187,994 m3 of 88,353
  wanted, in one run on Osu_1hru. It now sets a volume.
- The C++ example can go by today's flow: given a second copy of the project, it runs that copy each day first and never
  leaves the reach below the pass-by flow. Without one it goes by yesterday's, as before, and counts the days the river
  still ended below it (Osu_1hru, 0.001 m3/s kept and 0.002 wanted: none of 5,113 days, against 1,944).

## 0.27.0 (2026-12-26)

- A C++ wrapper, in `cpp/` ([cpp/README.md](cpp/README.md)): `swatplus_bmi::SwatPlusBmi`, a BMI 2.0 model against CSDMS's
  `bmi.hxx`, driving the same SWAT+ executable with the same config, variables and grids. It gives the Python wrapper's
  values bit for bit (`tests/test_cpp.py`) and passes CSDMS's bmi-tester, every stage. macOS and Linux, built with
  CMake; no Python at run time. Parameter changes, weather series, branching and saved states are the Python wrapper's
  only, so far. Nothing changes for Python, and the SWAT+ executable is the same.
- Fixed: `initialize` deleted whatever folder `run_dir` named before copying the project into it. With `run_dir = "."`
  beside the project, or `run_dir` the project itself, that was the project. It now replaces only a folder
  swatplus-bmi has run SWAT+ in (one with an `exchange.err`, which every earlier release leaves too) or an empty one,
  and refuses the project folder, a folder that holds it and any other folder, with nothing touched.
- Fixed: `load_state` deleted a state kept inside the run folder it was loading into. That is refused, and the run goes
  on. `save_state` and `branch` into the run folder, which copied the folder into itself, are refused too.
- Run folders can be kept inside the project: a copy of the project leaves them out. The second one used to be copied
  into itself.

## 0.26.0 (2026-12-22)

- An HRU's land use is settable: `land_surface__land-use_index`, its row in landuse.lum (1-based), read and set on
  the HRU grid, and `SwatPlusBmi.land_uses()` gives the names in that order. A set runs SWAT+'s own `lu_change`
  action at the pause, at once, on a one-row decision table: the same code a scenario table runs, so a set at the
  pause of day D gives every output file byte for byte what a `scen_lu.dtl` change on day D gives stock SWAT+. It sets
  no storage; the soil water, snow and lag stores stay where they are. Setting the land use the HRU has changes
  nothing. Refused: a value that isn't a row, a project with manure allocation, and a land use whose
  schedule has auto operations no HRU started with (stock SWAT+ crashes there, item 30), and a schedule whose auto
  operations the HRU's decision table counters don't hold (sized once from its first schedule: stock SWAT+ crashes
  the next day, item 35). Save, load and branch carry
  a set change; a set after a load is how a scenario changes land after a shared warm-up. The exchange change needs a
  rebuild. "Land use" is no longer among the scenario-only inputs.
- What a land use change drops, read on the HRU grid in kg m-2: the plants' whole mass, nitrogen and phosphorus
  (`land_vegetation__mass-per-area_density` and its `_nitrogen` and `_phosphorus`), the surface residue's nitrogen
  and phosphorus, and the fresh residue in the soil layers with its nitrogen and phosphorus
  (`soil_residue__mass-per-area_density`). Each is summed over the community's plants as SWAT+ holds them at the read,
  not from the community sums `pl_community` makes later in the day, so a read just after a set is the new
  community's. On Osu_1hru, rice to grass on May 30, 2014: the plants' 12 kg/ha and the soil layers' 39 kg/ha of
  residue go to 0 (`plant_init` reallocates them, default-initialized to 0), and the surface residue's nitrogen
  becomes grass's 0.42 x 10,000 / 10 = 420 kg/ha.
- A project with manure allocation stays refused, with the reasons in the message and docs/design.md (The land use):
  `mallo_control` runs between a scenario table and the pause, so on the day of a change it would judge manure
  demand on the old land use.

## 0.25.0 (2026-12-22)

- Renamed: the curated BMI variables follow CSDMS Standard Names, one name for one quantity across Northline's BMI
  wrappers. 112 of the 146 are renamed and 34 keep their names; docs/standard-names.md lists every variable with its
  name before. Twelve are now in the CSDMS registry, seven of them reached by a rename. For example:
  - `channel_water__volume_outflow_rate` is `channel_exit_water_x-section__volume_flow_rate`, and the inflow
    `channel_entrance_water_x-section__volume_flow_rate`.
  - `soil_water_table_surface__depth` and `soil_water_table__recharge_rate` are `soil_water_sat-zone_top__depth` and
    `soil_water_sat-zone_top__recharge_volume_flux`.
  - Rates in m s-1 end in `_volume_flux`, in m3 s-1 in `_volume_flow_rate` and in kg s-1 in `_mass_flow_rate`
    (`soil_water__percolation_volume_flux`, `channel_water__groundwater_exchange_volume_flow_rate`).
  - `point_source_water_*` and `place_of_use_water_*` are `point-source_water_*` and `place-of-use_water_*`.
  - Species and point source fields are spelled out: `channel_water_no3__mass_concentration` is
    `channel_water_nitrate-as-nitrogen__mass_concentration`, `solp` is `phosphorus~soluble`, `so4` is `sulfate`,
    `sed` is `sediment`, `cbod` is `carbonaceous-biochemical-oxygen-demand`, and so on. An aquifer's recharge mass
    takes the water's recharge object: `aquifer_water_no3__recharge_mass_rate` is
    `soil_water_sat-zone_top_nitrate-as-nitrogen__recharge_mass_flow_rate`.
  - The weather gages' daily extremes are `atmosphere_bottom_air__diurnal_max_of_temperature` and
    `atmosphere_bottom_air__diurnal_min_of_temperature`, and the wind is
    `atmosphere_bottom_air_flow__reference_height_speed`.

  The old names are gone, with no aliases. The generated reads (`<file>:<column>`) keep SWAT+'s names. The exchange
  change needs a rebuild.
- The groundwater nitrate and P into a soil layer
  (`soil_layer_water_phosphorus~soluble__groundwater_inflow_mass_flow_rate`) was described as labile P and its HRU
  total as soluble P. It is the same pool (`soil1(j)%mp(k)%lab`, which `nut_solp` leaches as soluble P), and the
  docs now say soluble P for both. Nothing in the values changed.
- Units are UDUNITS strings, as BMI's `get_var_units` asks. The printed daily columns carried SWAT+'s labels, ten of
  which UDUNITS can't read (`kgha`, `kgN`, `----`, `mj/m^2` and others), and `tons`, which UDUNITS reads as the
  U.S. short ton (907.18 kg) where SWAT+ means the metric tonne: a caller converting through UDUNITS was 9.3% low.
  `kgha` is now `kg ha-1`, `tons` is `t`, `----` is `1`, and so on (`exchange.UDUNITS`). The values are unchanged.
- Places of use, landscape units and the basin, which SWAT+ gives no location, are BMI `vector` grids (rank 1), not
  `points` with NaN coordinates.
- A set that changes nothing is taken as that instead of refused, so what `get_value` gives can be set back: NaN
  where the read is NaN (no record that day, none computed), and a constituent mass of 0 on a channel with no gain
  set, or into a soil layer with no groundwater set. Any value SWAT+ wouldn't use is still refused. The exchange
  change needs a rebuild.
- CSDMS's BMI conformance tests (bmi-tester, every stage, with its unit checks; `tools/bmi_conformance.py`) on both
  example projects, in CI on Linux, macOS and Windows and each night. bmi-tester is pinned to CSDMS's main (e2d626a),
  whose checks know BMI 2.0's `points` grids.

## 0.24.0 (2026-12-13)

- Each HRU's daily curve number can be set for the next day, a state like the soil cover:
  `land_surface_water__runoff_curve_number` (HRUs, dimensionless, in and out;
  `patches/62.0.1/exchange/0008-settable-curve-number.patch`). The hook, `exch_hru_cn`, is the line
  after `sq_dailycn` in `surface.f90`, before `sq_volq` takes the curve number for the day's runoff;
  the value set replaces SWAT+'s for that day and is printed as `hru_wb`'s `cn`. SWAT+ computes the
  curve number again each day from the profile's water, so a set carries on only through what the
  day's runoff did. Read after the day: the curve number the runoff took, set or SWAT+'s own; NaN on a
  wetland, whose surface doesn't run. Refused: a value not above 0 or above 100, and any set under
  Green-Ampt (`gampt`), which computes the curve number again in each step. For a caller's own curve
  number method, such as SWAT2012's plant-ET method (`ICN = 1`, `CNCOEF`), which SWAT+ dropped
  (`codes.bsn`'s `cn` is read and not used): setting one overrides SWAT+'s, and the study states the
  rule and why.
- A read of each HRU's `smx`, the retention at the curve number for dry conditions (CN1), the upper
  bound of `sq_dailycn`'s retention: `land_surface_water__runoff_curve_number_max_retention_depth`
  (HRUs, m, read only).
- A read of each HRU's effective precipitation for the day, `precip_eff`, the water the curve
  number splits into runoff and infiltration: rain and snowmelt less the canopy's catch, with
  run-on from upslope (`land_surface_water__effective_precipitation_rate`, HRUs, m s-1, read only;
  NaN on a wetland). `hru_wb:precip` is the day's precipitation before snow and the canopy, so on
  snow and melt days it isn't the water the curve number sees. The rest a plant-ET rule needs was
  readable already: PET, runoff (`surq_gen`, after the surface lag), lateral flow and percolation
  as curated variables, tile flow as `hru_wb:qtile`.
- All three come last in the catalog; every other variable keeps its place. With nothing set the
  exchange build is still stock, byte for byte (`tests/test_curve_number.py`).
- Saved states are `SWXSTATE-15`, carrying the curve numbers set for the next day and the saved
  day's curve number and effective precipitation; 0.23's `SWXSTATE-14` loads with none set.
- The build hash changes, so an executable built by 0.23 is refused: rebuild.

## 0.23.0 (2026-12-09)

- An opt-in fix for rain and evaporation SWAT+ 62.0.1 counts twice on a channel's footprint:
  `channel_surface = "land"` in the TOML config (`patches/62.0.1/0006-channel-surface-opt-in.patch`).
  SWAT+ puts both on a channel's bankfull width times its length, which the HRUs already cover;
  after a dry spell the doubled rain, all of it reaching the channel, can be most of a storm's
  streamflow (Rappahannock above Fredericksburg, 2002-08-28: 1.92 million m3 on the channels,
  more than the day's simulated outlet flow). With it the channel takes neither, and the
  footprint's rain and evaporation are the land's alone; the HRUs and aquifers don't change.
  `"swat"`, the default, is stock, byte for byte. A balance of a channel's printed record that
  leaves out `channel_sd`'s `precip` finds water made on the day a dry channel first fills; it is
  this rain, not the routing (docs/design.md, Found in SWAT+ 62.0.1, item 33; draft upstream
  report `docs/upstream-issue-channel-surface.md`).
- Three reads that close a channel's day, for a caller's own mass balance (Basin Ledger's channel
  books): `channel_water__transmission_loss_volume_flow_rate` (the routing's own loss, `ch_fp_wb%tl`;
  `channel_sd:seep` also holds what the exchange and the outflow share took),
  `channel_water__floodplain_volume` (`fp_stor`), and `channel_water__diversion_volume_flow_rate`
  (what water allocation took from the routed outflow; `patches/62.0.1/exchange/0007-channel-diversion-read.patch`
  brackets `wallo_control` in `sd_channel_control3`). With `channel_sd:precip` and `:evap`, every day
  of `Osu_1hru` closes to SWAT+'s 4-byte reals, a storm on the floodplain and a place of use
  included (`tests/test_channel_books.py`). Read only: the exchange build with nothing set is still
  stock, and they add no run setting. They come last in the catalog; every other keeps its place.
- Saved states are `SWXSTATE-14`, carrying the channel surface setting and the day's diversion;
  0.22's `SWXSTATE-13` loads with the surface off and no diversion read, as it ran. A warm start (`merge`) needs a state saved by this release.
- The patches for a SWAT+ release are in two folders: `patches/<tag>/exchange/`, the wrapper's own
  hooks (0001, 0005, 0007), and `patches/<tag>/fixes/`, its fixes to SWAT+ (0002, 0003, 0004, 0006).
  `build.sh` applies them as one sequence in the order of their numbers, so the build is the same.
  `SWATPLUS_FIXES.md` lists each fix with its bug, upstream report, setting, tests and removal
  condition, and what to do when SWAT+ releases a new version.
- A saved state records its run settings, the ones that change what SWAT+ computes (`held_lateral`,
  `routing_fix`, `channel_surface`), in its folder's `settings.toml`, and a load checks them: a state
  saved with other settings than the loading run's config is refused (`SettingsMismatch`, naming
  each setting and both values), with the model left as it was. `load_state(path,
  settings="state")` (and `set_state`) goes on with the state's. Before, the state's settings
  silently replaced the config's. A warm start refuses any difference. A state saved by 0.22 or
  before has no record and reads as stock for every setting, with a warning; SWAT+ refuses one
  that was run otherwise at the saved day, until a `settings.toml` written into its folder says how
  it was run. `SwatPlusBmi.settings` gives the settings a run is going on with.
- The build hash changes, so an executable built by 0.22 is refused: rebuild.

## 0.22.0 (2026-12-05)

- The rest of a point source's daily record settable, beside its flow, nitrate, soluble P and
  salt: `point_source_water_<field>__mass_flow_rate` (kg s-1) for `sed`, `orgn`, `sedp`, `nh3`,
  `no2`, `chla`, `cbod`, `dox` and the sediment's size classes `san`, `sil`, `cla`, `sag`, `lag`,
  `grv`. Each goes in the day's record SWAT+ reads it from (`recall(i)%hd(day,yr)`), converted to
  the file's units (metric tons a day for the sediment columns, kg a day for the rest), under the
  nitrate load's rules: daily recalls inside their records, not on a diversion, not negative.
  Read after the day: the recall object's hydrograph, what `recall_day.txt` prints. For runoff
  and its sediment and nutrients from outside, such as SWMM outfall loads (Basin Ledger). The
  record's temperature is left out: SWAT+ 62.0.1 replaces a channel inflow's temperature, so a
  set one would reach nothing. Opt in: with nothing set, or SWAT+'s own value set back every
  day, SWAT+ runs as stock. The new variables come last in the catalog; every other keeps its
  place.
- An HRU's area as SWAT+ holds it now, read-only: `land_surface__area` (m2). The grid's area is
  the startup one; a scenario decision table's `hru_fr_update` sets new HRU areas on a date (a
  site's land handed to another model, Basin Ledger), and this follows it. Tested with a land use
  change and an area change scheduled mid-run, including a save before them and a load carrying
  on through them byte for byte.
- A channel's sediment budget for the day just done, read-only, in kg s-1:
  `channel_water_sed__inflow_mass_rate`, `__outflow_mass_rate`,
  `__floodplain_deposition_mass_rate`, `__bed_deposition_mass_rate`, `__bank_erosion_mass_rate`,
  `__bed_erosion_mass_rate`, `__seepage_mass_rate`, `__outflow_taken_mass_rate`,
  `__groundwater_mass_exchange_rate`; and `channel_water_sed__mass` (kg), stored in the channel
  and its floodplain at the end of the day. SWAT+'s `ch_sed_bud` (`sd_chanbud_day.txt`) and
  storage, with two terms SWAT+ doesn't keep: the sediment its seepage takes from the storage,
  recorded by a new one-line hook in `ch_rtmusk` (patch 0005, which reads and changes nothing),
  and what the wrapper's outflow share and groundwater loss took. The budget closes each day; the
  bed's erosion is reported but SWAT+ 62.0.1 never adds it to the water. For Basin Ledger's
  channel sediment from SWMM sites.
- Saved states are `SWXSTATE-13`, carrying the fields set for the next day and the sediment
  the seepage and the wrapper took the day saved; 0.21's `SWXSTATE-12`
  loads with none set. A warm start (`merge`) needs a state saved by this release.
- The build hash changes, so an executable built by 0.21 is refused: rebuild.

## 0.21.0 (2026-12-04)

- A share of a channel's outflow taken out of the network, for the next day:
  `channel_water__outflow_taken_fraction` (0 to 1). After routing and water allocation, that share
  of the day's outflow leaves with the same share of its sediment, nitrate, phosphorus and salt,
  counted in the channel's seepage so SWAT+'s printed balance closes; a groundwater loss set the
  same day comes from what is left. Read after the day: `channel_water__outflow_taken_volume_rate`
  and `channel_water_<sp>__outflow_taken_mass_rate`. For a closed depression whose inflow
  recharges a groundwater model where it lies (Basin Ledger's kettles). Opt in: with nothing set,
  or 0 set every day, SWAT+ runs as stock. No new hook in SWAT+; it uses the loss's.
- Saved states are `SWXSTATE-12`, carrying what was set and taken; 0.18-0.20's `SWXSTATE-11`
  load with nothing set. A warm start (`merge`) needs a state saved by this release.
- The build hash changes, so an executable built by 0.20 is refused: rebuild.

## 0.20.0 (2026-12-03)

- Three read-only HRU outputs from SWAT+'s daily HRU water balance (`hwb_d`), beside percolation
  and ET, in m s-1: `land_surface_water__runoff_rate` (`surq_gen`), `soil_water__lateral_flow_rate`
  (`latq`) and `snowpack__melt_rate` (`snomlt`), each the day just done, what `hru_wb_day.txt`
  prints. They are the land's terms a reach heat balance mixes, read in memory instead of from
  `lsunit_wb_day.txt` (Basin Ledger's stream temperature during the run). Outputs only: SWAT+
  runs as before.
- The build hash changes, so an executable built by 0.19 is refused: rebuild.

## 0.19.0 (2026-11-29)

- A warm start with new parameters, a prototype (docs/warm-start.md): `load_state(path,
  parameters="own")` right after `initialize` keeps the model's own parameters and takes from the
  saved state what the saved run changed after its startup (its storages, plants, routing state),
  merging the saved state, the saving run's start-up and this run's start-up element by element.
  Everything SWAT+ derives from parameters while starting up is SWAT+'s own, from the new inputs.
  With the same parameters it carries on as the saved run, every output file. **Not stock SWAT+
  behavior** with new parameters: storages from one parameter set's history meet another's
  parameters (soil water above a lowered field capacity drains in the next days). It writes a
  report, `warm_start.csv`, of what came from where. A plain `load_state` is unchanged, and so are
  the state file's layout and digest.
- `exchange.unreviewed_merges(report)` lists the components a warm start took from the saved state
  where the new start-up differs that aren't reviewed in SWAT+'s source
  (`exchange.REVIEWED_MERGES`), for reading a new project's merge: a parameter SWAT+ changed during
  the saved run would keep the saved run's value. It's a tool, not an automatic warning.
- The build hash changes, so an executable built by 0.18 is refused: rebuild.

## 0.18.0 (2026-11-27)

- An opt-in fix for a confirmed SWAT+ 62.0.1 bug: Muskingum routing (`rte_cha` 1) on a daily step
  runs each day as one step with the coefficients computed for a substep, so every reach delays
  about 0.63 day whatever its K (Basin Ledger's Rappahannock study: the outlet at Fredericksburg,
  50 reaches down the median path, a month late in water year 2014). With
  `routing_fix = "muskingum_daily"` in the TOML config, SWAT+ keeps the substeps, takes the
  day's inflow once (with the substeps kept, it would count lateral and tile flow twice), routes no
  inflow on a substep with none, and gives the rating curve the substep's inflow rate
  (`patches/62.0.1/0004-muskingum-daily-opt-in.patch`; docs/design.md, Found in SWAT+ 62.0.1,
  item 29). The study's outlet is then on the observed day, with a peak of 156 m3/s against 306 and
  daily NSE 0.18, and doubling Manning's n adds a day. **Off by default**: a run that doesn't ask
  for it routes as stock, byte for byte, and with `rte_cha` 0 or a sub-daily step it changes
  nothing. To be removed when SWAT+ fixes it; the upstream report is drafted
  (`docs/upstream-issue-muskingum-daily.md`), not yet filed.
- Saved states carry the setting (`SWXSTATE-11`), so a load or a branch goes on routed as the run
  was. A state saved by 0.17 (`SWXSTATE-10`) or before still loads, with the fix off; the
  serializer's digest is unchanged, so warm-up states carry over.
- The build hash changes, so an executable built by 0.17 is refused: rebuild.

## 0.17.0 (2026-11-27)

- A water table in an HRU's soil, for a groundwater model coupled through the BMI (Basin Ledger's
  link to MODFLOW 6: in the Rappahannock study the soils over shallow water tables got 360 mm a
  year of groundwater and percolated 502 mm back down, and sat at field capacity before storms,
  so no saturation-excess runoff formed). `soil_layer__saturated_zone_flag` (HRU soil layers,
  0 or 1) holds the layers below the water table: a state, kept until set again. A held layer
  doesn't drain: its percolation is given back, and its lateral flow too unless the run's TOML
  config has `held_lateral = "swat"` (the default is `"none"`). The layer above the table
  percolates as SWAT+'s bottom layer does (times the HRU's `perco_lim`); that water fills the
  held zone, and what a full zone can't hold leaves as SWAT+'s percolation, the recharge
  (`soil_water__percolation_rate`). With the top layer held, infiltration stays in the profile
  and what it can't hold runs off as saturation excess, with no recharge. Releasing a layer
  (flag 0) lets SWAT+ drain it. Refused: a held layer above an unheld one, a value other than 0
  or 1, a project that runs gwflow. No new process: the hooks are boundary conditions on SWAT+'s
  own percolation and recharge (docs/design.md, The water table).
- **Changed for every run:** the groundwater inflow
  (`soil_layer_water__groundwater_inflow_rate`) now goes in after the day's ET and management and
  before surface runoff (`hru_control`), not after the curve number in `swr_percmain`, so the
  day's curve number sees the groundwater that came up overnight. A coupled run that sets it gets
  more runoff than with 0.16 on wet days; nothing set is still stock. In an HRU with held layers,
  the HRU's set inflow fills them, bottom up, to saturation, and none goes above the water table:
  what they can't take isn't taken. The inflow read gives what went in, and
  `soil_water__groundwater_inflow_not_taken_rate` (hru, m s-1, read only) what didn't, for the
  groundwater model to keep.
- `land_surface_water__saturation_excess_runoff_rate` (hru, m s-1, read only): the water
  `swr_satexcess` sends out of the top of the profile on the day, part of the surface runoff,
  whatever `gw_soil_flag` is. SWAT+ counts it (`satex` in `hru_wb`) only with gwflow (docs/design.md,
  Found in SWAT+ 62.0.1, item 28).
- Saved states carry the flags, the option, the day's saturation excess and what wasn't taken
  (`SWXSTATE-10`). A
  state saved by 0.16 (`SWXSTATE-9`) or before still loads, with no layer held; the serializer's
  digest is unchanged, so warm-up states carry over.
- The build hash changes, so an executable built by 0.16 is refused: rebuild. The patch is now
  twenty-two calls in thirteen SWAT+ files (`swr_satexcess.f90` added).

## 0.16.0 (2026-11-27)

- The soil cover of SWAT+'s soil evaporation can be set for an HRU's next day, the second
  settable state after soil temperature (Basin Ledger's Rappahannock study: forest ET too low).
  SWAT+ 62.0.1's `et_act.f90` scales the day's potential soil evaporation by
  `eaj = Exp(-5e-5 * (cover + 0.1))` (0.5 under snow), with `cover` the plant community's
  above-ground mass plus the surface residue, wood included, so a mature forest's soil hardly
  evaporates in any season. `soil_surface_cover__mass-per-area_density` (hru, kg m-2) replaces
  `cover` for that day, in a hook right after SWAT+ computes it (`exch_hru_cover`); read after
  the day, it is the cover used, set or SWAT+'s own, and NaN on a day `et_act` computed none (the
  canopy's storage took the whole PET), when a set cover isn't used either. Under snow, and on a
  wetland with water, SWAT+'s soil evaporation doesn't use the cover, so a set one changes
  nothing there. Refused: a negative value. No new science: the rule for a better cover is the
  caller's, and with nothing set, or SWAT+'s own cover set back every day, the output is stock's,
  byte for byte.
- Three reads of what SWAT+ makes the cover from, hru, kg m-2:
  `land_vegetation__above-ground_mass-per-area_density` and
  `land_vegetation_leaf__mass-per-area_density` (`pl_mass(j)%ab_gr_com`, `%leaf_com`), the
  community's masses as SWAT+ last summed them, and `land_surface_residue__mass-per-area_density`
  (`rsd_tot`, `residue` in `hru_pw`). The above-ground mass plus the residue read at a pause is
  the next day's cover, to the bit, unless that day's decision tables change it first. SWAT+
  marks no plant as a tree (its tree logic keys on `perennial`, which takes in perennial grasses),
  so no tree flag is exposed: a study knows its forest HRUs from its own land use.
- Found and documented, not patched (docs/design.md, Found in SWAT+ 62.0.1, items 26 and 27):
  the soil cover counts wood; and the first day's cover is the residue alone, since SWAT+ sums the
  community's masses (`pl_community`) after `et_act` and not before the first day.
- Saved states carry the cover set and the day's cover used (`SWXSTATE-9`). A state saved by 0.15
  (`SWXSTATE-8`), 0.14 or 0.13 still loads, with none set; SWAT+'s own variables are saved in the
  same layout, and the serializer's digest is unchanged, so warm-up states carry over.
- The build hash changes (the exchange patch and module), so an executable built by 0.15 is
  refused: rebuild with `swatplus-bmi build`, or install the wheel with SWAT+ inside. The patch
  is now twenty calls in twelve SWAT+ files (`et_act.f90` added).

## 0.15.0 (2026-11-26)

- Irrigation can be applied to an HRU from outside SWAT+, for a study's reported irrigators or
  estimated unreported irrigation (Basin Ledger's request 9). Four inputs on the hru grid, each
  set for the next day and read after it as what went in (0 on other days):
  `land_irrigation_water__infiltration_volume_flow_rate` and
  `land_irrigation_water__runoff_volume_flow_rate` (m3 s-1), the water that enters the soil and
  the water that runs off, and `land_irrigation_water_no3__mass_flow_rate` and
  `land_irrigation_water_solp__mass_flow_rate` (kg s-1), the nitrate (N) and soluble P it
  carries. A hook right after the day's management operations (`exch_hru_irr`,
  `hru_control.f90`) adds them to SWAT+'s own irrigation for the day, where SWAT+ puts it: the
  water on `irrig(j)%applied`, which enters the soil, prints as `irr` in `hru_wb`, counts in the
  year's irrigation decision tables test (`irr_yr`) and in `land_irrigation_water__volume_flow_rate`;
  the runoff on `irrig(j)%runoff`, which joins the day's surface runoff; either restarts the days
  since the last irrigation; the nitrate and P into the top soil layer, as fertilizer's go. A
  decision table's or a scheduled irrigation the same day adds to the set water, and the set
  water to it. No new science: with nothing set, or 0 set, SWAT+'s output is stock's, byte for
  byte.
- Refused: a negative value, an HRU of no area, a wetland or paddy HRU (SWAT+ irrigates its ponded
  water, and its own paddy irrigation replaces the day's), and a nitrate or P mass with no water
  set into that HRU's soil.
- Found and documented, not patched (docs/design.md, Found in SWAT+ 62.0.1, items 24 and 25): on a
  day with rain, SWAT+ 62.0.1 takes an irrigation's runoff, its own or set, out of the rain's
  infiltration (`precip_eff - surfq`), so the runoff adds water to the HRU only by what exceeds
  that; and an upland HRU's irrigation brings no nitrate (`irr.ops`' `no3_ppm` reaches only a
  paddy's ponded water), and `hru_nb` has no column for irrigation's nutrients. SWAT+ prints an
  irrigation's runoff in `surq_cont`, not in `irr`.
- Saved states carry what is set and what went in (`SWXSTATE-8`). A state saved by 0.14
  (`SWXSTATE-7`) or 0.13 (`SWXSTATE-6`) still loads, with nothing set; SWAT+'s own variables are
  saved in the same layout, and the serializer's digest is unchanged, so warm-up states carry over.
- The build hash changes (the exchange patch and module), so an executable built by 0.14 is
  refused: rebuild with `swatplus-bmi build`, or install the wheel with SWAT+ inside. The
  README's count of the patch's calls was stale: nineteen calls in eleven SWAT+ files.

## 0.14.0 (2026-11-25)

- Places of use on any channel, and several on one, now withdraw their own demand. SWAT+ 62.0.1's
  `wallo_withdraw.f90` sized a place of use's withdrawal from `pou(ipou)%pod(ipod)%duty`, with `ipou` its
  position in its point of diversion's list and `ipod` the point of diversion's number, where
  `pou(pou_num)%pod(pod_num)%duty` is meant. Places of use sharing a point of diversion took each other's
  demands (one over its own), and one on any point of diversion but the file's first read past the end of its
  list and withdrew nothing, or a stray value; since a channel has one point of diversion, places of use
  worked on one channel only (Basin Ledger's Rappahannock study: 8 of 9 intakes got nothing). The fix
  computes the two numbers first and indexes the duty by them, four lines, in its own patch,
  `patches/62.0.1/0002-wallo-withdraw-duty.patch`, applied after the exchange patch.
  **Why patched, not only documented**, as the aquifer withdrawal bug is: stock 62.0.1 has no result to stay
  faithful to here (what a place of use past the first channel withdraws is whatever memory lies past its
  array), and without the fix water allocation can't serve more than one channel. A project with one place
  of use on the file's first point of diversion runs as before, so every stock comparison still holds; one
  with places of use on several channels, or several on one, now differs from stock 62.0.1 by the fix. The
  stock build stays unpatched. Two tests on Osu_1hru (`tests/test_allocation.py`) fail without it. Draft
  SWAT+ issue: `docs/upstream-issue-wallo-withdraw.md`, which also lists related faults left as they are
  (compensation's arguments, `fin`'s loop index, `poud_met`'s `deliv`, the `irr` place of use type).

- What SWAT+'s irrigation takes from its channels and reservoirs, read-only, m3 s-1, for the day just done:
  `channel_water__irrigation_withdrawal_volume_flow_rate` by channel,
  `reservoir_water__irrigation_withdrawal_volume_flow_rate` by reservoir, and
  `land_irrigation_water__withdrawal_volume_flow_rate` by HRU. SWAT+ doesn't keep its irrigation by source, so a
  hook (`exch_irr_take`) adds up what each `irrigate` action (`actions.f90`) and each day of a paddy's
  scheduled irrigation (`irrp`, `wet_irrp.f90`) takes from a channel (`cha`, `sdc`) or a reservoir (`res`),
  `irrig(j)%water%flo`, where it takes it. The hooks only read: an irrigated project stepped while reading them
  writes what the exchange build run as a program writes, byte for byte, and one irrigating from a reservoir
  writes stock SWAT+'s output. The sources' total is the HRUs' total each day, and an HRU's withdrawal less
  `land_irrigation_water__volume_flow_rate` is its application's loss. An `irrigate` action gives all or
  nothing, so a day its source held too little reads 0; a paddy's `irrp` takes what it asks for, up to 99% of
  what the source holds. Not counted: water from an aquifer or from outside. Saved states carry the sums
  (`SWXSTATE-7`).
- A state saved by 0.13 (`SWXSTATE-6`) still loads: 0.14 adds only the withdrawal sums to a state, and they
  load as zero (SWAT+'s own variables are saved in the same layout; the serializer's digest is unchanged).
  So a study's warm-up states carry over without a new warm-up. One thing such a state can't hold: what the
  saved day's decision tables took from a channel or reservoir before the pause, so on that day the
  withdrawal reads miss it, and that day's channel take routes as 0.13 left it. A state from 0.13 is
  otherwise exactly the state 0.14 would load (`tests/test_state.py`; also checked on a 0.13.1 Rappahannock
  state). Older states are refused, as before.
- Irrigation from a channel takes the water out of the channel, which stock SWAT+ 62.0.1 doesn't. Its
  `irrigate` action from `cha`/`sdc` (`actions.f90`), and a paddy's `irrp` from a channel (`wet_irrp.f90`),
  cut the channel's `ch_stor`, but `ch_rtmusk.f90` routes from `tot_stor`, carried from the end of the day
  before, and then sets `ch_stor` from it again. So the channel never lost the water: its outflow and storage
  were what they'd be with no irrigation, and the field's water came from nowhere. The fix sets
  `tot_stor = ch_stor + fp_stor` right after the cut, as `ch_rtmusk` does at the end of each day (two lines,
  `fp_stor` untouched), in its own patch, `patches/62.0.1/0003-irrigate-channel-tot-stor.patch`.
  **Why patched, not only documented:** what stock gives here is water from nowhere, which no water balance
  can carry: a coupled model counting the channel's withdrawal on its outflow side takes it out twice, and one
  that doesn't has a basin gaining water. With the fix the channel's outflow and storage drop by exactly what
  was taken, day by day, until the field's return reaches it (`tests/test_irrigation.py`, for an action and
  for a paddy). Reservoirs and aquifers were right and are unchanged. A project that irrigates from a channel
  now differs from stock 62.0.1 by the fix; the test projects as shipped don't (Osu_1hru's paddy irrigates
  from outside), so every stock comparison still holds. The stock build stays unpatched. Draft SWAT+ issue:
  `docs/upstream-issue-irrigate-channel.md`.
- Found while testing the paddy's reads, and documented, not patched: in SWAT+ 62.0.1 a paddy's `irrp`
  applies water only on the operation's own day. `time_control.f90` zeroes `irrig(:)%eff` every day and only
  the operation sets it, so on later days `wet_irrp` takes its water from its source and applies none of it
  (a test pins it; noted in the draft issue). With the channel fix, such a withdrawal from a channel now
  leaves the channel, where stock took it from nowhere and lost it.
- The build hash changes (the patches and the exchange module), so an executable built by 0.13 is refused:
  rebuild with `swatplus-bmi build`, or install the wheel with SWAT+ inside. A warm-up run by 0.13 ran without
  the two fixes (places of use past the first channel withdrew nothing; irrigation from a channel took no
  water from it), so its state carries that history.

## 0.13.1 (2026-11-16)

- `pip install swatplus-bmi` is all it takes on Windows x86-64 (an ARM PC with an x86-64 Python too), macOS 15 or
  later on Apple silicon and Linux x86-64:
  each has a wheel with SWAT+ 62.0.1's exchange-mode executable inside, built from the release's sources on that
  platform and run installed alone before it's published (`hatch_build.py`, `tools/wheel_tag.py`,
  `tools/check_wheel.py`). The wrapper finds it in the package (`_bin/`) after `$SWATPLUS_EXCHANGE` and a source
  checkout's `bin/`, before a `swatplus-bmi build`. Other platforms get the package without it, as before.
- The macOS wheel with SWAT+ inside is built on macOS 15 (GitHub has retired its macOS 14 runners, which stopped
  0.13.0's release before anything was published), so it runs on macOS 15 or later; older Macs get the package
  without it and `swatplus-bmi build`, as before.

## 0.13.0 (2026-11-16; tagged, never published)

Its release stopped before anything was published: GitHub has retired the macOS 14 runner it built the Mac wheel on.
0.13.1 is the same with the Mac wheel built on macOS 15.

## 0.12.0 (2026-11-16)

- Windows. Exchange mode runs there, built with MSYS2's gfortran (`swatplus-bmi build` from
  PowerShell with MSYS2's folders on PATH, or `build.sh` in its UCRT64 shell); the full suite
  runs on windows-latest in CI. The C helper is compiled everywhere, its descriptors binary on
  Windows, and replies are written through it on every platform, so `/dev/stdout` isn't needed.
  A branch on Windows is the paused state saved and loaded by a new process (no fork).
  Executables are `.exe` there, and every Windows build, stock included, takes
  `patches/62.0.1/windows/`, which gives gfortran SWAT+'s Linux and macOS release flags in
  place of its debug checks. `swatplus-bmi build` passes over WSL's bash.
- A file outside the run folder is found on Windows too, where SWAT+ writes `out_path` with `\`.

## 0.11.0 (2026-11-15)

- Reservoirs, on a new `res` grid: their volume and area at the end of the day, and the day's
  inflow, outflow, precipitation, evaporation and SWAT+'s own seepage, read-only
  (`reservoir_water__volume`, `reservoir_water_surface__area`,
  `reservoir_water__volume_inflow_rate`, `__volume_outflow_rate`,
  `__precipitation_volume_flow_rate`, `__evaporation_volume_flow_rate`,
  `__seepage_volume_flow_rate`); and `reservoir_water__groundwater_volume_exchange_rate`, set for
  the next day, positive into the reservoir, for a groundwater model's lake: a gain joins the
  day's inflow, a loss leaves after SWAT+'s seepage, no more than the reservoir holds, and is
  counted as seepage. Two hooks in `res_control.f90`. Refused with gwflow on, which computes
  reservoir seepage itself. SWAT+ keeps no stage; a coupled model turns the volume into its
  lake's stage.
- HRU irrigation, read-only on the `hru` grid, the day just done:
  `land_irrigation_water__volume_flow_rate` (m3 s-1), the water the day's irrigation put on each
  HRU from any source, what reached the soil and what ran off, as SWAT+'s water balance takes it
  in (`irr` in `hru_wb_day.txt` times the area, plus the runoff). For a coupled groundwater
  model that pumps irrigation from its wells. SWAT+ zeroes it before the pause, so the wrapper
  keeps it at the end of the day; saved states carry it, and a state saved by 0.10.0 is refused
  (`SWXSTATE-6`).

## 0.10.0 (2026-11-14)

- Arrays cross the exchange as raw 8-byte reals instead of text (protocol 6): `get` answers
  `@bin n` and the values; `setv`, `seti` and `setr` give their count, SWAT+ answers `@send`
  and the bytes follow. gfortran had written a text array to the pipe a value at a time, with a
  system call each, and in a coupled run that was most of SWAT+'s time (the Clam basin build:
  61% of a sample in `write`, two thirds of the machine in the kernel with eight runs at once).
  Measured back to back under the same load (`tools/bench_exchange.py`): the Clam build's
  16 years, reading soil layer temperatures, snow, percolation and channel flow and setting the
  temperatures back every day (39,000 values a day), 5.7 times faster (SWAT+'s kernel time 57 s
  to 0.9 s); the study's own forward run, 1.75 times; Ames_sub1, 2.3 times. Values are bit for
  bit what they were: the same 8-byte reals, and every output file still matches stock SWAT+
  (the study's run gave the same 366 files as with 0.9.0, clock stamps aside).
- `get_value_at_indices` asks SWAT+ for only those values (`geti`).
- `setr` gives the gage count, and SWAT+ refuses a command whose count is wrong before any
  values are sent, so the two ends can't fall out of step.
- `echo`, a check of the channel itself: an array sent and sent back as it was.
- `tools/bench_exchange.py` times a run that reads and sets arrays every day, with any release.
- Exchange mode needs Mac or Linux: arrays go through POSIX reads and writes in `bmi_fork.c`.
  The Windows build, never tried, now stops at startup with a message.
- An executable and a wrapper from either side of this change refuse each other (the build hash
  and the protocol number).

## 0.9.0 (2026-11-11)

- Parameters at initialize, through SWAT+'s own `calibration.cal`: `[[parameter]]` tables in
  the TOML config (name, value, change type, objects, soil layers, conditions), written into the
  run copy after the project's own rows (`swatplus_bmi.calibration`). A run is the one stock
  SWAT+ makes from the same file, byte for byte. Changes SWAT+ 62.0.1 reads but doesn't make as
  asked are refused, on evidence from `tools/audit_parameters.py`: every parameter in the
  editor's `cal_parms.cal`, as 2.2.0 and as 3.1.0 have it, tried alone on both test projects,
  and the source read where nothing moved (`docs/parameters-62.0.1.md`: of 274 rows, 91 made,
  111 not checked, 50 refused, 22 with no code).
  `check_calibration` now lists every refused change in a project's own `calibration.cal`.

## 0.8.0 (2026-11-11)

- Every column of SWAT+'s daily output records, read-only, under SWAT+'s own names and units:
  `<file>:<column>`, the column as `<file>_day.txt` heads it (`hru_wb:perc`, `aquifer:rchrg`,
  `channel_sd:flo_out`). Covers the HRU, landscape unit and basin water, nutrient, loss and
  plant records, aquifers and channels: 360 columns in 62.0.1, generated at build time from
  SWAT+'s source (`tools/gen_reads.py`). Each read is the record for the day just done, checked
  against the printed files day by day on both test projects. NaN before the first day and in
  `print.prt`'s skipped years, when SWAT+ makes no records. New grids `lsu` (landscape
  units) and `bsn` (the basin), neither with a location. Protocol 5.

## 0.7.0 (2026-11-09)

- Groundwater into the soil, the way back from a groundwater model: set
  `soil_layer_water__groundwater_inflow_rate` (m s-1, on the soil-layer grid) for the next day,
  and the water goes into those layers where SWAT+'s own groundwater model, gwflow, puts its own
  (a new hook, `exch_hru_gwsoil`, right after `gwflow_soil` in `swr_percmain`), counted as SWAT+
  counts gwflow's (`gwsoilq` in `hru_wb`). Read-only `soil_water__groundwater_inflow_rate` gives
  each HRU's total. With percolation going down, water now goes both ways between each HRU's
  soil and a groundwater model. Refused when negative and in projects that run gwflow. Tested
  on Osu_1hru (read back, printed and closing over 14 years) and Ames_sub1 (one layer of one HRU
  changes that HRU's output only). A state saved by an earlier version is refused (format
  SWXSTATE-5).
- Each HRU soil layer as SWAT+ keeps it, read-only on the soil-layer grid, for sizing and placing
  that water: `soil_layer_bottom__depth`, `soil_layer__thickness`, `soil_layer_water__depth`
  (above the wilting point; the layers add up to `soil_water__depth`),
  `soil_layer_water__wilting_point_depth`, `soil_layer_water__field_capacity_depth`,
  `soil_layer_water__saturation_depth` and `soil_layer__saturated_hydraulic_conductivity`.
  Checked against the soil file by SWAT+'s own layering rule (Osu_1hru's file layers, Ames_sub1's
  `soil_lyr_depths.sol`) and the project's awc calibration.
- Nitrate and labile phosphorus with that groundwater, per layer:
  `soil_layer_water_no3__groundwater_inflow_mass_rate` and
  `soil_layer_water_solp__groundwater_inflow_mass_rate` (kg s-1, with the layer's water set),
  added where gwflow adds its own (new hook `exch_hru_gwsoil_mass` in `nut_nlch` and `nut_solp`)
  and counted as `gwsoiln`, `gwsoilp` (`hru_nb`); read-only HRU totals
  `soil_water_no3__groundwater_inflow_mass_rate` and `soil_water_solp__groundwater_inflow_mass_rate`.
  Checked against `hru_nb_day.txt` on Osu_1hru, in bounds, and across saves and branches.
- `swatplus_bmi.project.write_weather(project, file, start, values)` writes days into a weather
  file's records (in the file's units; NaN writes SWAT+'s missing value), for the first day (two
  for precipitation) SWAT+ reads before a run first pauses. Written first days with the rest set
  through the BMI are byte for byte the run on files holding the whole series.

## 0.6.1 (2026-11-08)

- **Fixed:** finishing a branch (`finalize`, `run_to_end`) returned when the branch's replies
  closed, which can be before SWAT+ has written the last of its outputs: at exit gfortran can
  close the reply pipe before the output files, so a branch's `aquifer_aa.txt`, the basin
  summaries and its last month's and year's lines could still be unwritten when the call
  returned (seen on macOS runners, 10 times in 40). It now returns once the branch's process has
  exited. The values SWAT+ computed were never affected; only reading the files too soon.

## 0.6.0 (2026-11-08)

- Weather, set ahead into the gages' records: precipitation, maximum and minimum temperature,
  solar radiation, relative humidity and wind speed, each on a grid of its gages (`pcp`, `tmp`,
  `slr`, `hmd`, `wnd`). `set_weather(name, start, values)` writes a series of days; `set_value`
  writes the first day SWAT+ hasn't read (`first_weather_day`: the day after the coming one, or
  the day after that for precipitation, which SWAT+ reads a day ahead). A run given a series is
  byte for byte the run whose files hold it (tested on Osu_1hru, also across branches, saves and
  day-by-day sets). Protocol 4 adds `setr`.
- HRU water, read-only on the `hru` grid, each the day just done: `soil_water__percolation_rate`
  (water leaving the bottom of the soil profile, what a groundwater model takes as recharge HRU by
  HRU, where `soil_water_table__recharge_rate` gives it only per aquifer),
  `land_surface__evapotranspiration_rate`, `land_surface__potential_evapotranspiration_rate` (m
  s-1) and `soil_water__depth` (m, the profile's water above the wilting point). Read against
  `hru_wb_day.txt` every day on Osu_1hru and on Ames_sub1's 12 HRUs.

## 0.5.0 (2026-11-07)

Chemistry that travels with the water through the coupling: for each salt ion SWAT+'s salt module
simulates, and for nitrate and soluble phosphorus, what a groundwater transport model needs from
SWAT+ and gives back. With nothing set, output is still stock.

- Four variables per species (`<sp>`: the salt ions from `constituents.cs`, then `no3` and
  `solp`): `channel_water_<sp>__mass_concentration` (the day's outflow concentration, kg m-3),
  `channel_water_<sp>__groundwater_mass_exchange_rate` (kg s-1, settable with a gain),
  `aquifer_water_<sp>__recharge_mass_rate` (kg s-1) and `point_source_water_<sp>__mass_flow_rate`
  (kg s-1, settable on daily point sources, as the flow is).
- A gain's nitrate and phosphorus go with its water through the transfer hydrograph. Its salt goes
  in through a new hook, `exch_channel_in`, because SWAT+ 62.0.1 drops a transfer's salt (docs,
  Found in SWAT+ 62.0.1, item 10).
- **Fixed:** a groundwater loss took a channel's water but left its salt and other constituents
  behind, so in a project with the salt module on, every losing reach gained concentration and the
  salt balance didn't close. A loss now takes the same share of the outflow's salt and constituents
  as of its water, counted as seepage as SWAT+ counts its own (a new hook, `exch_channel_cs`).
- **Fixed:** a groundwater exchange on a channel of no length (under 1 m) was accepted and never
  used, since SWAT+ passes such a channel's inflow straight on. It's now refused.
- **Fixed:** in a project with constituents on (salts or pesticides), a gain stopped the run (a
  hang in the release build), because SWAT+ 62.0.1 never allocates a channel's transfer
  constituents. The wrapper now allocates them, zero, before putting a gain in the transfer; no
  value changes.
- **Fixed:** a loaded state started SWAT+'s lazily opened output files (the salt balance's
  `fort.508x`) again from the top. A state now lists the files open at the save, and a load opens
  any not yet open at their ends.
- **Saved locals:** `scoef` in `sd_channel_control3.f90` carries state with salts on (SWAT+ uses
  it stale on some days), so it's in `carried-locals.toml` and saved with a state.
- SWAT+ 62.0.1's salt module runs only without aquifers and point sources, and only with a
  pesticide listed; the salt variables are tested on such a project (`tests/salts.py`), and a
  salt load on a point source is refused, since SWAT+ never reads `salt_recall.rec`.
- Refused: a mass with a loss or before the day's gain, a negative mass, a load on a diversion, a
  salt load without a daily record in `salt_recall.rec`.
- The read-only error from `set_value` now says the variable is an output only (it said "only
  fluxes", which stopped being true with soil temperature in 0.4.0).
- Found in SWAT+ 62.0.1 and drafted for upstream: the salt module's allocation and call gaps, its
  stale storage coefficient and its own routing schedule for salt; an aquifer's soluble P outflow
  is the day's recharge times `minp`, not its return flow, and recharge P isn't kept; `ch_temp`'s
  groundwater term is always zero with aquifers, and its mixing divides flows in mixed units.
- A soil layer's `bmix` is never set below the mixing depth in SWAT+ 62.0.1, so the `cons_bmix`
  column of `hru_carbvars.txt` prints whatever memory held: zero in a stock run as a rule, and
  sometimes not inside Python (a nightly Ames_sub1 run on macOS). The comparisons with stock leave
  that column out, a new test runs stock SWAT+ with its memory filled with a pattern to show it's
  the only output that reads unset memory on the test projects, and the issue is drafted for
  upstream.
- The patch adds ten calls to five SWAT+ files (two new, in `sd_channel_control3.f90`). Saved
  states have a new format (`SWXSTATE-4`) with masses and loads pending for the next day.

## 0.4.0 (2026-11-06)

Settable states, starting with soil layer temperature. A state can't be set at the start of the
day like a flux, because SWAT+ computes it from yesterday's. So each settable state gets a hook
right after SWAT+ computes it and before anything uses it, which replaces that day's value. The
first is in `hru_control.f90`, after `stmp_solt`. With nothing set, output is still stock.

- `soil_layer__temperature` (degC, settable) on a new grid, `hly`: one point per HRU soil layer,
  HRU by HRU, at the HRU's location, with `get_grid_z` the layer's mid-depth (m). It's in degrees
  C, as SWAT+ keeps it, so a value read and set back is exact (tested: setting SWAT+'s own
  temperatures back every day gives stock output).
- `snowpack__liquid-equivalent_depth` (m) on a new grid, `hru`, one point per HRU.
- Bulk sets, protocol 3: `setv` sets every object on a grid in one command and `seti` the objects
  given, all or nothing. `set_value` and `set_value_at_indices` use them, so a set of 12,000 soil
  layers is one exchange, not 12,000.
- The README's example keeps frozen layers under more than 10 mm of snow-water equivalent at
  0.1 °C (SWAT+ counts 0 °C as frozen). Tried on a study's 2,371-HRU basin build (11,383 layers): basin
  January–March soil temperature went from about −7 °C to about −1 °C, and percolation from 109
  to 122 mm a year.
- docs/design.md, Setting states: what a set state means (it overrides SWAT+'s own model; SWAT+'s
  soil temperature isn't an energy balance), and what adding another state takes.
- Saved states have a new format (`SWXSTATE-3`), with set soil temperatures pending for the next
  day.

## 0.3.0 (2026-11-06)

The wrapper's claim, made exact and tested as a whole: with nothing set, every output file is
stock SWAT+'s however the run is driven; a value set changes results only through that input;
anything SWAT+ would not use as given is refused, never accepted and dropped. Fixes from an
independent review of 0.2.0.

**Changed (breaking)**

- Values cross the protocol and come out of BMI as 8-byte reals: `get_var_type` is `float64`,
  `get_var_itemsize` 8. SWAT+ keeps 4-byte reals, and converting m3/day to m3/s in 4-byte
  arithmetic changed about one value in seven by one step, so a value read and set back wasn't
  SWAT+'s own. Now it is, to the bit (tested: setting SWAT+'s own point source flow or demand
  back every day gives stock output). Protocol version 2.
- Saved states have a new format (`SWXSTATE-2`); 0.2 states are refused.

**Fixed**

- Setting a point source that isn't a daily recall (sub-daily, monthly, yearly or constant)
  wrote into the wrong place in SWAT+'s recall array, or past its end, and replied `@ok`. It is
  now refused, and so is a day outside the recall file's years, for which SWAT+ uses no flow.
- A value set and then saved was lost on loading (kept on a branch). Values set for the next day
  are now part of the saved state.
- Loading put back only the run folder's top-level files, so outputs in an `out_path` folder
  lost their earlier days. Subfolders are restored too.
- A branch or a save is refused when SWAT+ has a file open that it couldn't carry: one outside
  the run folder (an `out_path` leading out of it, which both branches would write to), or one
  partway through reading (gwflow's `chan_depth.gw` and `pond_div.gw`, read a line a day, which
  a branch would share and a load would leave at the wrong line).
- The groundwater exchange is refused with sub-daily routing, where gains and losses wouldn't
  reach the hydrograph SWAT+ routes.
- A value that isn't a finite number, or too large for a 4-byte real, is refused; so is a
  `set_value_at_indices` with more or fewer values than indices (it was cut short silently), and
  an index outside the grid. A gain under 1e-6 m3/day was dropped; any gain now counts.
- `find_executable` picks the supported release's build, and refuses to guess between several.

**Added**

- The executable carries a hash of the swatplus-bmi sources it was built from (`@build` in the
  catalog), and the wrapper refuses one built from other sources, such as a stale `bin/`.
- `build.sh --check`: the exchange build with array bounds checked, for the tests that set
  values. Every build compiles from one folder, so a SWAT+ file the patch doesn't touch
  compiles to the same object in the stock and exchange builds; `tools/build_parity.py` checks
  that in CI.
- `tests/test_faithful.py`: every way of driving a run against stock (stepped and reading
  everything, chunks, branch, save and load) on four Osu_1hru variants, including an `out_path`
  folder, and any projects in `$SWATPLUS_BMI_PROJECTS`; setting SWAT+'s own values back; a
  value set before saving; every refusal.
- In CI a missing executable or project fails a test instead of skipping it, and an
  `exchange.log` that says a file was left behind counts as a difference from stock.
- `swatplus_bmi.project.check_calibration` and `check_soils`: read-only checks for inputs SWAT+
  62.0.1 ignores or misreads without a message (a `calibration.cal` change missing from
  `cal_parms.cal`, or to `chn`; a soil misread after a blank field in `soils.sol`).
- Drafts of five SWAT+ issues for upstream (`docs/upstream-issue-*.md`): the reservoir weir
  release, a reservoir's area at the principal spillway, `chn` in `calibration.cal`, yearly
  recalls outside their record, and hru_lte's end-of-growth decision table. The patch fixes none
  of them; it reproduces SWAT+ as it is.

**Documented**

- SWAT+ takes water from outside sources, water towers and unlimited sources before it works
  out the day's demand, so those get a set demand the following day, as they get SWAT+'s own.
  The docs had said "that day only".
- What the tests prove, and on which projects (COMPATIBILITY.md: Osu_1hru, Ames_sub1 and a
  2,371-HRU study build), in place of claims that went further.
- What the patch never does: change SWAT+'s physics, inputs or outputs, even where SWAT+ looks
  wrong.

## 0.2.0 (2026-11-05)

For coupling a groundwater model (Basin Ledger's SWAT+–MODFLOW 6 link).

- `channel_water__depth` (m): each channel's water depth on SWAT+'s own rating curve at the
  day's mean outflow, for a river stage.
- `channel_water__groundwater_volume_exchange_rate` (m3/s, settable, positive into the
  channel): gains join the channel's inflow, losses come out of the day's outflow (no more than
  is there) and count as seepage, so SWAT+'s channel balance still closes. Reading it gives what
  was exchanged.
- One more call in the patch, in `sd_channel_control3.f90`, for the loss.

## 0.1.1 (2026-11-04)

- `swatplus_bmi.project.set_print` turns SWAT+'s output on by object name. Unless print.prt's
  `use_obj_labels` switch is on, SWAT+ reads the object rows by position and ignores their names,
  so an edit by hand can switch on the wrong object; `set_print` turns labels on.
- Documented that a run stopped before its last day keeps its daily output up to that day (and
  writes no yearly or average-annual summaries), with a test.

## 0.1.0 (2026-11-04)

First release, for SWAT+ 62.0.1.

- Exchange mode for SWAT+, off unless started with `--exchange`: SWAT+ pauses before each day
  and takes commands on standard input. Six calls in three SWAT+ files, one Fortran module, and
  a C helper for branching (Mac, Linux).
- Python BMI 2.0 wrapper (`SwatPlusBmi`): one-day steps, time in days since the start date, one
  grid of points per object type, CSDMS-style names.
- Reading: channel outflow, inflow and storage; aquifer storage, depth to water, outflow and
  recharge; point source flow; water allocation demand and withdrawal.
- Setting, for the next day: point source flow, water allocation demand.
- Snapshots:
  - `branch()` forks the paused process (Mac, Linux);
  - `save_state`/`load_state` and `get_state`/`set_state` work on every platform, with the
    serializer generated from SWAT+'s module declarations;
  - saved locals that carry state are listed per release and saved too.
- `swatplus-bmi build` fetches, patches and builds SWAT+ from an installed package.
- Tests against unpatched SWAT+: every output file byte for byte, every variable against SWAT+'s
  daily output, water balances, branching and saving against unbroken runs.
- Example marimo notebook (`examples/tour.py`).
