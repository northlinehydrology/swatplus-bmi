"""A warm start: a saved state's storages with this run's own parameters (docs/warm-start.md).

``load_state(path, parameters="own")`` merges three states element by element: the saved
one, the saving run's own start-up and this run's start-up. A value the saved run changed
after its start-up comes from the saved state; one it never changed, from this run's.

The identity test is the one that matters: with the same parameters, a warm start carries on
exactly as the saved run did, every output file. The rest check that new parameters reach
what SWAT+ derives from them at start-up while the storages stay the saved run's.
"""

import os
import shutil
from pathlib import Path

import numpy as np
import pytest

from conftest import EXCHANGE, RUNS, ames_light, differences, fresh, made, need, project
from test_calibration import config, with_cal_parms
from test_soil_cover import COVER, forest
from test_water_table import BOTTOM3, GW, HELD, MM_DAY, YEARS
from swatplus_bmi import ExchangeError, SwatPlusBmi
from swatplus_bmi.exchange import merge_report as report, unreviewed_merges

ST = "soil_layer_water__depth"
FC = "soil_layer_water__field_capacity_depth"
CHANGES = [{"name": "esco", "value": 20.0},
           {"name": "cn2", "value": -10.0},
           {"name": "awc", "value": 25.0}]
OTHER = [{"name": "esco", "value": -20.0},
         {"name": "cn2", "value": 8.0},
         {"name": "awc", "value": -25.0}]


def value(m, name):
    return m.get_value(name, np.empty(m.get_var_nbytes(name) // 8)).copy()


def saved_and_continued(cfg, day, tag):
    """Run ``cfg`` to ``day``, save, and carry on to the end; the saved folder."""
    m = SwatPlusBmi()
    m.initialize(str(cfg))
    m.update_until(day)
    snap = m.save_state(fresh(f"{tag}-snap"))
    m.update_until(m.get_end_time())
    m.finalize()
    return snap


@pytest.mark.parametrize("day", [0, 365, 1000])
def test_a_warm_start_with_the_same_parameters_carries_on_as_saved(tmp_path, day):
    need(EXCHANGE)
    base = project("Osu_1hru", f"Osu_1hru-ws{day}-project", daily=True)
    snap = saved_and_continued(config(tmp_path, base, CHANGES, "saved"), day, f"Osu_1hru-ws{day}")
    n = SwatPlusBmi()
    n.initialize(str(config(tmp_path, base, CHANGES, "warm")))
    rep = n.load_state(snap, parameters="own")
    assert n.get_current_time() == day
    n.update_until(n.get_end_time())
    n.finalize()
    assert differences(RUNS / f"{base.name}-saved", RUNS / f"{base.name}-warm") == []
    # the two start-ups are the same, so the storages all came from the saved state
    rows = report(rep)
    for name in ("soil_module::soil_physical_properties%st", "hru_module::cn2"):
        assert rows.get(name, {}).get("own", 0) == 0, name


def test_new_parameters_reach_start_up_values_and_the_storages_stay_saved(tmp_path):
    need(EXCHANGE)
    day = 1000
    base = project("Osu_1hru", "Osu_1hru-wsnew-project")
    m = SwatPlusBmi()
    m.initialize(str(config(tmp_path, base, CHANGES, "saved")))
    m.update_until(day)
    saved_st = value(m, ST)
    snap = m.save_state(fresh("Osu_1hru-wsnew-snap"))
    m.finalize()

    f = SwatPlusBmi()                                   # a fresh run with the other parameters
    f.initialize(str(config(tmp_path, base, OTHER, "fresh")))
    fresh_fc = value(f, FC)
    f.finalize()

    n = SwatPlusBmi()
    n.initialize(str(config(tmp_path, base, OTHER, "warm")))
    rep = report(n.load_state(snap, parameters="own"))
    assert np.array_equal(value(n, FC), fresh_fc)      # field capacity from the new awc
    assert np.array_equal(value(n, ST), saved_st)      # soil water as saved
    n.update_until(day + 30)                           # and SWAT+ goes on from there
    n.finalize()
    assert rep["soil_module::soil_physical_properties%fc"]["own"] > 0
    assert rep["soil_module::soil_physical_properties%st"]["saved"] > 0
    assert rep["hru_module::cn2"]["own"] > 0


def test_a_warm_start_only_right_after_startup(tmp_path):
    need(EXCHANGE)
    base = project("Osu_1hru", "Osu_1hru-wslate-project")
    snap = saved_and_continued(config(tmp_path, base, [], "saved"), 20, "Osu_1hru-wslate")
    n = SwatPlusBmi()
    n.initialize(str(config(tmp_path, base, [], "warm")))
    n.update()
    with pytest.raises(ExchangeError, match="right after startup"):
        n.load_state(snap, parameters="own")
    with pytest.raises(ValueError, match='"saved" or "own"'):
        n.load_state(snap, parameters="new")
    n.finalize()


@pytest.mark.full
def test_a_warm_start_with_the_same_parameters_carries_on_as_saved_ames(tmp_path):
    """Ames_sub1: 12 HRUs with crop management, so plants, residue and decision tables."""
    need(EXCHANGE)

    def edit(run):
        ames_light(run)
        with_cal_parms(run)
    base = project("Ames_sub1", "Ames_sub1-ws-project", daily=True, edit=edit)
    snap = saved_and_continued(config(tmp_path, base, CHANGES, "saved"), 800, "Ames_sub1-ws")
    n = SwatPlusBmi()
    n.initialize(str(config(tmp_path, base, CHANGES, "warm")))
    n.load_state(snap, parameters="own")
    n.update_until(n.get_end_time())
    n.finalize()
    assert differences(RUNS / f"{base.name}-saved", RUNS / f"{base.name}-warm") == []


# -- values set from outside, as a coupled model sets them ----------------

def coupled_plan(day, m):
    """What a coupled groundwater model sets each day: layers held below a water table from
    day 60 (kept until set again; released on day 500), an inflow from below every day, and a
    soil cover on even days (a set lasting that day)."""
    if day == 60:
        m.set_value(HELD, BOTTOM3)
    if day == 500:
        m.set_value(HELD, np.zeros(6))
    m.set_value(GW, np.full(6, 1.0) / MM_DAY)
    if day % 2 == 0:
        m.set_value(COVER, np.array([0.3]))


def drive(m, plan):
    while m.get_current_time() < m.get_end_time():
        plan(int(m.get_current_time()), m)
        m.update()
    m.finalize()


def test_a_warm_start_with_values_set_from_outside_carries_on_as_saved(tmp_path):
    """Held layers set before the save stay held after the warm start, and the same values set
    every day after it give the saved run's outputs."""
    need(EXCHANGE)
    day = 300
    base = project("Osu_1hru", "Osu_1hru-wsset-project", daily=True, years=YEARS, edit=forest)
    m = SwatPlusBmi()
    m.initialize(str(config(tmp_path, base, CHANGES, "saved")))
    while m.get_current_time() < day:
        coupled_plan(int(m.get_current_time()), m)
        m.update()
    coupled_plan(day, m)                                # set for the next day, then saved
    snap = m.save_state(fresh("Osu_1hru-wsset-snap"))
    m.update()
    drive(m, coupled_plan)

    n = SwatPlusBmi()
    n.initialize(str(config(tmp_path, base, CHANGES, "warm")))
    n.load_state(snap, parameters="own")
    assert np.array_equal(value(n, HELD), BOTTOM3)
    n.update()                                          # the saved day's values were saved with it
    drive(n, coupled_plan)
    assert differences(RUNS / f"{base.name}-saved", RUNS / f"{base.name}-warm") == []


# -- the saving run's start-up, rebuilt or saved on its day 0 -------------

def test_the_rebuilt_start_up_gives_the_warm_start_a_real_one_gives(tmp_path):
    """The warm start rebuilds the saving run's start-up from the saved run folder. With new
    parameters, where it matters, it gives the same run as the start-up the saving run saved
    on its own day 0."""
    need(EXCHANGE)
    day = 700
    base = project("Osu_1hru", "Osu_1hru-wsb-project", daily=True)
    m = SwatPlusBmi()
    m.initialize(str(config(tmp_path, base, CHANGES, "saved")))
    real = m.save_state(fresh("Osu_1hru-wsb-day0"))
    m.update_until(day)
    snap = m.save_state(fresh("Osu_1hru-wsb-snap"))
    m.finalize()

    runs = {}
    for tag in ("rebuilt", "real"):
        n = SwatPlusBmi()
        n.initialize(str(config(tmp_path, base, OTHER, tag)))
        if tag == "rebuilt":
            n.load_state(snap, parameters="own")
        else:
            n._x.warm_start(snap, real)
        n.update_until(n.get_end_time())
        n.finalize()
        runs[tag] = RUNS / f"{base.name}-{tag}"
    assert differences(runs["rebuilt"], runs["real"]) == []


# -- the report's check ---------------------------------------------------

def test_components_taken_over_new_parameters_are_reported(tmp_path):
    rep = tmp_path / "warm_start.csv"
    rep.write_text("name,elements,saved,own,saved_over_own,shape_saved,shape_own\n"
                   "soil_module::soil_physical_properties%st,10,8,0,5,0,0\n"
                   "hru_module::cn2,4,1,3,1,0,0\n"
                   "hru_module::smx,4,0,4,0,0,0\n")
    assert unreviewed_merges(rep) == {"hru_module::cn2": 1}


# What the three changes (esco, cn2, awc) set and what SWAT+ derives from them while starting
# up (docs/warm-start.md, "What SWAT+ 62.0.1 holds"). hk is left out: swr_percmicro recomputes it
# before each use, so the saved run changes it.
CALIBRATED = ["hru_module::hydrology%esco", "hru_module::cn2", "hru_module::smx", "hru_module::wrt",
              "soil_module::soil_physical_properties%awc", "soil_module::soil_physical_properties%fc",
              "soil_module::soil_physical_properties%up", "soil_module::soil_profile%sumfc"]


def test_the_new_parameters_and_what_swat_derives_from_them_come_from_this_run(tmp_path):
    """With new parameters, every element of each changed parameter and of what SWAT+ derives
    from it at start-up is this run's: none comes from the saved state, and the ones the new
    parameters moved come from this run's start-up."""
    need(EXCHANGE)
    base = project("Osu_1hru", "Osu_1hru-wscal-project")
    snap = saved_and_continued(config(tmp_path, base, CHANGES, "saved"), 1000, "Osu_1hru-wscal")
    n = SwatPlusBmi()
    n.initialize(str(config(tmp_path, base, OTHER, "warm")))
    rows = report(n.load_state(snap, parameters="own"))
    n.finalize()
    for name in CALIBRATED:
        assert name in rows, name
        assert rows[name]["saved"] == 0, (name, rows[name])
        assert rows[name]["own"] > 0, (name, rows[name])


# -- a large project ------------------------------------------------------

BIG = os.environ.get("SWATPLUS_BMI_BIG_PROJECT")    # a large SWAT+ project, read only


@pytest.mark.full
@pytest.mark.skipif(not BIG, reason="set SWATPLUS_BMI_BIG_PROJECT to a large SWAT+ project")
def test_a_warm_start_with_the_same_parameters_carries_on_as_saved_big(tmp_path):
    """A large project (the Rappahannock's 33,525 HRUs and 1,183 channels in docs/warm-start.md),
    three years from 2010-10-01 with the daily Muskingum fix, saved after two, every channel,
    aquifer and the basin printed daily: the warm start equals the saved run carried on."""
    need(EXCHANGE)
    import datetime as dt
    from swatplus_bmi.project import set_print
    src = Path(BIG)
    base = made(RUNS / "big-ws-project")
    if base.exists():
        shutil.rmtree(base)
    shutil.copytree(src, base, ignore=shutil.ignore_patterns("*.txt", "*.csv", "*.out"))
    first, last, day = dt.date(2010, 10, 1), dt.date(2013, 9, 30), 731
    sim = base / "time.sim"
    rows = sim.read_text().splitlines()
    f = rows[2].split()
    f[:4] = [str(first.timetuple().tm_yday), str(first.year), str(last.timetuple().tm_yday), str(last.year)]
    rows[2] = "".join(f"{v:>10}" for v in f)
    sim.write_text("\n".join(rows) + "\n")
    set_print(base, ["channel_sd", "aquifer", "basin_wb", "basin_aqu", "basin_sd_cha"],
              intervals=["daily"], skip_years=0)
    changes = [{"name": "esco", "value": 10.0}, {"name": "awc", "value": 10.0}]

    def cfg(tag):
        p = tmp_path / f"{tag}.toml"
        p.write_text(f"project = '{base}'\nrun_dir = '{made(RUNS / f'big-ws-{tag}')}'\n"
                     'routing_fix = "muskingum_daily"\n'
                     + "".join(f"[[parameter]]\nname = \"{c['name']}\"\nvalue = {c['value']}\n" for c in changes))
        return p
    snap = saved_and_continued(cfg("saved"), day, "big-ws")
    n = SwatPlusBmi()
    n.initialize(str(cfg("warm")))
    n.load_state(snap, parameters="own")
    n.update_until(n.get_end_time())
    n.finalize()
    assert differences(RUNS / "big-ws-saved", RUNS / "big-ws-warm") == []
