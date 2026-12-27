"""A channel's sediment budget, read-only (0.22.0).

For each channel, the day just done: the sediment in and out, deposited on the floodplain and
on the bed, eroded from the bank and the bed, taken with SWAT+'s seepage and by the wrapper's
outflow share, groundwater loss and withdrawal, and the sediment stored in the channel and its floodplain
at the end of the day. SWAT+ keeps all but the seepage's in ch_sed_bud (sd_chanbud_day.txt) and
its storage; the seepage's is recorded by a hook in ch_rtmusk (patches/62.0.1/exchange/0005). The budget
closes each day: the change in storage is what came in, plus the bank's erosion, less both
depositions, what went out, the seepage's and what the wrapper took. The bed's erosion is
reported but never joins the water in SWAT+ 62.0.1 (docs/design.md, Found in SWAT+ 62.0.1).
Test projects: Osu_1hru with its daily point source carrying sediment (test_point_source_loads),
as it is (its short channel lets out all it holds each day) and routed by Muskingum with k
lowered, so that sediment stays in the channel from day to day and part of it seeps.
"""

import os

import numpy as np

from conftest import CHECK, EXCHANGE, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import SwatPlusBmi
from test_point_source_loads import with_every_field
from test_reading import daily_table

PS = "point-source_water__volume_flow_rate"
GW = "channel_water__groundwater_exchange_volume_flow_rate"
SHARE = "channel_water__outflow_taken_fraction"
SED = "channel_water_sediment__"
DRAW = "channel_water__withdrawal_volume_flow_rate"
LEAVE = "channel_water__pass-by_volume_flow_rate"
QOUT = "channel_exit_water_x-section__volume_flow_rate"
IN = "channel_entrance_water_x-section_sediment__mass_flow_rate"
OUT = "channel_exit_water_x-section_sediment__mass_flow_rate"
FP, BEDDEP, BANK, BEDERO, SEEP, TAKEN, DRAWN, EXCH, MASS = (
    SED + n for n in ("floodplain_deposition_mass_flow_rate", "bed_deposition_mass_flow_rate",
                      "bank_erosion_mass_flow_rate", "bed_erosion_mass_flow_rate",
                      "seepage_mass_flow_rate", "outflow_taken_mass_flow_rate", "withdrawal_mass_flow_rate",
                      "groundwater_exchange_mass_flow_rate", "mass"))
BUDGET = (IN, OUT, FP, BEDDEP, BANK, BEDERO, SEEP, TAKEN, DRAWN, EXCH, MASS)


def stored(run):
    """The point source's project routed by Muskingum (rte_cha 1, which on a daily step lets
    out 37.5% of the day's inflow and keeps the rest), with the channel's conductivity k from 5
    to 0.002 mm/hr, so that sediment stays in the channel from day to day and part of it seeps."""
    from test_routing_fix import codes
    with_every_field(run)
    codes(1)(run)
    cha = run / "hyd-sed-lte.cha"
    lines = cha.read_text().splitlines()
    head = lines[1].split()
    f = lines[2].split()
    f[head.index("k")] = "0.002"
    lines[2] = "  ".join(f)
    cha.write_text("\n".join(lines) + "\n")


def osu(dest, edit=with_every_field):
    return project("Osu_1hru", dest, daily=True, edit=edit)


def step(run, rule=None, read=BUDGET):
    m = SwatPlusBmi()
    m.initialize(str(run))
    got = {v: [] for v in read}
    while m.get_current_time() < m.get_end_time():
        if rule:
            rule(m, int(m.get_current_time()))
        m.update()
        for v in read:
            got[v].append(m.get_value(v, np.empty(1))[0])
    m.finalize()
    return {v: np.array(x) for v, x in got.items()}


def residual(b):
    """Each day's change in storage less what the budget says it should be, kg; and the day's
    gross sediment through the channel, kg, to scale it by. Day 1 is left out (the storage
    before it isn't read)."""
    day = 86400
    flux = (b[IN] + b[BANK] - b[FP] - b[BEDDEP] - b[OUT] - b[SEEP] - b[TAKEN] - b[DRAWN] + b[EXCH]) * day
    res = np.diff(b[MASS]) - flux[1:]
    gross = (b[IN] + b[BANK] + b[OUT] + b[SEEP] + b[TAKEN] + b[DRAWN] - b[EXCH]) * day
    return res, gross[1:] + b[MASS][1:] + b[MASS][:-1]


def test_the_budget_is_in_the_catalog():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("sedbud-catalog")))
    for v in BUDGET:
        assert v in m.get_output_var_names() and v not in m.get_input_var_names()
        assert m.get_var_grid(v) == m.get_var_grid(GW)
        assert m.get_var_units(v) == ("kg" if v == MASS else "kg s-1")
    m.finalize()


def test_the_budget_closes_every_day():
    """With the point source's sediment and the channel's bank erosion, on Osu_1hru as it is
    and routed by Muskingum with slow seepage (storage carried from day to day, part of it
    seeping): the change in storage is the budget's, every day, to SWAT+'s 4-byte precision."""
    need(EXCHANGE)
    for name, edit in (("as-is", with_every_field), ("stored", stored)):
        b = step(osu(f"sedbud-close-{name}", edit))
        res, gross = residual(b)
        assert (gross > 0).all()
        assert (np.abs(res) <= 1e-5 * gross + 1e-9).all(), (name, np.abs(res / gross).max())
        assert b[BANK].max() > 0 and b[BEDDEP].max() > 0
        if name == "stored":
            assert (b[MASS] > 0).sum() > 1000                # sediment kept from day to day
            assert ((b[SEEP] > 0) & (b[MASS] > 0)).sum() > 1000   # and part of it seeping
            assert b[SEEP].sum() * 86.4 > 10                 # tonnes SWAT+ doesn't record


def test_the_budget_closes_with_the_wrappers_share_and_loss():
    """A share of the outflow taken and a groundwater loss set on alternate days: what they
    took of the outflow's sediment closes the budget, and is that share of it."""
    need(EXCHANGE)

    def rule(m, d):
        if d % 2:
            m.set_value(SHARE, np.array([0.3]))
        else:
            m.set_value(GW, np.array([-0.0003]))

    b = step(osu("sedbud-take", stored), rule, read=BUDGET + (SHARE,))
    res, gross = residual(b)
    assert (np.abs(res) <= 1e-5 * gross + 1e-9).all(), np.abs(res / gross).max()
    odd = np.arange(len(b[OUT])) % 2 == 1
    assert (b[TAKEN][odd] > 0).any() and (b[EXCH][~odd] < 0).any()
    assert (b[TAKEN][~odd] == 0).all() and (b[EXCH][odd] == 0).all()
    ok = odd & (b[OUT] > 0)
    np.testing.assert_allclose(b[TAKEN][ok] / (b[TAKEN][ok] + b[OUT][ok]), 0.3, rtol=1e-5)


def test_the_budget_closes_with_a_withdrawal():
    """A withdrawal keeping a pass-by flow, beside a share and a loss: its sediment is the same
    part of the outflow's as its water, and the budget closes."""
    need(EXCHANGE)

    def rule(m, d):
        for var, v in ((DRAW, 0.0005), (LEAVE, 0.0003), (SHARE, 0.2), (GW, -0.0001)):
            m.set_value(var, np.array([v]))

    b = step(osu("sedbud-draw", stored), rule, read=BUDGET + (DRAW, QOUT))
    res, gross = residual(b)
    assert (np.abs(res) <= 1e-5 * gross + 1e-9).all(), np.abs(res / gross).max()
    on = (b[DRAW] > 0) & (b[OUT] > 0)
    assert on.sum() > 100 and (b[DRAWN][b[DRAW] == 0] == 0).all()
    np.testing.assert_allclose(b[DRAWN][on] / (b[DRAWN][on] + b[OUT][on]), b[DRAW][on] / (b[DRAW][on] + b[QOUT][on]),
                               rtol=1e-4)


def test_the_budget_is_swats_printed_one():
    """Against sd_chanbud_day.txt (in_sed, out_sed, fp_dep, ch_dep, bank_ero, bed_ero, tons)
    and channel_sdmorph_day.txt's sed_stor (the channel's storage, tons; the floodplain's is
    none on this channel), printed to four digits."""
    need(EXCHANGE)
    run = osu("sedbud-printed", stored)
    b = step(run)
    bud = daily_table(run / "sd_chanbud_day.txt")["cha01"]
    morph = daily_table(run / "channel_sdmorph_day.txt")["cha01"]
    for var, col in ((IN, "in_sed"), (OUT, "out_sed"), (FP, "fp_dep"), (BEDDEP, "ch_dep"),
                     (BANK, "bank_ero"), (BEDERO, "bed_ero")):
        np.testing.assert_allclose(b[var] * 86.4, bud[col], rtol=6e-4, atol=1e-12, err_msg=col)
    np.testing.assert_allclose(b[MASS] / 1000, morph["sed_stor"], rtol=6e-4, atol=1e-12)
    np.testing.assert_allclose(b[OUT] * 86.4, morph["sed_out"], rtol=6e-4, atol=1e-12)
    assert b[MASS].max() > 0 and b[BANK].max() > 0


def test_reading_the_budget_is_stock():
    need(STOCK, EXCHANGE)
    for name, edit in (("as-is", with_every_field), ("stored", stored)):
        stock = osu(f"sedbud-stock-{name}", edit)
        run_stock(stock)
        stepped = osu(f"sedbud-stepped-{name}", edit)
        step(stepped)
        assert differences(stock, stepped) == []


def test_the_budget_survives_save_and_load():
    """Read right after loading, the saved day's budget, the wrapper's share among it."""
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu("sedbud-save-a", stored)))
    m.update_until(400)
    m.set_value(SHARE, np.array([0.3]))
    m.update()
    want = {v: m.get_value(v, np.empty(1))[0] for v in BUDGET}
    snap = m.save_state(fresh("sedbud-save-snap"))
    m.finalize()
    assert want[TAKEN] > 0 and want[MASS] > 0
    k = SwatPlusBmi()
    k.initialize(str(osu("sedbud-save-b", stored)))
    k.load_state(snap)
    for v in BUDGET:
        assert k.get_value(v, np.empty(1))[0] == want[v], v
    k.finalize()


def test_the_seepage_hook_stays_in_bounds(monkeypatch):
    need(CHECK)
    monkeypatch.setenv("SWATPLUS_EXCHANGE", str(CHECK))
    run = osu("sedbud-bounds", stored)
    step(run)
    assert (run / "success.fin").exists()
