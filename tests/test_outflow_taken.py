"""A share of a channel's outflow taken out of the network (0.21.0).

Set `channel_water__outflow_taken_fraction` for the next day: after routing and
water allocation, that share of the day's outflow leaves the channel with the same
share of its sediment, nutrients and salt, counted as seepage so SWAT+'s printed
channel balance closes. A set groundwater loss on the same day comes from what is
left. What was taken is read after the day: `channel_water__outflow_taken_volume_rate`
and `channel_water_<sp>__outflow_taken_mass_rate`. It's for a caller that puts the
water where SWAT+ doesn't route, such as a groundwater model's recharge under a
closed depression. Test project: Osu_1hru with everything printed daily (one channel,
no channel storage carried between days, so later days are unchanged).
"""

import numpy as np
import pytest

from conftest import EXCHANGE, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import ExchangeError, SwatPlusBmi
from test_chemistry import NUTRIENTS, osu
from test_groundwater import short_channel
from test_reading import daily_table

QOUT = "channel_water__volume_outflow_rate"
GW = "channel_water__groundwater_volume_exchange_rate"
SHARE = "channel_water__outflow_taken_fraction"
TAKEN = "channel_water__outflow_taken_volume_rate"
EPS = np.finfo(np.float32).eps


def mass_taken(sp):
    return f"channel_water_{sp}__outflow_taken_mass_rate"


def step(run, share=None, loss=None, read=(QOUT, TAKEN, SHARE, GW)):
    """Step a run, setting the share taken (and a groundwater loss, m3/s) every day if
    given; read ``read`` after each day."""
    m = SwatPlusBmi()
    m.initialize(str(run))
    got = {v: [] for v in read}
    while m.get_current_time() < m.get_end_time():
        if share is not None:
            m.set_value(SHARE, np.array([share]))
        if loss is not None:
            m.set_value(GW, np.array([-loss]))
        m.update()
        for v in read:
            got[v].append(m.get_value(v, np.empty(1))[0])
    m.finalize()
    return {v: np.array(x) for v, x in got.items()}


def balance(run):
    """The channel's printed balance, m3/day: residual and scale."""
    cha = daily_table(run / "channel_sd_day.txt")["cha01"]
    q_in, q_out = cha["flo_in"] * 86400, cha["flo_out"] * 86400
    resid = (q_in + cha["precip"] - cha["evap"] - cha["seep"] - q_out
             - np.diff(np.r_[0.0, cha["flo_stor"]]))
    scale = q_in + cha["precip"] + cha["evap"] + cha["seep"] + q_out + cha["flo_stor"]
    return cha, resid, scale


def test_the_variables_are_in_the_catalog():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "take-catalog", daily=True)))
    assert SHARE in m.get_input_var_names() and SHARE in m.get_output_var_names()
    assert TAKEN not in m.get_input_var_names() and TAKEN in m.get_output_var_names()
    assert m.get_var_units(SHARE) == "1" and m.get_var_units(TAKEN) == "m3 s-1"
    assert m.get_var_grid(SHARE) == m.get_var_grid(TAKEN) == m.get_var_grid(QOUT)
    for sp in NUTRIENTS:
        assert m.get_var_units(mass_taken(sp)) == "kg s-1"
        assert mass_taken(sp) not in m.get_input_var_names()
    m.finalize()


@pytest.mark.parametrize("share", [0.0, 0.5, 1.0])
def test_the_share_is_taken_and_balances(share):
    """Taken is the share of the outflow SWAT+ routes with nothing set; the outflow is
    short by exactly that; SWAT+'s printed balance closes with it counted as seepage."""
    need(EXCHANGE)
    b = step(project("Osu_1hru", "take-base", daily=True))
    run = project("Osu_1hru", f"take-{share}", daily=True)
    r = step(run, share)
    q = b[QOUT]
    assert (q > 0).sum() > 1000
    taken = r[TAKEN]
    assert (np.abs(taken - share * q) <= 2 * EPS * q + 1e-12).all()
    assert (np.abs((q - r[QOUT]) - taken) <= 2 * EPS * q + 1e-12).all()
    if share == 1.0:
        assert (r[QOUT] == 0).all()
    np.testing.assert_allclose(r[SHARE][q > 0], share, rtol=1e-5, atol=1e-7)
    assert (r[GW] == 0).all()                           # not a groundwater exchange
    cha, resid, scale = balance(run)
    assert (np.abs(resid) <= 1e-3 * scale + 1e-3).all()
    np.testing.assert_allclose(cha["seep"], taken * 86400, rtol=1e-3, atol=1e-3)


def test_a_zero_share_every_day_is_stock():
    need(STOCK, EXCHANGE)
    stock = project("Osu_1hru", "take-zero-stock", daily=True)
    run_stock(stock)
    run = project("Osu_1hru", "take-zero-set", daily=True)
    step(run, 0.0)
    assert differences(stock, run) == []


def test_a_loss_comes_from_what_the_share_leaves():
    """Share first, then the groundwater loss from what is left, no more than is there."""
    need(EXCHANGE)
    b = step(project("Osu_1hru", "take-loss-base", daily=True))
    share, loss = 0.4, 0.0006                           # m3/s, more than what's left on many days
    run = project("Osu_1hru", "take-loss", daily=True)
    r = step(run, share, loss)
    q = b[QOUT]
    tol = 4 * EPS * q + 1e-12
    assert (np.abs(r[TAKEN] - share * q) <= tol).all()
    lost = -r[GW]
    assert (np.abs(lost - np.minimum(loss, (1 - share) * q)) <= tol).all()
    assert 100 < (lost < loss * (1 - 1e-6)).sum() < len(lost) - 100
    assert (np.abs(q - r[QOUT] - r[TAKEN] - lost) <= tol).all()
    cha, resid, scale = balance(run)
    assert (np.abs(resid) <= 1e-3 * scale + 1e-3).all()
    np.testing.assert_allclose(cha["seep"], (r[TAKEN] + lost) * 86400, rtol=1e-3, atol=1e-3)


def test_nutrients_go_with_the_share_and_not_with_the_exchange():
    """The share's nitrate and phosphorus are the same share of the outflow's, read as
    taken mass; none is booked as groundwater exchange."""
    need(EXCHANGE)
    share = 0.5
    read = [QOUT, TAKEN, GW] + [mass_taken(sp) for sp in NUTRIENTS] + [
        f"channel_water_{sp}__groundwater_mass_exchange_rate" for sp in NUTRIENTS]
    run = osu("take-chem")
    got = step(run, share, read=read)
    cha = daily_table(run / "channel_sd_day.txt")["cha01"]
    for sp in NUTRIENTS:
        taken = got[mass_taken(sp)] * 86400
        assert (taken >= 0).all() and taken.max() > 0
        ok = taken + cha[f"{sp}_out"] > 1e-6
        np.testing.assert_allclose(taken[ok] / (taken[ok] + cha[f"{sp}_out"][ok]), share, rtol=5e-3, atol=1e-4)
        assert (got[f"channel_water_{sp}__groundwater_mass_exchange_rate"] == 0).all()


def test_the_share_lasts_one_day_and_survives_save_and_load():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "take-save-a", daily=True)))
    m.update_until(776)
    m.set_value(SHARE, np.array([0.5]))
    m.update()
    want = m.get_value(TAKEN, np.empty(1)).copy()
    assert want[0] > 0
    snap = m.save_state(fresh("take-save-snap"))
    m.set_value(SHARE, np.array([0.25]))                # set for the next day, then saved
    snap2 = m.save_state(fresh("take-save-snap2"))
    m.update()
    nxt = m.get_value(TAKEN, np.empty(1)).copy()
    m.update()
    assert m.get_value(TAKEN, np.empty(1))[0] == 0      # one day only
    m.finalize()
    n = SwatPlusBmi()
    n.initialize(str(project("Osu_1hru", "take-save-b", daily=True)))
    n.load_state(snap)
    assert np.array_equal(n.get_value(TAKEN, np.empty(1)), want)
    n.finalize()
    n = SwatPlusBmi()
    n.initialize(str(project("Osu_1hru", "take-save-c", daily=True)))
    n.load_state(snap2)
    n.update()
    assert np.array_equal(n.get_value(TAKEN, np.empty(1)), nxt)
    n.finalize()


def test_refusals():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "take-refuse", daily=True)))
    m.update_until(10)
    for v in (-0.1, 1.5):
        with pytest.raises(ExchangeError, match="a fraction, 0 to 1"):
            m.set_value(SHARE, np.array([v]))
    with pytest.raises(ValueError, match="finite"):
        m.set_value(SHARE, np.array([np.nan]))
    with pytest.raises(ValueError, match="output only"):
        m.set_value(TAKEN, np.array([0.001]))           # a read, not a set
    m.update()
    assert m.get_value(TAKEN, np.empty(1))[0] == 0      # nothing refused was kept
    m.finalize()
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "take-short", daily=True, edit=short_channel)))
    m.update_until(10)
    with pytest.raises(ExchangeError, match="has no length"):
        m.set_value(SHARE, np.array([0.5]))
    m.finalize()


def test_salt_goes_with_the_share_and_the_loss_apart():
    """With salts on: the share takes the same share of the outflow's salt, read as taken
    mass; a loss set the same day takes its own share as exchange; both are printed as
    seepage, and the channel's salt balance closes every day."""
    from salts import SALTS
    from test_chemistry import exch, osu_salts, salt_balance, salt_table
    need(EXCHANGE)
    share, loss = 0.3, 0.0004                               # m3/s, all that's left on some days
    run = osu_salts("take-salt")
    got = step(run, share, loss, read=[QOUT, TAKEN, GW] + [mass_taken(s) for s in SALTS]
               + [exch(s) for s in SALTS])
    t = salt_table(run / "channel_salt_day.txt")
    q = got[QOUT] + got[TAKEN] - got[GW]                    # the outflow before both, m3/s
    some = q > 0
    for s in SALTS:
        took = got[mass_taken(s)] * 86400
        lost = -got[exch(s)] * 86400
        assert (took >= 0).all() and (lost >= 0).all() and took.sum() > 0
        before = took + lost + t[f"{s}_out"]
        ok = some & (before > 1e-6)
        assert ok.sum() > 100
        np.testing.assert_allclose(took[ok] / before[ok], share, rtol=5e-3, atol=1e-4)
        np.testing.assert_allclose(lost[ok] / before[ok], (-got[GW] / q)[ok], rtol=5e-3, atol=1e-4)
        np.testing.assert_allclose(t[f"{s}_seep"], took + lost, rtol=1e-5, atol=1e-6)
        res = salt_balance(t, s)
        assert (np.abs(res) <= 1e-6 * (t[f"{s}_in"] + t[f"{s}_out"] + t[f"{s}_seep"]
                                       + t[f"{s}_mass"])[1:] + 1e-4).all()
