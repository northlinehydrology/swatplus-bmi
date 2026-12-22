"""Each HRU's daily curve number (settable, 0.24.0; docs/design.md, "Setting states", and "The
curve number").

surface.f90 calls sq_dailycn, which sets the day's curve number cnday(j) from the profile's water
(smx, wrt, soil(j)%sw) and, on frozen soil, cn_froz; sq_volq takes it for the day's runoff and
hru_control prints it as hru_wb's cn. A hook right after sq_dailycn (exch_hru_cn, patch 0008)
replaces it with the value set for the day. With it come a read of smx, the retention at the
curve number for dry conditions (CN1), which bounds sq_dailycn's retention from above, and of
the day's effective precipitation (precip_eff), the water the curve number splits.

Osu_1hru's one HRU is a rice paddy, a wetland whose surface never runs. The tests make it the
soil cover tests' evergreen forest, without the paddy: its curve number runs from the one at smx
(about 61, dry summer soil) to SWAT+'s highest (98.8, wet soil). Two years, everything printed
daily.
"""

import os

import numpy as np
import pytest

from conftest import CHECK, EXCHANGE, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import ExchangeError, SwatPlusBmi
from test_reading import daily_table
from test_soil_cover import forest

CN = "land_surface_water__runoff_curve_number"
SMX = "land_surface_water__runoff_curve_number_max_retention_depth"
PE = "land_surface_water__effective_precipitation_volume_flux"
SATEX = "land_surface_water__saturation-excess_runoff_volume_flux"
MMDAY = 86400000.0                                  # mm/day per m s-1
RUNOFF = "land_surface_water__runoff_volume_flux"
YEARS = (2010, 2011)


def paddy(run):
    """No edit: the paddy stays, a wetland whose surface doesn't run."""


def started(dest, days=0, edit=forest):
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", dest, daily=True, years=YEARS, edit=edit)))
    m.update_until(days)
    return m


def value(m, name):
    return m.get_value(name, np.empty(1))[0]


def finish(m):
    while m.get_current_time() < m.get_end_time():
        m.update()
    run = m.run_dir
    m.finalize()
    return run


def set_run(dest, plan, edit=forest):
    """A run with plan(day) -> a curve number or None set for each day; the curve number read
    after each day, by day."""
    m = started(dest, edit=edit)
    back = {}
    while m.get_current_time() < m.get_end_time():
        day = int(m.get_current_time())
        c = plan(day)
        if c is not None:
            m.set_value(CN, np.array([c]))
        m.update()
        back[day] = value(m, CN)
    return finish(m), back


def stock_run(dest, edit=forest):
    need(STOCK)
    run = project("Osu_1hru", dest, daily=True, years=YEARS, edit=edit)
    run_stock(run)
    return run


def wb(run):
    return daily_table(run / "hru_wb_day.txt")["hru0001"]


def test_the_variables():
    need(EXCHANGE)
    m = started("cn-grid")
    assert CN in m.get_input_var_names() and CN in m.get_output_var_names()
    for name in (SMX, PE):
        assert name in m.get_output_var_names() and name not in m.get_input_var_names()
    for name in (CN, SMX, PE):
        assert m.get_var_grid(name) == m.get_var_grid(RUNOFF)
    assert m.get_var_units(CN) == "1" and m.get_var_units(SMX) == "m"
    assert m.get_var_units(PE) == "m s-1"
    assert np.isnan(value(m, CN)) and np.isnan(value(m, PE))   # no day done, none computed
    assert 0.01 < value(m, SMX) < 1.0                   # m: CN1 between about 20 and 96
    m.update()
    assert 60 < value(m, CN) < 99
    m.finalize()


def test_the_read_is_the_printed_cn_and_smx_bounds_it():
    """The curve number read after each day is hru_wb's cn for that day, to the digits printed;
    smx doesn't change in a run with no land use change, and no day's curve number is below
    the one at smx, 25400 / (smx + 254) in SWAT+'s 4-byte arithmetic, which dry days come near."""
    need(EXCHANGE)
    m = started("cn-read")
    smx = [value(m, SMX)]
    back = {}
    while m.get_current_time() < m.get_end_time():
        day = int(m.get_current_time())
        m.update()
        back[day] = value(m, CN)
        smx.append(value(m, SMX))
    run = finish(m)
    assert len(set(smx)) == 1
    cn = np.array([back[d] for d in sorted(back)])
    np.testing.assert_allclose(cn, wb(run)["cn"], atol=0.0051)
    low = np.float32(25400.) / (np.float32(smx[0] * 1000.) + np.float32(254.))
    assert (cn.astype(np.float32) >= low).all()
    assert cn.min() < low + 0.01


def test_nothing_set_is_stock():
    stock = stock_run("cn-stock")
    need(EXCHANGE)
    run, back = set_run("cn-nothing", lambda day: None)
    assert differences(stock, run) == []
    assert not any(np.isnan(v) for v in back.values())


def test_swats_own_curve_number_set_back_is_stock():
    """The curve number each day's runoff took, read in one run, set back for the same day in
    another: stock SWAT+'s output, byte for byte."""
    stock = stock_run("cn-own-stock")
    need(EXCHANGE)
    _, own = set_run("cn-own-a", lambda day: None)
    run, back = set_run("cn-own-b", lambda day: own[day])
    assert back == own
    assert differences(stock, run) == []


def storm_day(st):
    """A summer day with a storm, on soil that isn't wet: rain enough for runoff at a high curve
    number, little at SWAT+'s own."""
    for d in range(150, 250):
        if st["precip"][d] > 20 and st["sno_init"][d] == 0 and st["surq_gen"][d] < 5:
            return d
    raise AssertionError("no summer storm to set")


def test_a_set_changes_that_day_and_then_only_through_the_soil():
    """A curve number of 95 set on a summer storm day: the days before are stock's; that day the
    curve number read and printed is the set one, the HRU runs off more and the soil takes in
    less; the next day's curve number is SWAT+'s own again, computed from a drier profile, so
    the run goes on differing only through the water that day's runoff took."""
    stock = stock_run("cn-day-stock")
    need(EXCHANGE)
    st = wb(stock)
    day = storm_day(st)
    run, back = set_run("cn-day", lambda d: 95.0 if d == day else None)
    w = wb(run)
    for c in w:
        if isinstance(w[c], np.ndarray):
            assert np.array_equal(w[c][:day], st[c][:day]), c
    assert back[day] == 95.0
    assert w["cn"][day] == 95.0
    assert w["surq_gen"][day] > st["surq_gen"][day] + 2
    assert w["sw_final"][day] < st["sw_final"][day]
    np.testing.assert_array_equal(w["precip"], st["precip"])
    assert back[day + 1] != 95.0
    assert w["cn"][day + 1] == pytest.approx(back[day + 1], abs=0.0051)
    assert back[day + 1] <= st["cn"][day + 1] + 0.0051


def test_on_a_dry_day_a_set_changes_only_the_printed_cn():
    """With less than 0.1 mm of effective rain SWAT+ computes no runoff, so a curve number set on a
    dry day is printed as the day's cn and changes nothing else: every other file is stock's and
    hru_wb's other columns are too."""
    stock = stock_run("cn-dry-stock")
    need(EXCHANGE)
    st = wb(stock)
    day = next(d for d in range(150, 250) if st["precip"][d] == 0 and st["sno_init"][d] == 0)
    run, back = set_run("cn-dry", lambda d: 60.0 if d == day else None)
    assert back[day] == 60.0
    w = wb(run)
    for c in w:
        if isinstance(w[c], np.ndarray) and c != "cn":
            assert np.array_equal(w[c], st[c]), c
    assert w["cn"][day] == 60.0
    assert np.array_equal(np.delete(w["cn"], day), np.delete(st["cn"], day))
    # only the water balances, which print cn (and average it by month, year and run), differ
    diffs = differences(stock, run)
    assert diffs and all(d.split(": ", 1)[1].startswith(("hru_wb_", "lsunit_wb_", "basin_wb_"))
                         for d in diffs), diffs


def test_on_a_wetland_a_set_changes_nothing():
    """Osu_1hru as it ships: the HRU is a paddy, whose surface doesn't run, so no curve number
    is computed (the read is NaN), and one set is used as SWAT+'s own would be: not at all."""
    stock = stock_run("cn-paddy-stock", edit=paddy)
    need(EXCHANGE)
    run, back = set_run("cn-paddy", lambda d: 90.0 if d % 7 == 0 else None, edit=paddy)
    assert all(np.isnan(v) for v in back.values())
    assert differences(stock, run) == []
    m = started("cn-paddy-pe", 200, edit=paddy)
    assert np.isnan(value(m, PE))                       # no effective precipitation computed
    m.finalize()


def test_the_water_balance_closes_with_a_curve_number_every_day():
    """A rule every day: a curve number of 85. Day by day the printed balance's residual is
    stock's, and over the run what more runs off is what less leaves otherwise or is stored."""
    stock = stock_run("cn-rule-stock")
    need(EXCHANGE)
    run, back = set_run("cn-rule", lambda d: 85.0)
    w, st = wb(run), wb(stock)
    assert all(v == 85.0 for v in back.values())
    assert w["surq_gen"].sum() != st["surq_gen"].sum()
    resid = lambda x: (x["precip"] + x["irr"] - x["et"] - x["surq_cont"] - x["latq"] - x["perc"]
                       - x["qtile"] - (x["sw_final"] - x["sw_init"]) - (x["sno_final"] - x["sno_init"]))
    np.testing.assert_allclose(resid(w), resid(st), atol=0.02)
    out = lambda x: sum(x[c].sum() for c in ("et", "surq_gen", "latq", "perc", "qtile"))
    store = lambda x: x["sw_final"][-1] + x["sno_final"][-1]
    assert out(w) - out(st) + store(w) - store(st) == pytest.approx(0.0, abs=0.5)


def test_the_effective_precipitation_is_what_the_curve_number_splits():
    """With 85 set every day, SWAT+'s own split (sq_daycn, in 4-byte reals) of the effective
    precipitation read after each day gives the day's printed runoff, surq_cont, less the
    saturation excess swr_satexcess adds to it later in the day (the forest has no urban area,
    cracks or irrigation runoff); on a day with 0.1 mm or less there is none. On snow days the read is the melt and rain the soil sees, not the day's
    precipitation: it differs from hru_wb's precip."""
    need(EXCHANGE)
    m = started("cn-pe")
    pe, sat = {}, {}
    while m.get_current_time() < m.get_end_time():
        day = int(m.get_current_time())
        m.set_value(CN, np.array([85.0]))
        m.update()
        pe[day] = value(m, PE) * MMDAY
        sat[day] = value(m, SATEX) * MMDAY
    w = wb(finish(m))
    f = np.float32
    r2 = f(25400.) / f(85.0) - f(254.)
    bb = f(.2) * r2
    checked = 0
    for d in sorted(pe):
        p = f(pe[d])
        if p > f(0.1):
            pb = p - bb
            q = pb * pb / (p + f(.8) * r2) if pb > 0 else f(0.)
            assert w["surq_cont"][d] - sat[d] == pytest.approx(float(q), abs=0.0011, rel=1e-5), d
            checked += 1
        else:
            assert w["surq_cont"][d] == pytest.approx(sat[d], abs=0.0006), d
    assert checked > 150
    assert sum(w["surq_cont"] > 1) > 20
    snowy = [d for d in pe if w["snofall"][d] > 1 or w["snomlt"][d] > 1]
    assert snowy and any(abs(pe[d] - w["precip"][d]) > 1 for d in snowy)


def test_refusals_keep_nothing_and_a_set_lasts_one_day():
    need(EXCHANGE)
    m = started("cn-refuse", 150)
    for bad in (0.0, -5.0, 100.5, 1e-50):
        with pytest.raises(ExchangeError, match="a curve number is more than 0 and at most 100"):
            m.set_value(CN, np.array([bad]))
    with pytest.raises(ValueError, match="finite"):
        m.set_value(CN, np.array([np.nan]))
    with pytest.raises(IndexError):
        m.set_value_at_indices(CN, np.array([1]), np.array([90.0]))
    with pytest.raises(ValueError, match="output only"):
        m.set_value(SMX, np.array([0.1]))
    m.update()
    own = value(m, CN)
    assert own != 100.0                                 # nothing refused was kept
    m.set_value(CN, np.array([100.0]))
    m.update()
    assert value(m, CN) == 100.0
    m.update()
    assert value(m, CN) != 100.0                        # SWAT+'s own again
    m.finalize()


def green_ampt(run):
    """An edit: the forest, and Green-Ampt infiltration (codes.bsn gampt = 1)."""
    forest(run)
    p = run / "codes.bsn"
    lines = p.read_text().splitlines()
    head, vals = lines[1].split(), lines[2].split()
    k = head.index("gampt")
    vals[k] = "1"
    lines[2] = "".join(f"{v:>16}" if i < 2 else f"{v:>10}" for i, v in enumerate(vals))
    p.write_text("\n".join(lines) + "\n")


def test_under_green_ampt_a_set_is_refused():
    """Green-Ampt computes the curve number again in each step (sq_greenampt), so a set
    wouldn't be the day's: it is refused before the run starts."""
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "cn-gampt", daily=True, years=YEARS, edit=green_ampt)))
    with pytest.raises(ExchangeError, match="Green-Ampt"):
        m.set_value(CN, np.array([90.0]))
    m.finalize()


def test_a_curve_number_every_day_stays_in_bounds():
    """A curve number set every day of the run, on the build with array bounds checked."""
    need(CHECK)
    os.environ["SWATPLUS_EXCHANGE"] = str(CHECK)
    try:
        run, back = set_run("cn-bounds", lambda d: 70.0 + d % 29)
    finally:
        os.environ.pop("SWATPLUS_EXCHANGE", None)
    assert (run / "success.fin").exists()
    assert all(back[d] == 70.0 + d % 29 for d in back)


def test_set_before_a_save_or_branch_goes_in_after():
    """A curve number set for the next day, then a save and a branch: the loaded run, the branch
    and the original all use it, and all three finish as the same run."""
    need(EXCHANGE)
    m = started("cn-save", 520)
    m.set_value(CN, np.array([93.5]))
    snap = m.save_state(fresh("cn-snap"))
    b = m.branch(fresh("cn-branch"))
    k = SwatPlusBmi()
    k.initialize(str(project("Osu_1hru", "cn-loaded", daily=True, years=YEARS, edit=forest)))
    k.load_state(snap)
    for x in (m, b, k):
        x.update()
        assert value(x, CN) == 93.5
    runs = [finish(x) for x in (m, b, k)]
    assert differences(runs[0], runs[1]) == []
    assert differences(runs[0], runs[2]) == []
