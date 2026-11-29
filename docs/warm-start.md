# A warm start with new parameters

Design note and prototype, Nov 29, 2026. Not released. Whether a study uses it is the study's
call; nothing here changes a run that doesn't ask for it.

## The problem

A saved state (`SWXSTATE-11`, docs/design.md "Saving to a file") is every SWAT+ module variable:
SWAT+'s whole memory. Loading one brings back the saving run's parameters with its storages,
because SWAT+ keeps both in the same arrays, often in the same derived type
(`soil(j)%phys(ly)%st`, a layer's water, sits next to `%fc`, its field capacity). A calibration
that wants each realization's own parameters therefore can't load a warm state, and each run
starts SWAT+ fresh and spends its first years warming up. In the Rappahannock calibration that is
water years 2011-2013 of 2011-2023, three of thirteen years, before scoring starts in WY2014;
the storages of two realizations started fresh differ by about 60, 35, 17 and 0 mm across those
years.

What's wanted: a load that keeps the saved run's storages and takes the new run's parameters,
with everything SWAT+ derives from those parameters as SWAT+ itself derives it.

## What SWAT+ 62.0.1 holds

The serializer covers 66 modules, 2,050 module variables and 524 derived types. Their
contents fall into four kinds. The lists below are by reading the source; the merge report
(below) gives the same split counted element by element on a real project.

**Parameters**, read from the input files and changed by `calibration.cal` (`proc_cal`, after
the other start-up routines): `hru(j)%hyd` (`esco`, `epco`, `canmx`, `latq_co`, `lat_ttime`,
`perco`, `cn3_swf`, `pet_co`...), `hru(j)%sno`, `hru(j)%topo`, `cn2(j)`, `soil(j)%phys(ly)`
(`awc`, `k`, `bd`, `clay`...), the aquifers' `aqu_dat` and `aqu_prm`, the channels'
`sd_ch(i)` geometry and Manning's n, `bsn_prm` (`surlag`, `msk_x`...), the plant, tillage and
fertilizer databases, the weather records (read whole at start-up).

**Derived constants**, which SWAT+ computes from parameters while it starts up and doesn't
change after:

| derived | from | where | when |
|---|---|---|---|
| a layer's `wp`, `up`, `por`, `fc`, `ul`, `hk`, `wpmm`, `crdep`; the profile's `sumfc`, `sumul`, `sumwp` | `awc`, `bd`, `clay`, `k` | `soil_awc_init` (`soils_init`; again from `cal_parm_select` for `awc`) | before and in `proc_cal` |
| `cn1`/`cn3` as `smx`, `wrt(1:2, j)` | `cn2`, `cn3_swf`, `sumfc`, `sumul` | `curno` (`cn2_init`; again from `cal_parm_select` for `cn2`, `cn3_swf`, `awc`) | before and in `proc_cal` |
| `perco_lim` | `perco` | `topohyd_init`; `cal_parm_select` | both |
| `lat_ttime` as `1 - exp(-1/lat_ttime)` | `lat_ttime` | `hydro_init`; `cal_parm_select` | both |
| `brt(j)` | `surlag`, `tconc(j)` | `hydro_init`; `cal_parm_select` | both |
| `pcom(j)%plcur(ipl)%epco` | `epco` | `plant_init`; `cal_parm_select` | both |
| `sd_ch(i)%msk%substeps`, `nsteps` and the storage constants | Manning's n, `msk_x`, geometry | `sd_hydsed_init` (`proc_cha`) | **before** `proc_cal`, so a `calibration.cal` change of `chn` or `msk_x` never reaches them (the study writes those into the channel and basin files) |
| `hru_init`, `pcom_init`, `sdch_init`: start-up copies for soft calibration | everything above | `proc_*`, `calsoft_*` | start-up |

**States**, which SWAT+ changes day by day: soil water by layer (`st`) and the profile's `sw`,
the soil's nutrient and carbon pools (`soil1`), the plants (`pcom`: growth stage, heat units,
LAI, root depth; `pl_mass`: biomass, residue), snow, canopy storage, surface and lateral flow
in transit, the aquifers' `aqu_d` (`stor`, `dep_wt`, nitrate, phosphorus), channel storage and
the Muskingum inflow and outflow of the last step (`in1_vol`, `out1_vol`), reservoirs and
wetlands, the decision tables' counters and rotation years, the random number seeds, and the
output accumulators.

**Both at once**: values SWAT+ sets from parameters at start-up and then changes during the run.
These are where a warm start has to choose:

- the soil water itself: `soil_awc_init` starts every layer at `ffc` times its field capacity,
  so an `awc` change starts the water from the new field capacity;
- the aquifer's storage, started from `aqu_init`'s depth to water and the specific yield;
- `cn2` and its `smx`/`wrt`, wherever a management operation (`cnup` in `mgt_sched`), a decision
  table action (`cn_update`, `lu_change`) or a burn (`pl_burnop`) recomputes them during the run.
  The Rappahannock project has none of the three (its decision tables plant, harvest, kill, till,
  graze and fertilize), so its `cn2` is a start-up value only;
- `pcom(j)%plcur(ipl)%epco`, reset only by `lu_change`.

## The approach: a three-way merge

`load_state(path, parameters="own")` (`Exchange.warm_start`, the `merge` command) takes three
states with the same layout and merges them element by element:

- **S**, the saved state, on day D;
- **B**, the saving run's own state right after its start-up (its day 0);
- **N**, this run's state right after its start-up, from its own input files and
  `[[parameter]]` changes.

For each element (each scalar, array element, string, in every derived type):

- S differs from B: the saving run changed it after it started; **it's a state**, and the warm
  start takes S;
- S equals B: the saving run never changed it; **it's a parameter, a derived constant or an
  untouched state**, and the warm start takes N.

An allocatable whose shape differs among the three is taken whole: from N where S still has
B's shape (the shape comes from the inputs, as a per-layer array from the soil file), else from
S (the run allocated it).

So everything SWAT+ derives from parameters at start-up comes from SWAT+'s own start-up code
run on the new inputs, in its own order: field capacities and curve number retention from the
new `awc`, `cn2` and `cn3_swf`; `perco_lim`, `brt` and the lateral flow lag; the Muskingum
substeps from the new channel files, including SWAT+'s quirk of computing them before
`calibration.cal`. Nothing is recomputed outside SWAT+, and no list of SWAT+'s variables is
kept by hand: the rule needs no classification, the merge's report produces one.

**The identity property.** With the same inputs, N equals B (SWAT+'s start-up is deterministic),
so every element comes from S and the warm start is the plain load. The identity test checks
that every output file matches the saved run carried on.

**Where B comes from.** A saved state's `run/` folder holds the input files the saving run
started from (SWAT+ never writes its inputs). The first warm start from a state starts SWAT+ on
a copy of them, saves at its first pause, and keeps that as `path/startup` for the next one
(`Exchange.startup_state`). Nothing changes in how states are saved.

**How the load runs.** As a load (docs/design.md, "The loop counters"): the `merge` command is
given right after startup. SWAT+ writes N, runs forward to the saved day without computing it,
checks that it reached the saved calendar day (its `time.sim` has to start where the saved run's
did), reads S, B and N side by side through generated code (`swx_state_merge`,
`tools/gen_serializer.py`), writes the report and asks for the output files. The output files
put back are those the saving run wrote after its start-up (they differ from B's run folder);
this run's input files stay. What was set for the next day, the open files and the day come
from S, as in a load.

The merge code is generated with the serializer, from the same declarations; the state file's
layout and digest are unchanged, so states saved by 0.18.0 warm-start too.

### Why not the other two ways

- **Load, then run SWAT+'s parameter set-up again.** The set-up routines set states too:
  `soil_awc_init` resets every layer's water to `ffc` times field capacity, `cn2_init` resets
  `cn2`, `plant_init` restarts the plants, `aqu_initial` the aquifers. Re-running them after a
  load would undo the load; re-running parts of them is new code in SWAT+'s place, per routine
  and per release, the thing swatplus-bmi doesn't do.
- **Save only the states.** A hand-kept list of which of 2,050 variables and the components of
  524 types are states, redone each release. A miss either way is silent: a state left out
  starts fresh, a parameter kept carries the old value. The merge decides from what the saving
  run did, and its report shows the decision.

## What it changes about SWAT+'s behavior

A warm-started run is not a run stock SWAT+ makes from any input files: its storages come from
one parameter set's history, its parameters from another's. That is the point of it, and
it's stated here plainly:

1. **Storages can sit outside what the new parameters allow.** Soil water above a lowered field
   capacity drains through SWAT+'s percolation over the next days, as after a storm. An `awc`
   change leaves the saturation limit (`ul = (por - wp) thick`) where it was unless SWAT+'s
   clamp at `up >= por` applies, so soil water above saturation doesn't arise from `awc`. An
   aquifer's storage and depth to water are the saved run's whatever the new specific yield.
   Counted on the drift test below.
2. **A value SWAT+ computes from a parameter during the run keeps the saved run's** until SWAT+
   computes it again: a `cn2` a management operation changed (none in the Rappahannock project),
   a daily value recomputed before use (harmless). The report lists every component with
   elements taken from S where B and N differ (`saved_over_own`); each is a state that starts
   from a parameter, or a parameter SWAT+ changed after its start-up.
3. **A state the saving run never changed is this run's start-up value**: for example a nutrient
   pool in a layer nothing reached, started from the new parameters as a fresh run would.
4. **Values set from outside** before the warm start are overwritten where the saved run set
   them (weather records set ahead, for example): set them after.

## The merge's report: the classification, counted

Each warm start writes `warm_start.csv` in the run folder: one row per module variable or type
component with any elements, and how many came from where (`saved`: S differed from B; `own`: S
equalled B and N differed; `saved_over_own`: from S where B and N differ; `shape_saved`,
`shape_own`: allocatables taken whole). On the Rappahannock drift test below (33,525 HRUs,
233,058 soil layers, 1,183 channels, 9 reservoirs; P0 to P1), of 214 million elements:

- **States, from S** (354 components, 9.9 million elements): soil water by layer and profile,
  the soil's nutrient and carbon pools, plants and residue, snow, canopy, the aquifers, channel
  and reservoir storage, the routing's last step, decision table counters, random seeds and the
  output accumulators.
- **Parameters and derived constants, from N** (43 components, 1.5 million elements): `awc`, and
  from it `fc`, `up`, `vwt`, `ul`, `wp`, `wpmm`, `sumfc`, `sumul`, `sumwp`; `cn2`, `smx`, `wrt`;
  `perco` and `perco_lim`; `lat_ttime`, `latq_co`, `esco`, `epco` and the plants' `epco`,
  `canmx`, `pet_co`, `cn3_swf`, `melttmp`; `brt` from `surlag`; Manning's n and, from it and
  `msk_x`, every channel's Muskingum `nsteps`, `substeps`, `c1`-`c3` and storage constants; the
  rating curves; `calibration.cal`'s values. `cn2` came entirely from N: in this project nothing
  changes it after start-up.
- **Both** (5 components, 277,000 elements from S where the start-ups differ):
  - `soil_physical_properties%st` and `soil_profile%sw`: the soil water, a state that starts at
    `ffc` times the field capacity. As intended. 10,689 layers whose water the saved run never
    changed (still exactly at its start-up value) took N's.
  - `soil_physical_properties%hk`, the percolation travel time: derived at start-up, and
    recomputed from `ul`, `fc` and `k` by `swr_percmicro` every time it percolates a layer (with a
    floor of 2 h, where start-up's is 1 h, which is why the saved run changed it). The saved value
    is never used: SWAT+ writes the new one first.
  - `channel_rating_curve_parameters%ttime`: the routing step's working rating curves (`rcurv`,
    and the last step's inflow and outflow curves), interpolated from the channels' own curves
    (from N) before each use.
  - `water_allocation_module::water_transfer_data%ddown_days`: one element of uninitialized
    memory (it differs between any two processes; see below).
- **Taken whole from S** (20): arrays the saved run allocated during the run (the reservoirs'
  daily inflow and demand arrays, the sub-daily weather arrays).

So for the Rappahannock's calibration parameters, no parameter or derived constant the run uses
comes from the saved run. That's a statement about this project and these parameters: a project
whose management changes `cn2`, or a parameter SWAT+ re-derives during the run without
recomputing it first, would show under `saved_over_own`.

**Reading the report for a new project.** `swatplus_bmi.exchange.unreviewed_merges(report)` lists
the components under `saved_over_own` that aren't in `exchange.REVIEWED_MERGES`, the ones read in
the source and found to be states or values recomputed before use: the soil water (`st`, `sw`, and
`output_waterbal%sw_init`, the printed balances' soil water at a period's start), `hk`, the
routing's working rating curves, and the uninitialized memory below. Each one it lists is for a
person to read: a state that starts from a parameter is fine; a parameter SWAT+ changed after its
start-up keeps the saved run's value until SWAT+ sets it again. Nothing runs this automatically.
An automatic warning was tried and dropped: uninitialized memory differs by platform and build
(Linux CI found five elements macOS never showed), so it would raise false alarms on each new
platform or release, and telling garbage from real values by starting SWAT+ twice doesn't work
either (two start-ups of Osu_1hru with the same inputs differ in 6,537 bytes, not all of them
garbage). What is checked instead is fixed: the calibrated components test below.

**Uninitialized memory.** A few elements SWAT+ never sets hold whatever memory held, so they
differ between any two processes, and which ones show depends on the build's memory layout:
`plant_data_module::pl_class` (allocated, never filled), `plts_bsn` (filled only up to the
basin's plant count), `water_treatment_use_data%lag_days` and `water_transfer_data%ddown_days`
(declared without a value), `soilayer%bmix` (set only down to the mixing depth,
docs/upstream-issue-bmix.md), `om_init_name`, `om_treat_name`, `om_use_name`, `om_osrc_name` and
`constituents%pests` (allocated `(0:0)` when the project has no such file, and never set; seen on
Linux), and on Osu_1hru one weather record past the series' end. Each platform and build shows a
different subset, so the list is never complete. The merge
takes S for them where S differs from B, N where only N differs. Nothing reads them: the
identity tests compare every output file, on the release build and the bounds-checked one.

## Tests

`tests/test_warm_start.py`:

- **Identity** on Osu_1hru, saved at day 0, 365 and 1000 with three `calibration.cal` changes
  (`esco`, `cn2`, `awc`) and warm-started with the same ones, printing every object daily: every
  output file of the warm start equals the saved run carried on, byte for byte (the report is
  left out of the comparison). The soil water and `cn2` took nothing from N.
- **Identity on Ames_sub1** (`-m full`): 12 HRUs with crop rotations, decision tables, plant and
  residue pools, saved at day 800: every output file identical.
- **New parameters** on Osu_1hru: saved at day 1000 with one set, warm-started with another (`awc`
  down 25% instead of up 25%, `cn2` and `esco` the other way): the field capacities read through
  the BMI equal a fresh run's with the new set, the soil water equals the saved run's, and SWAT+
  carries on from there.
- **Identity with values set from outside**, as a coupled groundwater model sets them: on
  Osu_1hru as a forest, layers held below a water table from day 60 (kept until set again,
  released on day 500), an inflow from below every day and a soil cover every other day, saved on
  day 300 with the next day's values set. After the warm start the layers are still held, and
  the same values set from then on give every output file of the saved run.
- **Identity on the Rappahannock** (`-m full`, with `SWATPLUS_BMI_BIG_PROJECT` set to the project;
  read only): 33,525 HRUs, 1,183 channels, 238 aquifers, 9 reservoirs, the daily Muskingum fix,
  `esco` and `awc` changed, 2010-10-01 to 2013-09-30, saved after two years, every channel,
  aquifer and the basin printed daily (1.2 GB of channel output a run): every output file of the
  warm start equals the saved run carried on. 21 minutes on the efficiency cores.
- **The rebuilt start-up against a real one**: with new parameters, where B matters, a warm start
  from the start-up the saving run saved on its own day 0 and one from the start-up rebuilt from
  its run folder give identical output files.
- **The calibrated components come from this run**: with new `esco`, `cn2` and `awc`, every
  element of `hydrology%esco`, `cn2`, `smx`, `wrt`, the layers' `awc`, `fc` and `up` and the
  profile's `sumfc` is this run's, none from the saved state, and the ones the new parameters
  moved come from this run's start-up. A fixed list, so uninitialized memory can't trip it.
- A warm start after the first day, or with `parameters` other than `"saved"` or `"own"`, is
  refused; `unreviewed_merges` is unit-tested on a made-up report.

All of these pass on the release build and on the bounds-checked build (`-fcheck=bounds`,
`./build.sh --check`), which stops at any array write out of bounds. The plain save/load tests
(`tests/test_state.py`, states of 0.13 to 0.17 included), `tests/test_branch.py` and
`tests/test_faithful.py` pass on the new build; the state file is unchanged.

### The drift test (Rappahannock)

`tools/warm_start_drift.py` on copies of the Rappahannock's SWAT+ project
(`virginia-basin-study/rappahannock/coupled/build/swatplus_v3`, read only), **SWAT+ alone**
(its own aquifers; no MODFLOW 6, no Basin Ledger), `routing_fix = "muskingum_daily"`, on 2
cores. Parameters from the study's `parameters.csv`, its 36 joint-step SWAT+ rows (the
`calibration.cal` ones and the study's own `mann` and `msk_x` written into the channel and basin
files):

- **P0**, the saved run's: the table's starting values.
- **P1**, a far realization: each parameter at 20% or 80% of its range (alternating, in its
  transform), so forest `esco` 0.2 against 0.95, `perco_lim` and `lat_ttime` across decades,
  `awc` +30% and -30%, `cn2` -15% and +15%, `surlag` 1.6 against 8.
- **P2**, a near one: each parameter a quarter of the way from P0 to P1.

Four runs for each of P1 and P2: P0 from 2010-10-01 saved on 2012-10-01; the new set **fresh**
from 2010-10-01 to 2015-09-30 (the calibration's three warm-up years, the reference); the new
set **warm**, warm-started from P0's state on 2012-10-01 (one warm-up year, WY2013, before
WY2014); and the new set **short**, started fresh on 2012-10-01 (the same one year, no warm
start). Basin storage (soil, snow, aquifers, channels, reservoirs) in mm over the HRUs' area,
less the fresh run's:

| start of | P1 warm | P1 short | P2 warm | P2 short |
|---|---|---|---|---|
| WY2013 (the load) | -30.7 | +219.6 | -4.0 | +222.5 |
| WY2014 | -12.2 | +5.3 | -2.2 | +11.9 |
| WY2015 | -3.8 | -3.7 | -0.7 | -4.4 |
| WY2016 | -3.4 | -5.3 | -1.1 | -6.6 |

Flow at Fredericksburg (cha1029), and the range over the eight gages, against the fresh run:

| | water year | volume | daily NSE against fresh |
|---|---|---|---|
| P1 warm | WY2013 | -11.4% (-2 to -25%) | 0.958 (0.44-0.995) |
| P1 warm | WY2014 | -2.2% (-0.3 to -3.3%) | 0.997 (0.86-0.9998) |
| P1 short | WY2013 | +83% (+48 to +113%) | -0.37 (-0.82-0.71) |
| P1 short | WY2014 | -0.4% (-1.7 to +0.7%) | 0.998 (0.78-0.999) |
| P2 warm | WY2013 | -1.3% (0 to -3.0%) | 0.9994 (0.85-0.9998) |
| P2 warm | WY2014 | -0.4% (0 to -1.0%) | 0.9998 (0.996-1.0000) |
| P2 short | WY2014 | +0.7% (-1.1 to +4.0%) | 0.9987 (0.93-0.9995) |

(The low NSEs are Mountain Run, cha0578, a small gage.) What it shows:

- **The warm start's error scales with how far the new parameters are from the saved run's; a
  fresh start's doesn't.** A fresh start puts every layer at `ffc` times its field capacity,
  220 mm over the basin above where the new parameters have it after two years, whatever they
  are. A warm start starts where the saved run is, 31 mm off for P1, 4 mm for P2.
- **A fresh surplus drains faster than a warm deficit fills.** For the far set, P1, the fresh
  start's 220 mm is gone after one wet season (+5 mm a year later), while the warm start's 31 mm
  deficit, soil water a dry-ET parameter set left behind, takes longer (-12 mm). By WY2014's
  flows the two are equally good (NSE 0.997 and 0.998); the warm start is not better there.
- **For the near set, P2, the warm start is ahead throughout**: in WY2014 within 1.0% of the
  fresh run's volume at every gage and NSE 0.9998 at Fredericksburg, where the fresh one-year
  start is up to 4% off; and already in WY2013, the first year after the load with no warm-up
  at all, within 3% (Fredericksburg 1.3%).
- **The reference isn't fully converged either.** For P1, warm and short, from storages 250 mm
  apart, both end with the aquifers 4.3 mm below the fresh run, and stay there: the fresh run's
  own 2010 start still shows after three years in the slowest stores (aquifers, and reservoirs,
  1-3 mm). For P2 the warm run's aquifers end 1.3 mm below it, the short run's 3.7 mm. Here
  SWAT+'s aquifers hold the groundwater; in the coupled model MODFLOW 6 does, and SWAT+'s
  aquifers pass recharge through.
- **What breaks, counted at the load (P1):** 20,782 of 233,058 layers (9%) hold more water than
  their new field capacity, 276 m of water over all layers, 8 mm an HRU on average (not
  area-weighted), and SWAT+ percolates it in the next
  days as after rain; 307 (0.13%) hold more than their new saturation (where `awc` +30% hits
  `soil_awc_init`'s clamp at porosity and moves the wilting point), which SWAT+'s
  `swr_satexcess` moves up the profile and out, as it does any day. For P2, 14,046 and 149.
  Nothing else: no error, no warning in SWAT+'s logs, and the run's water balance is SWAT+'s.

Cost: a Rappahannock state is 0.98 GB (`state.bin`) with a 0.4 GB run folder. The first warm
start from a state also builds its start-up state (one SWAT+ start-up, 12 s, and a save): 59 s
in all; later ones 38 s (writing N, reading S, B and N side by side). A fresh run's start-up is
12 s, and SWAT+ alone runs a year of this project in about 70 s on one core.

## For the calibration (Andrew's call)

Not wired into anything. What the tests say, for deciding:

- The gain is the years not run: warm-starting on 2012-10-01 with one warm-up year runs 11 of
  13 water years (about 15% less); warm-starting on 2013-10-01 with none runs 10 (about 23%).
  The coupled run would need MODFLOW 6's heads (and whatever else Basin Ledger carries between
  days) from the same day, and the SWAT+ state saved by a coupled run, which carries what Basin
  Ledger set for the next day. The drift test here is SWAT+ alone.
- It pays when the realizations are near the state's parameters: a later iteration, warm-started
  from a state run with the previous iteration's mean or median parameters. For a wide prior
  (iteration 0), a fresh start with the same years is about as good.
- With no warm-up year at all, P2's first year was within 3% of the fresh run's volumes;
  whether that's close enough for scoring is a question for the calibration's weights, not for
  this note.
- It changes what a run is: the scored years then depend a little on the state's parameters as
  well as the realization's. How much is what the drift test measures; it shrinks as the
  ensemble narrows toward the state's parameters.

## Limits

- A state saved by a warm-started run warm-starts again: its `run/` holds the inputs it
  started from, so its start-up state is built from those, and the elements it took from its
  own start-up are equal there.
- B is rebuilt from the saved run folder, which also holds the files the saving run wrote. A
  start-up that finds a file the first run created (SWAT+ creates an empty file when it opens a
  missing one) can allocate an array the original start-up didn't: on Osu_1hru, 13 empty arrays,
  which the merge takes from S. Larger differences would show in the report's `shape_saved`.
- Same project, same build, same start day: the warm start refuses a state whose day this run's
  `time.sim` reaches on another date. Shapes that differ are taken whole, as above.
- The state has to be this release's (`SWXSTATE-11`, as 0.18.0 saves); older ones load as
  before, not merged.
- Values set from outside go in after the warm start (point 4 above).
- A warm start writes this run's start-up state (about 1 GB for the Rappahannock) next to the
  report and deletes it once merged.
- Tested on Osu_1hru, Ames_sub1 and the Rappahannock project only: no gwflow, salt or other
  constituents, wetlands, `hru_lte` or sub-daily steps. Their states are merged by the same rule,
  untested.
