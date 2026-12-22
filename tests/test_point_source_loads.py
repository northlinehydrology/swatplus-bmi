"""The rest of a point source's daily record (0.22.0).

Besides its flow, nitrate, soluble P and salt, a daily recall record carries sediment and its
size classes (metric tons), organic N and P, ammonia, nitrite, chlorophyll-a, CBOD and dissolved
oxygen (kg), and a temperature SWAT+ never uses. Each of the masses is settable as
``point-source_water_<field>__mass_flow_rate`` (the field spelled out) (kg s-1), put in the day's record SWAT+ reads it
from, under the rules of the nitrate load. Test project: Osu_1hru with its daily point source
(test_setting) carrying a steady, nonzero value of every field.
"""

import numpy as np
import pytest

from conftest import CHECK, EXCHANGE, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import ExchangeError, SwatPlusBmi
from test_chemistry import load, one, step
from test_faithful import monthly_point_source, short_point_source, started
from test_reading import daily_table
from test_setting import add_point_source

PS = "point-source_water__volume_flow_rate"
# each field in the recall file's units (t or kg per day), and the steady value the test's
# point source carries
TONS = ("sed", "san", "sil", "cla", "sag", "lag", "grv")
FILE = {"sed": 0.05, "orgn": 0.3, "sedp": 0.04, "no3": 1.0, "solp": 0.1, "chla": 0.01,
        "nh3": 0.2, "no2": 0.02, "cbod": 2.0, "dox": 5.0, "san": 0.01, "sil": 0.02,
        "cla": 0.015, "sag": 0.003, "lag": 0.002, "grv": 0.001, "temp": 12.0}
FIELDS = ("sed", "orgn", "sedp", "nh3", "no2", "chla", "cbod", "dox",
          "san", "sil", "cla", "sag", "lag", "grv")
ORDER = ("sed", "orgn", "sedp", "no3", "solp", "chla", "nh3", "no2", "cbod", "dox",
         "san", "sil", "cla", "sag", "lag", "grv", "temp")      # hyd_output's, the file's columns


def per_day(field):
    """kg/s -> the recall file's units per day."""
    return 86400 / 1000 if field in TONS else 86400


def with_every_field(run):
    """Osu_1hru's daily point source, carrying a steady value of every field."""
    add_point_source(run)
    rec = run / "pnt01.rec"
    lines = rec.read_text().splitlines()
    head = lines[2].split()
    assert head[7:] == list(ORDER)
    for k in range(3, len(lines)):
        f = lines[k].split()
        for h in ORDER:
            f[head.index(h)] = str(FILE[h])
        lines[k] = " ".join(f)
    rec.write_text("\n".join(lines) + "\n")


def osu(dest, edit=with_every_field):
    return project("Osu_1hru", dest, daily=True, edit=edit)


def test_the_fields_are_in_the_catalog():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("psf-catalog")))
    n = m.get_grid_size(m.get_var_grid(PS))
    assert n == 1
    for f in FIELDS:
        name = load(f)
        assert m.get_var_units(name) == "kg s-1"
        assert m.get_var_grid(name) == m.get_var_grid(PS)
        assert name in m.get_input_var_names() and name in m.get_output_var_names()
        assert m.get_var_type(name) == m.get_var_type(PS)
    # the temperature reaches nothing (sd_channel_control3 replaces an inflow's), so it isn't one
    names = m.get_output_var_names()
    assert not [v for v in names if v.startswith("point-source_water_") and "temp" in v]
    assert len([v for v in names if v.startswith("point-source_water_")]) == 1 + 2 + len(FIELDS)
    m.finalize()


def test_reads_are_the_recall_file_and_swats_printed_record():
    """Each day's field, read after the day: the recall file's value, and recall_day.txt's."""
    need(EXCHANGE)
    run = osu("psf-read")
    got = step(run, read=[load(f) for f in FIELDS])
    rec = daily_table(run / "recall_day.txt")["inflow"]
    for f in FIELDS:
        v = got[load(f)][:, 0] * per_day(f)
        np.testing.assert_allclose(v, rec[f], rtol=1e-6, err_msg=f)
        np.testing.assert_allclose(v, FILE[f], rtol=1e-6, err_msg=f)


def test_nothing_set_is_stock_with_the_fields_read():
    need(STOCK, EXCHANGE)
    stock = osu("psf-stock")
    run_stock(stock)
    stepped = osu("psf-stepped")
    step(stepped, read=[load(f) for f in FIELDS])
    assert differences(stock, stepped) == []


def test_fields_set_back_are_stock():
    """Each day's fields read in one run and set before that day in another: stock output."""
    need(STOCK, EXCHANGE)
    stock = osu("psf-back-stock")
    run_stock(stock)
    first = step(osu("psf-back-first"), read=[load(f) for f in FIELDS])

    def rule(m, d):
        for f in FIELDS:
            m.set_value(load(f), first[load(f)][d])

    again = osu("psf-back-again")
    step(again, rule)
    assert differences(stock, again) == []


def test_a_set_field_reaches_the_channel_that_day_only():
    """Every field set on one day: recall_day.txt prints it, and the channel's inflow that day
    (channel_sd_day.txt's <field>_in) rises by the set value less the file's. Nothing before
    changes, and nothing the same day but what was set."""
    need(EXCHANGE)
    day = 300
    want = {f: 4 * FILE[f] + 0.5 * (f not in TONS) for f in FIELDS}        # t or kg/day

    def rule(m, d):
        if d == day:
            for f in FIELDS:
                m.set_value(load(f), np.array([want[f] / per_day(f)]))

    base = osu("psf-day-base")
    step(base)
    setrun = osu("psf-day-set")
    got = step(setrun, rule, read=[load(f) for f in FIELDS])
    b = daily_table(base / "recall_day.txt")["inflow"]
    s = daily_table(setrun / "recall_day.txt")["inflow"]
    bi = daily_table(base / "channel_sd_day.txt")["cha01"]
    si = daily_table(setrun / "channel_sd_day.txt")["cha01"]
    for f in FIELDS:
        assert list(np.flatnonzero(b[f] != s[f])) == [day], f
        np.testing.assert_allclose(s[f][day], want[f], rtol=1e-6, err_msg=f)
        np.testing.assert_allclose(got[load(f)][day, 0] * per_day(f), want[f], rtol=1e-6, err_msg=f)
        if f"{f}_in" in si:
            np.testing.assert_allclose(si[f"{f}_in"][day] - bi[f"{f}_in"][day], want[f] - FILE[f],
                                       rtol=2e-3, atol=1e-6, err_msg=f)
    for col in ("flo", "no3", "solp"):
        assert (s[col] == b[col]).all()
    for col in bi:
        if isinstance(bi[col], np.ndarray):
            assert (si[col][:day] == bi[col][:day]).all(), col
    assert "sed_in" in si and "orgn_in" in si and "sedp_in" in si


def test_a_set_sediment_load_routes_as_predicted():
    """The prediction, before building: SWAT+ adds the recall's sediment to the channel's inflow,
    so sed_in rises by exactly the load that day. sd_channel_sediment3 traps a share of the
    inflow's sediment on the floodplain and the channel routes the rest with its storage, so
    sed_out rises that day by more than nothing and no more than the load, never falls, and over
    the rest of the run carries no more than the load out. The water doesn't change. (On
    Osu_1hru's small channel all of it leaves the same day.)"""
    need(EXCHANGE)
    day, tons = 500, 2.0

    def rule(m, d):
        if d == day:
            m.set_value(load("sed"), np.array([tons * 1000 / 86400]))

    base = osu("psf-sed-base")
    step(base)
    setrun = osu("psf-sed-set")
    step(setrun, rule)
    b = daily_table(base / "channel_sd_day.txt")["cha01"]
    s = daily_table(setrun / "channel_sd_day.txt")["cha01"]
    assert (s["flo_out"] == b["flo_out"]).all() and (s["flo_in"] == b["flo_in"]).all()
    d_in = s["sed_in"] - b["sed_in"]
    np.testing.assert_allclose(d_in[day], tons - FILE["sed"], rtol=1e-3)
    assert (np.delete(d_in, day) == 0).all()
    d_out = s["sed_out"] - b["sed_out"]
    assert (d_out[:day] == 0).all()
    assert 0 < d_out[day] <= tons - FILE["sed"] + 1e-4
    assert (d_out >= -1e-4).all()
    assert d_out.sum() <= (tons - FILE["sed"]) * (1 + 1e-3)


@pytest.mark.filterwarnings("ignore:a negative point source")
def test_refusals_as_for_nitrate():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("psf-refuse")))
    m.update_until(100)
    with pytest.raises(ExchangeError, match="a mass can't be negative"):
        m.set_value(load("sed"), np.array([-1e-5]))
    # a diversion takes the channel's concentration: no load with it, either way round
    m.set_value(PS, np.array([-0.0002]))
    for f in FIELDS:
        with pytest.raises(ExchangeError, match="is a diversion on that day"):
            m.set_value(load(f), np.array([1e-5]))
    m.set_value(PS, np.array([0.001]))
    m.set_value(load("cbod"), np.array([1e-5]))
    with pytest.raises(ExchangeError, match="a load is set for point source"):
        m.set_value(PS, np.array([-0.0002]))
    m.update()
    np.testing.assert_allclose(one(m, load("cbod"))[0], 1e-5, rtol=1e-6)    # what was kept arrived
    np.testing.assert_allclose(one(m, PS)[0], 0.001, rtol=1e-6)
    m.finalize()


def test_a_point_source_that_isnt_daily_is_refused():
    need(EXCHANGE)
    m = started(monthly_point_source, "psf-refuse-monthly")
    for f in FIELDS:
        with pytest.raises(ExchangeError, match="recall type 2; only daily"):
            m.set_value(load(f), np.array([1e-5]))
    m.finalize()


def test_a_point_source_outside_its_record_is_refused():
    need(EXCHANGE)
    m = started(short_point_source, "psf-refuse-years", days=400)
    m.set_value(load("sed"), np.array([1e-5]))           # 2011: in the record
    m.update_until(4 * 365)                             # 2013: past it
    for f in FIELDS:
        with pytest.raises(ExchangeError, match="no record in 2013"):
            m.set_value(load(f), np.array([1e-5]))
    m.finalize()


def test_set_fields_survive_save_and_load():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("psf-save-a")))
    m.update_until(400)
    m.set_value(load("sed"), np.array([3e-3]))
    m.set_value(load("dox"), np.array([4e-5]))
    snap = m.save_state(fresh("psf-save-snap"))
    m.finalize()
    k = SwatPlusBmi()
    k.initialize(str(osu("psf-save-b")))
    k.load_state(snap)
    k.update()
    np.testing.assert_allclose(one(k, load("sed"))[0], 3e-3, rtol=1e-6)
    np.testing.assert_allclose(one(k, load("dox"))[0], 4e-5, rtol=1e-6)
    np.testing.assert_allclose(one(k, load("orgn"))[0], FILE["orgn"] / 86400, rtol=1e-6)
    k.finalize()


def test_every_field_set_stays_in_bounds(monkeypatch):
    """Every field set every day, on the build with array bounds checked: a write outside
    SWAT+'s arrays would stop it with an error."""
    need(CHECK)
    monkeypatch.setenv("SWATPLUS_EXCHANGE", str(CHECK))

    def rule(m, d):
        for f in FIELDS:
            m.set_value(load(f), np.array([2e-6 * (1 + d % 3)]))

    run = osu("psf-bounds")
    step(run, rule)
    assert (run / "success.fin").exists()
