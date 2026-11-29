"""A warm start: a saved state's storages with this run's own parameters (docs/warm-start.md).

``load_state(path, parameters="own")`` merges three states element by element: the saved
one, the saving run's own start-up and this run's start-up. A value the saved run changed
after its start-up comes from the saved state; one it never changed, from this run's.

The identity test is the one that matters: with the same parameters, a warm start carries on
exactly as the saved run did, every output file. The rest check that new parameters reach
what SWAT+ derives from them at start-up while the storages stay the saved run's.
"""

import csv

import numpy as np
import pytest

from conftest import EXCHANGE, RUNS, ames_light, differences, fresh, need, project
from test_calibration import config, with_cal_parms
from swatplus_bmi import ExchangeError, SwatPlusBmi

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


def report(path):
    with open(path, newline="") as f:
        return {r["name"]: {k: int(v) for k, v in r.items() if k != "name"} for r in csv.DictReader(f)}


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
