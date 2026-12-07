"""The opt-in fix for the rain and evaporation SWAT+ 62.0.1 counts twice on a channel's footprint
(channel_surface = "land", patches/62.0.1/fixes/0006).

SWAT+ puts rain and evaporation on a channel's bankfull footprint (chl * chw), which the HRUs
already cover: sd_channel_sediment3.f90 adds the rain to the day's inflow whenever the channel has
any, and ch_rtmusk.f90 takes the evaporation from its storage. A balance of what SWAT+ prints as the
channel's inflow and outflow then finds water made on the days a dry channel first fills, exactly
the rain on the channel. With the fix the channel takes neither, and its balance closes with no
rain or evaporation term.

1. Off (the default, or "swat") is stock, to the byte, with either routing method.
2. Stock: the water a dry channel seems to make when it first fills is the rain on its footprint,
   and the footprint is inside the HRU's area.
3. On, with the routing fix off and on and with rte_cha 0: every day closes, a dry channel filling
   in a storm included (inflow - outflow - seepage = the change in channel, floodplain and wetland
   storage, from SWAT+'s own channel and floodplain record); the land is untouched.
4. A saved state and a branch keep the setting.

Osu_1hru, whose one channel (cha01, 27 m by 3.4 km, 9.3 ha) drains a 10 ha HRU, run for 2010-2012
with the channel seeping 0.05 mm/hr (112 m3 a day; Osu's 5 mm/hr takes all the HRU sends on most
days, so with no rain on it the channel would never hold water) and no rain from 2011's day 191 to
220, so the channel dries before day 221's 180 mm.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from conftest import EXCHANGE, RUNS, STOCK, differences, fresh, need, project, run_stock
from swatplus_bmi import SwatPlusBmi
from test_reading import daily_table
from test_routing_fix import codes

YEARS = (2010, 2012)
K = "0.05"                      # mm/hr, cha01's seepage
FP = ("inflo", "outflo", "tl", "ev", "ch_i", "ch", "fp_i", "fp", "tot_i", "tot", "wet_i", "wet")


def edit(rte: int = 1, step: int = 0):
    """rte_cha and the time step (test_routing_fix.codes), cha01's seepage, a dry spell before a
    storm, and SWAT+'s channel and floodplain water balance for cha01 printed daily (object.prt,
    hyd_typ cha_fp: cha_fp.txt), with the SWIFT export off: for a cha_fp row it writes past the end
    of an array at the end of the run, which can crash SWAT+ (docs/design.md, Found in SWAT+ 62.0.1,
    item 34)."""
    def f(run: Path) -> None:
        codes(rte, step)(run)
        # swift_out off: codes.bsn is read into bsn_cc in order, and its 6th field is swift_out
        # whatever the editor's header calls it (rtu_wq here)
        lines = (run / "codes.bsn").read_text().splitlines()
        vals = lines[2].split()
        vals[5] = "0"
        lines[2] = "  ".join(vals)
        (run / "codes.bsn").write_text("\n".join(lines) + "\n")
        lines = (run / "hyd-sed-lte.cha").read_text().splitlines()
        head = lines[1].split()
        for i in range(2, len(lines)):
            fields = lines[i].split()
            if fields and fields[0] == "hydcha01":
                fields[head.index("k")] = K
                lines[i] = "  ".join(fields)
        (run / "hyd-sed-lte.cha").write_text("\n".join(lines) + "\n")
        pcp = run / "Imsilpcp.pcp"
        lines = pcp.read_text().splitlines()
        for i in range(3, len(lines)):
            fields = lines[i].split()
            if fields and fields[0] == "2011" and 191 <= int(fields[1]) <= 220:
                lines[i] = f"{fields[0]:>4}{fields[1]:>5}{0.:>11.5f}  "
        pcp.write_text("\n".join(lines) + "\n")
        cio = (run / "file.cio").read_text().splitlines()
        fields = cio[1].split()
        fields[3] = "object.prt"
        cio[1] = "  ".join(fields)
        (run / "file.cio").write_text("\n".join(cio) + "\n")
        (run / "object.prt").write_text(
            "object.prt: cha01's channel and floodplain water balance\n"
            "      id            ob_typ  ob_typ_no           hyd_typ          filename\n"
            "       1               sdc          1            cha_fp        cha_fp.txt\n")
    return f


def osu(dest: str, rte: int = 1, step: int = 0) -> Path:
    return project("Osu_1hru", dest, daily=True, years=YEARS, edit=edit(rte, step))


def config(dest: str, rte: int = 1, step: int = 0, **opts: str) -> str:
    p = osu(dest, rte, step)
    if not opts:
        return str(p)
    toml = p.parent / f"{dest}.toml"
    toml.write_text(f"project = '{p}'\n" + "".join(f'{k} = "{v}"\n' for k, v in opts.items()))
    return str(toml)


def run(cfg: str) -> None:
    m = SwatPlusBmi()
    m.initialize(cfg)
    m.update_until(m.get_end_time())
    m.finalize()


def stock(dest: str, rte: int = 1, step: int = 0) -> Path:
    p = osu(dest, rte, step)
    run_stock(p)
    return p


def channel(path: Path) -> dict:
    return daily_table(path / "channel_sd_day.txt")["cha01"]


def floodplain(path: Path) -> dict:
    """SWAT+'s channel and floodplain water balance for cha01 (ch_rtmusk's ch_fp_wb), m3 a day:
    inflo is the day's inflow with any rain on the channel, outflo what was routed out."""
    rows = [ln.split() for ln in (path / "cha_fp.txt").read_text().splitlines()]
    rows = [r[6:] for r in rows if len(r) == 6 + len(FP)]
    return {c: np.array([r[i] for r in rows], dtype=float) for i, c in enumerate(FP)}


def closure(w: dict) -> np.ndarray:
    """Each day's inflow - outflow - seepage - evaporation - the change in channel, floodplain and
    floodplain wetland storage, m3."""
    dstor = (w["ch"] - w["ch_i"]) + (w["fp"] - w["fp_i"]) + (w["wet"] - w["wet_i"])
    return w["inflo"] - w["outflo"] - w["tl"] - w["ev"] - dstor


def printed(c: dict) -> np.ndarray:
    """Each day's balance from the channel's printed record, without the rain on the channel:
    inflow - outflow - evaporation - seepage - the change in storage, m3."""
    dstor = np.diff(np.concatenate([[c["flo_stor"][0]], c["flo_stor"]]))
    dstor[0] = 0.
    return (c["flo_in"] - c["flo_out"]) * 86400. - c["evap"] - c["seep"] - dstor


def onsets(w: dict) -> np.ndarray:
    """The days the channel holds water at the end after starting dry."""
    return np.where((w["ch_i"] + w["fp_i"] < 1.) & (w["ch"] + w["fp"] > 1.))[0]


# -- 1. off is stock ----------------------------------------------------------------------------

@pytest.mark.parametrize("rte", [0, 1])
def test_off_is_stock(rte):
    need(STOCK, EXCHANGE)
    s = stock(f"cs-off-{rte}-stock", rte)
    run(config(f"cs-off-{rte}-default", rte))
    run(config(f"cs-off-{rte}-swat", rte, channel_surface="swat"))
    for d in (f"cs-off-{rte}-default", f"cs-off-{rte}-swat"):
        assert differences(s, RUNS / d) == [], d


# -- 2. stock counts the footprint twice ----------------------------------------------------------

def test_stock_the_water_a_dry_channel_makes_is_its_rain():
    need(STOCK)
    p = stock("cs-stock")
    c, w = channel(p), floodplain(p)
    hru = float(Path(p / "hru.con").read_text().splitlines()[2].split()[3])     # ha
    assert 0.5 * hru < c["area"][0] < hru          # the footprint (9.3 ha) inside the HRU's 10 ha
    # SWAT+'s own record closes: the rain is in its inflow
    assert np.abs(closure(w)).max() < 0.05
    # the printed record seems to make water: the rain on the channel, to the print's 4 figures
    made = -printed(c)
    rain = c["precip"]
    assert rain.sum() > 1e5
    assert np.abs(made - rain).max() < 1e-3 * (c["flo_in"].max() * 86400. + rain.max())
    # on the days a dry channel first holds water, that is where the water seems to come from
    days = onsets(w)
    assert len(days) >= 10
    assert rain[days].sum() > 0.5 * made[days].sum() > 0.
    assert abs(made[days].sum() - rain[days].sum()) < 1e-4 * rain[days].sum() + 10.
    held = w["ch"] + w["fp"] + w["wet"]
    land = w["inflo"] - rain - w["outflo"] - w["tl"] - w["ev"]             # what the land sent, less losses
    assert (held[days] > land[days] + 1.).sum() >= 10                       # more kept than that

# -- 3. on: the channel's balance closes with no rain or evaporation ------------------------------

@pytest.mark.parametrize("rte,fix", [(1, "none"), (1, "muskingum_daily"), (0, "none")])
def test_on_every_day_closes_a_dry_channel_filling_included(rte, fix):
    need(STOCK, EXCHANGE)
    s = stock(f"cs-on-{rte}-{fix}-stock", rte)
    run(config(f"cs-on-{rte}-{fix}", rte, channel_surface="land", routing_fix=fix))
    d = RUNS / f"cs-on-{rte}-{fix}"
    c, w = channel(d), floodplain(d)
    assert (c["precip"] == 0.).all() and (c["evap"] == 0.).all() and (w["ev"] == 0.).all()
    # SWAT+'s inflow is what the land sent, no more
    assert np.allclose(w["inflo"], c["flo_in"] * 86400., rtol=1e-3, atol=1e-3)
    tol = 1e-5 * np.maximum(w["inflo"], w["outflo"]) + 0.01
    assert (np.abs(closure(w)) <= tol).all(), np.abs(closure(w)).max()
    days = onsets(w)
    assert len(days) >= (1 if rte == 1 else 0)
    for i in days:
        held = w["ch"][i] + w["fp"][i] + w["wet"][i]
        assert held <= w["inflo"][i] - w["outflo"][i] - w["tl"][i] + tol[i]
    # over the run the printed record closes too, with nothing for the channel's rain
    left = printed(c).sum()
    assert abs(left) < 1e-3 * (c["flo_in"].sum() * 86400.), left
    # the land is untouched
    for f in ("hru_wb_day.txt", "hru_ls_day.txt", "hru_nb_day.txt", "aquifer_day.txt"):
        assert (s / f).read_bytes() == (d / f).read_bytes(), f


# -- 4. saved states and branches keep the setting -------------------------------------------------

def test_on_survives_save_load_and_branch():
    """A state saved with the fix on carries it: loaded by a process started without it and told
    to go on with the state's settings, the run goes on fixed, as the unbroken run does."""
    need(EXCHANGE)
    run(config("cs-keep-straight", channel_surface="land"))
    m = SwatPlusBmi()
    m.initialize(config("cs-keep-saved", channel_surface="land"))
    m.update_until(400)
    snap = m.save_state(fresh("cs-keep-snap"))
    b = m.branch(fresh("cs-keep-branch"))
    m.finalize()
    b.update_until(b.get_end_time())
    b.finalize()
    n = SwatPlusBmi()
    n.initialize(config("cs-keep-loaded"))
    n.load_state(snap, settings="state")
    n.update_until(n.get_end_time())
    n.finalize()
    for d in ("cs-keep-branch", "cs-keep-loaded"):
        assert differences(RUNS / "cs-keep-straight", RUNS / d) == [], d


def test_an_unknown_surface_is_refused():
    with pytest.raises(ValueError, match="channel_surface"):
        SwatPlusBmi().initialize(config("cs-bad", channel_surface="none"))
