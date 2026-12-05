"""Land changed on dates by SWAT+'s own scenario decision tables.

A study changes an HRU's land use (``lu_change``: pre-development, construction, built out) and
its area (``hru_fr_update``, which reads new ``ls_unit.ele`` and ``rout_unit.ele`` files and sets
each HRU's area from its basin fraction, ``hru_fr_change``) on dates, through ``scen_lu.dtl`` and
``scen_dtl.upd``, read at startup. The wrapper changes nothing there; these tests show that an
HRU's area read each day follows SWAT+'s, and that a run saved before the changes and loaded
carries on through them as the unbroken run and stock SWAT+ do. Test project: Osu_1hru (one
10 ha HRU, 2010-2023).
"""

import datetime as dt

import numpy as np

from conftest import EXCHANGE, RUNS, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import SwatPlusBmi

AREA = "land_surface__area"
START = dt.date(2010, 1, 1)
LU_DATE = dt.date(2014, 5, 30)          # rice140_lum -> gras_lum
FR_DATE = dt.date(2016, 7, 18)          # the HRU's basin fraction 1 -> 0.4
FRAC = 0.4


def table(name, date, action):
    """A scenario decision table that acts on one date."""
    return (f" NAME CONDS ALTS ACTS\n {name} 2 1 1\n"
            " VAR OBJ OB_NUM LIM_VAR LIM_OP LIM_CONST ALT1\n"
            f" year_cal hru 0 null - {date.year} =\n"
            f" jday hru 0 null - {date.timetuple().tm_yday} =\n"
            " ACT_TYP OBJ OBJ_NUM NAME OPTION CONST CONST2 FP OUTCOMES\n"
            f" {action} y\n\n")


def scheduled(lu=True, fr=True):
    """An edit: Osu_1hru with a land use change and an area change scheduled."""
    def edit(run):
        tables = []
        if lu:
            tables.append(("lu", table("lu", LU_DATE, "lu_change hru 0 lu null 0 1 gras_lum")))
        if fr:
            tables.append(("fr", table("fr", FR_DATE,
                                       "hru_fr_update hru 0 fr ls_unit_upd.ele 0 1 rout_unit_upd.ele")))
            lsu = (run / "ls_unit.ele").read_text().splitlines()
            f = lsu[2].split()
            f[4] = str(FRAC)                                  # bsn_frac
            lsu[2] = "  ".join(f)
            (run / "ls_unit_upd.ele").write_text("\n".join(lsu) + "\n")
            (run / "rout_unit_upd.ele").write_text((run / "rout_unit.ele").read_text())
        (run / "scen_lu.dtl").write_text(
            f"scen_lu.dtl: swatplus-bmi tests\n{len(tables)}\n\n" + "".join(t for _, t in tables))
        (run / "scen_dtl.upd").write_text(
            f"scen_dtl.upd: swatplus-bmi tests\n{len(tables)}\nMAX_HITS TYP DTBL\n"
            + "".join(f"1 lu_change {n}\n" for n, _ in tables))
        cio = (run / "file.cio").read_text().splitlines()
        for i, line in enumerate(cio):
            f = line.split()
            if f and f[0] == "decision_table":
                f[3] = "scen_lu.dtl"
                cio[i] = "  ".join(f)
        (run / "file.cio").write_text("\n".join(cio) + "\n")
    return edit


def osu(dest, edit=None):
    return project("Osu_1hru", dest, daily=True, edit=edit)


def areas(run):
    """The HRU's area read after each day, and the grid's area at startup (m2)."""
    m = SwatPlusBmi()
    m.initialize(str(run))
    start = m._x.catalog.grids["hru"].area_ha * 10000
    got = []
    while m.get_current_time() < m.get_end_time():
        m.update()
        got.append(m.get_value(AREA, np.empty(1))[0])
    m.finalize()
    return np.array(got), start


def test_the_area_is_read_only():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("land-catalog")))
    assert AREA in m.get_output_var_names() and AREA not in m.get_input_var_names()
    assert m.get_var_units(AREA) == "m2" and m.get_var_grid(AREA) == m.get_var_grid("soil_water__depth")
    m.finalize()


def test_without_a_change_the_area_is_the_startup_area():
    need(EXCHANGE)
    got, start = areas(osu("land-area-none"))
    assert (got == start[0]).all() and start[0] == 100000.0


def test_the_area_follows_a_scheduled_hru_fr_change():
    """Read after each day, the area is the startup area until the decision tables of the day
    of the change have run (before the pause that ends the day before it, docs/design.md), and
    the new basin fraction times the landscape area after; lu_change_out.txt lists both
    changes on their dates."""
    need(EXCHANGE)
    run = osu("land-area-fr", scheduled())
    got, start = areas(run)
    k = (FR_DATE - START).days                          # the day of the change, from 0
    assert (got[:k - 1] == start[0]).all()
    np.testing.assert_allclose(got[k - 1:], FRAC * start[0], rtol=1e-6)
    log = (run / "lu_change_out.txt").read_text()
    assert "LU_CHANGE" in log and "HRU_FRACTION_CHANGE" in log
    rows = [l.split() for l in log.splitlines() if "CHANGE" in l]
    assert [(int(r[1]), int(r[2]), int(r[3])) for r in rows] == [
        (LU_DATE.year, LU_DATE.month, LU_DATE.day), (FR_DATE.year, FR_DATE.month, FR_DATE.day)]


def test_the_changes_change_the_run_only_from_their_dates():
    """The scheduled run against one without the schedule: the HRU's daily output is the same
    up to the land use change, and differs after it."""
    need(EXCHANGE)
    from test_reading import daily_table
    base, sched = osu("land-base"), osu("land-sched", scheduled())
    for run in (base, sched):
        areas(run)
    b = daily_table(base / "hru_wb_day.txt")["hru0001"]
    s = daily_table(sched / "hru_wb_day.txt")["hru0001"]
    k = (LU_DATE - START).days
    for col in ("et", "surq_gen", "perc"):
        assert (b[col][:k] == s[col][:k]).all(), col
    assert any((b[col][k:] != s[col][k:]).any() for col in ("et", "surq_gen", "perc"))


def test_saved_before_the_changes_and_loaded_carries_on_through_them():
    """Saved before the land use change and the area change, loaded in a new process: the
    run carries on through both, every output file byte for byte the unbroken run's and stock
    SWAT+'s."""
    need(STOCK, EXCHANGE)
    stock = osu("land-save-stock", scheduled())
    run_stock(stock)
    unbroken = osu("land-save-unbroken", scheduled())
    m = SwatPlusBmi()
    m.initialize(str(unbroken))
    m.update_until(1000)                                # 2012: before both changes
    snap = m.save_state(fresh("land-save-snap"))
    m.update_until(m.get_end_time())
    m.finalize()
    loaded = osu("land-save-loaded", scheduled())
    n = SwatPlusBmi()
    n.initialize(str(loaded))
    n.load_state(snap)
    assert n.get_current_time() == 1000
    n.update_until(n.get_end_time())
    n.finalize()
    assert "HRU_FRACTION_CHANGE" in (loaded / "lu_change_out.txt").read_text()
    assert differences(stock, unbroken) == []
    assert differences(stock, loaded) == []
    assert differences(unbroken, loaded) == []
