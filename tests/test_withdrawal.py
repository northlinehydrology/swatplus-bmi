"""A withdrawal that keeps a pass-by flow (0.28.0).

Set `channel_water__withdrawal_volume_flow_rate` for the next day, and with it the flow the withdrawal has
to leave, `channel_water__pass-by_volume_flow_rate`. After routing, water allocation, the outflow share and a
groundwater loss, SWAT+ takes the volume set, no more than keeps that day's own outflow at the pass-by flow,
with the same share of the outflow's sediment, nutrients and salt, counted as seepage so its printed channel
balance closes. Read after the day, the withdrawal is what was taken.

The independent check is a second, untouched copy of the basin: with one intake it knows the day's flow
before anything is taken, so min(demand, flow - pass-by) is the answer. With two on a river it doesn't.
"""

import numpy as np
import pytest

from conftest import CHECK, EXCHANGE, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import ExchangeError, SwatPlusBmi
from test_chemistry import NUTRIENTS, WORD, osu, step
from test_groundwater import short_channel
from test_outflow_taken import balance
from test_reading import daily_table

QOUT = "channel_exit_water_x-section__volume_flow_rate"
GW = "channel_water__groundwater_exchange_volume_flow_rate"
SHARE = "channel_water__outflow_taken_fraction"
TAKEN = "channel_water__outflow_taken_volume_flow_rate"
DRAW = "channel_water__withdrawal_volume_flow_rate"
LEAVE = "channel_water__pass-by_volume_flow_rate"
SED = "channel_water_sediment__{}_mass_flow_rate"
EPS = np.finfo(np.float32).eps


def mass_drawn(sp):
    return f"channel_water_{WORD[sp]}__withdrawal_mass_flow_rate"


def draw(demand, leave=None, share=None, loss=None):
    """A rule setting the same values before every day."""
    def rule(m, day):
        for var, v in ((DRAW, demand), (LEAVE, leave), (SHARE, share), (GW, loss)):
            if v is not None:
                m.set_value(var, np.atleast_1d(np.array(v, float)))
    return rule


def two_channels(run):
    """Osu_1hru with a second channel below the first, of the same shape."""
    def edit(name, change):
        p = run / name
        lines = p.read_text().splitlines()
        change(lines)
        p.write_text("\n".join(lines) + "\n")

    def count(lines):
        head, f = lines[1].split(), lines[2].split()
        for col in ("obj", "lcha"):
            f[head.index(col)] = str(int(f[head.index(col)]) + 1)
        lines[2] = "  ".join(f)

    def connect(lines):
        f = lines[2].split()
        assert f[-1] == "0"                             # the first channel goes nowhere
        second = ["2", "cha02", "2"] + f[3:7] + ["2"] + f[8:]
        lines[2:] = ["  ".join(f[:-1] + ["1", "sdc", "2", "tot", "1.00000"]), "  ".join(second)]

    edit("object.cnt", count)
    edit("chandeg.con", connect)


def two_channels_and_land(run):
    """And half the land's water straight into the second channel. ch_temp.f90 reads out of bounds where a
    channel's first inflow is another channel (docs/upstream-issue-ch-temp.md), which the bounds-checked build
    stops at with nothing set; with the land first it doesn't."""
    two_channels(run)
    p = run / "rout_unit.con"
    lines = p.read_text().splitlines()
    f = lines[2].split()
    k = f.index("sdc")
    assert f[k - 1:k + 4] == ["2", "sdc", "1", "tot", "1.00000"]
    lines[2] = "  ".join(f[:k - 1] + ["3", "sdc", "1", "tot", "0.50000", "sdc", "2", "tot", "0.50000"] + f[k + 4:])
    p.write_text("\n".join(lines) + "\n")


def test_the_variables_are_in_the_catalog():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "draw-catalog", daily=True)))
    for var in (DRAW, LEAVE):
        assert var in m.get_input_var_names() and var in m.get_output_var_names()
        assert m.get_var_units(var) == "m3 s-1" and m.get_var_grid(var) == m.get_var_grid(QOUT)
    for var in [mass_drawn(sp) for sp in NUTRIENTS] + [SED.format("withdrawal")]:
        assert var in m.get_output_var_names() and var not in m.get_input_var_names()
        assert m.get_var_units(var) == "kg s-1"
    m.finalize()


@pytest.mark.parametrize("demand, leave", [(0.002, 0.001), (0.0002, 0.0001), (0.0002, 0.0), (1.0, 0.0), (1.0, 0.001)])
def test_the_same_days_flow_decides(demand, leave):
    """What an untouched copy's flow the same day allows, every day, and the balance closes."""
    need(EXCHANGE)
    q = step(project("Osu_1hru", "draw-base", daily=True), read=[QOUT])[QOUT][:, 0]
    run = project("Osu_1hru", "draw", daily=True)
    r = {v: x[:, 0] for v, x in step(run, draw(demand, leave), read=[QOUT, DRAW, LEAVE, TAKEN, GW]).items()}
    want = np.clip(q - leave, 0, demand)
    tol = 4 * EPS * q + 1e-12
    assert (np.abs(r[DRAW] - want) <= tol).all()
    assert (np.abs(q - r[QOUT] - r[DRAW]) <= tol).all()
    assert (r[QOUT] >= np.minimum(q, leave) - tol).all()        # never below it for the withdrawal
    assert (r[DRAW][q <= leave * (1 - EPS)] == 0).all()
    assert (r[DRAW] > 0).sum() > 1000
    np.testing.assert_allclose(r[LEAVE], leave, rtol=2 * EPS)
    assert (r[TAKEN] == 0).all() and (r[GW] == 0).all()         # neither a share nor an exchange
    cha, resid, scale = balance(run)
    assert (np.abs(resid) <= 1e-3 * scale + 1e-3).all()
    np.testing.assert_allclose(cha["seep"], r[DRAW] * 86400, rtol=1e-3, atol=1e-3)


@pytest.mark.parametrize("rule", [draw(0.0, 0.001), draw(None, 0.001), draw(0.0)])
def test_nothing_withdrawn_is_stock(rule):
    """A pass-by flow alone changes nothing."""
    need(STOCK, EXCHANGE)
    stock = project("Osu_1hru", "draw-zero-stock", daily=True)
    run_stock(stock)
    run = project("Osu_1hru", "draw-zero-set", daily=True)
    step(run, rule)
    assert differences(stock, run) == []


def test_the_share_and_a_loss_come_first():
    """The pass-by flow is what the channel is left with after all three."""
    need(EXCHANGE)
    q = step(project("Osu_1hru", "draw-order-base", daily=True), read=[QOUT])[QOUT][:, 0]
    share, loss, demand, leave = 0.3, 0.0004, 0.002, 0.001
    run = project("Osu_1hru", "draw-order", daily=True)
    r = {v: x[:, 0] for v, x in step(run, draw(demand, leave, share, -loss),
                                     read=[QOUT, DRAW, TAKEN, GW, SHARE]).items()}
    tol = 8 * EPS * q + 1e-12
    left = q - share * q - np.minimum(loss, (1 - share) * q)
    assert (np.abs(r[TAKEN] - share * q) <= tol).all()
    assert (np.abs(-r[GW] - np.minimum(loss, (1 - share) * q)) <= tol).all()
    assert (np.abs(r[DRAW] - np.clip(left - leave, 0, demand)) <= tol).all()
    assert (np.abs(q - r[QOUT] - r[TAKEN] + r[GW] - r[DRAW]) <= tol).all()
    assert (r[DRAW] > 0).sum() > 500 and (r[QOUT][r[DRAW] > 0] >= leave - tol[r[DRAW] > 0]).all()
    np.testing.assert_allclose(r[SHARE][q > 0], share, rtol=1e-5, atol=1e-7)
    cha, resid, scale = balance(run)
    assert (np.abs(resid) <= 1e-3 * scale + 1e-3).all()


@pytest.mark.parametrize("edit", [two_channels, two_channels_and_land])
def test_two_intakes_on_one_river(edit):
    """The lower intake keeps its pass-by flow with the upper one drawing. An untouched copy of the basin
    doesn't know what the upper one took, and would leave the river short."""
    need(EXCHANGE)
    demand, leave = np.array([0.002, 0.002]), np.array([0.0005, 0.001])
    q = step(project("Osu_1hru", "draw-two-base", daily=True, edit=edit), read=[QOUT])[QOUT]
    assert q.shape[1] == 2 and (q[:, 1] > 0).sum() > 1000
    r = step(project("Osu_1hru", "draw-two", daily=True, edit=edit), draw(demand, leave), read=[QOUT, DRAW])
    out, drew = r[QOUT], r[DRAW]
    before = out + drew                                 # each channel's outflow had it not drawn
    tol = 8 * EPS * before.max(axis=1) + 1e-12
    for c in (0, 1):
        assert (np.abs(drew[:, c] - np.clip(before[:, c] - leave[c], 0, demand[c])) <= tol).all()
        on = drew[:, c] > 0
        assert on.sum() > 500 and (out[on, c] >= leave[c] - tol[on]).all()
    # the upper intake: the untouched copy's answer
    assert (np.abs(drew[:, 0] - np.clip(q[:, 0] - leave[0], 0, demand[0])) <= tol).all()
    # the lower one: that answer is more than the river has left, on many days
    assert (np.clip(q[:, 1] - leave[1], 0, demand[1]) > before[:, 1] - leave[1] + tol).sum() > 100


def test_nutrients_go_with_the_withdrawal():
    """Its nitrate and phosphorus are the same share of the outflow's as its water."""
    need(EXCHANGE)
    run = osu("draw-chem")
    r = {v: x[:, 0] for v, x in step(run, draw(0.001, 0.0005), read=[QOUT, DRAW] + [mass_drawn(s) for s in NUTRIENTS]
                                     ).items()}
    cha = daily_table(run / "channel_sd_day.txt")["cha01"]
    part = r[DRAW] / np.where(r[QOUT] + r[DRAW] > 0, r[QOUT] + r[DRAW], 1)
    for sp in NUTRIENTS:
        drawn = r[mass_drawn(sp)] * 86400
        assert (drawn >= 0).all() and drawn.max() > 0 and (drawn[r[DRAW] == 0] == 0).all()
        ok = drawn + cha[f"{sp}_out"] > 1e-6
        np.testing.assert_allclose(drawn[ok] / (drawn[ok] + cha[f"{sp}_out"][ok]), part[ok], rtol=5e-3, atol=1e-4)


def test_salt_goes_with_the_withdrawal():
    """With salts on, beside a share and a loss: each takes its own part, and the salt balance closes."""
    from salts import SALTS
    from test_chemistry import exch, osu_salts, salt_balance, salt_table
    from test_outflow_taken import mass_taken
    need(EXCHANGE)
    run = osu_salts("draw-salt")
    r = {v: x[:, 0] for v, x in step(run, draw(0.001, 0.0005, 0.2, -0.0003), read=[QOUT, DRAW, TAKEN, GW] + [
        f(s) for f in (mass_drawn, mass_taken, exch) for s in SALTS]).items()}
    t = salt_table(run / "channel_salt_day.txt")
    q = r[QOUT] + r[DRAW] + r[TAKEN] - r[GW]            # the outflow before all three
    for s in SALTS:
        drawn, took, lost = r[mass_drawn(s)] * 86400, r[mass_taken(s)] * 86400, -r[exch(s)] * 86400
        assert (drawn >= 0).all() and drawn.sum() > 0
        before = drawn + took + lost + t[f"{s}_out"]
        ok = (q > 0) & (before > 1e-6)
        assert ok.sum() > 100
        np.testing.assert_allclose(drawn[ok] / before[ok], (r[DRAW][ok] / q[ok]), rtol=5e-3, atol=1e-4)
        np.testing.assert_allclose(t[f"{s}_seep"], drawn + took + lost, rtol=1e-5, atol=1e-6)
        res = salt_balance(t, s)
        assert (np.abs(res) <= 1e-6 * (t[f"{s}_in"] + t[f"{s}_out"] + t[f"{s}_seep"] + t[f"{s}_mass"])[1:]
                + 1e-4).all()


def test_it_lasts_one_day_and_survives_save_and_load():
    need(EXCHANGE)
    def start(dest):
        m = SwatPlusBmi()
        m.initialize(str(project("Osu_1hru", dest, daily=True)))
        return m

    def read(m):
        return [m.get_value(v, np.empty(1))[0] for v in (DRAW, LEAVE, SED.format("withdrawal"))]
    m = start("draw-save-a")
    m.update_until(776)
    m.set_value(DRAW, np.array([0.0005]))
    m.set_value(LEAVE, np.array([0.0001]))
    m.update()
    done = read(m)
    assert done[0] > 0 and done[1] > 0
    after = m.save_state(fresh("draw-save-after"))
    m.set_value(DRAW, np.array([0.0003]))               # set for the next day, then saved
    m.set_value(LEAVE, np.array([0.0002]))
    pending = m.save_state(fresh("draw-save-pending"))
    m.update()
    nxt = read(m)
    m.update()
    assert read(m) == [0, 0, 0]                         # one day only
    m.finalize()
    n = start("draw-save-b")
    n.load_state(after)
    assert read(n) == done
    n.finalize()
    n = start("draw-save-c")
    n.load_state(pending)
    n.update()
    assert read(n) == nxt
    n.finalize()


def test_refusals():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "draw-refuse", daily=True)))
    m.update_until(10)
    for var in (DRAW, LEAVE):
        with pytest.raises(ExchangeError, match="zero or more"):
            m.set_value(var, np.array([-0.001]))
    with pytest.raises(ValueError, match="output only"):
        m.set_value(mass_drawn("no3"), np.array([0.001]))
    m.update()
    assert m.get_value(DRAW, np.empty(1))[0] == 0       # nothing refused was kept
    m.finalize()
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "draw-short", daily=True, edit=short_channel)))
    m.update_until(10)
    with pytest.raises(ExchangeError, match="has no length"):
        m.set_value(DRAW, np.array([0.001]))
    m.finalize()


def test_no_write_out_of_bounds():
    need(CHECK)
    run = project("Osu_1hru", "draw-bounds", daily=True, edit=two_channels_and_land)
    m = SwatPlusBmi()
    cfg = run.parent / "draw-bounds.toml"
    cfg.write_text(f'project = "{run.as_posix()}"\nexecutable = "{CHECK.as_posix()}"\n')
    m.initialize(str(cfg))
    while m.get_current_time() < m.get_end_time():
        draw([0.001, 0.001], [0.0005, 0.0005])(m, 0)
        m.update()
    m.finalize()
    cfg.unlink()
    assert (run / "success.fin").exists()
