"""An HRU's land use set through the BMI: SWAT+'s own lu_change, run at the pause.

``land_surface__land-use_index`` is the HRU's land use as landuse.lum's row. Setting it runs
the ``lu_change`` action of SWAT+'s ``actions.f90`` on a one-row decision table at the pause,
before the day's water allocation and command loop, so the code that runs is the code a
scenario decision table runs on its date. The test of faithfulness is an identity: a set on day
D gives every output file byte for byte the same as a ``scen_lu.dtl`` change on day D, in stock
SWAT+. Test project: Osu_1hru (one 10 ha HRU, 2010-2023, starting as ``rice140_lum``).
"""

import datetime as dt

import numpy as np
import pytest

from conftest import CHECK, EXCHANGE, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import SwatPlusBmi
from test_land_change import LU_DATE, START, scheduled, table

LU = "land_surface__land-use_index"
K = (LU_DATE - START).days                 # days run before the pause of the change's day
NEVER = dt.date(2099, 1, 1)                # a table date outside the run


def osu(dest, edit=None):
    return project("Osu_1hru", dest, daily=True, edit=edit)


def unfired(run):
    """The scheduled project with its table dated outside the run: the same files, read the
    same way, and no change. A set run on it compares byte for byte with a table run, since
    both projects read a scen_lu.dtl."""
    scheduled(fr=False)(run)
    dtl = run / "scen_lu.dtl"
    dtl.write_text(dtl.read_text().replace(f"{LU_DATE.year} =", f"{NEVER.year} ="))


def outputs_differ(a, b):
    """``differences`` but for scen_lu.dtl, the one input the two projects write differently (the table's date)."""
    return [d for d in differences(a, b) if not d.endswith("scen_lu.dtl")]


def table_run(dest):
    """Stock SWAT+ with gras_lum by scen_lu.dtl on LU_DATE."""
    need(STOCK)
    run = osu(dest, scheduled(fr=False))
    run_stock(run)
    return run


def set_run(dest, at=K, value="gras_lum", exe=EXCHANGE):
    """The exchange build, land use set at the pause after ``at`` days."""
    run = osu(dest, unfired)
    m = SwatPlusBmi()
    m.initialize(str(run) if exe == EXCHANGE else _config(run, exe))
    lus = m.land_uses()
    m.update_until(at)
    m.set_value(LU, np.array([lus.index(value) + 1.0]))
    m.update_until(m.get_end_time())
    m.finalize()
    return run


def _config(run, exe):
    cfg = run.parent / f"{run.name}.toml"
    cfg.write_text(f'project = "{run.as_posix()}"\nexecutable = "{exe.as_posix()}"\n')
    return str(cfg)


def test_the_land_use_is_an_input_on_the_hru_grid():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("lu-catalog")))
    assert LU in m.get_input_var_names() and LU in m.get_output_var_names()
    assert m.get_var_units(LU) == "1"
    assert m.get_var_grid(LU) == m.get_var_grid("soil_water__depth")
    lus = m.land_uses()
    assert lus[:5] == ["gras_lum", "frst_tems_lum", "frse_tecf_lum", "agrl_lum", "rice140_lum"]
    assert m.get_value(LU, np.empty(1))[0] == lus.index("rice140_lum") + 1
    m.finalize()


def test_a_set_is_a_scenario_tables_lu_change_byte_for_byte():
    """The identity: set on the pause of LU_DATE against scen_lu.dtl's change on LU_DATE in
    stock SWAT+, every output file, lu_change_out.txt's line included."""
    need(STOCK, EXCHANGE)
    stock = table_run("lu-id-table")
    setr = set_run("lu-id-set")
    assert "LU_CHANGE" in (setr / "lu_change_out.txt").read_text()
    assert outputs_differ(stock, setr) == []


def test_a_set_a_day_early_is_not_the_table():
    """The identity is not trivial: the same set one day early differs."""
    need(STOCK, EXCHANGE)
    stock = table_run("lu-early-table")
    early = set_run("lu-early-set", at=K - 1)
    assert outputs_differ(stock, early) != []


def test_setting_the_land_use_the_hru_has_changes_nothing():
    """Every day set back to its own land use: stock output, no line in lu_change_out.txt."""
    need(STOCK, EXCHANGE)
    stock = osu("lu-same-stock", unfired)
    run_stock(stock)
    run = osu("lu-same-set", unfired)
    m = SwatPlusBmi()
    m.initialize(str(run))
    own = m.get_value(LU, np.empty(1)).copy()
    while m.get_current_time() < m.get_end_time():
        m.set_value(LU, own)
        m.update()
    m.finalize()
    assert "LU_CHANGE" not in (run / "lu_change_out.txt").read_text()
    assert outputs_differ(stock, run) == []


def test_the_set_is_read_back_at_once_and_keeps_the_water():
    """At the pause, read before and after the set: the land use is the new one at once, and
    the soil water by layer, the profile's water and the snow are unchanged (lu_change leaves
    the water where it is); the plant community is rebuilt."""
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("lu-readback", unfired)))
    m.update_until(K)
    names = ("soil_layer_water__depth", "soil_water__depth", "snowpack__liquid-equivalent_depth")
    before = {n: m.get_value(n, np.empty(m.get_grid_size(m.get_var_grid(n)))).copy() for n in names}
    m.set_value(LU, np.array([1.0]))
    assert m.get_value(LU, np.empty(1))[0] == 1.0
    for n in names:
        after = m.get_value(n, np.empty(before[n].size))
        assert (after == before[n]).all(), n
    m.finalize()


@pytest.mark.parametrize("value, why", [
    (0.0, "a row of landuse.lum"),
    (1.5, "a row of landuse.lum"),
    (float("nan"), "finite"),
    (1000.0, "a row of landuse.lum"),
    ("agrl_lum", "item 30"),
])
def test_refused(value, why):
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("lu-refused")))
    if isinstance(value, str):
        value = m.land_uses().index(value) + 1.0
    m.update()
    with pytest.raises(Exception, match=why):
        m.set_value(LU, np.array([value]))
    assert m.get_value(LU, np.empty(1))[0] == m.land_uses().index("rice140_lum") + 1
    m.finalize()


def test_saved_after_a_set_and_loaded_carries_on():
    """Set, saved after the change, loaded in a new process: every output file byte for byte
    the unbroken run's and the table's."""
    need(STOCK, EXCHANGE)
    stock = table_run("lu-save-table")
    run = osu("lu-save-unbroken", unfired)
    m = SwatPlusBmi()
    m.initialize(str(run))
    m.update_until(K)
    m.set_value(LU, np.array([1.0]))
    m.update_until(K + 200)
    snap = m.save_state(fresh("lu-save-snap"))
    m.update_until(m.get_end_time())
    m.finalize()
    loaded = osu("lu-save-loaded", unfired)
    n = SwatPlusBmi()
    n.initialize(str(loaded))
    n.load_state(snap)
    assert n.get_value(LU, np.empty(1))[0] == 1.0
    n.update_until(n.get_end_time())
    n.finalize()
    assert outputs_differ(stock, run) == []
    assert outputs_differ(stock, loaded) == []


def test_a_set_after_a_load_is_a_set_in_the_unbroken_run():
    """A scenario from a warm-up saved before the change: loaded, then set on its day, it is
    the table's run byte for byte (a scenario table's date would be in the saved memory)."""
    need(STOCK, EXCHANGE)
    stock = table_run("lu-warm-table")
    warm = osu("lu-warm-up", unfired)
    m = SwatPlusBmi()
    m.initialize(str(warm))
    m.update_until(K - 30)
    snap = m.save_state(fresh("lu-warm-snap"))
    m.finalize()
    run = osu("lu-warm-scenario", unfired)
    n = SwatPlusBmi()
    n.initialize(str(run))
    n.load_state(snap)
    n.update_until(K)
    n.set_value(LU, np.array([1.0]))
    n.update_until(n.get_end_time())
    n.finalize()
    assert outputs_differ(stock, run) == []


def test_a_branch_after_a_set_carries_the_change():
    """A branch taken after the set runs on as the trunk does."""
    need(EXCHANGE)
    trunk_dir = osu("lu-branch-trunk", unfired)
    m = SwatPlusBmi()
    m.initialize(str(trunk_dir))
    m.update_until(K)
    m.set_value(LU, np.array([1.0]))
    m.update()
    b = m.branch(fresh("lu-branch-b"))
    branch_dir = b.run_dir
    assert b.get_value(LU, np.empty(1))[0] == 1.0
    m.update_until(m.get_end_time())
    b.update_until(b.get_end_time())
    m.finalize()
    b.finalize()
    assert differences(trunk_dir, branch_dir) == []


def test_a_set_runs_in_bounds():
    """The bounds-checked build: the set and the years after it run clean, and match the table."""
    need(CHECK, STOCK)
    stock = table_run("lu-check-table")
    run = set_run("lu-check-set", exe=CHECK)
    assert outputs_differ(stock, run) == []


MASS = ["land_vegetation__mass-per-area_density", "land_vegetation_nitrogen__mass-per-area_density",
        "land_vegetation_phosphorus__mass-per-area_density",
        "land_surface_residue_nitrogen__mass-per-area_density",
        "land_surface_residue_phosphorus__mass-per-area_density", "soil_residue__mass-per-area_density",
        "soil_residue_nitrogen__mass-per-area_density", "soil_residue_phosphorus__mass-per-area_density"]


def test_the_mass_a_change_drops_is_read_before_and_after_the_set():
    """The plants' whole mass and N and P, the surface residue's N and P and the residue in the
    soil layers, read per plant, so they follow the set at once: plant_init zeroes the soil
    layers' residue, resets the surface residue to the new community's rsdin (N 0.42 rsdin / 10,
    P 0.42 rsdin / 100) and starts the plants from plant.ini."""
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("lu-mass", unfired)))
    for name in MASS:
        assert name in m.get_output_var_names() and name not in m.get_input_var_names()
        assert m.get_var_units(name) == "kg m-2"
    lus = m.land_uses()
    m.update_until(K)
    before = {n: m.get_value(n, np.empty(1))[0] for n in MASS}
    m.set_value(LU, np.array([lus.index("gras_lum") + 1.0]))
    after = {n: m.get_value(n, np.empty(1))[0] for n in MASS}
    m.finalize()
    assert all(np.isfinite(v) and v >= 0 for v in [*before.values(), *after.values()])
    # four years of rice leave residue in the soil layers, with its N and P; the change drops all of it
    for n in MASS[5:]:
        assert before[n] > 0 and after[n] == 0.0
    # Osu's plant.ini starts gras_comm bare
    for n in MASS[:3]:
        assert after[n] == 0.0
    # gras_comm's rsd_init is 10,000 kg/ha
    rsdin = 10000.0
    assert after[MASS[3]] == pytest.approx(0.42 * rsdin / 10 / 1e4, rel=1e-6)
    assert after[MASS[4]] == pytest.approx(0.42 * rsdin / 100 / 1e4, rel=1e-6)


def test_an_hru_without_decision_table_counters_is_refused_a_schedule_with_autos():
    """Item 35: Ames_sub1's hru0002 starts on mgt_08, which has no auto operations, so stock SWAT+
    gives it no decision table counters (pcom%dtbl); cosy_lum's mgt_01 has autos that the other
    HRUs start with. lu_change keeps the counters, and the next day's hru_control reads them out
    of bounds (a segfault without bounds checks), so the set is refused. The other way, an HRU on
    mgt_01 into mntill_corn_lum's mgt_08, has nothing to count and is set."""
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Ames_sub1", "lu-ames-item31")))
    lus = m.land_uses()
    n = m.get_grid_size(m.get_var_grid(LU))
    m.update()
    v = m.get_value(LU, np.empty(n))
    start = v.copy()
    v[1] = lus.index("cosy_lum") + 1.0
    with pytest.raises(Exception, match="item 35"):
        m.set_value(LU, v)
    assert (m.get_value(LU, np.empty(n)) == start).all()
    v = start.copy()
    v[2] = lus.index("mntill_corn_lum") + 1.0
    m.set_value(LU, v)
    m.update_until(30)
    assert m.get_value(LU, np.empty(n))[2] == lus.index("mntill_corn_lum") + 1.0
    m.finalize()
