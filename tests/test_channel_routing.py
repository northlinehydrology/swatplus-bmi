"""Channels routed in hours while SWAT+ keeps its daily step (channel_routing = "hourly",
patches/62.0.1/exchange/0009, and hourly rain from swatplus_bmi.rain_hours).

1. Off (the default, or "daily") is stock, to the byte, a project with hourly rain included.
2. On, the land is stock's to the byte: only the channels' files differ.
3. On, the routing is the Muskingum method's on one-hour steps: a chain of three channels gives the
   daily outflow an independent copy of the arithmetic gives (Chain, below), with water arriving
   evenly and with it arriving in the rain's hours; rte_cha 0 closes too.
4. Every day closes, with a groundwater gain, a loss, a share taken and a withdrawal set, and what
   leaves one channel enters the next.
5. Rain late in the day leaves later than rain early in it, and none of a day's runoff is lost.
6. A saved state and a branch go on as the unbroken run; a state keeps its setting, and one saved
   before the setting existed loads as daily.
7. What can't work is refused before the first day: a sub-daily project, hourly rain that lacks a
   gage or a day.

Osu_1hru (10 ha, one HRU) for 2010-2012, with cha01 flowing on through cha03 and cha04 of
channel-lte.cha and the routing unit draining half to cha01, 0.3 to cha03 and 0.2 to cha04.
"""
from __future__ import annotations

import datetime as dt
import math
import subprocess

import numpy as np
import pytest

from conftest import CHECK, EXCHANGE, RUNS, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import SwatPlusBmi, rain_hours
from swatplus_bmi import settings as run_settings
from swatplus_bmi.settings import SettingsMismatch
from test_reading import daily_table
from test_routing_fix import codes
from test_state import as_0_30

YEARS = (2010, 2012)
DAYS = 1096
GAGE = "Imsilpcp.pcp"
CHAIN = ("cha01", "cha03", "cha04")
PART = (0.5, 0.3, 0.2)           # of the routing unit's water, to each
QIN = "channel_entrance_water_x-section__volume_flow_rate"
QOUT = "channel_exit_water_x-section__volume_flow_rate"
VOL = "channel_water__volume"
FPV = "channel_floodplain_water__volume"
TL = "channel_water__transmission_loss_volume_flow_rate"
GW = "channel_water__groundwater_exchange_volume_flow_rate"
FRAC = "channel_water__outflow_taken_fraction"
TAKEN = "channel_water__outflow_taken_volume_flow_rate"
WDR = "channel_water__withdrawal_volume_flow_rate"


def column(run, name: str, col: str, value: str) -> None:
    """A column of a table (its header on the second line), set in every row."""
    lines = (run / name).read_text().splitlines()
    i = lines[1].split().index(col)
    for k in range(2, len(lines)):
        f = lines[k].split()
        if f:
            f[i] = value
            lines[k] = "  ".join(f)
    (run / name).write_text("\n".join(lines) + "\n")


def chain(rte: int = 1, step: int = 0, k: str = "0.0"):
    """cha01 -> cha03 -> cha04, seeping k mm/hr."""
    def edit(run) -> None:
        codes(rte, step)(run)
        lines = (run / "chandeg.con").read_text().splitlines()
        row = lines[2].split()
        rows = []
        for i, name in enumerate(CHAIN, 1):
            r = [str(i), name, *row[2:7], str(i), *row[8:12]]
            rows.append("  ".join(r + (["1", "sdc", str(i + 1), "tot", "1.00000"] if i < len(CHAIN) else ["0"])))
        (run / "chandeg.con").write_text("\n".join(lines[:2] + rows) + "\n")
        lines = (run / "rout_unit.con").read_text().splitlines()
        row = lines[2].split()
        assert row[12:17] == ["2", "sdc", "1", "tot", "1.00000"]
        to = [x for i, f in enumerate(PART, 1) for x in ("sdc", str(i), "tot", f"{f:.5f}")]
        lines[2] = "  ".join([*row[:12], str(len(PART) + 1), *to, *row[17:]])
        (run / "rout_unit.con").write_text("\n".join(lines) + "\n")
        lines = (run / "object.cnt").read_text().splitlines()
        head, vals = lines[1].split(), lines[2].split()
        vals[head.index("lcha")] = str(len(CHAIN))
        vals[head.index("obj")] = str(int(vals[head.index("obj")]) + len(CHAIN) - 1)
        lines[2] = "  ".join(vals)
        (run / "object.cnt").write_text("\n".join(lines) + "\n")
        column(run, "hyd-sed-lte.cha", "k", k)
    return edit


def osu(dest: str, edit, hours=None):
    p = project("Osu_1hru", dest, daily=True, years=YEARS, edit=edit)
    if hours is not None:
        rain_hours.write(p, dt.date(YEARS[0], 1, 1), [GAGE], hours)
    return p


def config(dest: str, edit, hours=None, **opts: str) -> str:
    p = osu(dest, edit, hours)
    opts = {"channel_surface": "land"} | opts
    toml = p.parent / f"{dest}.toml"
    toml.write_text(f"project = '{p}'\n" + "".join(f"{k} = '{v}'\n" for k, v in opts.items()))
    return str(toml)


def test_swat_started_on_its_own_with_it_stops_and_says_so():
    """The option's arrays are made at the exchange's start, so without --exchange SWAT+ stops before it reads a file."""
    need(EXCHANGE)
    p = osu("cr-alone", chain())
    r = subprocess.run([EXCHANGE, "--channel-routing=hourly"], cwd=p, capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "works only with --exchange" in r.stderr
    assert not (p / "success.fin").exists()


def run(cfg: str) -> None:
    m = SwatPlusBmi()
    m.initialize(cfg)
    m.update_until(m.get_end_time())
    m.finalize()


def rain_in(*hours: int) -> np.ndarray:
    """Every day's rain in these hours (1 to 24)."""
    r = np.zeros((DAYS, 1, 24))
    r[:, :, [h - 1 for h in hours]] = 1.
    return r


def channels(path) -> dict:
    return daily_table(path / "channel_sd_day.txt")


# -- an independent copy of the arithmetic ---------------------------------------------------------

class Chain:
    """Muskingum routing on hourly steps, from the project's own files: sd_hydsed_init.f90's storage
    time and coefficients, and one volume in and one out per substep."""

    def __init__(self, path):
        lines = (path / "hyd-sed-lte.cha").read_text().splitlines()
        head = lines[1].split()
        self.cha = {}
        for ln in lines[2:]:
            f = ln.split()
            if f:
                self.cha[f[0].replace("hyd", "")] = {h: float(v) for h, v in zip(head[1:], f[1:])}
        lines = (path / "parameters.bsn").read_text().splitlines()
        self.p = dict(zip(lines[1].split(), map(float, lines[2].split())))

    def coefficients(self, name: str):
        c, x = self.cha[name], self.p["msk_x"]
        side = c["side_slp"]
        b = c["wd"] - 2. * side * c["dp"]
        if b <= 0.:
            b = .5 * c["wd"]

        def hours(dep: float) -> float:
            a = b * dep + dep / side                    # as SWAT+ has it
            rh = a / (b + 2. * dep * math.sqrt(1. + 1. / side ** 2))
            v = rh ** .6666 * math.sqrt(c["slp"]) / (c["mann"] + .001)
            return c["len"] / (3.6 * v * 5. / 3.)
        w = self.p["msk_co1"] / (self.p["msk_co1"] + self.p["msk_co2"])
        k = w * hours(c["dp"]) + (1. - w) * hours(.1 * c["dp"])
        n = int(1. / (2. * k * (1. - x))) + 1 if 1. > 2. * k * (1. - x) else 1
        dth = 1. / n
        den = 2. * k * (1. - x) + dth
        c1, c2, c3 = max(0., (dth - 2. * k * x) / den), (dth + 2. * k * x) / den, (2. * k * (1. - x) - dth) / den
        s = c1 + c2 + c3
        return n, c1 / s, c2 / s, c3 / s, k

    def route(self, name: str, q: np.ndarray) -> np.ndarray:
        """Hourly volumes out, for hourly volumes in."""
        n, c1, c2, c3, _ = self.coefficients(name)
        out = np.zeros_like(q)
        i1 = o1 = stor = 0.
        for h, v in enumerate(q):
            for _ in range(n):
                i2 = v / n
                stor += i2
                o = min(max(c1 * i2 + c2 * i1 + c3 * o1, 0.), stor)
                stor -= o
                out[h] += o
                i1, o1 = i2, o
        return out


# -- 1. off is stock --------------------------------------------------------------------------------

def test_off_is_stock():
    need(STOCK, EXCHANGE)
    s = osu("cr-stock", chain())
    run_stock(s)
    for name, opts in (("cr-none", {}), ("cr-daily", {"channel_routing": "daily"})):
        run(config(name, chain(), rain_in(24), channel_surface="swat", **opts))
        left = [d for d in differences(s, RUNS / name) if "rain_hours" not in d]
        assert left == [], name


# -- 2. the land is untouched -------------------------------------------------------------------------

@pytest.mark.parametrize("rte", [0, 1])
def test_the_land_is_stock(rte):
    need(EXCHANGE)
    run(config(f"cr-land-day-{rte}", chain(rte), rain_in(24)))
    run(config(f"cr-land-hour-{rte}", chain(rte), rain_in(24), channel_routing="hourly"))
    d = differences(RUNS / f"cr-land-day-{rte}", RUNS / f"cr-land-hour-{rte}")
    changed = {x.split(": ")[1].split("/")[-1] for x in d}
    assert "channel_sd_day.txt" in changed
    land = [x for x in changed if x.startswith(("hru_", "ru", "aquifer", "basin_wb", "basin_ls", "basin_nb",
                                                "basin_pw", "basin_aqu", "lsunit", "mgt", "crop", "soil"))]
    assert land == []


# -- 3. the routing is Muskingum's, in hours ------------------------------------------------------------

@pytest.mark.parametrize("hours", [None, (1,), (5, 6), (24,)])
def test_the_chain_routes_as_an_independent_copy_does(hours):
    """The runoff hydrograph is made shorter than an hour (tb_adj), so runoff comes in the rain's hours."""
    need(EXCHANGE)

    def edit(p):
        chain()(p)
        lines = (p / "parameters.bsn").read_text().splitlines()
        head, vals = lines[1].split(), lines[2].split()
        vals[head.index("adj_uhyd")] = "-90.00000"
        lines[2] = "  ".join(vals)
        (p / "parameters.bsn").write_text("\n".join(lines) + "\n")
    name = "cr-copy-" + ("even" if hours is None else "-".join(map(str, hours)))
    shares = np.full((DAYS, 24), 1. / 24)
    if hours is not None:
        rain = rain_in(*hours)
        rain[::3] = 0.                                            # no hourly rain: runoff comes in evenly
        shares = np.where(rain[:, 0].any(1)[:, None], rain[:, 0] / len(hours), shares)
    run(config(name, edit, None if hours is None else rain, channel_routing="hourly"))
    c, ref = channels(RUNS / name), Chain(RUNS / name)
    hru = daily_table(RUNS / name / "hru_wb_day.txt")
    hru = hru[next(iter(hru))]
    runoff = np.asarray(hru["surq_gen"], float) * 100.            # the day's release after surq_lag, mm on 10 ha: m3
    out, left = np.zeros(24 * DAYS), np.zeros(DAYS)
    for cha, part in zip(CHAIN, PART):
        rest = np.asarray(c[cha]["flo_in"], float) * 86400. - left - part * runoff      # lateral flow, the aquifer
        assert rest.min() > -0.002 * runoff.max()
        out = ref.route(cha, out + (part * runoff[:, None] * shares + rest[:, None] / 24.).ravel())
        left = np.asarray(c[cha]["flo_out"], float) * 86400.
        want = out.reshape(-1, 24).sum(1)
        assert (want > 0.02 * want.max()).sum() > 20
        assert np.abs(left[1:] - want[1:]).max() < 0.004 * want.max(), cha
        assert left.sum() == pytest.approx(want.sum(), rel=2e-3)


# -- 4. every day closes ----------------------------------------------------------------------------------

@pytest.mark.parametrize("rte", [0, 1])
def test_every_day_closes_with_everything_set(rte):
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(config(f"cr-close-{rte}", chain(rte, k="0.05"), rain_in(3, 4, 20), channel_routing="hourly"))
    n = len(CHAIN)

    def get(name):
        return m.get_value(name, np.empty(n)).copy()
    before = get(VOL) + get(FPV)
    moved = np.zeros(4)
    rng = np.random.default_rng(5)
    for day in range(DAYS):
        m.set_value(GW, rng.choice([2e-4, -3e-4, 0.], n))
        if day % 3 == 0:
            m.set_value(FRAC, np.array([0., 0.2, 0.]))
        if day % 4 == 0:
            m.set_value(WDR, np.array([1e-4, 0., 2e-4]))
        m.update()
        qin, qout, gw, taken, wdr, tl = (get(v) for v in (QIN, QOUT, GW, TAKEN, WDR, TL))
        after = get(VOL) + get(FPV)
        left = (qin - qout - np.clip(-gw, 0., None) - taken - wdr - tl) * 86400. - (after - before)
        gross = (qin + qout) * 86400. + before + after
        assert (np.abs(left) <= 2e-5 * gross + 1e-3).all(), (day, left, gross)
        gain = np.clip(gw, 0., None)
        assert (qin[1:] >= (qout[:-1] + gain[1:]) * (1. - 1e-5) - 1e-9).all(), day
        moved += [gain.sum(), np.clip(-gw, 0., None).sum(), taken.sum(), wdr.sum()]
        before = after
    m.finalize()
    assert (moved > 0.).all()


# -- 5. the rain's hours ------------------------------------------------------------------------------------

def test_late_rain_leaves_later_and_all_of_it_leaves():
    need(EXCHANGE)
    out = {}
    for h in (1, 24):
        run(config(f"cr-at-{h}", chain(), rain_in(h), channel_routing="hourly"))
        out[h] = {k: np.asarray(v, float) for k, v in channels(RUNS / f"cr-at-{h}")["cha04"].items()
                  if k in ("flo_in", "flo_out", "flo_stor")}
    t = np.arange(DAYS)
    middle = {h: (t * o["flo_out"]).sum() / o["flo_out"].sum() for h, o in out.items()}
    assert 0.3 < middle[24] - middle[1] < 1.
    total = {h: o["flo_out"].sum() * 86400. + o["flo_stor"][-1] for h, o in out.items()}
    assert total[24] == pytest.approx(total[1], rel=1e-3)


# -- 6. states and branches ----------------------------------------------------------------------------------

def test_a_saved_state_and_a_branch_are_the_unbroken_run():
    need(EXCHANGE)
    rng = np.random.default_rng(1)
    rain = rng.gamma(.3, 1., (DAYS, 1, 24))
    run(config("cr-straight", chain(), rain, channel_routing="hourly"))
    m = SwatPlusBmi()
    m.initialize(config("cr-saved", chain(), rain, channel_routing="hourly"))
    m.update_until(m.get_start_time() + 560)
    snap = m.save_state(fresh("cr-snap"))
    assert run_settings.read(snap)[0]["channel_routing"] == "hourly"
    b = m.branch(fresh("cr-branch"))
    for x in (m, b):
        x.update_until(x.get_end_time())
        x.finalize()
    n = SwatPlusBmi()
    n.initialize(config("cr-loaded", chain(), rain, channel_routing="hourly"))
    n.load_state(snap)
    n.update_until(n.get_end_time())
    n.finalize()
    for d in ("cr-saved", "cr-branch", "cr-loaded"):
        assert differences(RUNS / "cr-straight", RUNS / d) == [], d
    o = SwatPlusBmi()
    o.initialize(config("cr-refused", chain(), rain))
    with pytest.raises(SettingsMismatch, match="channel_routing"):
        o.load_state(snap)
    o.finalize()


def test_a_state_saved_before_the_setting_loads_as_daily():
    need(EXCHANGE)
    run(config("cr-old-straight", chain()))
    m = SwatPlusBmi()
    m.initialize(config("cr-old-saved", chain()))
    m.update_until(m.get_start_time() + 300)
    snap = m.save_state(fresh("cr-old-snap"))
    m.finalize()
    as_0_30(snap)
    n = SwatPlusBmi()
    n.initialize(config("cr-old-loaded", chain()))
    n.load_state(snap)
    n.update_until(n.get_end_time())
    n.finalize()
    assert differences(RUNS / "cr-old-straight", RUNS / "cr-old-loaded") == []


# -- 7. what is refused ----------------------------------------------------------------------------------------

def refused(cfg: str, why: str) -> None:
    with pytest.raises(Exception, match=why):
        SwatPlusBmi().initialize(cfg)


def test_what_cant_work_is_refused_at_the_start():
    need(EXCHANGE)
    refused(config("cr-no-step", chain(step=24), channel_routing="hourly"), "runs 24 steps a day")
    refused(config("cr-no-day", chain(), rain_in(1)[:-1], channel_routing="hourly"), "doesn't cover the run")
    p = osu("cr-no-gage", chain(), rain_in(1))
    data = (p / "rain_hours.bin").read_bytes()
    toml = p.parent / "cr-no-gage.toml"
    toml.write_text(f"project = '{p}'\nchannel_routing = \"hourly\"\n")
    (p / "rain_hours.bin").write_bytes(data.replace(GAGE.encode(), b"another.pcp "))
    refused(str(toml), f"has no gage {GAGE}")
    (p / "rain_hours.bin").write_bytes(data[:-8])
    refused(str(toml), "ends early")
    (p / "rain_hours.bin").write_bytes(b"not rain" * 9)
    refused(str(toml), "isn't hourly rain")
    (p / "rain_hours.bin").unlink()
    refused(str(toml), "can't read the hourly rain")
    refused(config("cr-no-word", chain(), channel_routing="sometimes"), '"daily" or "hourly"')


def test_the_writer_checks_what_it_is_given(tmp_path):
    p = osu("cr-write", chain())
    day = dt.date(2010, 1, 1)
    for rain, names, why in ((np.zeros((3, 1, 23)), [GAGE], "24 hours"), (np.zeros((3, 1, 24)), ["x.pcp"], "no hourly rain"),
                             (np.full((3, 1, 24), np.nan), [GAGE], "none missing"), (-np.ones((3, 1, 24)), [GAGE], "zero or more"),
                             (np.zeros((3, 2, 24)), [GAGE, GAGE], "named twice")):
        with pytest.raises(ValueError, match=why):
            rain_hours.write(p, day, names, rain)
        assert not list(p.glob("rain_hours*"))
    assert rain_hours.gages(p) == [GAGE]
    out = rain_hours.write(p, day, [GAGE], np.zeros((3, 1, 24)), tmp_path / "shared" / "hours.bin")
    assert out.stat().st_size == 32 + 50 + 3 * 24 * 4
    assert (p / rain_hours.INDEX).read_text().splitlines()[1] == str(out)


def test_no_array_is_overrun():
    need(CHECK)
    cfg = config("cr-check", chain(), rain_in(2, 23), channel_routing="hourly", executable=str(CHECK))
    run(cfg)
    run(config("cr-check-same", chain(), rain_in(2, 23), channel_routing="hourly"))
    a, b = (channels(RUNS / d)["cha04"]["flo_out"] for d in ("cr-check", "cr-check-same"))
    assert np.asarray(a, float) == pytest.approx(np.asarray(b, float), rel=1e-3)
