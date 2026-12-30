# swatplus-bmi design

Nov 4, 2026. SWAT+ 62.0.1.

## Goal

Run SWAT+ one day at a time under outside control: a caller runs a day,
reads state, sets fluxes (and a few states) for the next day, and so on,
with output identical to stock SWAT+ when nothing is set. This allows same-day feedback (curtail a withdrawal when
yesterday's flow was low, pass-by flows, drawdown limits) and coupling
through BMI 2.0 (CSDMS) to other models, NextGen and eWaterCycle.

Decisions behind the design:

- **Stepping, not a batch wrapper.** A wrapper that writes inputs, runs
  SWAT+ to the end and reads outputs was rejected. One-way use (another
  model's results feeding SWAT+) is better served by writing SWAT+ input
  files directly.
- **Daily steps.** SWAT+'s sub-daily options aren't exposed. A run can route its channels in hours
  within the daily step (Channels routed in hours).
- **Fluxes, and states through hooks.** Point source flow and load, water
  allocation demand, a channel's groundwater exchange and the mass it
  carries, and irrigation applied to an HRU with its nitrate and P can be
  set, and soil layer temperature as the first state (Setting states). Storage, land
  use, soils and parameters can't; they are scenario inputs.
- **Snapshots.** A warm-up is run once and every scenario starts from it.

## Pieces

```
SWAT+ 62.0.1 (tag)  + patches/62.0.1/exchange/   the wrapper's own changes to SWAT+:
                        0001-exchange-mode       the exchange hooks: thirteen SWAT+ files
                                                 and CMakeLists.txt, 47 lines added
                        0005-channel-seepage-    a hook: the sediment SWAT+'s seepage
                             sediment            takes (item 32)
                        0007-channel-diversion-  a read: what water allocation took
                             read                from a channel
                        0008-settable-curve-     a hook: each HRU's daily curve
                             number              number can be set (The curve number)
                        0009-hourly-channel-     opt in: channels routed in hours on a
                             routing-opt-in      daily step (channel_routing)
                    + patches/62.0.1/fixes/      fixes to SWAT+ itself (SWATPLUS_FIXES.md):
                        0002-wallo-withdraw-duty places of use (item 21)
                        0003-irrigate-channel-   irrigation from a channel (item 22)
                             tot-stor
                        0004-muskingum-daily-    opt in: daily Muskingum routing
                             opt-in              (item 29; routing_fix)
                        0006-channel-surface-    opt in: rain and evaporation on a
                             opt-in              channel's footprint counted once
                                                 (item 33; channel_surface)
                      applied as one sequence, in the order of their numbers
                    + fortran/bmi_exchange_module.f90   the exchange mode
                    + fortran/bmi_fork.c                fork for branching, whole reads and
                                                        writes for arrays (Mac, Linux)
                    + bmi_state_module.f90              state serializer, generated per release
                                                        (tools/gen_serializer.py)
                    = bin/swatplus-62.0.1-exchange     (build.sh, CMake)

src/swatplus_bmi/exchange.py    the protocol: one SWAT+ process
src/swatplus_bmi/bmi.py         BMI 2.0 (bmipy) on top of it

cpp/src/exchange.cxx            the same protocol in C++
cpp/src/swatplus_bmi.cxx        BMI 2.0 (CSDMS's bmi.hxx) on top of it (cpp/README.md)
```

The Python side is a separate program. It starts SWAT+ as a child process
and talks to it over standard input and output; nothing is linked. The C++
side does the same, and neither uses the other. What both hold a copy of (the
protocol number, the units labels, the grid order, the settings) is compared
in `tests/test_cpp.py`, along with everything they return.

## Where SWAT+ pauses

The daily loop is in `time_control.f90`. The patch adds four calls there,
three in `sd_channel_control3.f90` (the channel hooks), three in
`hru_control.f90` (the soil temperature hook, irrigation applied from outside and groundwater
into the soil), one in `swr_percmain.f90` (layers held below a water table), one in
`swr_satexcess.f90` (the saturation excess), one each in `nut_nlch.f90` and `nut_solp.f90`
(the groundwater's nitrate and phosphorus), two in `res_control.f90` (the reservoir hooks), one in
`actions.f90` and two in `wet_irrp.f90` (irrigation withdrawals), one in `et_act.f90` (the soil
cover of soil evaporation), one in
`main.f90.in` and one in `command.f90`: twenty-two in thirteen files. Patches 0005, 0007 and 0008
add one in `ch_rtmusk.f90`, two in `sd_channel_control3.f90` and one in `surface.f90`. Each returns at once when exchange mode is off.

| Call | Where | What it does in exchange mode |
|---|---|---|
| `exch_open` | first line of `main` | turns the mode on if SWAT+ was started with `--exchange`; moves the console to `exchange.log` |
| `exch_start` | `time_control`, before the year loop | sends the catalog (grids, objects, variables, dates) |
| `exch_pause` | each day, after the weather, the land use decision tables and the manure allocation, **before** `wallo_start_day`, as `if (exch_pause()) cycle` | sends `@paused`, then answers commands until told to run; while a saved state is loading, skips the days before the saved one |
| `exch_apply` | each day, **after** `wallo_start_day`, before `call command` | puts values set while paused in place for this day |
| `exch_record` | `command.f90`, after the command loop, before outputs are printed | keeps the day's water allocation demand and withdrawal, which printing zeroes, the day's irrigation, and the irrigation withdrawals added up since the last record, which it then zeroes |
| `exch_irr_take` | `actions.f90`, `irrigate`, right after the action takes its water from its source; `wet_irrp.f90`, right after a paddy's scheduled irrigation takes from a channel or reservoir | adds what was taken from a channel or reservoir (`irrig(j)%water%flo`, m3) to that source's and the HRU's withdrawal for the day; only reads |
| `exch_channel_in` | `sd_channel_control3.f90`, right after the channel's incoming salt load (`hcs1`) is set | adds the salt set with the day's groundwater gain |
| `exch_channel` | `sd_channel_control3.f90`, after routing and water allocation, before the outflow is set | takes a set groundwater loss from the day's outflow, with its sediment and nutrients, and records the day's exchange |
| `exch_channel_cs` | `sd_channel_control3.f90`, after SWAT+ splits salt and constituents between outflow and storage | takes the loss's share of the outflow's salt and constituents, as seepage |
| `exch_res_in` | `res_control.f90`, right after the day's inflow is added to the reservoir | adds a set groundwater gain to the reservoir and its inflow |
| `exch_res` | `res_control.f90`, after the day's outflow, evaporation and seepage are taken, before the area is updated | takes a set groundwater loss, no more than the reservoir holds, as seepage, and keeps the day's water |
| `exch_hru_soil` | `hru_control.f90`, right after `stmp_solt` | replaces the day's soil layer temperatures that were set |
| `exch_hru_cover` | `et_act.f90`, right after the soil cover is computed (`cover = pl_mass(j)%ab_gr_com%m + pl_mass(j)%rsd_tot%m`), before `eaj` uses it | replaces the day's cover with the one set, and keeps the cover used for the read |
| `exch_hru_cn` | `surface.f90`, right after `sq_dailycn`, before `sq_volq` (patch 0008) | replaces the day's curve number (`cnday(j)`) with the one set, and keeps the one used for the read (The curve number) |
| `exch_hru_irr` | `hru_control.f90`, right after `mgt_operatn`, before `surface` | adds the irrigation set for the day to SWAT+'s own: water into the soil to `irrig(j)%applied` (and `hru(j)%irr_yr`), runoff to `irrig(j)%runoff`, nitrate and soluble P to the top soil layer |
| `exch_hru_gwsoil` | `hru_control.f90`, right after `exch_hru_irr`, before `surface` (until 0.16: in `swr_percmain.f90`, after `gwflow_soil`) | adds the groundwater set for the day to the HRU's soil layers, counted in `gwsoilq` as gwflow's is, and sums the profile's water again (`soil(j)%sw`) for the day's curve number; with held layers, fills them first (The water table) |
| `exch_hru_held` | `swr_percmain.f90`'s layer loop, right after `swr_percmicro` | a held layer gives back its percolation (and lateral flow, unless `held_lateral = "swat"`); the layer above the water table percolates as the bottom of the profile does (`perco_lim`); water percolating into a full held zone leaves as `sepbtm` (The water table) |
| `exch_hru_satex` | `swr_satexcess.f90`, where water above saturation leaves the top of the profile | adds it to the day's saturation excess for the read; only adds up |
| `exch_hru_gwsoil_mass` | `nut_nlch.f90` and `nut_solp.f90`, right after gwflow adds its groundwater's nitrate and P | adds the nitrate and soluble P set with the day's groundwater, counted in `gwsoiln`, `gwsoilp` |
| `exch_end` | `time_control`, after the year loop | sends `@ended`, then answers commands until told to finish |

The wait and the apply are split around `wallo_start_day` for two reasons.
`wallo_start_day` zeroes the previous day's water allocation totals, so
reading must happen before it. It also sets each place of use's demand for
the day from its inputs and decision tables, so setting must happen after
it, or SWAT+ would overwrite the value.

So, at a pause before day *d*:

- values read are those at the end of day *d*-1, after SWAT+'s end-of-year
  processing if *d*-1 was December 31;
- day *d*'s weather has already been read or generated;
- values set apply to day *d* only. After day *d*, SWAT+ goes back to its
  own inputs (the recall file, the water allocation rules). The one
  exception is SWAT+'s own: it takes water from outside sources, water
  towers and unlimited sources before it works out the day's demand, so
  those sources get a set demand on day *d*+1, as they get SWAT+'s own
  (Setting fluxes).

With the mode off, nothing changes (the exchange patch; the two fixes to SWAT+,
`0002-wallo-withdraw-duty.patch` for places of use and `0003-irrigate-channel-tot-stor.patch`
for irrigation from a channel, apply with the mode off too, `0004-muskingum-daily-opt-in.patch`
changes nothing unless a run asks for it: Patches that fix SWAT+; and `0005-channel-seepage-sediment.patch`
is one more exchange hook, which records and changes nothing). The test suite checks every output file,
byte for byte, against the unpatched release, with the mode off, stepped one
day at a time, read every day, branched, and saved and loaded (What the tests
prove, below, says on which projects).

## Protocol

Text lines in both directions, and arrays as raw bytes. Commands go to
SWAT+'s standard input, one per line. Replies come on standard output, one
per line, each starting with `@`. SWAT+'s own console messages go to
`exchange.log`, so standard output carries only replies: each is written
whole by `bmi_fork.c` (`swx_write_line`) on SWAT+'s own copy of standard
output, binary on Windows, where standard streams start as text (0.12.0;
until then replies went through a Fortran unit on `/dev/stdout`, which
Windows doesn't have). The Python side still writes any line without an
`@` to `exchange.log`. No sockets.

An array crosses right after the line that gives its length, as raw 8-byte
reals in the machine's byte order (both ends are on the same machine):
SWAT+ sends `@bin n` and then the n values. A command that sends an array
gives its length; SWAT+ checks the command, answers `@send` (or `@error`,
and then nothing is sent), and reads exactly that many bytes. Indices go as
4-byte 1-based integers. So a value crosses exactly as it is held, NaN
included, and a whole array costs a few system calls.

Until protocol 6 (0.10.0) arrays went as text: seventeen significant digits
per value, exact too, but gfortran wrote the record to the pipe one value at
a time, a system call each, and parsing them cost as much again. A sample of
a SWAT+ process in a coupled run (the Clam basin build, reading 12,000 soil
layer temperatures a day) found 61% of its time in those writes, and with
eight runs at once two thirds of the machine was kernel time. The bytes are
written and read by `bmi_fork.c` (`swx_write`, `swx_read`) on its own copies
of the two channels, not through Fortran units: gfortran reads an
unformatted stream from a pipe in one read call and takes a short read for
the end of the file. SWAT+ reads a command line through a Fortran unit,
which can read ahead of the line; the caller sends nothing after a command
until SWAT+ answers it, and `@send` is that answer, so the bytes are always
still in the pipe for `swx_read`.

Startup (SWAT+ to caller):

```
@hello swatplus-exchange 6
@model SWAT+ 2026-10-16        MODULAR Rev 2026.62.0.1
@build 3f9c0e...                  hash of the swatplus-bmi sources it was built from
@start 2010 1                    first year, first day of year
@days 5113                       days in the simulation
@grid cha 1                      a grid: name, number of objects
@obj cha 1 cha01 1.27328949E+02 3.55263214E+01 1.04000006E+01    grid, index, name, lon, lat, area (ha)
@grid aqu 1
@obj aqu 1 aqu001 ...
@grid rec 0
@grid pou 0
@grid hru 1
@obj hru 1 hru0001 ...
@grid hly 5                      HRU soil layers; a seventh field, the layer's mid-depth (m)
@obj hly 1 hru0001:1 1.27328949E+02 3.55263214E+01 1.04000006E+01 5.00000000E-03
(the weather gages' grids, pcp, tmp, slr, hmd and wnd)
@grid lsu 1                      landscape units; no location (NaN)
@obj lsu 1 lsu01 NaN NaN 1.04000006E+01
@grid bsn 1                      the basin; none without landscape unit elements
@obj bsn 1 Osu NaN NaN 1.04000006E+01
@var channel_exit_water_x-section__volume_flow_rate cha out m3 s-1
...
@var hru_wb:perc hru out mm      a printed daily column (generated), in SWAT+'s units
...
@ready
@paused 0 2010 1                 days done, year and day of year of the next day
```

Commands, while paused:

| Command | Reply | Meaning |
|---|---|---|
| `run [n]` | `@paused d y j` or `@ended d` | run *n* days (default 1) without pausing in between |
| `get <var>` | `@bin n`, then *n* values | one value per object on the variable's grid, in grid order |
| `geti <var> <n>`; after `@send`, *n* indices | `@bin n`, then *n* values | the values at those indices (1-based, any order, repeats allowed); refused, after the indices, if one is out of range |
| `set <var> <i> <v>` | `@ok` | object *i* (1-based) gets *v* (text, read as an 8-byte real) for the next day; refused (`@error`) when SWAT+ would not use it as given (Setting fluxes) |
| `setv <var> <n>`; after `@send`, *n* values | `@ok` | every object on the grid, in grid order, in one command; refused before `@send` unless *n* is the grid's size |
| `seti <var> <n>`; after `@send`, *n* indices, then *n* values | `@ok` | the objects given; for both, all or nothing: one refused value refuses them all, and the reply names it |
| `setr <var> <yr> <day> <n> <g>`; after `@send`, *n* x *g* values, day by day | `@ok` | weather records for *n* days from day *day* of *yr*, a value for each of the *g* gages each day, written now (Setting weather records); refused before `@send` unless *g* is the grid's size; all or nothing |
| `echo <n>`; after `@send`, *n* values | `@bin n`, then the same values | a check of the channel itself |
| `flush` | `@ok` | write out every open file's buffer |
| `branch "<new>" "<old>" "<in>" "<out>"` | `@branched pid` | fork; see Snapshots |
| `save "<file>" "<run dir>"` | `@ok` | write SWAT+'s module state at this pause, and the values set for the next day, to the file (see Snapshots); refused when an open file couldn't be carried |
| `load "<file>"` | `@restore`, later `@paused` | right after startup only: run forward to the saved day and load the state; the caller puts back the saved files and sends `restored` |
| `merge "<file>" "<start-up file>" "<report>"` | `@restore`, later `@paused` | right after startup only: a warm start with this run's parameters ([warm-start.md](warm-start.md)); writes this run's start-up state, runs forward like `load`, merges the saved state with both start-ups element by element and writes the report; the caller puts back the files the saved run wrote after its start-up |
| `finish` | (process exits 0) | run to the end without pausing and complete the outputs |
| `stop` | `@bye` | exit now; outputs stay incomplete |
| `ping` | `@ok` | |

Errors come back as `@error <message>`, and SWAT+ keeps waiting. If
standard input closes, SWAT+ stops (`error stop 3`). Exchange mode refuses
to start with soft or hard calibration on (`error stop 2`), because those
run the daily loop more than once.

## Variables

SWAT+ keeps its values in 4-byte reals. They cross the protocol, and come out
of BMI, as 8-byte reals (`float64`) in SI units; flows that SWAT+ keeps in
m3/day are converted to m3/s in 8-byte arithmetic. So a value read and set
back is SWAT+'s own 4-byte value to the bit, which 4-byte conversion didn't
give (it changed about one value in seven by one step). Names follow CSDMS Standard Names (object, then quantity).
Twelve are in the CSDMS registry (the channel's flow in and out and its
volume, the water table's depth and recharge, the precipitation, solar
radiation, humidity and wind gages, the snowpack, its melt and runoff). The others are new, built by the same rules: the registry was
last updated in 2016 and lists no aquifer, reservoir, withdrawal or water
quality names. 0.25.0 renamed 112 variables so that one quantity has one
name across Northline's BMI wrappers; docs/standard-names.md gives each
variable's name before. docs/standard-names.md
gives each name's status and the closest registry name, checked by
tests/test_standard_names.py against the registry pinned in tests/data.

| Variable | Grid | In/out | Units | SWAT+ source | Notes |
|---|---|---|---|---|---|
| `channel_exit_water_x-section__volume_flow_rate` | cha | out | m3 s-1 | `ch_out_d(i)%flo` | the `flo_out` column of `channel_sd_day.txt` |
| `channel_water__volume` | cha | out | m3 | `ch_stor(i)%flo` | `flo_stor` |
| `channel_entrance_water_x-section__volume_flow_rate` | cha | out | m3 s-1 | `ch_in_d(i)%flo` | net inflow, `flo_in`; negative when a point source diversion is larger than the other inflow (see Found in SWAT+ 62.0.1, item 2) |
| `aquifer_water__volume` | aqu | out | m3 | `aqu_d(i)%stor` (mm) x 10 x area (ha) | `stor` in `aquifer_day.txt` |
| `soil_water_sat-zone_top__depth` | aqu | out | m | `aqu_d(i)%dep_wt` | depth to the water table, `dep_wt` |
| `aquifer_water~outgoing__volume_flow_rate` | aqu | out | m3 s-1 | `ob(iob)%hd(1)%flo` | return flow, `flo` in `aquifer_day.txt` |
| `soil_water_sat-zone_top__recharge_volume_flux` | aqu | out | m s-1 | `aqu_d(i)%rchrg` (mm/day) | `rchrg` in `aquifer_day.txt`; what MODFLOW 6's recharge package takes |
| `channel_water__depth` | cha | out | m | SWAT+'s rating curve (`rcurv_interp_flo`) at the day's mean outflow, `ch_out_d(i)%flo` | the working rating curve `rcurv` is put back after, so reading changes nothing |
| `channel_water__groundwater_exchange_volume_flow_rate` | cha | in and out | m3 s-1 | gains into `ob(iob)%trans`; losses from `ht2` after routing, counted in `ch_wat_d(i)%seep` | positive into the channel; reading gives what was exchanged on the day just done |
| `channel_water__outflow_taken_fraction` | cha | in and out | 1 | that share of `ht2` after routing, before a loss, counted in `ch_wat_d(i)%seep` (`exch_channel`) | 0 to 1, for the next day; reading gives the share taken on the day just done (0 with no outflow) |
| `channel_water__outflow_taken_volume_flow_rate` | cha | out | m3 s-1 | the share of `ht2%flo` taken (`exch_channel`) | what the share took on the day just done |
| `channel_water__withdrawal_volume_flow_rate` | cha | in and out | m3 s-1 | a volume of `ht2` after routing, a share and a loss, counted in `ch_wat_d(i)%seep` (`exch_channel`) | for the next day, no more than leaves the pass-by flow; reading gives what was taken on the day just done |
| `channel_water__pass-by_volume_flow_rate` | cha | in and out | m3 s-1 | the `ht2%flo` a withdrawal has to leave (`exch_channel`) | for the next day; 0 if not set; does nothing without a withdrawal |
| `channel_water__transmission_loss_volume_flow_rate` | cha | out | m3 s-1 | `ch_fp_wb(i)%tl` / 86400 (`ch_rtmusk`'s `trans_loss`) | the routing's own loss; `ch_wat_d(i)%seep` adds what `exch_channel` takes (a loss, the share), and gwflow zeroes `seep`, so it is not this |
| `channel_floodplain_water__volume` | cha | out | m3 | `fp_stor(i)%flo` | the floodplain's water at the day's end; with `ch_stor` it is the channel's whole storage |
| `channel_water__diversion_volume_flow_rate` | cha | out | m3 s-1 | `ht2%flo` before `wallo_control` less after (`exch_channel_div_before`, `_after`; patch 0007) | water allocation's take from the channel (`wallo_withdraw` case `cha`); kept in `chd_day`, saved with the state |
| `channel_entrance_water_x-section_sediment__mass_flow_rate`, `channel_exit_water_x-section_sediment__mass_flow_rate` | cha | out | kg s-1 | `ch_sed_bud(i)%in_sed` (`ch_in_d`), `ob(iob)%hd(1)%sed` (t) | the day's sediment in, and out after the outflow share and a loss; `in_sed`, `out_sed` in `sd_chanbud_day.txt` (A channel's sediment budget) |
| `channel_water_sediment__floodplain_deposition_mass_flow_rate`, `__bed_deposition_mass_flow_rate` | cha | out | kg s-1 | `ch_sed_bud(i)%fp_dep`, `%ch_dep` (t) | `fp_dep`, `ch_dep`: deposited on the floodplain, and the bed load of the bank's erosion (`wash_bed_fr`) |
| `channel_water_sediment__bank_erosion_mass_flow_rate`, `__bed_erosion_mass_flow_rate` | cha | out | kg s-1 | `ch_sed_bud(i)%bank_ero`, `%bed_ero` (t) | `bank_ero`, `bed_ero`; the bed's erosion never joins the water in 62.0.1 (Found in SWAT+ 62.0.1, item 31) |
| `channel_water_sediment__seepage_mass_flow_rate` | cha | out | kg s-1 | the share of `ch_stor(i)%sed` the day's transmission loss takes in `ch_rtmusk` (`exch_channel_seep`, patch 0005) | SWAT+ takes it and keeps no record (item 32) |
| `channel_water_sediment__outflow_taken_mass_flow_rate`, `__groundwater_exchange_mass_flow_rate` | cha | out | kg s-1 | the outflow share's and a loss's share of `ht2%sed` (`exch_channel`) | what the wrapper took the day just done; the exchange is negative (out of the channel) |
| `channel_water_sediment__withdrawal_mass_flow_rate` | cha | out | kg s-1 | a withdrawal's share of `ht2%sed` (`exch_channel`) | what a withdrawal took the day just done |
| `channel_water_sediment__mass` | cha | out | kg | `ch_stor(i)%sed + fp_stor(i)%sed` (t) | stored in the channel and its floodplain at the end of the day; `sed_stor` in `channel_sdmorph_day.txt` is the channel's part |
| `soil_layer__temperature` | hly | in and out | degC | `soil(j)%phys(k)%tmp` | a state: setting replaces the day's value right after SWAT+ computes it (Setting states); degrees C, as SWAT+ keeps it, so a value read and set back is exact; layer 2 is `sol_tmp` in `hru_pw_day.txt` |
| `snowpack__liquid-equivalent_depth` | hru | out | m | `hru(j)%sno_mm` | `sno_final` in `hru_wb_day.txt` |
| `soil_water__percolation_volume_flux` | hru | out | m s-1 | `hwb_d(j)%perc` (`sepbtm`, mm/day) | water leaving the bottom of the soil profile on the day, `perc` in `hru_wb_day.txt`; what a groundwater model takes as recharge HRU by HRU |
| `land_surface_water__evapotranspiration_volume_flux` | hru | out | m s-1 | `hwb_d(j)%et` (mm/day) | actual ET, `et`, with ponded water's evaporation |
| `land_surface_water__potential_evapotranspiration_volume_flux` | hru | out | m s-1 | `hwb_d(j)%pet` (mm/day) | `pet` |
| `land_surface_water__runoff_volume_flux` | hru | out | m s-1 | `hwb_d(j)%surq_gen` (`qday`, mm/day) | the day's surface runoff leaving the HRU, `surq_gen` in `hru_wb_day.txt`: after SWAT+'s surface runoff lag (`sq_surfst`: the runoff stored from earlier days plus the day's, times `brt`); what `hru_control` sends on, before routing units and channels. The runoff generated on the day, saturation excess and irrigation runoff included, is `surfq`, printed as `surq_cont` (`hru_wb:surq_cont`) |
| `soil_water__lateral_flow_volume_flux` | hru | out | m s-1 | `hwb_d(j)%latq` (`latq(j)`, mm/day) | the day's lateral flow out of the soil profile, `latq` |
| `snowpack__melt_volume_flux` | hru | out | m s-1 | `hwb_d(j)%snomlt` (mm/day) | the day's snowmelt, water equivalent, `snomlt`; part of the water the soil takes in, not a flow of its own out of the HRU |
| `soil_water__depth` | hru | out | m | `soil(j)%sw` (mm) | the profile's water above the wilting point at the end of the day, `sw_final` |
| `land_surface__area` | hru | out | m2 | `hru(j)%area_ha` | the HRU's area now; a decision table's `hru_fr_update` (`hru_fr_change`, from new `ls_unit.ele` and `rout_unit.ele` files) sets new areas on a date, before the pause that ends the day before it; the grid's area is the startup one. Last in the catalog (0.22.0) |
| `land_irrigation_water__volume_flow_rate` | hru | out | m3 s-1 | `irrig(j)%applied + irrig(j)%runoff` (mm) x 10 x area (ha), kept at the end of the day (`exch_record`) | the day's irrigation from any source, as SWAT+'s water balance takes it in (HRU irrigation) |
| `land_irrigation_water__withdrawal_volume_flow_rate` | hru | out | m3 s-1 | `irrig(j)%water%flo` (m3) after each `irrigate` action, and each paddy `irrp` day, that takes from a channel or reservoir, added up (`exch_irr_take`) | what the HRU's irrigation took from SWAT+'s channels and reservoirs the day just done, before the application's loss (HRU irrigation) |
| `channel_water__irrigation_withdrawal_volume_flow_rate` | cha | out | m3 s-1 | as above, by source channel | what irrigation took from the channel's `ch_stor` and, with the fix, its `tot_stor`, which the channel loses (Found in SWAT+ 62.0.1, item 22) |
| `reservoir_water__irrigation_withdrawal_volume_flow_rate` | res | out | m3 s-1 | as above, by source reservoir | what irrigation took from the reservoir (`res(iob)`), which it loses |
| `land_irrigation_water__infiltration_volume_flow_rate` | hru | in and out | m3 s-1 | added to `irrig(j)%applied` and `hru(j)%irr_yr` (mm = m3 / (10 x area)) | irrigation applied from outside for the next day, the water that enters the soil; printed in `irr`; reading gives what went in on the day just done (Irrigation applied from outside) |
| `land_irrigation_water__runoff_volume_flow_rate` | hru | in and out | m3 s-1 | added to `irrig(j)%runoff` (mm) | the water that runs off; `surface` adds it to `surfq` (`surq_cont`) |
| `land_irrigation_water_nitrate-as-nitrogen__mass_flow_rate`, `land_irrigation_water_phosphorus~soluble__mass_flow_rate` | hru | in and out | kg s-1 | added to `soil1(j)%mn(1)%no3`, `soil1(j)%mp(1)%lab` (kg/ha) | the water's nitrate (N) and soluble P, into the top soil layer; set only with water into the soil |
| `soil_surface_cover__mass-per-area_density` | hru | in and out | kg m-2 | replaces `cover` in `et_act.f90` (kg/ha) | the soil cover of the day's soil evaporation, for the next day (The soil cover); reading gives the cover used the day just done, set or SWAT+'s own, NaN on a day `et_act` computed none |
| `land_vegetation__above-ground_mass-per-area_density` | hru | out | kg m-2 | `pl_mass(j)%ab_gr_com%m` (kg/ha) | the plant community's above-ground mass as SWAT+ last summed it (`pl_community`, before the day's growth, less what senescence dropped since): with the residue, the next day's soil cover |
| `land_vegetation_leaf__mass-per-area_density` | hru | out | kg m-2 | `pl_mass(j)%leaf_com%m` (kg/ha) | the community's leaf mass, summed the same way |
| `land_surface_residue__mass-per-area_density` | hru | out | kg m-2 | `pl_mass(j)%rsd_tot%m` (kg/ha) | the surface residue, `residue` in `hru_pw_day.txt` (but on December 31: the read is after the end-of-year processing) |
| `land_surface_water__runoff_curve_number` | hru | in and out | 1 | replaces `cnday(j)` after `sq_dailycn` (`exch_hru_cn`) | a state for the next day (The curve number); reading gives the curve number the day's runoff took, set or SWAT+'s own, `cn` in `hru_wb_day.txt`; NaN on a wetland. Last in the catalog but one (0.24.0) |
| `land_surface_water__runoff_curve_number_max_retention_depth` | hru | out | m | `smx(j)` (mm) | the retention at the curve number for dry conditions, 254 (100 / CN1 - 1) mm, as `curno` last set it; `sq_dailycn`'s retention is never more |
| `land_surface_water__effective_precipitation_volume_flux` | hru | out | m s-1 | `precip_eff` (mm/day), kept at `exch_hru_cn` | the day's water the curve number splits (The curve number): rain and snowmelt less the canopy's catch, with run-on from upslope; NaN on a wetland |
| `land_surface__land-use_index` | hru | in and out | 1 | `hru(j)%land_use_mgt` | the HRU's land use, its row in landuse.lum (1-based). A set runs SWAT+'s own `lu_change` at once, at the pause (The land use); read back at the same pause, it is the new row. Last in the catalog |
| `land_vegetation__mass-per-area_density` | hru | out | kg m-2 | Σ `pl_mass(j)%tot(ipl)%m` (kg/ha) | the plants' whole mass, above ground and roots, summed over the community's plants as SWAT+ holds them at the read (The land use) |
| `land_vegetation_nitrogen__mass-per-area_density` | hru | out | kg m-2 | Σ `pl_mass(j)%tot(ipl)%n` (kg/ha) | the plants' nitrogen, summed over the community's plants as SWAT+ holds them at the read (The land use) |
| `land_vegetation_phosphorus__mass-per-area_density` | hru | out | kg m-2 | Σ `pl_mass(j)%tot(ipl)%p` (kg/ha) | the plants' phosphorus, summed over the community's plants as SWAT+ holds them at the read (The land use) |
| `land_surface_residue_nitrogen__mass-per-area_density` | hru | out | kg m-2 | `pl_mass(j)%rsd_tot%n` (kg/ha) | the surface residue's nitrogen, summed over the community's plants as SWAT+ holds them at the read (The land use) |
| `land_surface_residue_phosphorus__mass-per-area_density` | hru | out | kg m-2 | `pl_mass(j)%rsd_tot%p` (kg/ha) | the surface residue's phosphorus, summed over the community's plants as SWAT+ holds them at the read (The land use) |
| `soil_residue__mass-per-area_density` | hru | out | kg m-2 | Σ `soil1(j)%pl(ipl)%rsd(k)%m` (kg/ha) | fresh residue in the soil layers, summed over the community's plants as SWAT+ holds them at the read (The land use) |
| `soil_residue_nitrogen__mass-per-area_density` | hru | out | kg m-2 | Σ `soil1(j)%pl(ipl)%rsd(k)%n` (kg/ha) | its nitrogen, summed over the community's plants as SWAT+ holds them at the read (The land use) |
| `soil_residue_phosphorus__mass-per-area_density` | hru | out | kg m-2 | Σ `soil1(j)%pl(ipl)%rsd(k)%p` (kg/ha) | its phosphorus, summed over the community's plants as SWAT+ holds them at the read (The land use) |
| `soil_layer_water__groundwater_inflow_volume_flux` | hly | in and out | m s-1 | added to `soil(j)%phys(k)%st` (mm) and `gwsoilq(j)` | a flux for the next day, in before the day's surface runoff (Groundwater into the soil); with held layers, the HRU's set inflow fills them and only them (The water table); reading gives what went in on the day just done |
| `soil_layer__sat-zone_flag` | hly | in and out | 1 | `hly_held` (the wrapper's) | 1 for a layer held below a water table, 0 if not: a state, kept until set again; a held layer can't be above one that isn't (The water table) |
| `soil_water__rejected_groundwater_inflow_volume_flux` | hru | out | m s-1 | `nt_day` (the wrapper's, mm/day) | the groundwater set for the day that the held layers couldn't take (The water table); what was set is what went in plus this, to SWAT+'s 4-byte rounding |
| `land_surface_water__saturation-excess_runoff_volume_flux` | hru | out | m s-1 | what `swr_satexcess` sends out of the top of the profile (mm/day) | the day's saturation excess, part of `surq_gen` (or of a ponded HRU's water), whatever `gw_soil_flag` is (`satex` in `hru_wb_day.txt` only counts it with gwflow) |
| `soil_water__groundwater_inflow_volume_flux` | hru | out | m s-1 | `hwb_d(j)%gwsoil` (`gwsoilq`, mm/day) | `gwsoilq` in `hru_wb_day.txt`: gwflow's and what was set |
| `soil_layer_bottom__depth`, `soil_layer__thickness` | hly | out | m | `soil(j)%phys(k)%d`, `%thick` (mm) | SWAT+'s layers: a 10 mm top layer, then the file's, or the depths in `soil_lyr_depths.sol` with the file's properties averaged mm by mm (`soils_init`) |
| `soil_layer_water__depth` | hly | out | m | `soil(j)%phys(k)%st` (mm) | water above the wilting point, as SWAT+ counts it; the layers add up to `soil(j)%sw` |
| `soil_layer_water__wilting-point_depth`, `__field-capacity_depth`, `__saturated_depth` | hly | out | m | `%wpmm`, `%fc`, `%ul` (mm) | `fc` and `ul` are above the wilting point; `fc` is after the project's awc calibration |
| `soil_layer__saturated_hydraulic_conductivity` | hly | out | m s-1 | `%k` (mm/hr) | |
| `soil_layer_water_nitrate-as-nitrogen__groundwater_inflow_mass_flow_rate`, `soil_layer_water_phosphorus~soluble__groundwater_inflow_mass_flow_rate` | hly | in and out | kg s-1 | added to `soil1(j)%mn(k)%no3`, `soil1(j)%mp(k)%lab` (kg/ha) and `gwsoiln`, `gwsoilp` | with the layer's groundwater the next day; reading gives what went in |
| `soil_water_nitrate-as-nitrogen__groundwater_inflow_mass_flow_rate`, `soil_water_phosphorus~soluble__groundwater_inflow_mass_flow_rate` | hru | out | kg s-1 | `hnb_d(j)%gwsoiln`, `%gwsoilp` (kg/ha) x area | `gwsoiln`, `gwsoilp` in `hru_nb_day.txt` |
| `atmosphere_water__precipitation_leq-volume_flux` | pcp | in and out | m s-1 | `pcp(i)%ts(day,col)` (mm/day) | a record, set ahead (Setting weather records); reading gives the day just done's record, NaN where there's none |
| `atmosphere_bottom_air__diurnal_max_of_temperature` | tmp | in and out | degC | `tmp(i)%ts` | as above |
| `atmosphere_bottom_air__diurnal_min_of_temperature` | tmp | in and out | degC | `tmp(i)%ts2` | as above |
| `land_surface_radiation~incoming~shortwave__energy_flux` | slr | in and out | W m-2 | `slr(i)%ts` (MJ/m2/day) | as above |
| `atmosphere_bottom_air_water~vapor__relative_saturation` | hmd | in and out | 1 | `hmd(i)%ts` (a fraction) | as above |
| `atmosphere_bottom_air_flow__reference_height_speed` | wnd | in and out | m s-1 | `wnd(i)%ts` | as above |
| `point-source_water__volume_flow_rate` | rec | in and out | m3 s-1 | `recall(i)%hd(day,yr)%flo` | settable on daily recall objects inside their records only; negative is a withdrawal |
| `place-of-use_water__demand_volume_flow_rate` | pou | in and out | m3 s-1 | `pou(i)%demand` | reading gives the day's demand; setting replaces SWAT+'s for the next day |
| `place-of-use_water__withdrawal_volume_flow_rate` | pou | out | m3 s-1 | `poud_met(i)%duty_tot%deliv` | what was actually taken |
| `reservoir_water__volume` | res | out | m3 | `res(i)%flo` | at the end of the day; `stor` in `reservoir_day.txt` |
| `reservoir_water_surface__area` | res | out | m2 | `res_wat_d(i)%area_ha` | on SWAT+'s volume-area curve (`br1`, `br2`) at the end of the day |
| `reservoir_water~incoming__volume_flow_rate` | res | out | m3 s-1 | `ht1%flo` in `res_control` | the day's inflow, with a set gain; `flo_in` |
| `reservoir_water~outgoing__volume_flow_rate` | res | out | m3 s-1 | `ht2%flo` in `res_control` | the day's release; `flo_out` |
| `reservoir_water__precipitation_volume_flow_rate`, `__evaporation_volume_flow_rate` | res | out | m3 s-1 | `res_wat_d(i)%precip`, `%evap` | `precip`, `evap` |
| `reservoir_water__seepage_volume_flow_rate` | res | out | m3 s-1 | `res_wat_d(i)%seep` before a set loss | SWAT+'s own seepage, from the bottom's conductivity `k` in `hydrology.res` (or gwflow's); `seep` prints it with a set loss |
| `reservoir_water__groundwater_exchange_volume_flow_rate` | res | in and out | m3 s-1 | gains into `res(i)%flo` and `ht1`; losses from `res(i)%flo` after SWAT+'s seepage, counted in `res_wat_d(i)%seep` | positive into the reservoir; reading gives what was exchanged on the day just done (The groundwater exchange with reservoirs) |
| `channel_water_<sp>__mass_concentration` | cha | out | kg m-3 | `obcs(iob)%hd(1)%salt(k)`, `ob(iob)%hd(1)%no3`, `%solp`, over `ob(iob)%hd(1)%flo` | the day's outflow concentration; 0 with no outflow |
| `channel_water_<sp>__outflow_taken_mass_flow_rate` | cha | out | kg s-1 | the share of `ht2`'s nitrate and P (`exch_channel`) and of `hcs2`'s salt (`exch_channel_cs`) | the mass the outflow share took on the day just done |
| `channel_water_<sp>__withdrawal_mass_flow_rate` | cha | out | kg s-1 | the share of `ht2`'s nitrate and P (`exch_channel`) and of `hcs2`'s salt (`exch_channel_cs`) | the mass a withdrawal took on the day just done |
| `channel_water_<sp>__groundwater_exchange_mass_flow_rate` | cha | in and out | kg s-1 | gains: salt into `hcs1` (`exch_channel_in`), nitrate and P into `ob(iob)%trans`; losses: the loss's share of `ht2` and `hcs2` | positive into the channel; set only with a gain; reading gives what was exchanged on the day just done |
| `soil_water_sat-zone_top_<sp>__recharge_mass_flow_rate` | aqu | out | kg s-1 | `obcs(iob)%hin(1)%salt(k)`, `ob(iob)%hin%no3`, `%solp` | what reaches the aquifer, as `aqu_1d_control` takes it; nitrate is `no3_rchg` × area in `aquifer_day.txt` |
| `point-source_water_<sp>__mass_flow_rate` | rec | in and out | kg s-1 | `rec_salt(i)%hd_salt(day,yr)%salt(k)`, `recall(i)%hd(day,yr)%no3`, `%solp` | as for the flow: daily recalls inside their records; salt needs a daily record in `salt_recall.rec`; 0 for a diversion |
| `point-source_water_<field>__mass_flow_rate` | rec | in and out | kg s-1 | `recall(i)%hd(day,yr)%<field>`: `sed`, `san`, `sil`, `cla`, `sag`, `lag`, `grv` in metric tons; `orgn`, `sedp`, `nh3`, `no2`, `chla`, `cbod`, `dox` in kg | the rest of the daily record (0.22.0), under the load's rules; reading gives the recall object's hydrograph for the day just done (`ob(iob)%hd(1)`, `recall_day.txt`) |

`<sp>` is each salt ion SWAT+ reads from `constituents.cs`, in the salt
module's order, spelled out (`sp_word`): `sulfate`, `calcium`, `magnesium`,
`sodium`, `potassium`, `chloride`, `carbonate`, `bicarbonate` for `so4`,
`ca`, `mg`, `na`, `k`, `cl`, `co3`, `hco3` (a salt with another name keeps
it), then `nitrate-as-nitrogen` (`no3`, as N) and `phosphorus~soluble`
(`solp`, as P). The catalog is built when SWAT+ starts: without the salt
module only the last two are there. SWAT+'s other constituents (`cs`: selenium, boron) and
pesticides and pathogens aren't exposed.

`<field>` is each of the rest of a point source's daily record, the
recall file's columns after `flo`, `no3` and `solp` (SWAT+'s `hyd_output`),
spelled out (`rcf_word`): `sediment` (`sed`), `nitrogen~organic` (`orgn`),
`phosphorus~organic` (`sedp`), `ammonium-as-nitrogen` (`nh3`),
`nitrite-as-nitrogen` (`no2`), `chlorophyll-a` (`chla`),
`carbonaceous-biochemical-oxygen-demand` (`cbod`), `oxygen~dissolved`
(`dox`), and the sediment's size classes `sediment_sand`, `sediment_silt`,
`sediment_clay`, `sediment_aggregate~small`, `sediment_aggregate~large`,
`sediment_gravel` (`san`, `sil`, `cla`, `sag`, `lag`, `grv`). The file gives the sediment columns in metric tons a day and the
rest in kg a day; the variables are kg s-1 for all of them (t/day =
kg/s x 86.4, kg/day = kg/s x 86400). They are always in the catalog, after
the generated columns, so every variable before keeps its place. SWAT+
doesn't make the size classes add up to `sed`: each column is the file's
(or the set value) as given. The record's last column, a temperature, isn't
a variable: SWAT+ reads it and prints it in `recall_day.txt` (headed
`null`), but `sd_channel_control3` replaces the inflow's temperature with
one from the air (`ht1%temp = 5 + 0.75 tave`) and `ch_temp` mixes only
tributary channels' temperatures, so a set value would reach nothing.

The reading tests compare every day of every output variable with SWAT+'s
own daily files, to the precision SWAT+ prints them (seven or eight
significant digits); exact agreement with SWAT+'s memory is shown by setting
values back (What the tests prove).

### Every printed daily column (generated)

Besides the curated variables, each column of SWAT+'s daily output records
is a read-only variable named `<file>:<column>`: the daily file without
`_day.txt`, and the column as its header prints it (`hru_wb:perc`,
`aquifer:rchrg`, `channel_sd:flo_out`), in the units printed under it. No
conversion and no new names: these are SWAT+'s own, for anyone who knows
the output files, and the curated CSDMS names stay the ones to couple with.
The unit labels are written as UDUNITS strings for `get_var_units`
(`exchange.UDUNITS`: `kgha` as `kg ha-1`, `----` as `1`, and `tons`, the
metric tonne, as `t`, since UDUNITS reads `tons` as the U.S. short ton);
the catalog itself keeps SWAT+'s labels.

- **Generated, not hand-written.** `tools/gen_reads.py` reads this release's
  source at build time (before the state serializer) and writes
  `bmi_reads_module.f90`: the catalog (name, grid, units) and one `select
  case` that returns column *k* of object *n*'s record. A column is matched
  to the record component printed under it by position, as SWAT+'s write
  statements do: the header type's leading columns are the date and the
  object, and the rest follow the printed components in order. The
  generator stops if a header names fewer columns than the record has, a
  component isn't a real, or a column name repeats in a file.
- **Covered:** `hru_wb`, `hru_nb`, `hru_ls`, `hru_pw` (hru grid),
  `lsunit_wb` ... `lsunit_pw` (lsu grid: landscape units, no location),
  `basin_wb` ... `basin_pw` (bsn grid: one object, or none without
  landscape unit elements, since SWAT+ then makes no basin records),
  `aquifer` (aqu) and `channel_sd` (cha): 360 columns in 62.0.1. Left out:
  columns headed `null` (a hydrograph's temperature), printed values that
  aren't in a record (`channel_sd`'s `wtemp`, a local; `hru_wb`'s
  `plant_cov` and `mgt_ops`, text), and the water balances' `sw_init` and
  `sno_init`, which the output step (`hru_output`, `basin_output`) sets
  to the day's final values right after printing, for the next day; at the pause they no longer hold what
  was printed (the test found it), and the day's start is the day before's
  `sw_final` and `sno_final`. Reservoirs' printed columns aren't generated yet; the curated
  reservoir variables (0.11.0) cover their water.
- **When there's a value.** The value is the record for the day just done:
  SWAT+ fills it during the day and finishes it in its output step
  (`hru_output` averages `sw` from `sw_init` and `sw_final`, `lsu_output`
  and `basin_output` sum the HRUs), and the pause comes after. SWAT+ runs
  its output step only in the years it summarizes (`time%yrs >
  pco%nyskip`), so before the first day and after a day in a skipped
  year there's no record and a read gives NaN (not an error, so a client
  that reads every output at the start, as BMI allows, still works). At a pause the coming day is `time%day` of year `time%yrs`, so
  on a year's first day the day just done is in the year before
  (`out_made`); no saved-state change is needed.
- **Tested** by the printed files themselves: with every daily file on,
  each read after each day equals what SWAT+ printed for that object and
  day, to the digits printed (`tests/test_generated_reads.py`, on both
  projects), and a skipped year gives NaN.

### Grids and IDs

Each object type is one BMI grid of type `points`: one point per SWAT+
object, in the order of SWAT+'s input files, longitude as x and latitude as
y. BMI has no element names, so the wrapper adds
`get_grid_object_names(grid)` and `get_object_index(var, name)`, which use
SWAT+'s object names (`cha01`). Places of use, landscape units and the
basin have no location: their grids are BMI `vector` grids (rank 1), and
their coordinates are NaN. Grids with no objects in a project are left out, along
with their variables.

### The groundwater exchange with channels

This is for coupling a groundwater model, such as MODFLOW 6's river or stream package, that
computes each day's stream–aquifer exchange.
- **Gains** (positive) are added to the channel's transfer hydrograph (`ob(iob)%trans`) when set
  values are put in place. SWAT+ adds that to the channel's inflow before routing, as it does for
  water allocation returns, so a gain shows in `flo_in`.
- **Losses** (negative) are taken in a hook in `sd_channel_control3.f90`, after routing and water
  allocation and before the outflow is set: `exch_channel` takes up to the day's outflow (`ht2`),
  with its constituents in proportion, and adds it to the channel's seepage (`ch_wat_d%seep`). So
  SWAT+'s printed balance (inflow + precipitation − evaporation − seepage − outflow − change in
  storage) still closes.
- **Reading** after the day gives what was exchanged: the gain, less what was taken.
- **A share of the outflow taken** (`channel_water__outflow_taken_fraction`, 0.21.0) uses the
  same hook and needs none of its own: in `exch_channel` the share comes off `ht2` first, then a
  loss set the same day takes from what is left (at most `1 - share` of the outflow), both
  counted in `ch_wat_d%seep`; in `exch_channel_cs` the same share of `hcs2`'s salt and other
  constituents goes to their seepage. What was taken is kept apart from the exchange
  (`chf_day`, `chm_take`), so a caller that couples both a groundwater exchange and a closed
  depression books each where it goes. With the share 0, `ht2` is scaled by `1 - rto - 0`,
  bit-identical to before. Saved with the state (`SWXSTATE-12`; an 11 loads with nothing set).
- **A withdrawal with a pass-by flow** (`channel_water__withdrawal_volume_flow_rate`,
  `channel_water__pass-by_volume_flow_rate`, 0.28.0). An intake that must leave a flow in the
  river needs the day's own flow, and a caller has only the day before's: on Osu_1hru, a river that
  rises and falls daily, a rule on yesterday's flow (0.001 m3/s kept, 0.002 wanted) left it short on 1,944 of 5,113 days. A second,
  untouched copy of the basin run a day ahead gives the flow, for one intake only, since it doesn't
  know what others took upstream. So the rule is applied where the flow is known, in the same hook:
  `min(withdrawal, ht2 - pass-by)`, or nothing with `ht2` at or below it.
  - *Its own input.* A loss on the groundwater exchange takes a volume too, but a study can have an
    intake and an aquifer on one channel, and each is booked where it goes.
  - *Last*, after water allocation, the share and a loss, so the pass-by flow is the channel's
    outflow. SWAT+'s own water allocation has a minimum flow (`const_min`), but it only decides
    whether to take: above it, the whole demand goes, and the river can end below it.
  - *One day*, both values, as every set flux. With neither set, or a pass-by flow alone, `ht2`
    isn't touched and a run is stock SWAT+'s byte for byte.
  - Its water is counted in `ch_wat_d%seep`, with its share of the sediment, nutrients and salt, and
    kept apart from the exchange and the share (`chw_day`, `chm_wdr`, `chs_wdr`). Saved with the state
    (`SWXSTATE-16`; a 15 loads with nothing set).
  - Checked against the untouched copy every day for one intake, and with two on one river
    (`tests/test_withdrawal.py`).
- **Chemistry with a gain** (`channel_water_<sp>__groundwater_exchange_mass_flow_rate`, set after the
  gain): nitrate and phosphorus go into the transfer hydrograph with the water. Salt can't, because
  SWAT+ 62.0.1 sets the channel's incoming salt load (`hcs1`) again after adding the transfer's
  (Found in SWAT+ 62.0.1, item 10). So a second hook, `exch_channel_in`, right after that line,
  adds the gain's salt to `hcs1`, which is how SWAT+ takes in an aquifer's salt. A transfer under
  1e-6 m3 waits in `ob%trans` for a later day (SWAT+ adds it only above that), and its salt
  waits with it.
- **Chemistry with a loss:** the loss takes the same fraction of the day's outflow for every
  constituent. Sediment and nutrients go with `ht2` in `exch_channel`. Salt and SWAT+'s other
  constituents are split between outflow and storage later, so a third hook, `exch_channel_cs`,
  after that split, takes the same fraction of the outflow's `hcs2` and adds it to the
  channel's salt and constituent seepage (`chsalt_d%seep`, `chcs_d%seep`), as SWAT+'s own
  seepage does. The loss's mass is read back as a negative exchange.
- **Channels of no length** (`len` under 0.001 km) are passed straight through in `command.f90`
  and never reach `sd_channel_control3`, so an exchange there is refused (0.4.0 and earlier
  accepted it and SWAT+ never used it).
- **Daily steps only.** With a time step in `time.sim` above 1 gains
  wouldn't reach the sub-daily hydrograph SWAT+ routes and losses wouldn't come out of it, so a
  set is refused there. Channels routed in hours on a daily step (below) take every exchange.

The tests check that a gain raises the inflow by exactly that water, that a loss takes no more
than the outflow and the balance closes, that a set value lasts one day, and that the day's
exchange survives saving and loading.

### A channel's sediment budget

Read-only, for each channel and the day just done (0.22.0), so a caller that puts sediment into
channels (SWMM outfalls through a point source) can follow it. SWAT+ keeps most of the budget in
`ch_sed_bud` (printed in `sd_chanbud_day.txt`): the sediment in (the inflow hydrograph, with a
groundwater gain's transfer and the aquifer's flow), out, deposited on the floodplain
(`sd_channel_sediment3`'s trap efficiency, on days above bankfull) and on the bed (the bed load
share `wash_bed_fr` of the bank's erosion), and eroded from the bank and from the bed; the basin
output zeroes `ch_sed_bud` once it has summed it, so `exch_record` keeps a copy at the end of the
day, before the outputs. Two more
terms are needed to close it, and SWAT+ keeps neither: the sediment the day's seepage takes
from the channel's storage in `ch_rtmusk` (`ch_stor = (1 - rto) * ch_stor`, everything in it),
recorded by `exch_channel_seep` right before (patch 0005, a call that reads and changes nothing);
and what the wrapper's outflow share, groundwater loss and withdrawal took of the outflow's sediment
(`exch_channel`). With the storage, the channel's and its floodplain's (`ch_stor + fp_stor`),
each day

    mass(end) - mass(start) = inflow + bank_erosion - floodplain_deposition - bed_deposition
                              - outflow - seepage - outflow_taken - withdrawal + groundwater_mass_exchange

to SWAT+'s 4-byte precision (`tests/test_channel_sediment.py`, Osu_1hru with a sediment point
source, as it is and routed by Muskingum with slow seepage, and with the share and a loss set). The bed's erosion is
reported and isn't in it: SWAT+ 62.0.1 computes it and never adds it to the water (item 31).
Paths the budget leaves out, none on the test project, are listed with item 32. Saved states
carry the seepage's and the wrapper's sediment for the day saved.

### Channels routed in hours

Opt in: `channel_routing = "hourly"` (`patches/62.0.1/exchange/0009`, `open_hours` to
`exch_hours_pass` in the exchange module, `swatplus_bmi/rain_hours.py`).

**Why.** SWAT+'s command loop hands each object's water on as one total a day. A reach that holds
water for a few hours then gives part of the day's total to the next day, spread over the whole
of it, and the next reach does the same to that. After a chain of them a storm arrives late and
flat. The loss grows with the number of reaches, whatever each one's K. On the Rappahannock above
Fredericksburg, 37 hours from the average reach to the gage, the yearly peak came out at 0.36 of
the observed.

**Why not SWAT+'s own sub-daily step.** `time.sim`'s step makes the whole run sub-daily. With daily
curve numbers (`gampt` 0) that changes the land, which a study has usually calibrated:
`sq_canopyint.f90` fills the canopy from the sub-daily rain and leaves the day's effective rain
whole, so the canopy's water is made from nothing. `flow_hyd_ru_hru.f90` starts each day's unit hydrograph at midnight
whatever hour it rained, which puts an afternoon storm half a day early. And the groundwater
exchange is refused there. So SWAT+ stays on its daily step (`time%step` 1) and only
`ch_rtmusk.f90`'s loop runs in hours.

**What it does.**

- `sd_hydsed_init.f90` makes the Muskingum coefficients, and the substeps their stability needs, for
  one hour in place of a day.
- *The hours the inflow comes in* (`exch_hours_in`, as shares of the day's inflow). Water from an
  upstream channel comes in the hours it left there. A routing unit's or an HRU's surface runoff
  comes in by its gage's rain by hour, through SWAT+'s own unit hydrograph (`unit_hyd.f90`'s base,
  peak and shape). The rest comes in evenly. Rain on the channel and flood plain losses change the
  day's inflow in proportion, as SWAT+ changes its own sub-daily inflow.
- `ch_rtmusk.f90` routes the 24 hours with either `rte_cha` and keeps each hour's outflow.
- *Everything taken after routing* (water allocation, a loss, a share, a withdrawal) is taken from
  the day's outflow as before, and the hours are then scaled to what is left (`exch_hours_out`).
  So the hours always add up to the day SWAT+ prints, and every balance that closed still does.
- A channel of no length passes its inflow's hours on.

**Choices.**

- *The unit hydrograph's tail stays in the day.* What it would bring after midnight comes in the last hour.
  Carrying it over would hold water between the land and the channel that no SWAT+ store shows.
- *Rain hours are an input file, not a variable.* They describe the weather, as `pcp` files do, and a
  coupling has nothing to decide about them. The data file sits outside the project so copies of a
  run folder don't copy it, and it is opened for each day's read, so a branch or a saved state has
  no open file to carry.
- *Evaporation, seepage, water quality and sediment stay daily*, from the day's totals, as SWAT+
  computes them.
- *Nothing new is saved but the setting.* SWAT+ routes upstream channels first, so no day needs the
  hours of the day before; the Muskingum memory is SWAT+'s own (`in1_vol`, `out1_vol`).

`tests/test_channel_routing.py`: off is stock, byte for byte; on, every land file is stock's, byte for
byte; the daily outflow of a chain of three channels matches an independent copy of the Muskingum
arithmetic; every day closes with a gain, a loss, a share and a withdrawal set; saved states and
branches are the unbroken run.

### The groundwater exchange with reservoirs

This is for coupling a groundwater model's lake, such as MODFLOW 6's lake package, to the SWAT+
reservoir that holds the lake's water. Each day the coupled model reads the reservoir's volume
(and its area), gives its lake that water, computes the lake's exchange with the aquifer, and
sets it on the reservoir for the next day.

- **No stage.** SWAT+ 62.0.1 keeps a reservoir's volume and its area (from the volume, on the
  curve `br1`, `br2` that `res_initial` fits through the principal and emergency spillways'),
  not its water level. A coupled model turns the volume into its lake's stage on its own
  bathymetry.
- **Gains** (positive) are added in a hook in `res_control.f90`, `exch_res_in`, right after the
  day's inflow joins the reservoir: to its water (`res(i)%flo`) and to the day's inflow
  (`ht1`), so the release rules that look at inflow see it and `flo_in` shows it, as a
  channel's gain shows in its inflow. Groundwater carries no sediment or nutrients in.
- **Losses** (negative) are taken in a second hook, `exch_res`, after SWAT+ takes the day's
  outflow, evaporation and its own seepage, before the area is updated: no more than the
  reservoir holds, added to its seepage (`res_wat_d(i)%seep`), so SWAT+'s printed balance still
  closes. As SWAT+'s own seepage does, a loss takes water only; the reservoir's sediment and
  nutrients stay.
- **SWAT+'s own seepage** (`240 k area` a day, `k` the bottom's conductivity in
  `hydrology.res`) still happens and is read on its own
  (`reservoir_water__seepage_volume_flow_rate`). A coupled model that computes the lake's
  exchange itself sets `k` to 0, or the lake leaks twice. With gwflow on, gwflow computes the
  seepage (`gwflow_reservoir`), so a set exchange is refused.
- **Reading** after the day gives what was exchanged: the gain, less what was taken; and the
  day's inflow, outflow, precipitation, evaporation and SWAT+'s seepage, kept in `exch_res`.
  So the day's balance closes on the values read: the change in volume is inflow (with the
  gain) + precipitation − outflow − evaporation − seepage − the loss taken.
- **Before it's built** (`yr_op`, `mon_op` in `hydrology.res`, a calendar year and month)
  SWAT+ passes a reservoir's inflow straight on and never reaches the hooks: a set exchange
  isn't used, and every read is 0.
- **Daily routing only,** as for channels.

The tests (`tests/test_reservoir.py`, on Osu_1hru with a reservoir below its channel,
`tests/reservoir.py`) check that the reads are what `reservoir_day.txt` prints, that the
reservoir's inflow is the channel's outflow, that the balance closes every day with no exchange,
with a gain, with a loss and with SWAT+'s own seepage, that a gain joins the inflow exactly,
that a loss takes no more than the reservoir holds (and empties it when it's short), and that a
reservoir not yet built exchanges nothing.

### Groundwater into the soil

The way back from a groundwater model to the land. SWAT+ has it already, for
its own groundwater model: with gwflow on, `gwflow_soil` runs at the top of
`swr_percmain`, before the day's infiltration and percolation. Where a
cell's water table is within an HRU's soil profile, it takes the cell's
specific yield times the height of the water table above the bottom of the
profile, over the part of the cell in the HRU, and adds it to the layers
below the water table in proportion to how much of each lies below. It
adds to `soil(j)%phys(k)%st` and counts the water in `gwsoilq(j)`, which
`hru_control` prints as `gwsoilq` in `hru_wb`; the cell loses it.

The hook, `exch_hru_gwsoil`, adds the water set for each of the HRU's
layers the same way, to the same two places. Since 0.17 it is in
`hru_control`, after the day's ET (`et_act`) and management and before
`surface`, and it sums the profile's water again (`soil(j)%sw`), so the
day's curve number (`sq_dailycn`) sees the groundwater that came up
overnight; until 0.16 it was the line after `gwflow_soil`, after the curve
number was set. Plants take up water later in the day (`pl_grow`), as from
any water. Everything after is SWAT+'s own: percolation moves water above field capacity down,
saturation excess sends what the profile can't hold to the surface, and
plants and lateral flow take from the layers as they would. So a coupled
groundwater model gives water back to the soil where SWAT+'s own would, and
SWAT+'s printed water balance includes it. How much goes into which layer
is the caller's to decide (gwflow's rule is above), and so is taking the
same water out of the groundwater model. For that, each layer's bottom,
thickness, water, wilting point, field capacity, saturation and conductivity
can be read on the same grid, as SWAT+ keeps them; the tests check them
against the soil file by SWAT+'s own layering rule on both projects, and the
layers' water against the HRU's every day.

Only additions: water leaving the soil to the groundwater is percolation,
read with `soil_water__percolation_volume_flux`, so a negative value is refused. A
project that runs gwflow is refused too, since gwflow would put in its own.
gwflow also brings solutes and heat with the water. Nitrate and soluble
phosphorus it keeps by layer (`hru_soil`) and adds at the top of `nut_nlch`
and `nut_solp`, to `soil1(j)%mn(k)%no3` and `soil1(j)%mp(k)%lab`, counted
in `gwsoiln` and `gwsoilp` (`hru_nb`). A second hook, `exch_hru_gwsoil_mass`,
is the next line in each and adds the mass set with a layer's groundwater the
same way. A mass needs the water set for its layer that day, as a channel
gain's does. Salts (`salt_lch`, `cs_lch`) are left out: SWAT+ 62.0.1's salt
module can't run with aquifers. Heat is left out too.

The tests set a different amount into each layer every third day for two
years and check that it goes in as set, is printed as `gwsoilq`, and closes
(the totals below are 0.16's; the move changed them by the runoff the
earlier water makes):
over the run, the water added, less the irrigation the wetter soil no longer
needed, leaves as more runoff, lateral flow, percolation and ET, within
0.5 mm of 2,632 mm. On a 12-HRU basin, water set into one layer of one HRU
changes that HRU's output only.

### The water table

For a groundwater model whose water table reaches into an HRU's soil
(Basin Ledger's link to MODFLOW 6, its design note "A water-table link
between MODFLOW 6 and SWAT+'s soils"). The soil zone is SWAT+'s: the
groundwater model's top is the bottom of the profile, its water comes up
through the groundwater inflow, and what SWAT+ percolates out of the bottom
goes back as recharge. Without a water table in the soil, SWAT+'s
percolation drains everything above field capacity the same day, the
bottom layer sends it back down, and the soils sit at field capacity before
storms, so no saturation-excess runoff forms.

`soil_layer__sat-zone_flag` holds the layers below the water table, a
state kept until set again (a set at the pause before day *d* is in force
from day *d* on). Which layers, the one the table cuts through included, is
the caller's rule; a set that would leave a held layer above one that isn't
is refused whole. The hooks are boundary conditions on SWAT+'s own
processes, not new ones:

- **The inflow fills the held zone, and only it.** With held layers,
  `exch_hru_gwsoil` takes the HRU's whole set inflow and fills the held
  layers from the bottom up, to saturation (`ul`). What they can't take
  isn't taken (Andrew's choice, option A, Nov 27): none goes into the
  layers above the water table, so groundwater reaches the surface only
  through the caller's own route (a land-surface drain). It stays in the
  groundwater model: the inflow read gives what went in, layer by layer,
  and `soil_water__rejected_groundwater_inflow_volume_flux` what didn't, HRU by
  HRU. An HRU with no held layer takes the inflow layer by layer as set. Nitrate and P set with the groundwater go into the
  layers they were set on.
- **A held layer doesn't drain.** `exch_hru_held`, after `swr_percmicro`
  in `swr_percmain`'s layer loop, gives a held layer back its percolation,
  and its lateral flow too unless the run was started with
  `held_lateral = "swat"` (a TOML key; branches and saved states keep it),
  which keeps the lateral flow SWAT+ computes for the layer.
- **The water table is the bottom of the profile.** The layer just above
  it percolates as SWAT+'s bottom layer does: what `swr_percmicro` gives,
  times the HRU's `perco_lim`, the rest staying in the layer. That water
  fills the held zone from the bottom up; what a full zone can't hold
  leaves as `sepbtm`, SWAT+'s percolation out of the profile, read as
  `soil_water__percolation_volume_flux`, the recharge. It is counted as
  percolation out of each held layer it passes (`soil%ly%prk`), so
  SWAT+'s nitrate leaching carries its nitrate down as for any recharge.
- **With the top layer held** (the water table at the surface), the day's
  infiltration stays in it, `swr_satexcess` sends what the profile can't
  hold to the surface, and nothing recharges.
- **Still SWAT+'s own:** ET from held layers (soil evaporation before the
  inflow, plant uptake after), tile flow on a tile-drained HRU (taken after
  the loop from any layer above field capacity), and `swr_satexcess`
  filling held layers that have room from above.
- **A released layer** (flag back to 0) drains by SWAT+'s percolation over
  the following days, out of the profile as recharge.

`land_surface_water__saturation-excess_runoff_volume_flux` reads what
`swr_satexcess` sends out of the top of the profile on the day
(`exch_hru_satex`), whatever `gw_soil_flag` is. It is part of the surface
runoff, which SWAT+ prints after its surface lag (`surq_gen`), or of a
ponded HRU's water. The flags are refused in a project that runs gwflow,
which keeps its own water table in the soil. Saved states carry the
flags, the option, the day's saturation excess and what wasn't taken (`SWXSTATE-10`); a state
saved by 0.16 or before loads with no layer held.

The tests (`test_water_table.py`) make Osu_1hru an evergreen forest
without its paddy and check: nothing held, or flags of 0 set every day, is
stock byte for byte with every new value read every day; the inflow on a
rainy day raises that day's curve number; held layers never go above
saturation and lose water only to ET; nothing percolates out of the
profile until the held zone is full (but for what plants took after); the
inflow fills only the held layers, and what they can't take is read as
not taken, the two adding up to what was set; a whole held profile makes
saturation-excess runoff and no recharge; a zone released layer by layer
drains through percolation, the balance closing through the release and
after; on the paddy as it ships, a held profile spills into the ponded
water and holding and releasing add nothing to what SWAT+'s printed paddy
balance misses on its own; `held_lateral` both ways; the printed water balance closes
every day as stock's does (within 0.02 mm); refusals; save, load and
branch with the option; and the bounds-checked build.

### HRU irrigation

`land_irrigation_water__volume_flow_rate` is the water the day's irrigation put on each HRU: what
reached the soil (`irrig(j)%applied`, the `irr` column of `hru_wb_day.txt`) and what ran off
(`irrig(j)%runoff`, added to the day's surface runoff), times the HRU's area. Every way SWAT+
62.0.1 irrigates sets these: a decision table's `irrigate` (from an aquifer, a channel, a
reservoir, or anything else, which SWAT+ takes as an outside source), `irr_demand` with an
unlimited source, water allocation's deliveries to an HRU, and a scheduled `irrm`. So the read
is what SWAT+'s water balance took in, whatever the source; a coupled model that knows the
sources (the decision tables and the water allocation file) picks the HRUs it pumps for.

What an application loses (the efficiency in `irr.ops`) is subtracted before either value and
never enters SWAT+'s balance, so it isn't in the read. `irrig(j)%demand` isn't exposed: each
action sets it on its own terms (`irr_demand` from the table's amount while it applies
`irr.ops`' amount, `res_irr_dmd` without applying anything, a scheduled `irrm` not at all).

SWAT+ zeroes the day's irrigation at the start of the next day, before the pause, so
`exch_record` keeps it at the end of the day, and saved states carry it (`SWXSTATE-6`).

**Withdrawals from SWAT+'s channels and reservoirs.** A decision table's `irrigate` action from a
channel (`cha`, `sdc`) or a reservoir (`res`) takes its demand from that source's storage the same
day, all or nothing: `rto * ch_stor(iob)` or `rto * res(iob)`, with `rto` the demand over the
storage, and nothing when the source holds no more than the demand (the field then gets none). SWAT+
doesn't keep that water by source: `irrig(j)%demand` is the action's demand whatever the source.
So a hook in `actions.f90`, `exch_irr_take`, right after the action takes the water, adds
`irrig(j)%water%flo` (m3) to the source's and the HRU's withdrawal for the day. It only reads.
`exch_record` keeps the sums at the end of the day and zeroes them, so the reads are the day just
done: `channel_water__irrigation_withdrawal_volume_flow_rate`,
`reservoir_water__irrigation_withdrawal_volume_flow_rate` and, by HRU,
`land_irrigation_water__withdrawal_volume_flow_rate`, in m3 s-1. Each day the sources' total is the
HRUs' total. An HRU's withdrawal is at least its `land_irrigation_water__volume_flow_rate`: the
difference is the application's loss (`1 - eff` of what doesn't run off), and on a wetland or paddy
HRU also the runoff part, which SWAT+ zeroes there (`hru_control.f90`, `irrig(j)%runoff = 0.` when
`ires > 0`). Saved states carry the sums (`SWXSTATE-7`). A state saved by 0.13 (`SWXSTATE-6`, the same
layout without them) loads with them zero; what the saved day's decision tables took before the pause
isn't in it.

A paddy's scheduled irrigation (`irrp` in `management.sch`, `wet_irrp.f90`) takes from a channel
or reservoir too, without a decision table, and the same hook counts it, right after the take.
It isn't all or nothing: on a day the ponding is below 90% of its target, it asks for what fills
it back up, less the day's rain, and takes that, up to 99% of what the source holds. Its source is
`irrp`'s `op_data2` (`cha`, `sdc`, `res`), and its number is `op_data3` when positive, which is
also the target depth in mm (SWAT+ 62.0.1 reads one field as both); with `op_data3` negative, the
target is `irr.ops`' amount and the source the first of that type the HRU's routing unit sends
water to. In SWAT+ 62.0.1 the paddy gets water from it only on the operation's own day (Found in
SWAT+ 62.0.1, item 23): on every other day the withdrawal is taken and none of it applied, so
there the HRU's withdrawal less `land_irrigation_water__volume_flow_rate` is all of it.

Not counted: water from an aquifer (`aqu`; a coupled groundwater model owns that water) or from
outside (`null`, `unl`, or `irrp` with no source).

**In SWAT+ 62.0.1 a channel doesn't lose what irrigation takes from it** (Found in SWAT+ 62.0.1,
item 22): the action reduces `ch_stor`, but the channel routes from `tot_stor`, which it carries
from the day before, and sets `ch_stor` from it again. The channel's outflow and storage were what
they'd be without the irrigation; the field's water came from nowhere. The exchange build fixes it
(`0003-irrigate-channel-tot-stor.patch`, Patches that fix SWAT+): right after the cut, `tot_stor` is
set again from `ch_stor` and `fp_stor`, as `ch_rtmusk.f90` sets it at the end of each day. So the
channel's outflow and storage drop by what was taken, and a coupled model that keeps a water
balance takes the channel read out of the channel. A reservoir always lost its withdrawal:
`res(iob)` is the reservoir's own state, and its printed balance is short by it.

### Irrigation applied from outside

The way in for irrigation a coupled model withdraws and SWAT+ doesn't: a study's reported
irrigators, or estimates of unreported irrigation, applied to the HRUs they water. SWAT+ 62.0.1
has no way to give an HRU a stated amount: water allocation's `irr` place of use reads an HRU
number it never sets, an `irrigate` action applies its table's constant depth, and upland
irrigation's nitrate (`irr.ops`' `no3_ppm`) reaches no soil (only a paddy's ponded water,
`wetland_control.f90`).

Four variables on the hru grid, set for the next day and read after it as what went in:
`land_irrigation_water__infiltration_volume_flow_rate` and
`land_irrigation_water__runoff_volume_flow_rate` (m3 s-1), the water that enters the soil and the
water that runs off, as SWAT+ splits its own irrigation (`irr.ops`' `surq` fraction), after any
application loss; and `land_irrigation_water_nitrate-as-nitrogen__mass_flow_rate` and
`land_irrigation_water_phosphorus~soluble__mass_flow_rate` (kg s-1), the nitrate (as N) and soluble P the water
carries. The hook, `exch_hru_irr`, is the line after `mgt_operatn` in `hru_control.f90`. SWAT+
sets `irrig(j)%applied` and `irrig(j)%runoff` with `=` when it irrigates, and its decision tables
(at the top of the HRU's day) and scheduled `irrm` (in `mgt_operatn`) have done so by then, so the
hook adds to the day's irrigation and they don't replace it. (Water allocation's `irr` place of
use, which would deliver from inside a channel's or aquifer's day, irrigates no HRU in 62.0.1: it
reads an HRU number it never sets.) From there on it is SWAT+'s own irrigation:

- the water into the soil goes on `irrig(j)%applied`, which `swr_percmain` adds to the water
  entering the top layer (with sub-daily steps, `hru_control` spreads it over the day), which
  `hru_control` prints as `irr` in `hru_wb` (`hwb_d(j)%irr`), and which the 0.11 read
  `land_irrigation_water__volume_flow_rate` includes. It is added to the year's irrigation that
  decision tables test (`hru(j)%irr_yr`, `irr_year`), as SWAT+ adds its own;
- the runoff goes on `irrig(j)%runoff`, which `surface` adds to the day's surface runoff
  (`surfq`, printed as `surq_cont`), and which SWAT+'s surface runoff lag (`sq_surfst`) sends on
  over the next days (`surq_gen`); the 0.11 read includes it;
- either restarts the days since the last irrigation (`pcom(j)%days_irr`, the `days_irr`
  condition), as each of SWAT+'s irrigations does;
- the nitrate and soluble P go into the top soil layer, `soil1(j)%mn(1)%no3` and
  `soil1(j)%mp(1)%lab`, as fertilizer's do, before the day's water routing and nutrient
  processes, so the runoff, percolation, lateral flow and plants take them from there.

Refused: a negative value; a value on an HRU of no area; any value on a wetland or paddy HRU
(`surf_stor` in `hru-data.hru`), where SWAT+ irrigates the ponded water, not the soil, zeroes
the runoff, and its own paddy irrigation (`wet_irrp`) replaces the day's after the hook; and a
nitrate or P mass with no water set into that HRU's soil for the day, since the mass comes with
the water (and once one is set, that water can't be set back to 0). An HRU a decision table
turns into a wetland during the day (`actions.f90`) takes none of what was set, and reads 0.
Zero is always accepted, and setting 0 everywhere every day is stock SWAT+, byte for byte.

What SWAT+ doesn't keep, and the reads therefore are the only record of: the set nitrate and P
(no `hru_nb` column takes irrigation's nutrients; the soil's nitrate and P rise), and the runoff
(SWAT+ prints an irrigation's runoff in `surq_cont` and `surq_gen` but not in `irr`, for its own
irrigation as for the set one, so `hru_wb`'s printed balance is short by it). Not written: a line
in `mgt_out.txt`, which SWAT+ writes for its own irrigation. Salts and other constituents in the
water aren't exposed.

**On a day with rain, the runoff comes out of the rain** (Found in SWAT+ 62.0.1, item 24):
`hru_control` takes the rain's infiltration as `precip_eff - surfq(j)`, and by then `surfq`
holds the irrigation's runoff too. So an irrigation's runoff, SWAT+'s own or set, adds water to
the HRU only by what it exceeds the day's rain infiltration by; the rest leaves in the rain's
place. A model that books the runoff as water applied should apply it on dry days, or put it
into the soil instead and let SWAT+ make the runoff. Documented, not patched.

The tests (`tests/test_irrigation_applied.py`, Osu_1hru made upland, two years): nothing set and
0 set every day are stock; water set on 30 days of a summer reads back as set, prints as `irr`,
raises the soil by what went in and the runoff by what was set that day, and closes over the
run, within 0.5 mm of 192 mm (180 into the soil, 12 of runoff on dry days), and day by day as
SWAT+ prints it; a decision table's 21.25 mm on
its own days prints with the set water added; 20 kg of nitrate set with water on one day all
leaves the HRU within the run (2.0 kg/ha, no crop), through SWAT+'s percolation,
denitrification and runoff, and the runoff's nitrate and P rise that day; a rainy day's runoff
adds nothing (item 24); a paddy is refused; every refusal keeps nothing; all four every day run
in bounds on the checked build; and a set saved or branched before its day goes in after.
Saved states carry what is set and what went in (`SWXSTATE-8`); a state saved by 0.14
(`SWXSTATE-7`) or 0.13 loads with none set.

### Setting fluxes

- A set value applies to the next day only. Anything SWAT+ would not use
  as given is refused with `@error` (an `ExchangeError` in Python), never
  accepted and dropped: a value that isn't a finite number, or is too large
  for a 4-byte real, and the cases below. The one exception is a set that
  provably changes nothing, which is taken as that, so a client (CSDMS's
  bmi-tester among them) can set back what it read: NaN where the read is
  NaN (no record that day, none computed; Python drops those indices
  before sending), and a constituent mass of 0 on a channel with no gain
  set, or into a soil layer with no groundwater set (the exchange returns
  before its refusal, since no mass can be pending).
- **Point sources** (`rec`) must be daily recall objects (type 1). The
  value replaces the recall file's flow for that day; the other
  constituents stay as in the file. Refused: sub-daily, monthly, yearly and
  constant recalls, whose records have other shapes (setting one used to
  write into the wrong place, or past the end of the array), and a day
  outside the recall file's years, for which SWAT+ uses no flow at all.
- **Water allocation demand** (`pou`) replaces the demand `wallo_start_day`
  computed. As SWAT+ does, it is capped at the place of use's `rate_max`
  and split among its points of diversion by their fractions. It affects
  withdrawals from channels, aquifers and reservoirs, which SWAT+ makes
  during the command loop, on the day it is set for. SWAT+ takes water from
  outside sources, water towers and unlimited sources inside
  `wallo_start_day` before it recomputes the demand, using the previous
  day's; so those get a set demand on the following day, exactly as they
  get SWAT+'s own. That lag is SWAT+'s, and the wrapper keeps it.
- **The groundwater exchange**: daily routing only, and channels with
  length (above). A mass with it needs a gain set first for that channel
  and day, can't be negative, and makes a later loss for that day an
  error, since a loss takes the outflow's own concentration.
- **Point source loads** replace the day's load in the records SWAT+
  reads: `recall(i)%hd(day,yr)` for nitrate and phosphorus and the rest of
  the record's masses (sediment and its size classes, organic N and P,
  ammonium, nitrite, chlorophyll a, CBOD, dissolved oxygen; 0.22.0), and
  `rec_salt(i)%hd_salt(day,yr)` for salt, which also needs the point
  source's record in `salt_recall.rec` to be daily (type 1) and cover the
  year. A load on a diversion (a negative flow, set or SWAT+'s own) is
  refused, and so is a negative flow on a day a load is set: SWAT+ gives a
  diversion the channel's concentration (`recall_salt`, `recall_nut`).
  Saved states carry the loads set for the next day (`SWXSTATE-13` for the
  rest of the record; a state saved by 0.21, `SWXSTATE-12`, loads with
  none of them set).
- **Irrigation applied from outside**: upland HRUs with area; a mass with
  water into the soil (Irrigation applied from outside).
- Storage can't be set.

### Setting states

A state is set differently from a flux. A flux is an input SWAT+ takes for
the day, so a set flux goes in at the start of the day or where SWAT+ uses
it. A state is something SWAT+ computes from yesterday's state each day, so
a value set at the start of the day would be overwritten. Instead, each
settable state has a hook placed right after SWAT+ computes it and before
anything uses it. The hook replaces SWAT+'s value for that day with the
value set, and SWAT+ carries it into the next day as it would carry its
own. As with fluxes, a set lasts one day, so a held state is set every day.

Soil layer temperature is the first. `stmp_solt` computes it at the start
of each HRU's day in `hru_control.f90`. Snowmelt, the frozen-soil curve
number (`sq_dailycn`) and percolation (`swr_percmicro`, which stops at or
below 0 °C) come after. The hook, `exch_hru_soil`, is the line after
`stmp_solt`. Uses: a soil temperature from another model, or a rule in the
caller, such as keeping a layer just above 0 °C under lasting snow (just
above: SWAT+ tests `tmp <= 0.`, so a layer held at exactly 0 °C still
counts as frozen). SWAT+ 62.0.1
lets half the snow's insulation through (`stmp_solt.f90`), so soils under
snow can sit at −5 to −8 °C and stop percolating all winter.

**What a set state means.** It overrides SWAT+'s own model of that state,
and SWAT+'s soil temperature isn't an energy balance (it's an empirical
lag), so no heat is accounted for. A study that sets a state states the
rule it used and why. With gwflow's heat transport on, gwflow can change
layer temperatures later in the day (`gwflow_soil.f90`).

The soil cover of soil evaporation is the second (The soil cover, below).
It is not a state SWAT+ carries from day to day but a value it computes
and uses within the day, so the hook replaces it for that day's soil
evaporation only, and what it changes carries on through the soil water.

Each HRU's daily curve number is the third (The curve number, below).
Like the cover, SWAT+ computes it again each day rather than carrying it,
so a set changes that day's runoff and carries on through the soil water.

The saturated zone flags (The water table) are the wrapper's own state,
not SWAT+'s: nothing in SWAT+ computes them, so a set is kept until set
again, not for one day.

**Adding another state** takes, for each one:
1. the point in SWAT+'s day after it is computed and before anything uses
   it, and nothing later in the day that changes it again;
2. one call there in the patch, and the variable's read, set and grid in
   `bmi_exchange_module.f90`, with its set values saved in the state;
3. the tests every settable variable has: nothing set is stock; setting
   SWAT+'s own value back every day is stock; a set changes that day and
   then only through SWAT+'s own carry-over; it runs in bounds on the
   checked build; a set saved before its day applies after loading.

### The soil cover

`et_act.f90` scales each day's potential soil evaporation by a cover
factor: `cover = pl_mass(j)%ab_gr_com%m + pl_mass(j)%rsd_tot%m`, the plant
community's above-ground mass plus the surface residue (kg/ha), then
`eaj = Exp(-5.e-5 * (cover + 0.1))`, or 0.5 under snow (`sno_mm >= 0.5`),
and `es_max = pet * eaj`. The above-ground mass includes wood: a forest of
40 t/ha above ground has `eaj` about 0.13, and one of 170 t/ha about
0.0002, so its soil hardly evaporates in any season, leaf-off included,
while a dormant grass's (little mass, little residue) evaporates near PET
(Found in SWAT+ 62.0.1, item 26). The hook, `exch_hru_cover`, is the line
after `cover` is computed and before `eaj` uses it; a cover set for the
day replaces SWAT+'s. A rule for a better cover, such as a forest's leaves
and residue but not its wood, belongs to the caller; the reads give it
SWAT+'s own pieces.

- `soil_surface_cover__mass-per-area_density` (kg m-2; kg/ha is 10^4
  times it): set for the next day; read after it, the cover the day's soil
  evaporation used, set or SWAT+'s own. `et_act` computes no cover on a
  day the canopy's storage takes the whole PET (`pet <= 1.e-6` after it),
  and the read is then NaN and a set cover isn't used. Under snow SWAT+
  takes `eaj = 0.5` whatever the cover, and on a wetland with water its
  evaporation doesn't use the cover: a set cover is used there as SWAT+'s
  own would be, not at all. Refused: a negative value.
- `land_vegetation__above-ground_mass-per-area_density`,
  `land_vegetation_leaf__mass-per-area_density` and
  `land_surface_residue__mass-per-area_density` (kg m-2): the community's
  above-ground and leaf mass and the surface residue at the end of the day.
  SWAT+ sums the community's masses in `pl_community`, after `et_act` and
  before the day's growth, and takes off what senescence and dormancy drop
  later in the day; so the above-ground mass plus the residue read at a
  pause is, to the bit in SWAT+'s 4-byte arithmetic, the cover the next
  day's `et_act` computes, unless that day's decision tables (harvest,
  kill, burn) change it first. The first day's cover is the residue alone:
  the masses aren't summed until `pl_community` first runs (item 27).

SWAT+ 62.0.1 marks no plant as a tree. Its tree-like logic keys on
`plants.plt`'s `typ == "perennial"` (`pl_partition`'s 0.02 leaf fraction,
commented "forest"), which takes in perennial grasses as well, so the
wrapper doesn't expose a tree flag: a study knows which HRUs are forest
from its own land use and plant communities (`plant.ini`).

The tests (`tests/test_soil_cover.py`, Osu_1hru made an evergreen forest
growing from the start, 50 t/ha of biomass and 10 t/ha of residue, two
years): nothing set is stock; the cover read in one run, set back for the
same day in another, is stock, byte for byte; each day's cover is the
above-ground mass plus the residue read before it, to the bit; 1 t/ha set
on one summer day leaves the days before as stock's, raises that day's
soil evaporation and the next day's cover is SWAT+'s own again; a cover set
under snow changes nothing; a cover of the leaves and residue every day
(about 360 kg/ha, against SWAT+'s 40,000) raises the soil evaporation from
44 to 250 mm a year and ET from 164 to 370 (the project's PET), and the
water balance closes day by day as stock's does and over the run within
0.5 mm; refusals keep nothing and a set lasts one day; a cover every day
runs in bounds on the checked build; and a set saved or branched before its
day goes in after. Saved states carry what is set and the day's cover
(`SWXSTATE-9`); a state saved by 0.15, 0.14 or 0.13 loads with none set.

### The curve number

`surface.f90` calls `sq_dailycn` each day for every HRU that isn't a
wetland (`hru(j)%dbs%surf_stor = 0`). It sets `cnday(j)` from the
profile's water: a retention `r2 = smx * (1 - sw / (sw + exp(wrt1 - wrt2 *
sw)))`, at most `smx`, the retention at the curve number for dry
conditions (CN1, `smx = 254 (100 / cn1 - 1)` mm, set by `curno` at the
start and whenever a decision table or operation changes `cn2`); on frozen
soil (layer 2 at or below 0 °C) `r2 = smx (1 - exp(-cn_froz r2))`; at
least 3 mm; and `cnday = 25400 / (r2 + 254)`. `sq_volq` then takes it for
the day's runoff, if the day's effective rain is over 0.1 mm (`sq_daycn`:
`surfq = (P - 0.2 r2)^2 / (P + 0.8 r2)`, with urban impervious area at CN
98 as before), and `hru_control` prints it as `hru_wb`'s `cn`. Nothing
later in the day computes it again on that path, and nothing carries it
to the next day (`sim_initday` zeroes it). The hook, `exch_hru_cn`, is the
line after `sq_dailycn` (patch 0008); a curve number set for the day
replaces SWAT+'s.

SWAT2012 had a second method, the curve number from plant ET (`ICN = 1`,
with `CNCOEF`), whose retention is carried from day to day: it grows with
the day's PET, damped as it nears `smx`, and shrinks with the day's
precipitation less the water that leaves the profile. SWAT+ dropped it
(`codes.bsn`'s `cn` is read and not used, in 61.0.2, 62.0.1 and main).
A rule like it belongs to the caller: the retention is the caller's state,
and the reads give it the pieces: `smx` and the day's effective
precipitation here, the day's PET, runoff (`surq_gen`, SWAT2012's `qday`),
lateral flow and percolation as curated variables, and tile flow as
`hru_wb:qtile`. SWAT2012 took off the day's precipitation as it stood after
snow and the canopy, plus run-on: SWAT+'s `precip_eff`, not `hru_wb:precip`.

- `land_surface_water__runoff_curve_number` (dimensionless): set for the
  next day; read after it, the curve number the day's runoff took, set or
  SWAT+'s own, which is the `cn` printed. NaN on a day `surface` didn't
  run: every day on a wetland, and there a set isn't used. On a day with
  0.1 mm or less of effective rain SWAT+ computes no runoff, so a set
  changes only the `cn` printed. Refused: a value not above 0 or above
  100 (`sq_daycn` takes the retention as `25400 / cn - 254`, 0 at 100),
  and any set on a project run with Green-Ampt (`codes.bsn` `gampt`),
  whose `sq_greenampt` takes the day's curve number for its first step's
  conductivity and computes it again in each step.
- `land_surface_water__runoff_curve_number_max_retention_depth` (m):
  `smx` as `curno` last set it, read only. A curve number at `smx` is
  `25400 / (smx + 254)`, the lowest `sq_dailycn` gives.
- `land_surface_water__effective_precipitation_volume_flux` (m s-1; mm/day is
  86,400,000 times it): `precip_eff` as the hook finds it, read only. It
  starts as the day's precipitation (`hru_control`); `sq_snom` takes
  snowfall out and adds melt, `sq_canopyint` takes the canopy's catch, and
  `rls_routesurf` adds run-on from upslope units (`ls_overq`); `sq_daycn`
  splits it with the curve number. Nothing after `surface` changes it.
  NaN where `surface` didn't run (a wetland).

A set overrides SWAT+'s curve number method for the day, frozen soil
included; nothing else changes. The water the day's runoff takes, more or
less, stays out of or goes into the soil as SWAT+'s own runoff does, so
the balance closes as stock's does.

The tests (`tests/test_curve_number.py`, Osu_1hru as the soil cover tests' forest, two
years): the read is the `cn` printed and never below the curve number at
`smx`; nothing set is stock; the curve number read in one run, set back
for the same day in another, is stock, byte for byte; 95 set on a summer
storm day leaves the days before as stock's, raises that day's runoff,
dries the soil and the next day's curve number is SWAT+'s own again, no
higher than stock's; with 85 every day, SWAT+'s split of the effective
precipitation read gives the printed `surq_cont` less the day's saturation
excess, in 4-byte reals, and on
snow days the read isn't `hru_wb`'s `precip`; 60 set on a dry day changes
only the `cn` printed;
on the paddy a set changes nothing; 85 every day keeps the water balance
closed day by day as stock's does and over the run within 0.5 mm;
refusals keep nothing and a set lasts one day; a set under Green-Ampt is
refused; a curve number every day runs in bounds on the checked build;
and a set saved or branched before its day goes in after. Saved states
carry what is set and the day's curve number and effective precipitation
(`SWXSTATE-15`); a state
saved by 0.23 loads with none set.

### The land use

`land_surface__land-use_index` is an HRU's land use as its row in landuse.lum (`hru(j)%land_use_mgt`,
1-based, in the file's order; `SwatPlusBmi.land_uses()` gives the names). Setting it to another row
runs SWAT+'s own land use change at once, at the pause (`exch_lu_change`): the wrapper holds a
decision table of one row, an `lu_change` action on that HRU to that land use, points SWAT+'s
`d_tbl` at it, calls `actions` (actions.f90), and points `d_tbl` back. So the code that runs is
SWAT+'s, line for line: the land use and its name, `hru_lum_init` (plant community, schedule,
structures, curve number row, conservation practice), `plant_init` (the plants rebuilt, the surface
residue reset to the new community's), `cn2_init` (CN2 from cntable.lum, so a `calibration.cal`
change to `cn2` is not carried), the USLE factor, and the line in `lu_change_out.txt`. It sets no
storage: the soil water, snow and lag stores stay where they are. A set to the row the HRU already
has is no change and runs nothing, so `get_value` can be set back.

Why at the pause. A scenario table's `lu_change` on day D runs in `time_control`'s conditional
reset, after the day's weather and before the pause that ends day D-1; a set at that pause runs
after it. Between the two SWAT+ runs only manure allocation (`mallo_control`), which can read the
plants, and zeroes the day's irrigation and sediment budget, which a land use change doesn't touch.
So with no manure allocation, a set at the pause of day D gives every output file byte for byte
what a `scen_lu.dtl` change on day D gives stock SWAT+ (`tests/test_land_use_set.py`). A project
with manure allocation stays refused, for three reasons read in the 62.0.1 source: on the day of
the change `mallo_control` would evaluate the HRU's manure demand on the old land use, where a
table changes it first, which no set at a pause can reproduce without moving SWAT+'s day order;
`mallo_control` itself reads `mallo%src(isrc)` with `isrc` still 0 in its first comparison and
calls `actions` with the decision table's database number where `actions` indexes the HRU's own
tables (`pcom(j)%dtbl`), which a land use change rebuilds; and no project that ships with SWAT+
has a `manure_allo.mnu` to test the identity on.

What a change drops. `plant_init` rebuilds the plant community and its pools: the plants
(`pl_mass(j)%tot`), the surface residue (`pl_mass(j)%rsd_tot`, reset to the new community's
`rsdin`) and each plant's fresh residue in the soil layers (`soil1(j)%pl(ipl)%rsd(k)`, the pool
`cbn_rsd_decomp` decomposes), reallocated and so set to 0 by `organic_mass`'s default
initialization. Eight reads give what was there, read before a set, and what is there, read after:
the plants' whole mass, N and P, the surface residue's N and P, and the soil layers' residue, N and
P, each summed over the plants as SWAT+ holds them at the read. The community sums SWAT+ keeps
(`ab_gr_com`, `tot_com`) are made in `pl_community`, later in the HRU's day, so
`land_vegetation__above-ground_mass-per-area_density` read just after a set is still the old
community's; the eight are not. A land use with no plant community (`plnt_com` null, as `urbn_lum`)
rebuilds nothing: `plant_init` sets the plant count to 0 and leaves the pools, which SWAT+ no longer
reads, so the plants and soil layers' residue read 0 after the set and the surface residue is kept.

Refused, with the value kept as it was: a value that isn't a row of landuse.lum; manure allocation;
and a land use whose schedule has auto operations no HRU started with (Found in SWAT+ 62.0.1, item
30), which stock SWAT+ can't run. Everything else is SWAT+'s behaviour and passes through: what
`lu_change` keeps and drops (`tconc` and the hydrology record kept, `urb_lu` not reset to 0 when the
new land use isn't urban, tile and septic not installed) is the caller's to know. A wetland or
paddy HRU keeps its surface storage, as with a table.

The change is in SWAT+'s memory, so a save, a load and a branch carry it as they carry a table's.
A set after a load takes effect in the loaded run, so a scenario's changes after a shared
warm-up's saved day are set after the load (a scenario table's dates are in the saved memory, so a
load would bring back the warm-up's tables). A warm start with new parameters keeps the saved
run's post-change values for an HRU changed before the saved day, as for a table's change.

### Setting weather records

Weather is neither a flux set for the day nor a state. SWAT+ reads each
day's weather in `climate_control`, which runs before the pause that
precedes the day, and precipitation one day earlier still
(`cli_precip_control` reads the next day's record into `precip_next`, which
decision tables test during the day). From the day's weather it builds the
mean temperature, PET, the 30-day precipitation and PET sums, heat units,
the stream temperature's air lag and the generator's wet and dry state. A
value put in after that would leave all of those built from the old one.

So a weather value is written into the gage's record (`pcp`, `tmp`, `slr`,
`hmd`, `wnd` in `climate_module`), where the file's value would be, for a day
SWAT+ hasn't read: from the day after the coming one, or for precipitation
the day after that. Nothing reads a record before its day, so the run is the
run whose file held the value, which the tests check byte for byte. A
record can be set again until it's read. Records are module state, so
branches and saved states carry them. Refused: a day already read, a day
outside the gage's records (SWAT+ would generate it), a day after the run, a
gage with sub-daily records, and values SWAT+ would read otherwise
(negative precipitation, solar radiation or wind, a temperature of -97 or
below, which SWAT+ reads as missing, a humidity outside 0 to 1).

A pause before the first day's weather would let those first days be set
too, but it moves where the first pause, branches and day-0 saves happen,
so it's left for later. The first days come from the files, and
`project.write_weather` writes them there before the run starts (tested:
written first days and set later days are byte for byte the run on files
holding the whole series).


### Parameters at initialize

Parameters change once, before the first day, through SWAT+'s own
`calibration.cal`: `[[parameter]]` tables in the TOML config (or
`calibration.write_changes`) become rows after the project's own, in the run
copy, and SWAT+ reads and makes them (`proc_cal`: `cal_parmchg_read`,
`cal_conditions`, `cal_parm_select`). Never as a `set_value` partway
through: SWAT+ derives values from its parameters while it starts up, and
a later change wouldn't reach them. The wrapper writes the file and nothing
else, so a run with changes is the run stock SWAT+ makes from the same file;
the test runs both and compares them byte for byte.

What SWAT+ does with each change isn't what its file format suggests, so
the wrapper refuses on evidence. `tools/audit_parameters.py run` tries each
parameter in the SWAT+ editor's `cal_parms.cal`, as 2.2.0 wrote it (in
SWAT+'s example projects) and as 3.1.0 has it (rebuilt from the editor's
update code; unchanged through 4.0.0), keyed by name and object type, alone,
as an `absval` for
every object, on both test projects with everything printed daily, and
compares every output file with the run without it under the same list
(two identical runs first, to leave out anything that differs between
them; the unset
`cons_bmix` column masked). `summary` turns that into
`src/swatplus_bmi/calibration-62.0.1.json` and the table in
`docs/parameters-62.0.1.md`, with SWAT+'s source read for every change
that moved nothing:

Of 274 rows:

- **made** (91): moved an output on a project with its objects.
- **skipped** (22): no case in `cal_parm_select`; refused. Editor 3.1's
  HRU `lai_pot`, `harv_idx` and `phu_mat` are among them.
- **refused** (50): used only while SWAT+ starts up, before `proc_cal`
  (33, from `hrudb_init`'s copies of `nperco` and the other nutrient
  coefficients and `aqu_initial`'s starting aquifer to the rating curves);
  overwritten (4: a soil's pools, which `soil_nutcarb_init` sets again right
  after `proc_cal`); never read (5); `d50`, reset to 1.0 each day;
  `tile_latk`, which changes the tile lag; the six plant rows.
- **not checked** (111): no test project has their objects, or their
  process doesn't run there (Osu_1hru's one HRU is a rice paddy, whose
  runoff doesn't use the curve number; neither project has tiles,
  elevation bands or pesticides). Allowed, with a warning.

Also refused: an `absval` outside `cal_parms.cal`'s range (SWAT+ clamps it
without a message), a change type `chg_par` doesn't know (it has no
default and returns whatever memory held), objects outside the project's
count for the type, `layers` on anything but a soil parameter, and
conditions other than `hsg`, `texture` and `landuse` with `=`, or on
anything but HRU, soil and layer parameters (the condition code reads the
HRU arrays at the object's number, whatever the object). The project needs
a `cal_parms.cal`; without one SWAT+ makes no change at all. The 15 names
SWAT+ has code for that neither editor list has (`nperco_h` and the other
HRU-level nutrient coefficients, gwflow's `tile_K`) aren't checked, so
they're refused.

Reading the source is where errors creep in, so each reason names the
routine and, where it matters, the line. One was caught on the second
pass: `soil_nutcarb_init` is called from `main.f90.in` (line 126, after
`proc_cal`, on purpose, so the carbon pools' start-up fractions take
effect), which a search of the `.f90` files alone missed.

Prior art: the SWAT+ team's
[swatplus-calibration-test-suite](https://github.com/swat-model/swatplus-calibration-test-suite)
(C. J. Chawanda, 0.1.0, September 2023, for 60.x executables) reports which
parameters are sensitive, and whether a change through `calibration.cal`
gives the same result as one in the parameter's own file. The audit here
asks the first question of 62.0.1 and reads the source for the answers; its
second comparison, made with its parameter tables, is the next step.

Objects and conditions are tested on Ames_sub1 by the first day's curve
number (`hru_wb:cn`): later days can't show which HRUs changed, because
its decision tables draw from one random number generator in HRU order,
so a change in one HRU shifts the draws of the ones after it, in stock
SWAT+ too.

## Time

BMI time is days since the start of the simulation: `get_time_units()`
returns `days since 2010-01-01 00:00:00`, the form eWaterCycle expects.
Start time is 0, the step is 1, and current time is the number of days
done. `update_until(t)` needs a whole number of days and sends one
`run n`.

`get_value_ptr` is declined (NotImplementedError). The values live in the
SWAT+ process, so there is nothing to point to; grpc4bmi declines it for
the same reason.

## Snapshots

The required test for any snapshot method: snapshot at day N, restore or
branch, continue, and match an unbroken run bit for bit, every output file.

Both wrappers do what follows, under Python's names here and as `Branch`,
`SaveState` and `LoadState` in C++ (`cpp/README.md`). They write the same
folder, so a state saved by one loads in the other.

### Branching in memory (done; on Windows, a save and a load)

`branch(run_dir)` duplicates the paused SWAT+ process with `fork`. Both
copies have the same state down to every saved local and the random number
generator. A warm-up is run once, and every scenario branches from it.

1. The caller sends `flush`; SWAT+ writes out every open file's buffer.
2. The caller copies the run folder to the branch's folder and makes two
   named pipes.
3. The caller sends `branch`. SWAT+ forks. The parent replies
   `@branched <pid>` and goes on as before.
4. The child closes the parent's reply channel, moves to the new folder,
   points standard input and output at `/dev/null` and standard error at
   its own `exchange.err`, and reopens every open file in the new folder at
   the same place (start or end). It then talks over the named pipes and
   replies with the same `@paused` line.

Before forking, SWAT+ checks its open files and refuses the branch when one
can't be carried: a file outside the run folder (an `out_path` in
`file.cio` that leads out of it), which the copy doesn't have and both
processes would write to; or a file open partway through, which can't be
reopened at the same place and would be shared, both processes reading from
one position. gwflow reads `chan_depth.gw` and `pond_div.gw` a line a day,
so a gwflow project with those files can't be branched or saved. Neither
test project has such a file at any pause. An `out_path` inside the run
folder is fine.

SIGCHLD is ignored in the parent, so finished branches are reaped and leave
no zombies. A branch outlives its parent. The C helper (`bmi_fork.c`) is
four functions for branching: `fork`, `chdir`, rewiring the standard
streams, and `getpid`; and five that move arrays (Protocol): a copy of a
standard stream's descriptor, open, close, and whole reads and writes. A
branch closes its copies of the parent's channels, so the parent's caller
still sees the end of the parent's replies, and opens its own on the named
pipes.

Windows has no fork. There the C helper's stream, open, close, read and
write functions are the C runtime's, with every descriptor binary, and
`fork` fails, so SWAT+ refuses `branch`. The Python side branches instead by
saving the paused state to a temporary folder and loading it in the
branch's folder with a new process (`Exchange._branch_by_loading`): the same
state, and the same tests pass, but making it takes a load's time, and it's
refused where a save is (0.12.0).

Tests: branch at day 0, 365, 1000 and the last day, with parent and child
stepped in turn; a branch of a branch; and three water allocation scenarios
from one warm-up, each identical to the same scenario run unbroken.

### Saving to a file (built; every platform)

`save_state(path)` writes a folder: `state.bin`, with all of SWAT+'s module
state and the values set for the next day, and `run/`, a copy of the run
folder (subfolders too, so an `out_path` inside it) with every output file
complete up to the pause. `load_state(path)` carries on from it in a new
process. `get_state()` and `set_state(bytes)` do the same with the folder as
bytes. A save is refused for the same open files as a branch.

**The run settings go with the state.** The TOML keys that change what SWAT+
computes, `held_lateral`, `routing_fix`, `channel_surface` and `channel_routing`
(`swatplus_bmi/settings.py`, the one list of them), are SWAT+ start options
and module flags. A save writes them twice: in `state.bin`, and beside it in
`settings.toml`, a record a person or a coupling (Basin Ledger's restart
check) reads without starting SWAT+. A branch keeps them (the forked process
has them; on Windows the load is started with them). A load reads the record
first and compares it with the loading run's settings, the config's: a
difference is refused (`SettingsMismatch`, one line per setting with both
values) before anything is stopped, so the model goes on as it was;
`settings="state"` goes on with the state's, and the loading process is
started with them. A warm start keeps this run's settings, so there a
difference is always refused. At the saved day `read_head` reads the flags
`state.bin` holds into locals and refuses (`@error`, then a stop) a state
run with other settings than the process was started with: a load never
changes a run's settings. A state saved by 0.22 or before has no record and
reads as stock for every setting, with a warning; one that was in fact run
otherwise (routing fix on, saved by 0.18-0.22, say) is refused by SWAT+,
and a `settings.toml` written into its folder saying what it was run with
lets it load. A key a record lacks reads as stock, which a state saved
before that key existed was (`tests/test_state_settings.py`). Until this
record, a loaded state's flags silently replaced the loading process's.

**The serializer is generated, never written by hand.**
`tools/gen_serializer.py` reads the release's module declarations and writes
`bmi_state_module.f90`; `build.sh` runs it for every build. For 62.0.1 that's
66 modules, 2,049 variables and 524 derived types, about 60,000 lines.

- Intrinsic scalars and fixed-size arrays get one write.
- Allocatable arrays get a flag (allocated or not), their bounds, then
  their values.
- Allocatable scalars, including deferred-length strings, get a flag, a
  length and a value.
- Every derived type gets a recursive write routine and a read routine
  that handle its components the same way. Four type names are defined in
  two modules each, so types are keyed by their module.
- Every module variable is preceded by a tag naming it. The file header
  records a digest of the generated code, so a state is only loaded by
  the build that wrote it; any other build is refused (tested).

`tools/state_inventory.py` gives the scale:

| | |
|---|---|
| modules | 67 (65 with variables) |
| module variables | 2,055, of which 1,049 are allocatable and 1,142 are derived types |
| derived types | 521; 128 have allocatable components; none has pointer components |
| module pointers | 7: `d_tbl`, `wbody`, `h`, `pl_cp`, `pl_db`, `wbody_prm`, `wbody_wb` |
| implicitly saved locals | 5,379 in 537 procedures |

**What's left out, and why that's safe:**

- **The 7 module pointers.** SWAT+ points each at a table entry just
  before it uses it, so a value left from before a load is never read.
  Checked by reading every assignment and use in 62.0.1 (Nov 6, 2026):
  `d_tbl` is set just before every call to `conditions`, `actions` and
  `res_hydro`; `wbody`, `wbody_wb` and `wbody_prm` at the top of
  `res_control` and `wetland_control`, within the branch that uses them;
  `pl_db` is set but never read; `h` and `pl_cp` are never used. Nothing
  calls `associated` on them. The save/load tests pass with them left out.
- **Saved locals, except the few that carry state.** In Fortran a local
  with an initializer (`real :: rto = 0.`) keeps its value between calls,
  so 5,379 locals in 537 procedures are technically state. A local can't
  be reached from outside its procedure, so the serializer can't save it
  where it is. To find which ones matter, `tools/reset_saved_locals.py`
  rewrites the locals to be set on every call instead (5,372 of them; the
  rest have an explicit SAVE, or are pointers or parameters), and
  `build.sh --nosave` builds that variant.
  - On Osu_1hru, in five variants, its output is identical to stock.
  - On Ames_sub1 it isn't. `write_hdr` in `soil_nutcarb_write_legacy.f90`
    is a "header written" flag, and resetting it writes the soil carbon
    layer headers again. A save/load test on Ames showed the same two files
    differing, and nothing else.
  - On Osu_1hru with salts (0.5.0), `scoef` in `sd_channel_control3.f90`
    carries state: SWAT+ sets it only on days whose travel time is longer
    than the routing step and uses the last value otherwise (Found in
    SWAT+ 62.0.1, item 15). Resetting it changes the channel's salt from
    day 56.
  - Locals like that are listed per release in
    `patches/<tag>/carried-locals.toml`; for 62.0.1 the list is those two.
    `tools/carried_locals.py` moves each into a generated module
    (`bmi_locals_module.f90`) at build time, and the procedure uses it
    under its old name. A module variable keeps its value between calls
    just as a saved local does, so SWAT+ behaves the same; the tests that
    compare against stock still pass. The serializer then saves it.
  - The no-saved-locals build leaves listed locals alone, so its test
    checks that the list is complete. With the list, Ames_sub1 matches
    stock, and so does saving and loading on Ames
    (`tests/test_saved_locals.py` and `tests/test_state.py`, under
    `-m full`).

  The list is complete only for the procedures these projects run. A
  coverage build (stock compiled with
  `--coverage`, the five Osu_1hru variants run, `gcov -f` over the
  counters) shows how far that is. It ran 432 of SWAT+'s 1,394 procedures,
  including 325 of the 537 with saved locals: 2,906 of the 5,379 saved
  locals, about 54%. Those not run are mostly gwflow (24), salt and
  other constituents (39), reservoir (20), calibration (19) and pesticide
  (15) code, and parts of the wetland code. Ames_sub1 (12 HRUs, crop
  management) adds more (not yet counted), and a project with reservoirs
  and pesticides would widen it further. A new release, or a project that
  runs code the tests haven't, should be checked with `build.sh --nosave`
  and `pytest -m full` before relying on save and load. Saved locals don't
  affect branching: a fork copies them with everything else.
- **Random numbers.** SWAT+ doesn't use Fortran's generator. Its own
  (`aunif.f90`) keeps its seeds in module variables (`rndseed`,
  `rndseed_cond` in `climate_module`), so they are saved.

**The loop counters.** The year and day counters of `time_control`'s loops
are locals, not module state, so a new process can't just read the state
and carry on. Instead, `load` is given right after startup. The process
then runs forward to the saved day without computing it: the pause hook is
`if (exch_pause()) cycle`, and it returns true for each day before the
saved one. That skips the rest of the day: no command loop, no outputs. At
the saved day's pause, the process reads the saved state over its own,
closes its output files, and replies `@restore`. The caller then puts back
the saved run folder's files (SWAT+ rewrote them at startup) and answers
`restored`. SWAT+ reopens the files at their ends and pauses with the saved
`@paused` line. A state also lists the output files the saving process had
open; any of those the loading process hasn't opened yet is opened at its
end too. SWAT+ opens some files only on their first write (the salt
balance's units 5080–5086, as `fort.<unit>`); without this, the loaded
run's first write would start the restored file again from the top. The year-end processing that runs during the skipped years
changes only state that the load replaces, and anything it writes to
output files is discarded when the saved files are put back.

**Tests** (`tests/test_state.py`):

- Save at day 0, 365, 1000 and the last day, load in a new process, and
  continue. Every output file matches stock, and the run that was saved
  also carries on unchanged.
- Every output variable read after loading equals the saved value exactly.
- A value set before saving applies after loading.
- Two water allocation scenarios from one saved warm-up each match the same
  scenario run unbroken.
- The `get_state`/`set_state` round trip works.
- A state from another build is refused.

On Osu_1hru, `state.bin` is 1.2 MB.

**Naming.** BMI 2.0 has no state functions. The nearest conventions are:

- **CSDMS bmi PR #112** (Rolf Hut, eWaterCycle; opened Sep 2022, still
  open). It adds `get_state` and `set_state` (with `_ptr` variants) to the
  spec: the whole model state in one request.
- **NGWPC's ngen fork** (merged Mar 2026). It passes serialized state
  through BMI variables (`serialization_create`, `serialization_state`,
  `serialization_size` (spelled `serializatoin_size` in the code),
  `serialization_free`, `reset_time`) and a `state_saving` block in the
  realization config (`direction` save or load, `path`, `type`
  `FilePerUnit`, `when` `StartOfRun` or `EndOfRun`).

The wrapper offers `get_state()` and `set_state(bytes)`, after the CSDMS
proposal, plus `save_state(path)` and `load_state(path)` as file versions.
The NGWPC variables could be added on top for ngen.

### A warm start with new parameters (prototype)

A load brings back the saved run's parameters with its storages: SWAT+ keeps both in the same
arrays. `load_state(path, parameters="own")`, right after `initialize`, keeps this run's: it
merges the saved state, the saving run's own start-up state and this run's, element by
element, taking the saved value only where the saved run changed it after starting. With the
same parameters it is the plain load, every output file. Generated with the serializer
(`swx_state_merge`); the state file is unchanged. Design, classification, risks and the
Rappahannock drift test: [warm-start.md](warm-start.md).

### Process freeze (container-only fallback)

On Linux, CRIU (Checkpoint/Restore In Userspace) can freeze the paused SWAT+
process to disk and restore it later, with no serializer. It needs Linux,
root or CAP_CHECKPOINT_RESTORE, and the same kernel and binary on restore,
so in practice it's for containers (Docker and Podman support
`checkpoint`). It's a fallback for long warm-ups on Linux servers, not a
general answer.

## What the tests prove

The claim is three sentences, and each has its own tests:

1. **With nothing set, every output file is stock SWAT+'s, however the run
   is driven.** `tests/test_faithful.py` runs each project stepped one day
   at a time while reading every variable every day, in uneven chunks,
   branched partway through a year (both copies run to the end), and saved
   and loaded there, and compares every file with a stock run, byte for
   byte. `tests/test_stepping.py`, `test_branch.py` and `test_state.py`
   add the mode switched off, branches and saves at the first and last
   days, and branches of branches. `test_routing_fix.py` adds Muskingum
   routing (`rte_cha` 1) with the routing fix off, and on with `rte_cha` 0
   or an hourly step, where it changes nothing; `test_channel_surface.py`
   the channel surface fix off (unset or `"swat"`) with either routing
   method. (On the test projects, which have at most
   one place of use and don't irrigate from a channel; one with places of
   use on several channels, or several on one, or irrigation from a channel,
   differs from stock 62.0.1 by the fixes, Patches that fix SWAT+.)
2. **A value set changes results only through that input.** Setting
   SWAT+'s own point source flow, loads or demand back every day, read
   from a first run, gives stock output, byte for byte, and so does a zero
   groundwater exchange every day. A set on one day changes only that day
   (`test_setting.py`, `test_groundwater.py`, `test_gw_soil.py`,
   `test_irrigation_applied.py`, `test_soil_cover.py`, `test_curve_number.py`,
   `test_water_table.py`), by
   exactly the water set (balances close). Every kind of set runs on a build with array bounds
   checked (`build.sh --check`). The channel itself is checked apart from SWAT+
   (`test_transport.py`): any 8-byte bit pattern, NaN payloads and
   signaling NaNs among them, goes to SWAT+ and back unchanged (`echo`), in
   arrays larger than a pipe holds, on a branch too; a 4-byte value set reads
   back to the bit; and a refused command leaves both ends in step.
3. **Anything that can't be carried out faithfully is refused.** Each
   refusal above has a test that it raises an error and leaves the run
   able to go on.

And for the build: every SWAT+ file the patch doesn't touch compiles to
the same object, byte for byte, as in the stock build
(`tools/build_parity.py`, in CI), and an executable built from other
swatplus-bmi sources is refused. In CI a test whose executable or project
is missing fails rather than skips, and an `exchange.log` that says a file
was left behind counts as a difference.

**What isn't proven.** The checks run on SWAT+'s two example projects, a
few variants of them, and whatever is added with `$SWATPLUS_BMI_PROJECTS`
(COMPATIBILITY.md lists the projects checked). Code those don't run (gwflow,
salts with aquifers or point sources, which stock 62.0.1 can't run, other
constituents, pesticide applications, most reservoir and wetland code,
calibration) is covered by the reasoning in this note, not by tests. The
generated reads are checked against every daily file that `Osu_1hru`
prints and the HRU files of `Ames_sub1`; neither project has a reservoir,
which is why reservoir records aren't generated yet. Of
the chemistry variables, an aquifer's salt recharge and a point source's
salt load have no project to run on, and SWAT+ prints no soluble P
recharge to check against. The
saved-locals list is complete only for the procedures the test projects
run. Saved states are checked on macOS and on Linux, each loaded on the
platform that wrote it. A state moved between platforms would be accepted
(its digest is of the generated serializer, the same on both) but hasn't
been tried.

## Code organization

- **swatplus-bmi** (this repository) has three layers, split by license and
  language:
  - `fortran/` holds new SWAT+ source files (LGPL 2.1, like SWAT+); these
    are what an upstream pull request would contribute.
  - `patches/<tag>/` holds the edits to existing SWAT+ files, one folder
    per supported release (COMPATIBILITY.md).
  - `src/swatplus_bmi/` is the Python wrapper. It's a separate program
    that talks to SWAT+ over pipes.
  If SWAT+ takes the exchange mode, `fortran/` and `patches/` go away from
  that release on, and this repository is the Python wrapper and tests
  against stock SWAT+.
- **The waterledger packages** don't depend on SWAT+ or on this
  repository. `CoolingWaterBmi` gets only the input it needs for coupling
  (a dry mode or a withdrawal limit).
- **Coupling** of the two lives where it's used: a demo (Plaster Creek)
  that depends on both, Northline's engine for client work, and an
  eWaterCycle plugin as its own small package.

## Found in SWAT+ 62.0.1

These are worth reporting upstream, separately from the exchange mode. The
ones swatplus-bmi patches are listed in [SWATPLUS_FIXES.md](../SWATPLUS_FIXES.md).

1. `recall_day.txt` labels the flow column `m^3/s`, but the values are
   m3/day. A daily recall of 86.4 raises channel inflow by 0.001 m3/s.
   (Shown by the point source tests.)
2. A recall used as a withdrawal (negative flow) isn't limited to the water
   in the channel. When it is larger than the channel's other inflow, the
   net inflow is negative, and `ch_rtmusk.f90` adds inflow to storage only
   `if (ht1%flo > 1.e-6)`. So nothing is taken and outflow is zero, but
   `recall_day.txt` records the full withdrawal, and the channel balance is
   off by the untaken part. `recall_nut.f90` limits the diversion's
   nutrients to what's in the channel, but nothing limits the water. In the
   curtailment test, 7,539 of 182,339 m3 recorded (4.1%) was never taken,
   on 198 low-flow days. (Shown by the curtailment test; draft issue in
   docs/upstream-issue-recall-diversion.md.) The wrapper warns when a
   negative point source is set, and `channel_entrance_water_x-section__volume_flow_rate`
   shows the shortfall. Withdrawals that must be limited to the water
   available belong in water allocation.
3. In `wallo_withdraw.f90`, for an aquifer point of diversion, storage is
   reduced before the withdrawal is computed from it:
   `aqu_d(j)%stor = (1. - rto) * aqu_d(j)%stor`, then
   `outflo_om%flo = rto * aqu_d(j)%stor * ...`. The aquifer loses
   rto × S, but the place of use receives rto × (1 − rto) × S. Nitrate
   and phosphorus have the same problem. With a 0.002 m3/s well on
   Osu_1hru's aquifer, the aquifer loses 172.8 m3/day and the user receives
   171.3. The gap grows as the aquifer drains; at rto = 1 the aquifer is
   emptied and the user receives nothing. (Shown by
   `test_aquifer_withdrawal_delivers_less_than_it_removes_swatplus_62_0_1`,
   which will fail when SWAT+ fixes it; draft issue in
   docs/upstream-issue-aquifer-withdrawal.md.)
4. `water_allocation_read.f90` opens the place of use and point of
   diversion files even when they don't exist
   (`if (.not. i_exist .or. ... /= "null")`), creating empty files in the
   run folder. (Found by reading the code.)
5. A yearly recall (type 3) is used in every year, inside its record or
   not: `command.f90` tests `time%yrc >= start_yr .or. time%yrc <= end_yr`,
   which is always true; the daily and monthly cases use `.and.`. (Found by
   reading the code; draft issue in docs/upstream-issue-recall-yearly.md.)
6. In `hru_lte_control.f90`, the end-of-growth decision table is checked
   with `call conditions (isd, icmd)`, passing the command number where the
   table number `iend` belongs (the start-of-growth call two lines up
   passes `istart`). (Found by reading the code; draft issue in
   docs/upstream-issue-hru-lte-conditions.md.)
7. The reservoir `weir` release in `res_hydro.f90` takes the crest height
   from `wet_ob(jres)%weir_hgt`, the wetland array, when it runs for
   reservoir `jres`. (Draft issue in docs/upstream-issue-reservoir-weir.md.)
8. With br2 = 0.9, `res_initial.f90` sets `br1 = (psa / pvol)**0.9`, so a
   reservoir's area at the principal volume is psa^0.9 ha. (Draft issue in
   docs/upstream-issue-reservoir-area.md.)
9. A `chn` change in `calibration.cal` is applied after the rating curves
   are built and never reaches the routing. (Draft issue in
   docs/upstream-issue-calibration-chn.md; `check_calibration` warns.)

10. In `sd_channel_control3.f90`, a transfer's salt and constituents
    (`obcs%trans`) are added to the incoming load `hcs1`, and then `hcs1`
    is set again from `obcs%hin(1)` before routing, so they never reach
    the channel. Nothing puts salt in a transfer in 62.0.1 (water
    allocation adds to `ob%trans` only), so water allocation returns carry
    no salt. (Draft issue in docs/upstream-issue-transfer-salt.md; the
    exchange's salt goes in through its own hook.)
11. An aquifer's soluble P outflow (`aqu_1d_control.f90`) is the day's
    recharge volume (`ob%hin%flo`) times `minp`, not the return flow, and
    the P arriving with recharge isn't kept anywhere. `aqu_d%minp` holds kg
    but is labeled kg/ha. (Draft issue in
    docs/upstream-issue-aquifer-phosphorus.md.)
12. `ch_temp.f90`'s groundwater term is always zero with `aqu_1d_control`
    aquifers: it reads `hdsep_in%flo_gwsw`, which no aquifer routine fills.
    The mixing also divides flows in mixed units (HRU water yields in mm,
    unweighted, and m3/s), and `channel_sd_day.txt`'s `water_temp` column
    is the old air-temperature regression, not `ch_temp`'s result (the
    column before it, headed `null`). Where a channel's first inflow is
    another channel it reads `hin_d(0)`, out of bounds, into the mixed
    temperature. (Draft issue in docs/upstream-issue-ch-temp.md.)

13. The salt module can't run with an aquifer or a point source: without
    pesticides `salt_hru_init` writes to `cs_soil%ly`, which only
    `pesticide_init` allocates; with them `aqu_initial` allocates
    `cs_aqu%salt` twice; `recall_read_salt` is never called, so `rec_salt`
    is never read; and `recall_salt` writes `div_conc_salt`, which only
    gwflow allocates. Salts with a placeholder pesticide, no aquifer and no
    point source do run. Salt also leaves a channel on its own schedule
    (`scoef`), not the water's, so the outflow concentration can reach
    10^7 g/m3 on near-zero flows; and `hru_salt_day.txt`'s header has eight
    names its rows don't. (Draft issue in
    docs/upstream-issue-salt-module.md; `tests/salts.py` builds both
    projects.)
14. `obcs%trans` (an object's transfer constituents) is never allocated,
    so with any constituent on, a transfer into a channel reads past
    unallocated arrays in `sd_channel_control3` (an error with bounds
    checked; a hang without). The wrapper allocates them, zero, before
    putting a gain in the transfer (`trans_cs_ready`), so a gain works
    with constituents on; no value changes, since SWAT+ sets the incoming
    load again before using it (item 10). SWAT+'s own transfers in a run
    with nothing set are untouched. (In docs/upstream-issue-transfer-salt.md.)

15. In `sd_channel_control3.f90`, the storage coefficient `scoef` is set
    only when the travel time is longer than the routing step. On other
    days the salt and constituent split (`hcs2 = scoef * hcs3`) and the
    hydrograph separation use the last value computed, from an earlier day
    or another channel (a saved local; 0 on the first call). It's in
    `carried-locals.toml`, so a saved state keeps it. (In
    docs/upstream-issue-salt-module.md.)

16. A soil layer's `bmix` (`soil_module.f90`) has no initial value, and
    `mgt_biomix` sets it only down to the mixing depth, so the `cons_bmix`
    column of `hru_carbvars.txt` prints whatever memory held for deeper
    layers: zero in a fresh process, as a rule, and old heap contents
    inside Python. It's the one output found to read unset memory
    (`tests/test_unset_memory.py`), and the comparisons with stock leave
    that column out (`UNSET` in `tests/conftest.py`). (Draft issue in
    docs/upstream-issue-bmix.md.)

17. `hru_output.f90` moves `hwb_d(j)%sw_init` and `sno_init` on to the
    day's final values only inside its daily print block (`pco%day_print
    == "y"`). With daily printing off, or outside the print window, they
    keep their first values, so `sw_ave` and `snopack` (the averages of
    initial and final) and the monthly and yearly `sw_init`, `sw_ave` and
    `snopack` built from them are off. The generated reads show SWAT+'s
    values as they are; `soil_water__depth` reads `soil(j)%sw` directly.

18. Some header labels don't match what's printed under them:
    `aquifer_day.txt`'s `orgn` and `orgp` columns print `aqu_d%cbn` and
    `aqu_d%orgn` (`aqu_header` has no carbon column and `aquifer_dynamic`
    no organic P), and `hru_ls`'s `lat3no3` is `latno3`. The generated
    reads follow the printed headers, so they match the files.

19. `calibration.cal` accepts many changes without a message that change
    nothing (`docs/parameters-62.0.1.md`; draft issue in
    docs/upstream-issue-calibration.md, which extends the `chn` one): 25
    parameters are read only by start-up routines that run before
    `proc_cal`, among them `nperco`, `pperco`, `phoskd`, `psp` and `cmn`,
    which `hrudb_init` copies into each HRU, and the aquifer's starting
    values, which `aqu_initial` copies; a soil's `lab_p`, `cbn`, `hum_c_n`
    and `hum_c_p` are overwritten by `soil_nutcarb_init` right after; five
    are never read; `sd_channel_sediment3` sets `d50` to 1.0 each day; `tile_latk` changes the tile lag, the plant `epco` changes
    `lai_pot`, and the climate `temp` case indexes `tmp(ig)` with `ig`
    unset; 17 names have no code; plant rows count objects in
    plant-database rows and use them as HRU numbers; and `chg_par` has no
    default for an unknown change type. Editor 3.x adds its own: HRU
    `lai_pot`, `harv_idx` and `phu_mat`, `flood_sedfrac` (its new name for
    `chseq`) and `part_size` have no code.

20. `aqu_initial.f90`, line 172, computes each aquifer's starting storage
    from `aqu_d(iaqdb)%dep_wt`, where `iaqdb` is the aquifer's row in the
    database (`ob(iob)%props`), not the aquifer: the line before sets
    `aqu_d(iaq)%dep_wt`. With one aquifer per database row in order the two
    agree; otherwise an aquifer starts with storage from another
    aquifer's water table, or from zero. (In
    docs/upstream-issue-calibration.md.)

21. `wallo_withdraw.f90` sizes a place of use's withdrawal from
    `pou(ipou)%pod(ipod)%duty`, where `ipou` is the place of use's position
    in its point of diversion's list and `ipod` the point of diversion's
    number; `pou(pou_num)%pod(pod_num)%duty`, computed a few lines later,
    is meant. Places of use sharing a point of diversion each withdraw
    another's demand, and one on any point of diversion but the file's first
    reads past the end of its own list (0, or a stray value), so places of
    use work on one channel only. **Patched** (`patches/62.0.1/fixes/0002-wallo-withdraw-duty.patch`;
    Patches that fix SWAT+, below). The
    compensation path's other faults (`wallo_control` calls the routine with
    a place of use number and a POD's position in its list; `fin` is set by
    a loop index), `poud_met`'s `deliv` added to `pou`'s, and the `irr`
    place of use type (`wallo_pou_deliv`, `wallo_start_day`) are documented,
    not patched. (`tests/test_allocation.py`, the two place of use tests;
    draft issue in docs/upstream-issue-wallo-withdraw.md.)

22. A decision table's `irrigate` from a channel (`actions.f90`, `cha`, `sdc`) takes its water
    from `ch_stor`, but `ch_rtmusk.f90` routes from `tot_stor`, carried from the day before and
    untouched by the action, and then sets `ch_stor` from it again. So the channel never loses the
    water: its outflow and storage are those of a run without the irrigation, and the field's
    water comes from nowhere. `wet_irrp.f90` takes from `ch_stor` the same way. From a reservoir,
    the water does leave. **Patched** (`patches/62.0.1/fixes/0003-irrigate-channel-tot-stor.patch`;
    Patches that fix SWAT+, below). (`tests/test_irrigation.py`,
    `test_the_channel_loses_what_it_gives` and `test_a_paddy_takes_from_its_channel`; draft issue
    in docs/upstream-issue-irrigate-channel.md.)

23. A paddy's scheduled irrigation (`irrp`) applies water only on the
    operation's own day. `mgt_sched.f90` sets `irrig(j)%eff` from `irr.ops`
    when the operation runs, but `time_control.f90` zeroes `irrig(:)%eff`
    at the start of every day, and `wet_irrp.f90` applies
    `irrig(j)%water%flo * irrig(j)%eff`. So on every later day the paddy
    takes its water from its source (a channel, reservoir or aquifer) and
    applies none of it. Documented, not patched; the withdrawal reads count
    what was taken. (`tests/test_irrigation.py`,
    `test_a_paddy_takes_from_its_channel`.)
24. On an upland HRU, an irrigation's runoff on a day with rain is taken out
    of the rain. `surface.f90` adds `irrig(j)%runoff` to `surfq(j)`, and
    `hru_control.f90` then takes the rain's infiltration as
    `precip_eff - surfq(j)` (at least 0). So the runoff leaves, but the soil
    gets that much less of the rain, and the HRU gains water from the
    runoff only by what exceeds the rain's infiltration. SWAT+'s own
    irrigation (`irr.ops`' `surq` fraction, as in `furrow`) and the set
    runoff alike. Documented, not patched. (`tests/test_irrigation_applied.py`,
    `test_runoff_on_a_rainy_day_comes_out_of_the_rain`.)
25. Upland irrigation's water quality is never used: `mgt_sched.f90` sets
    `irrig(j)%no3` from `irr.ops`' `no3_ppm` for a paddy's `irrp`, and only
    `wetland_control.f90` adds it, to the ponded water. An upland HRU's
    irrigation, from any source, brings no nitrate, and SWAT+'s
    nutrient balance (`hru_nb`) has no column for irrigation's. The wrapper's
    nitrate and P set with irrigation go into the top layer instead
    (Irrigation applied from outside). Documented, not patched.
26. The soil cover that scales soil evaporation counts wood. `et_act.f90`
    takes `cover = pl_mass(j)%ab_gr_com%m + pl_mass(j)%rsd_tot%m`, the
    community's whole above-ground mass (stems included) plus the residue,
    and `eaj = Exp(-5.e-5 * (cover + 0.1))`. A mature forest's 100-200 t/ha
    of wood gives `eaj` of 0.007 to 0.00005, so its soil hardly evaporates
    in any season, leaf-off included, while a dormant grass with little
    mass evaporates near PET. Basin Ledger's Rappahannock study, two
    iterations into a joint calibration, had its forest's ET 16 mm a year
    above open land's against an observed 93, with the forest's soil
    evaporation factor `esco` at its bound. The cover factor is SWAT 2009's
    (above-ground biomass and residue); whether wood should count is for
    the SWAT+ team. Documented, not patched; the cover can be set (The soil
    cover).
27. The first day's soil cover is the residue alone. `pl_community`, which
    sums the community's masses (`ab_gr_com`), runs after `et_act` in
    `hru_control.f90`, and nothing sums them before the first day, so on
    that day `ab_gr_com` is 0 whatever `plant.ini` gives. From the second
    day on, `et_act` uses the sums from the day before. Documented, not
    patched; a day's difference.
28. The saturation excess that reaches the surface is counted only with
    gwflow. `swr_satexcess` adds what the profile can't hold to `surfq`
    (or a ponded HRU's water) in every run, but adds it to `satexq`,
    printed as `satex` in `hru_wb`, only when gwflow's `gw_soil_flag` is
    on; otherwise it is in `surq_gen` with nothing to tell it apart.
    Documented, not patched; the wrapper reads it
    (`land_surface_water__saturation-excess_runoff_volume_flux`).
29. Muskingum routing (`rte_cha` 1) on a daily step runs each day as one
    step with a substep's coefficients. `sd_hydsed_init.f90` splits the day
    into the substeps the Muskingum stability limit needs (`detmax = 2K(1 -
    X)`) and computes c1, c2 and c3 for one substep; `ch_rtmusk.f90` then
    resets the substeps to 1 on every call when `time%step` is 1. Since the
    substep is chosen just under `detmax`, the coefficients go to a fixed
    point whatever K (c1 0.375, c2 0.625, c3 0 with `msk_x` 0.2): every
    reach releases 37.5% of a day's inflow that day and the rest the next,
    about 0.63 day of delay whatever its length, slope or roughness. Two
    more faults in the same path show once the substeps are kept:
    `command.f90` builds a channel's inflow hydrograph `tsin` from an HRU's
    total flow plus its lateral and tile flow again (right on a sub-daily
    step, where `hyd_flo` is surface runoff only), hidden today by
    `sd_channel_control3.f90` setting `tsin(1) = ht1` when there is one step;
    and `ch_rtmusk.f90`'s inflow `inflo`, a saved local, keeps the last
    channel's value on a substep with no inflow, and its rate for the rating
    curve is a substep's volume over a day. Found by Basin Ledger's
    Rappahannock study: at Fredericksburg (50 reaches from a headwater on
    the median path) the outlet lags the `rte_cha` 0 run by 31-36 days in
    water year 2014, peak 70 m3/s against 306 (observed 1,419), daily NSE
    -0.02 against 0.18, and doubling Manning's n moves it one day. **Patched,
    opt in** (`patches/62.0.1/fixes/0004-muskingum-daily-opt-in.patch`,
    `routing_fix = "muskingum_daily"`; Patches that fix SWAT+, below). With
    it: on the observed day, 1 day behind `rte_cha` 0, peak 156 m3/s, NSE
    0.18, and doubled n adds a day; stock 62.0.1 on an hourly step, where
    the reset doesn't apply, gives the same lag (peak 193, NSE 0.23). Not
    taken: `sd_hydsed_init.f90`'s initial Muskingum volumes divide a rate by a
    time (`rcurv%flo_rate / (86400. / nsteps)`), but `rcurv` isn't set for
    the channel there, so they are 0 either way; and the channel
    cross-section (`a = b * dep + dep / chss`, not an area, with the side
    slope read two ways), which shortens K by 1.15-1.4 times on the study's
    small channels, is a geometry choice for the SWAT+ team. (`tests/test_routing_fix.py`;
    draft issue in docs/upstream-issue-muskingum-daily.md.)

30. A land use change (`lu_change`, from a scenario decision table or
    `lum.dtl`) to a land use whose management schedule no HRU had at startup
    crashes if that schedule has auto operations: `proc_cond.f90` crosswalks
    the auto operations' decision tables (`sched(i)%num_db`) only for the
    schedules HRUs start with, so after the change `hru_control.f90` reads
    `dtbl_lum(0)`, below the array, and stock 62.0.1 stops with a
    segmentation fault on the day of the change (Osu_1hru changed from
    `rice140_lum` to `agrl_lum`, whose `agrl_rot` runs `pl_hv_agro` and
    `fert_stress`; the bounds-checked build names the line). A land use with
    no schedule, or one some HRU starts with, changes cleanly. Not patched:
    a study gives each land use it changes to a schedule some HRU uses from
    the start. (Found writing `tests/test_land_change.py`.)

31. A channel's bed erosion is computed and reported but never joins the
    water: `sd_channel_sediment3.f90` sets `bed_ero%sed` (from the bed's
    shear, `wash_bed_fr` times `ebtm_t`) and prints it as `bed_ero` in
    `sd_chanbud_day.txt` and `deg_btm` in `channel_sdmorph_day.txt`, but
    the line that adds it to the inflow, `ht1 = ht1 + bed_ero`, is commented
    out. The bank's erosion is added. So the printed budget closes without
    the bed's erosion, and a reader adding it gets more sediment than SWAT+
    routed. Not patched: whether it should join is the SWAT+ team's call.
    (Found adding the channel sediment budget, 0.22.0.)

32. SWAT+ keeps no record of sediment that leaves a channel by some paths,
    so its printed budget (`sd_chanbud_day.txt`) doesn't close: the day's
    seepage takes its share of everything in the channel's storage
    (`ch_rtmusk.f90`, `ch_stor = (1 - rto) * ch_stor`), sediment too: on
    Osu_1hru routed by Muskingum with k 0.002 mm/hr and a sediment point
    source, 30 t over its 14 years. The exchange build records that sediment (patch 0005,
    `channel_water_sediment__seepage_mass_flow_rate`). Still unrecorded, and not on
    the test projects: an inflow of 1e-6 m3 or less, whose sediment
    `ch_rtmusk` never adds; a floodplain wetland's share of an overbank
    inflow (`sd_channel_sediment3`, into `wet` of the floodplain HRUs);
    irrigation from the channel (`actions.f90`, `wet_irrp.f90`, which take
    their share of the storage); and `ch_watqual4.f90` emptying the
    channel's storage and outflow when the rating curve gives no depth.
    (Found adding the channel sediment budget, 0.22.0.)

33. A channel takes rain and evaporation on its bankfull footprint
    (`chl * chw`), which the HRUs already cover, so the footprint's water is
    counted twice: `sd_channel_sediment3.f90` adds `10 * precip * chl * chw
    / 10` to the day's inflow (`ht1` and `tsin`) whenever the channel has
    any, and `ch_rtmusk.f90` takes `evrch * pet * chl * chw` from its
    storage. A QSWAT+ project's HRUs add up to the watershed. After a dry
    spell the land holds nearly all of a storm and the channel passes all
    the rain on it, so the second copy can be most of the storm's
    streamflow; and since the rain joins the inflow after `flo_in` is
    printed, a balance of the printed inflow, outflow, seepage, evaporation
    and storage without `channel_sd_day.txt`'s `precip` shows water made on
    the day a dry channel first fills. The Muskingum loop, the routing fix,
    the channel and floodplain split and the carried volumes all close
    (SWAT+'s own `cha_fp` record, `object.prt`). Rappahannock above
    Fredericksburg: the channels' footprint is 4,088 ha of 413,152 (1.0%);
    on 2002-08-28, the first storm after the summer drought (44 mm), 1.92
    million m3 of rain fell on channels (22.2 m3/s over the day) against
    19.0 m3/s simulated at the outlet, about the whole excess of the storm's
    simulated volume over what the land, groundwater and point sources sent.
    On `Osu_1hru` the channel (9.3 ha on a 10 ha HRU) gets 409,792 m3 of
    rain in 2010-2012, more than the 389,940 m3 the HRU sends it. Patched,
    opt in (`channel_surface = "land"`, 0006): the channel takes neither,
    and the footprint's rain and evaporation are the land's alone.
    (`tests/test_channel_surface.py`; draft issue in
    docs/upstream-issue-channel-surface.md.)

34. With the SWIFT export on (`bsn_cc%swift_out` 1: `codes.bsn` is read
    into `bsn_cc` in order, so it is the file's 6th field, which the
    editor's header calls `rtu_wq`), an `object.prt` row whose `hyd_typ`
    numbers past the object's hydrographs (`cha_fp`, a channel's channel
    and floodplain water balance, is `hydno` 10; a channel has 3) makes
    `swift_output.f90`, at the end of the run, divide and write
    `ob(iob)%hd_aa(hydno)`, past the end of `hd_aa`
    (`ob(iob)%hd_aa(ihyd) = ob(iob)%hd_aa(ihyd) / yrs_print`, line 286).
    It reads and writes memory that isn't the array's: `SWIFT/object_prt.swf`
    holds whatever was there (6.9e-20 in one run, 0 in the next), and
    the write can corrupt the heap, so SWAT+ may crash as the run ends,
    after its daily outputs are right but before the average annual ones
    and `success.fin` are written (on Windows, a segmentation fault and
    exit code 3, in two of three CI runs of PR #29; a build with bounds
    checked stops there on every run). The daily `cha_fp` file itself is
    right. Not patched; the tests that print `cha_fp` turn the SWIFT
    export off. (Found writing `tests/test_channel_surface.py`; the write
    found by the Windows CI, Dec 6, 2026.)

35. A land use change (`lu_change`) leaves the HRU's decision table counters
    (`pcom(j)%dtbl`) as `hru_dtbl_actions_init` sized them once, from the
    HRU's first schedule. An HRU that started on a schedule without auto
    operations has none, so after a change into a schedule with them
    `hru_control.f90` reads `pcom(j)%dtbl(1)` unallocated the next day: a
    segmentation fault in stock 62.0.1, and the bounds-checked build stops at
    line 217 (Ames_sub1's hru0002, on `mgt_08`, changed to `cosy_lum`, whose
    `mgt_01` runs `irr_year_irr`). Changes the other way, or between
    schedules whose counters fit, run cleanly. Not patched: the set refuses
    a schedule whose auto operations the HRU's counters don't hold.
    (Found by Basin Ledger's tests on Ames_sub1, Dec 22, 2026.)

Items 7–9 and 12 were found by a study's model build (Nov 6, 2026) and
confirmed by reading the source. Items 10, 11 and 13–15 were found while
adding chemistry to the exchange (0.5.0), and item 16 by the nightly
comparisons (Nov 7, 2026), items 17 and 18 while generating the
reads of every printed column (0.8.0), items 19 and 20 while adding
parameters at initialize (0.9.0), item 21 by Basin Ledger's
Rappahannock study (Nov 24, 2026), items 22 and 23 while adding the irrigation
withdrawals (0.14.0), items 24 and 25 while adding irrigation applied from outside
(0.15.0), item 26 by the Rappahannock study's ET calibration, item 27
while adding the soil cover (0.16.0), item 28 while adding the water table (0.17.0), item 29
by the Rappahannock study's routing (Nov 27, 2026), item 30 while testing dated land changes,
items 31 and 32 while adding the channel sediment budget (0.22.0), item 33 by the
Rappahannock study's storm volumes after dry spells (Dec 6, 2026), item 34 while testing its fix, and item 35 by Basin Ledger's dated land change tests (Dec 22, 2026).

### Patches that fix SWAT+

The fixes are in `patches/62.0.1/fixes/`, apart from the exchange hooks in
`patches/62.0.1/exchange/`, and [SWATPLUS_FIXES.md](../SWATPLUS_FIXES.md)
lists them with what to check when SWAT+ releases a new version.

The exchange patch never changes what SWAT+ does. A SWAT+ bug is documented
above and drafted upstream, and a test pins it, so it fails when SWAT+
fixes it (the aquifer withdrawal, item 3). Three are patched instead, each in
its own file applied after the exchange patch, where stock 62.0.1 gives no
result a model can rely on; the third only when a run asks for it:

- Item 21, `0002-wallo-withdraw-duty.patch`: a place of use past the first
  channel reads memory beyond its array, so what it withdraws depends on
  the heap, and Basin Ledger's intakes (one point of diversion per channel)
  get nothing. The fix changes four lines and nothing a project with one
  place of use on the file's first point of diversion does; a project with
  places of use on several channels, or several on one, differs from stock
  62.0.1 by the fix.
- Item 22, `0003-irrigate-channel-tot-stor.patch`: irrigation from a
  channel gets water from nowhere, which no water balance can carry (a
  coupled model counting the withdrawal on the channel's outflow side takes
  it out twice; one that doesn't has the basin gaining water). The fix adds
  two lines, `tot_stor = ch_stor + fp_stor` after the cut in `actions.f90`
  and `wet_irrp.f90`, and changes nothing a project that doesn't irrigate
  from a channel does; one that does differs from stock 62.0.1 by the fix.
- Item 29, `0004-muskingum-daily-opt-in.patch`: daily Muskingum routing
  delays every reach the same 0.63 day. Opt in, and temporary: Opt-in fixes
  for documented SWAT+ bugs, below.
- Item 33, `0006-channel-surface-opt-in.patch`: rain and evaporation on a
  channel's footprint counted twice, on the land and on the channel. Opt
  in, and temporary, likewise.

The stock comparisons still hold for every test project as shipped, and the
stock build (`--stock`) stays unpatched.

### Opt-in fixes for documented SWAT+ bugs

Some SWAT+ bugs leave a study with no usable result but have a fix that is
plain from the code. For those, the exchange build can carry a fix a run
turns on (Andrew's rule, Nov 27, 2026). Each one:

- **is tied to a documented bug**: an item in Found in SWAT+ 62.0.1 above,
  with the code lines, and a draft upstream report in
  `docs/upstream-issue-*.md` (or the study's `SWATPLUS_ISSUES.md`), written
  alongside the fix for Andrew to file;
- **is opt in**: a TOML key, passed to SWAT+ as a start option. The default
  is stock, byte for byte, and the identity tests (What the tests prove)
  hold it there, with the fix off and with it on wherever it shouldn't
  apply;
- **is temporary**: a patch file of its own, `patches/<tag>/NNNN-*-opt-in.patch`,
  with every change behind its flag and marked `swatplus-bmi`, so it can be
  dropped whole from the first SWAT+ release that fixes the bug. The key then
  changes nothing, since SWAT+ itself is right, and the fix's tests check
  stock instead;
- **is tested**: that it changes what the bug is about (against the
  documented effect), that balances close, and that saved states and
  branches carry the setting;
- **is only what a study needs**: other bugs found stay documented, not
  fixed, until a study needs them (on an hourly step with the curve number,
  canopy interception and HRU sediment yield; others in the list above).

| Fix | TOML key | Bug | Upstream report | Removed when |
|---|---|---|---|---|
| `0004-muskingum-daily-opt-in.patch` (0.18.0) | `routing_fix = "muskingum_daily"` | Item 29: Muskingum routing (`rte_cha` 1) on a daily step runs one step with a substep's coefficients, about 0.63 day per reach whatever K; Rappahannock study, `SWATPLUS_ISSUES.md` issue 6 | `docs/upstream-issue-muskingum-daily.md`, drafted, not yet filed | SWAT+ keeps the Muskingum substeps on a daily step and counts lateral and tile flow once in `tsin` |
| `0006-channel-surface-opt-in.patch` (0.23.0) | `channel_surface = "land"` | Item 33: a channel takes rain and evaporation on its bankfull footprint, which the HRUs already cover; after a dry spell the doubled rain is most of a storm's streamflow; Rappahannock study | `docs/upstream-issue-channel-surface.md`, drafted, not yet filed | SWAT+ counts the footprint once (no rain or evaporation on the channel, or the footprint taken out of the HRUs) |

What the fix does: with it on, and only on a daily step with `rte_cha` 1,
`ch_rtmusk.f90` keeps the substeps, sets the inflow to 0 on a substep with
none and gives the rating curve the substep's rate, and
`sd_channel_control3.f90` sets `tsin(1) = ht1` on any daily step. SWAT+ is
started with `--routing-fix=muskingum_daily`, read into `exch_msk_daily`.
With `rte_cha` 0, or a sub-daily step, it changes nothing (tested byte for
byte). A saved state carries the setting (SWXSTATE-11, and its
`settings.toml`), so a load and a branch go on as the run was routed; a
load into a run started otherwise is refused unless told to take the
state's (Saving to a file); a state saved by 0.17 or before was routed as
stock. On `Osu_1hru`'s one 3.4 km channel, a day's pulse has a mean delay
of 0.64 day at Manning's n 0.05 and 0.69 at 0.10 in stock, and 0.050 and
0.111 day with the fix; the channel's water balance closes as stock's does
(`tests/test_routing_fix.py`).

What the channel surface fix does: with it on, `sd_channel_sediment3.f90`
sets the channel's rain to 0 (so `precip` prints 0 and neither `ht1` nor
`tsin` grows) and `ch_rtmusk.f90` sets its evaporation to 0, with either
routing method and either step. SWAT+ is started with
`--channel-surface=land`, read into `exch_cha_land`. A saved state carries
it (SWXSTATE-14, and its `settings.toml`), checked on a load as the routing
fix is; a state saved by 0.22 or before ran with it off. On
`Osu_1hru` each day's channel and floodplain balance (`cha_fp`) closes with
no rain or evaporation term, a dry channel filling in a storm included,
with `rte_cha` 1 (routing fix off and on) and 0, and the HRUs and aquifer
print the same as stock (`tests/test_channel_surface.py`). The other
correction, rain straight to the channel and the footprint taken out of
the HRUs, is a build change (each routing unit's HRU areas less its
channels' bankfull area), left to the study's model build if it wants it.

The always-on fixes (0002 and 0003, above) came first, before this rule.
They are for bugs where stock gives no result at all (memory past an array,
water from nowhere), and they stay always on.

## Limits

- Daily steps only; the groundwater exchange is refused with sub-daily
  routing.
- Only fluxes and listed states can be set: point source flow and loads
  (daily recalls inside their records), water allocation demand, a
  channel's groundwater exchange and the mass a gain carries, irrigation
  applied to upland HRUs with its nitrate and P, soil layer temperature,
  the soil cover of soil evaporation and each HRU's daily curve number.
- Chemistry is salt ions, nitrate and soluble phosphorus. SWAT+'s other
  constituents, pesticides and pathogens aren't exposed; a loss takes the
  other constituents with its water but leaves pesticides and pathogens,
  as SWAT+'s own seepage does.
- A gwflow project that reads `chan_depth.gw` or `pond_div.gw` can't be
  branched or saved, and nor can a project whose `out_path` leads out of
  the run folder.
- On Windows a branch is a save and a load (no fork), so it takes a load's
  time. Windows is built with MSYS2's gfortran and tested in CI; Intel ifx
  there isn't tried. SWAT+'s CMake gives gfortran on Windows its debug
  checks in release builds, so every Windows build, stock included, takes
  `patches/<tag>/windows/`: the Linux and macOS release flags.
- Loading a saved state starts a new process and runs forward through the
  saved days without computing them, so it takes a little time on long
  warm-ups; branching is instant.
- One process per SWAT+ run. NextGen can use SWAT+ only as a domain-wide
  model (one formulation covering the whole SWAT+ project), not split by
  catchment, because SWAT+ routes its own network.
- Soft and hard calibration runs are refused in exchange mode.
- Proven on the projects in COMPATIBILITY.md, not on every project; What
  the tests prove says what each check shows.
