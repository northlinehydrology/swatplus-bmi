"""A channel's whole day, read: what a caller needs to close each channel's water balance (Basin Ledger's
channel books; its docs/requests.md, swatplus-bmi request 10).

Three reads, for the day just done:
- `channel_water__transmission_loss_volume_flow_rate`: ch_rtmusk's own transmission loss (ch_fp_wb%tl),
  apart from what the exchange's loss and share take (exch_channel adds those to ch_wat_d%seep);
- `channel_floodplain_water__volume`: the water on the floodplain at the day's end (fp_stor);
  `channel_water__volume` is the channel's own (ch_stor);
- `channel_water__diversion_volume_flow_rate`: what SWAT+'s water allocation took from the channel's
  routed outflow (patches/62.0.1/exchange/0007, around sd_channel_control3's wallo_control).

With the reads already there (inflow, outflow, the exchange, the share taken, irrigation) and the daily
record's rain and evaporation on the channel (`channel_sd:precip`, `channel_sd:evap`), every day closes:

    inflow + rain = outflow + evaporation + transmission loss + groundwater loss + share taken
                    + diversion + irrigation + the gain in channel and floodplain storage

Test project: test_channel_surface's Osu_1hru (cha01 seeping, a dry spell, then a 180 mm storm), cha01 made
a fiftieth as deep so storms put water on its floodplain, with test_allocation's place of use taking from cha01.
"""
from __future__ import annotations

import numpy as np
import pytest

from conftest import EXCHANGE, RUNS, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import SwatPlusBmi
from test_allocation import RATE, add_allocation
from test_channel_surface import YEARS, edit, floodplain

QIN = "channel_entrance_water_x-section__volume_flow_rate"
QOUT = "channel_exit_water_x-section__volume_flow_rate"
VOL = "channel_water__volume"
GW = "channel_water__groundwater_exchange_volume_flow_rate"
TAKEN = "channel_water__outflow_taken_volume_flow_rate"
IRR = "channel_water__irrigation_withdrawal_volume_flow_rate"
TL = "channel_water__transmission_loss_volume_flow_rate"
FPV = "channel_floodplain_water__volume"
DIV = "channel_water__diversion_volume_flow_rate"
RAIN, EVAP, SEEP = "channel_sd:precip", "channel_sd:evap", "channel_sd:seep"
WDR = "place-of-use_water__withdrawal_volume_flow_rate"
NEW = (TL, FPV, DIV)
READ = (QIN, QOUT, VOL, GW, TAKEN, IRR, TL, FPV, DIV, RAIN, EVAP, SEEP, WDR)


def shallow(run, depth: str = "0.02000") -> None:
    """cha01 a fiftieth as deep (0.02 m rather than 0.99), so storms overtop it with either routing:
    water on the floodplain on 55 days."""
    lines = (run / "hyd-sed-lte.cha").read_text().splitlines()
    col = lines[1].split().index("dp")
    for i in range(2, len(lines)):
        fields = lines[i].split()
        if fields and fields[0] == "hydcha01":
            fields[col] = depth
            lines[i] = "  ".join(fields)
    (run / "hyd-sed-lte.cha").write_text("\n".join(lines) + "\n")


def osu(dest: str, allocation: bool = True):
    def f(run):
        edit()(run)
        shallow(run)
        if allocation:
            add_allocation(run)
    return project("Osu_1hru", dest, daily=True, years=YEARS, edit=f)


def config(dest: str, allocation: bool = True, **opts: str) -> str:
    p = osu(dest, allocation)
    if not opts:
        return str(p)
    toml = p.parent / f"{dest}.toml"
    toml.write_text(f"project = '{p}'\n" + "".join(f'{k} = "{v}"\n' for k, v in opts.items()))
    return str(toml)


def step(cfg: str) -> dict:
    """The run, a day at a time: every read after each day, and the storage it started from."""
    m = SwatPlusBmi()
    m.initialize(cfg)
    start = m.get_value(VOL, np.empty(1))[0] + m.get_value(FPV, np.empty(1))[0]
    got = {v: [] for v in READ}
    while m.get_current_time() < m.get_end_time():
        m.update()
        for v in READ:
            got[v].append(m.get_value(v, np.empty(1))[0])
    m.finalize()
    out = {v: np.array(x, dtype=float) for v, x in got.items()}
    out["start"] = start
    return out


def day_closure(r: dict) -> tuple[np.ndarray, np.ndarray]:
    """Each day's out + gain in storage - in, m3, and the day's gross."""
    d = 86400.
    stor = r[VOL] + r[FPV]
    gain = np.diff(np.concatenate([[r["start"]], stor]))
    ins = r[QIN] * d + r[RAIN]
    outs = (r[QOUT] + r[TL] + r[TAKEN] + r[DIV] + r[IRR] + np.clip(-r[GW], 0., None)) * d + r[EVAP]
    gross = np.abs(ins) + np.abs(outs) + np.abs(stor) + np.abs(stor - gain)
    return outs + gain - ins, gross


def test_the_reads_are_in_the_catalog():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(config("cb-catalog"))
    for v in NEW:
        assert v in m.get_output_var_names() and v not in m.get_input_var_names()
        assert m.get_var_grid(v) == m.get_var_grid(QOUT)
    assert m.get_var_units(TL) == m.get_var_units(DIV) == "m3 s-1" and m.get_var_units(FPV) == "m3"
    m.finalize()


@pytest.mark.parametrize("fix", ["none", "muskingum_daily"])
def test_every_day_closes_with_them(fix):
    """Every term in play: rain on the channel, evaporation, its seepage, the floodplain in the storm, the
    place of use's diversion. Each day closes to SWAT+'s 4-byte reals."""
    need(EXCHANGE)
    r = step(config(f"cb-close-{fix}", routing_fix=fix))
    made, gross = day_closure(r)
    assert (np.abs(made) <= 1e-5 * gross + 1e-3).all(), (np.abs(made).max(), int(np.abs(made).argmax()))
    # each new term is exercised
    assert r[TL].max() > 0 and r[FPV].max() > 0 and r[DIV].max() > 0 and r[RAIN].max() > 0
    # the floodplain's storage changes by more than the tolerance: without it the storm's days wouldn't close
    assert np.abs(np.diff(r[FPV])).max() > 1e-5 * gross.max() + 1e-3
    # the diversion is what the place of use withdrew, from the channel it draws on: what left the
    # routed outflow, which SWAT+ holds in 4-byte reals (43 m3 off a storm day's 13,000 m3 rounds by
    # up to 1e-3 m3)
    np.testing.assert_allclose(r[DIV] * 86400., r[WDR] * 86400., rtol=1e-5, atol=1e-3)
    assert np.isclose(r[DIV].max(), RATE, rtol=1e-5)
    # with no exchange or share set, SWAT+'s printed seepage is its transmission loss
    np.testing.assert_allclose(r[TL] * 86400., r[SEEP], rtol=1e-6, atol=1e-6)


def test_the_transmission_loss_is_ch_rtmusks():
    """Against SWAT+'s own channel and floodplain record (object.prt's cha_fp row: ch_fp_wb), and the
    floodplain against its fp_stor."""
    need(EXCHANGE)
    cfg = config("cb-own")
    r = step(cfg)
    w = floodplain(RUNS / "cb-own")
    np.testing.assert_allclose(r[TL] * 86400., w["tl"], rtol=1e-5, atol=1e-3)
    np.testing.assert_allclose(r[FPV], w["fp"], rtol=1e-5, atol=1e-3)


def test_a_loss_and_a_share_are_not_transmission_loss():
    """exch_channel adds a set groundwater loss and an outflow share to ch_wat_d%seep; the transmission
    loss read leaves them out, and the day still closes."""
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(config("cb-taken", allocation=False))
    start = m.get_value(VOL, np.empty(1))[0] + m.get_value(FPV, np.empty(1))[0]
    got = {v: [] for v in READ if v != WDR}
    while m.get_current_time() < m.get_end_time():
        m.set_value("channel_water__outflow_taken_fraction", np.array([0.1]))
        m.set_value(GW, np.array([-0.0002]))
        m.update()
        for v in got:
            got[v].append(m.get_value(v, np.empty(1))[0])
    m.finalize()
    r = {v: np.array(x, dtype=float) for v, x in got.items()}
    r["start"] = start
    assert r[TAKEN].max() > 0 and r[GW].min() < 0
    extra = (r[TAKEN] + np.clip(-r[GW], 0., None)) * 86400.
    np.testing.assert_allclose(r[SEEP], r[TL] * 86400. + extra, rtol=1e-5, atol=1e-3)
    made, gross = day_closure(r)
    assert (np.abs(made) <= 1e-5 * gross + 1e-3).all(), np.abs(made).max()


def test_the_diversion_survives_save_and_load():
    """Read right after a load, the diversion is the saved day's, as the other reads of the day just done."""
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(config("cb-save"))
    m.update_until(300)
    want = {v: m.get_value(v, np.empty(1))[0] for v in NEW}
    snap = m.save_state(fresh("cb-save-snap"))
    m.finalize()
    n = SwatPlusBmi()
    n.initialize(config("cb-load"))
    n.load_state(snap)
    assert want[DIV] > 0
    for v in NEW:
        assert n.get_value(v, np.empty(1))[0] == want[v], v
    n.finalize()


def test_nothing_changes_what_swat_does():
    """The reads only read: the exchange build with the allocation, nothing set, is stock to the byte."""
    need(STOCK, EXCHANGE)
    s = osu("cb-stock")
    run_stock(s)
    cfg = config("cb-exchange")
    m = SwatPlusBmi()
    m.initialize(cfg)
    m.update_until(m.get_end_time())
    m.finalize()
    assert differences(s, RUNS / "cb-exchange") == []
