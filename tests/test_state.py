"""Milestone 4b: saving state to a file and loading it in a new process.

The snapshot test: save at day N, load in a new SWAT+ process, continue to
the end, and match an unbroken stock run bit for bit, every output file.
Works on every platform (no fork). The serializer is generated from
SWAT+'s module declarations by tools/gen_serializer.py at build time.
"""


import numpy as np
import pytest

from conftest import EXCHANGE, RUNS, STOCK, ames_light, differences, fresh, need, project, run_stock
from swatplus_bmi import ExchangeError, SwatPlusBmi
from test_allocation import DMD, osu_with_allocation



def stock_daily():
    stock = project("Osu_1hru", "Osu_1hru-daily-stock", daily=True)
    run_stock(stock)
    return stock


@pytest.mark.parametrize("day", [0, 365, 1000, 5112])
def test_save_load_continue_is_stock(day):
    need(STOCK, EXCHANGE)
    stock = stock_daily()
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", f"Osu_1hru-st{day}-saved", daily=True)))
    m.update_until(day)
    snap = m.save_state(fresh(f"Osu_1hru-st{day}-snapshot"))
    m.update_until(m.get_end_time())                   # the saved run carries on unchanged
    m.finalize()

    n = SwatPlusBmi()
    n.initialize(str(project("Osu_1hru", f"Osu_1hru-st{day}-loaded", daily=True)))
    n.load_state(snap)
    assert n.get_current_time() == day
    n.update_until(n.get_end_time())
    n.finalize()

    assert differences(stock, RUNS / f"Osu_1hru-st{day}-saved") == []
    assert differences(stock, RUNS / f"Osu_1hru-st{day}-loaded") == []


def test_values_read_after_loading_are_the_saved_ones():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(osu_with_allocation("Osu_1hru-st-values-a")))
    m.update_until(777)
    want = {v: m.get_value(v, np.empty(m.get_grid_size(m.get_var_grid(v)), np.float32)).copy()
            for v in m.get_output_var_names()}
    snap = m.save_state(fresh("Osu_1hru-st-values-snap"))
    m.finalize()
    n = SwatPlusBmi()
    n.initialize(str(osu_with_allocation("Osu_1hru-st-values-b")))
    n.load_state(snap)
    for v, w in want.items():
        got = n.get_value(v, np.empty(n.get_grid_size(n.get_var_grid(v)), np.float32))
        assert np.array_equal(got, w, equal_nan=True), v    # NaN: none computed (a wetland's curve number)
    n.finalize()


def test_scenarios_from_one_saved_warm_up_match_unbroken_runs():
    need(EXCHANGE)
    warm_up = 2000

    def drive(m, rate):
        while m.get_current_time() < m.get_end_time():
            if rate is not None and m.get_current_time() >= warm_up:
                m.set_value(DMD, np.array([rate], np.float32))
            m.update()
        m.finalize()

    base = SwatPlusBmi()
    base.initialize(str(osu_with_allocation("Osu_1hru-st-warmup")))
    base.update_until(warm_up)
    snap = base.save_state(fresh("Osu_1hru-st-warmup-snap"))
    base.finalize()
    for name, rate in {"none": None, "cut": 0.0}.items():
        u = SwatPlusBmi()
        u.initialize(str(osu_with_allocation(f"Osu_1hru-st-{name}-unbroken")))
        drive(u, rate)
        s = SwatPlusBmi()
        s.initialize(str(osu_with_allocation(f"Osu_1hru-st-{name}-loaded")))
        s.load_state(snap)
        drive(s, rate)
        assert differences(RUNS / f"Osu_1hru-st-{name}-unbroken",
                           RUNS / f"Osu_1hru-st-{name}-loaded") == [], name


def test_get_state_set_state_round_trip():
    need(STOCK, EXCHANGE)
    stock = stock_daily()
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-bytes-a", daily=True)))
    m.update_until(1500)
    state = m.get_state()
    assert isinstance(state, bytes) and len(state) > 1000
    m.finalize()
    n = SwatPlusBmi()
    n.initialize(str(project("Osu_1hru", "Osu_1hru-st-bytes-b", daily=True)))
    n.set_state(state)
    assert n.get_current_time() == 1500
    n.update_until(n.get_end_time())
    n.finalize()
    assert differences(stock, RUNS / "Osu_1hru-st-bytes-b") == []


def test_a_state_from_another_build_is_refused(tmp_path):
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-bad-a")))
    m.update_until(10)
    snap = m.save_state(tmp_path / "snap")
    m.finalize()
    data = bytearray((snap / "state.bin").read_bytes())
    data[16:32] = b"0000000000000000"                  # the build digest
    (snap / "state.bin").write_bytes(bytes(data))
    n = SwatPlusBmi()
    n.initialize(str(project("Osu_1hru", "Osu_1hru-st-bad-b")))
    with pytest.raises(ExchangeError, match="different build"):
        n.load_state(snap)


@pytest.mark.full
def test_save_load_continue_is_stock_ames():
    """Ames_sub1 prints the soil carbon layer files, whose header flag is a saved
    local that carries state (patches/<tag>/carried-locals.toml)."""
    need(STOCK, EXCHANGE)
    stock = project("Ames_sub1", "Ames_sub1-st-stock", edit=ames_light)
    run_stock(stock)
    m = SwatPlusBmi()
    m.initialize(str(project("Ames_sub1", "Ames_sub1-st-saved", edit=ames_light)))
    m.update_until(3000)
    snap = m.save_state(fresh("Ames_sub1-st-snapshot"))
    m.finalize()
    n = SwatPlusBmi()
    n.initialize(str(project("Ames_sub1", "Ames_sub1-st-loaded", edit=ames_light)))
    n.load_state(snap)
    n.update_until(n.get_end_time())
    n.finalize()
    assert differences(stock, RUNS / "Ames_sub1-st-loaded") == []


def _after_hru_irrigation(data):
    """Where the irrigation withdrawals' record starts: after the places of use and the HRU
    irrigation; and the number of HRUs."""
    import struct
    off = 16 + 16 + 4 + 80                                   # magic, digest, days_done, paused_line
    (n,) = struct.unpack_from("<i", data, off)
    off += 4 + 2 * 4 * n                                     # pou_dmd_day, pou_wdr_day
    (nh,) = struct.unpack_from("<i", data, off)
    return off + 4 + 4 * nh, nh                              # hru_irr_day


def _after_withdrawals(data, off, nh):
    """Where the irrigation applied from outside starts, given where the withdrawals do."""
    import struct
    nc, nr = struct.unpack_from("<ii", data, off)
    return off + 8 + 8 * 2 * (nc + nr + nh)


def _after_cover(data, off, nh):
    """The offset past the irrigation applied from outside and the soil cover."""
    off += 4 + 4 * nh * (8 + 4 + 8)                          # ira_set, ira_on, ira_day
    return off + 4 + nh * (4 + 4 + 4)                        # cov_set, cov_on, cov_day


def _at_outflow_share(data):
    """Where the outflow share's record starts (it follows the species' record), and the
    number of channels, species and point sources."""
    import struct
    (npou,) = struct.unpack_from("<i", data, 16 + 16 + 4 + 80)
    off, nh = _after_hru_irrigation(data)
    off = _after_cover(data, _after_withdrawals(data, off, nh), nh)
    nl, n = struct.unpack_from("<ii", data, off)
    off += 8 + 4 * nl + 4 + 8 * nh + 4                       # the water table, exch_msk_daily
    (nc,) = struct.unpack_from("<i", data, off)
    off += 4 + 4 * nc                                        # chx_day
    (nr,) = struct.unpack_from("<i", data, off)
    off += 4 + 4 * nr * (1 + 1 + 6)                          # rsx_flo, rsx_on, rsv_day
    (nrec,) = struct.unpack_from("<i", data, off)
    off += 4 + 8 * nrec + 8 * npou + 8 * nc                  # rec_flo(_on), dmd_flo(_on), chx_flo, chx_on
    (nl2,) = struct.unpack_from("<i", data, off)
    assert nl2 == nl
    off += 4 + 44 * nl                                       # the soil layers' sets and day
    (nsp,) = struct.unpack_from("<i", data, off)
    off += 4 + 12 * nsp * nc + 4 * max(nsp - 2, 1) * nc + 8 * nsp * nrec   # chm_*, rcm_*
    assert struct.unpack_from("<i", data, off)[0] == nc      # the outflow share's record
    return off, nc, nsp, nrec


def _at_channel_surface(data):
    """Where the channel surface option starts (it follows the channels' sediment taken), and
    the number of channels."""
    import struct
    off, nc, nsp, nrec = _at_outflow_share(data)
    off += 4 + 4 * nc * (3 + nsp)                            # chf_frc, chf_on, chf_day, chm_take
    nf, n = struct.unpack_from("<ii", data, off)
    assert (nf, n) == (14, nrec)                             # the point source fields' record
    off += 8 + 8 * nf * nrec
    assert struct.unpack_from("<i", data, off)[0] == nc      # the channels' sediment taken
    off += 4 + 36 * nc
    assert struct.unpack_from("<i", data, off)[0] in (0, 1)  # the channel surface option
    assert struct.unpack_from("<i", data, off + 4)[0] == nc  # the day's diversion
    return off, nc


def as_0_30(snap):
    """Rewrite a saved state as swatplus-bmi 0.28-0.30 wrote it (SWXSTATE-16): the same layout
    without the channel routing (exch_cha_hours, a 4-byte logical), which follows the withdrawals'
    record."""
    import struct
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    assert data[:16] == b"SWXSTATE-17".ljust(16) and data[-16:] == b"SWXSTATE-17".ljust(16)
    _, nh = _after_hru_irrigation(data)
    _, nc, nsp, _ = _at_outflow_share(data)
    off, _ = _at_channel_surface(data)
    off += 8 + 4 * nc + 4 + 16 * nh                          # to the end of the curve number's record
    assert struct.unpack_from("<i", data, off)[0] == nc      # the withdrawals' record
    off += 4 + 4 * nc * (7 + nsp)
    assert struct.unpack_from("<i", data, off)[0] == 0       # the channel routing: daily
    del data[off:off + 4]
    data[:16] = data[-16:] = b"SWXSTATE-16".ljust(16)
    p.write_bytes(bytes(data))
    record = snap / "settings.toml"
    record.write_text("".join(ln for ln in record.read_text().splitlines(True) if "channel_routing" not in ln))


def as_0_27(snap):
    """Rewrite a saved state as swatplus-bmi 0.24-0.27 wrote it (SWXSTATE-15): the same layout
    without the withdrawals (chw_set, chw_on, chp_set, chp_on, chw_day, chp_day, chs_wdr by
    channel, chm_wdr by species and channel), which follow the curve number's record."""
    import struct
    as_0_30(snap)
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    assert data[:16] == b"SWXSTATE-16".ljust(16) and data[-16:] == b"SWXSTATE-16".ljust(16)
    _, nh = _after_hru_irrigation(data)
    _, nc, nsp, _ = _at_outflow_share(data)
    off, _ = _at_channel_surface(data)
    off += 8 + 4 * nc + 4 + 16 * nh                          # to the end of the curve number's record
    assert struct.unpack_from("<i", data, off)[0] == nc      # the withdrawals' record
    del data[off:off + 4 + 4 * nc * (7 + nsp)]
    data[:16] = data[-16:] = b"SWXSTATE-15".ljust(16)
    p.write_bytes(bytes(data))


def as_0_23(snap):
    """Rewrite a saved state as swatplus-bmi 0.23 wrote it (SWXSTATE-14): the same layout
    without the daily curve number and effective precipitation (cn_set, cn_on, cn_day, pe_day:
    4 bytes each by HRU), which follow the day's diversion from each channel."""
    import struct
    as_0_27(snap)
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    assert data[:16] == b"SWXSTATE-15".ljust(16) and data[-16:] == b"SWXSTATE-15".ljust(16)
    _, nh = _after_hru_irrigation(data)
    off, nc = _at_channel_surface(data)
    off += 8 + 4 * nc                                        # exch_cha_land, chd_day
    assert struct.unpack_from("<i", data, off)[0] == nh      # the curve number's record
    del data[off:off + 4 + 16 * nh]
    data[:16] = data[-16:] = b"SWXSTATE-14".ljust(16)
    p.write_bytes(bytes(data))


def as_0_22(snap):
    """Rewrite a saved state as swatplus-bmi 0.22 wrote it (SWXSTATE-13): the 0.23 layout
    without the channel surface option (exch_cha_land, a 4-byte logical), which follows the
    channels' sediment taken, the day's diversion from each channel (chd_day), which follows
    it, and without the record of its run settings (settings.toml)."""
    as_0_23(snap)
    (snap / "settings.toml").unlink()
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    assert data[:16] == b"SWXSTATE-14".ljust(16) and data[-16:] == b"SWXSTATE-14".ljust(16)
    off, nc = _at_channel_surface(data)
    del data[off:off + 8 + 4 * nc]                           # exch_cha_land, chd_day
    data[:16] = data[-16:] = b"SWXSTATE-13".ljust(16)
    p.write_bytes(bytes(data))


def as_0_21(snap):
    """Rewrite a saved state as swatplus-bmi 0.21 wrote it (SWXSTATE-12): the 0.22 layout
    without the record of a point source's other fields (rcf_flo, rcf_on) and the channels'
    sediment taken (chs_seep, chs_take), which follow the outflow share's record."""
    import struct
    as_0_22(snap)
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    assert data[:16] == b"SWXSTATE-13".ljust(16) and data[-16:] == b"SWXSTATE-13".ljust(16)
    off, nc, nsp, nrec = _at_outflow_share(data)
    off += 4 + 4 * nc * (3 + nsp)                            # chf_frc, chf_on, chf_day, chm_take
    nf, n = struct.unpack_from("<ii", data, off)
    assert (nf, n) == (14, nrec)                             # the point source fields' record
    end = off + 8 + 8 * nf * nrec
    assert struct.unpack_from("<i", data, end)[0] == nc      # the channels' sediment taken
    del data[off:end + 4 + 36 * nc]                         # chs_seep, chs_take, chs_bud
    data[:16] = data[-16:] = b"SWXSTATE-12".ljust(16)
    p.write_bytes(bytes(data))


def as_0_20(snap):
    """Rewrite a saved state as swatplus-bmi 0.18-0.20 wrote it (SWXSTATE-11): the 0.21 layout
    without the outflow share's record (chf_frc, chf_on, chf_day, chm_take), which follows the
    species' record."""
    as_0_21(snap)
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    assert data[:16] == b"SWXSTATE-12".ljust(16) and data[-16:] == b"SWXSTATE-12".ljust(16)
    off, nc, nsp, nrec = _at_outflow_share(data)
    del data[off:off + 4 + 4 * nc * (3 + nsp)]
    data[:16] = data[-16:] = b"SWXSTATE-11".ljust(16)
    p.write_bytes(bytes(data))


def as_0_17(snap):
    """Rewrite a saved state as swatplus-bmi 0.17 wrote it (SWXSTATE-10): the 0.20 layout without
    the routing fix option, which follows the water table."""
    import struct
    as_0_20(snap)
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    assert data[:16] == b"SWXSTATE-11".ljust(16) and data[-16:] == b"SWXSTATE-11".ljust(16)
    off, nh = _after_hru_irrigation(data)
    off = _after_cover(data, _after_withdrawals(data, off, nh), nh)
    nl, n = struct.unpack_from("<ii", data, off)
    assert n == nh
    off += 8 + 4 * nl + 4 + 8 * nh                           # hly_held, held_lat, sat_day, nt_day
    del data[off:off + 4]                                    # exch_msk_daily
    data[:16] = data[-16:] = b"SWXSTATE-10".ljust(16)
    p.write_bytes(bytes(data))


def as_0_16(snap):
    """Rewrite a saved state as swatplus-bmi 0.16 wrote it (SWXSTATE-9): the 0.17 layout without
    the water table (the held layers, the held_lateral option, the day's saturation excess and
    groundwater not taken), which follows the soil cover."""
    import struct
    as_0_17(snap)
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    assert data[:16] == b"SWXSTATE-10".ljust(16) and data[-16:] == b"SWXSTATE-10".ljust(16)
    off, nh = _after_hru_irrigation(data)
    off = _after_cover(data, _after_withdrawals(data, off, nh), nh)
    nl, n = struct.unpack_from("<ii", data, off)
    assert n == nh
    del data[off:off + 8 + 4 * nl + 4 + 8 * nh]              # hly_held, held_lat, sat_day, nt_day
    data[:16] = data[-16:] = b"SWXSTATE-9".ljust(16)
    p.write_bytes(bytes(data))


def as_0_15(snap):
    """Rewrite a saved state as swatplus-bmi 0.15 wrote it (SWXSTATE-8): the 0.16 layout without
    the soil cover, which follows the irrigation applied from outside."""
    import struct
    as_0_16(snap)
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    assert data[:16] == b"SWXSTATE-9".ljust(16) and data[-16:] == b"SWXSTATE-9".ljust(16)
    off, nh = _after_hru_irrigation(data)
    off = _after_withdrawals(data, off, nh)
    off += 4 + 4 * nh * (8 + 4 + 8)                          # ira_set, ira_on, ira_day: 4 each by HRU
    (n,) = struct.unpack_from("<i", data, off)
    assert n == nh
    del data[off:off + 4 + nh * (4 + 4 + 4)]                 # cov_set, cov_on, cov_day by HRU
    data[:16] = data[-16:] = b"SWXSTATE-8".ljust(16)
    p.write_bytes(bytes(data))


def as_0_14(snap):
    """Rewrite a saved state as swatplus-bmi 0.14 wrote it (SWXSTATE-7): the 0.15 layout without
    the irrigation applied from outside, which follows the irrigation withdrawals."""
    import struct
    as_0_15(snap)
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    off, nh = _after_hru_irrigation(data)
    nc, nr = struct.unpack_from("<ii", data, off)
    off += 8 + 8 * 2 * (nc + nr + nh)                        # the irrigation withdrawals
    (n,) = struct.unpack_from("<i", data, off)
    assert n == nh
    del data[off:off + 4 + 4 * nh * (8 + 4 + 8)]             # ira_set, ira_on, ira_day: 4 each by HRU
    data[:16] = data[-16:] = b"SWXSTATE-7".ljust(16)
    p.write_bytes(bytes(data))


def as_0_13(snap):
    """Rewrite a saved state as swatplus-bmi 0.13 wrote it (SWXSTATE-6): the 0.14 layout without
    the irrigation withdrawals' record."""
    import struct
    as_0_14(snap)
    p = snap / "state.bin"
    data = bytearray(p.read_bytes())
    off, nh = _after_hru_irrigation(data)
    nc, nr = struct.unpack_from("<ii", data, off)
    del data[off:off + 8 + 8 * 2 * (nc + nr + nh)]           # the irrigation withdrawals
    data[:16] = data[-16:] = b"SWXSTATE-6".ljust(16)
    p.write_bytes(bytes(data))


def test_a_state_saved_by_0_13_loads_with_the_withdrawals_zero(tmp_path):
    """0.14 adds the day's irrigation withdrawals to a saved state (SWXSTATE-7) and changes
    nothing else in it, so a 0.13 state (SWXSTATE-6) loads with them zero: the run carries on as
    from the same state saved by 0.17, every output file byte for byte, and the withdrawals read
    0 for the day before the load and the same as the 0.14 state's from the first day on (when,
    as here, the saved day's decision tables took nothing before the pause)."""
    import shutil
    from test_irrigation import WCHA, WHRU, from_source
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-013-a", daily=True, edit=from_source())))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v11")
    m.finalize()
    old = tmp_path / "v6"
    shutil.copytree(snap, old)
    as_0_13(old)

    reads = {}
    for name, state in (("v11", snap), ("v6", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-013-{name}", daily=True, edit=from_source())))
        n.load_state(state)
        assert n.get_current_time() == 2000
        first = n.get_value(WCHA, np.empty(1))[0]
        got = []
        while n.get_current_time() < n.get_end_time():
            n.update()
            got.append([n.get_value(WCHA, np.empty(1))[0], n.get_value(WHRU, np.empty(1))[0]])
        n.finalize()
        reads[name] = (first, np.array(got))
    assert reads["v6"][0] == 0
    assert np.array_equal(reads["v6"][1], reads["v11"][1])
    assert (reads["v6"][1][:, 0] > 0).sum() > 10
    assert differences(RUNS / "Osu_1hru-st-013-v11", RUNS / "Osu_1hru-st-013-v6") == []


def test_a_state_saved_by_0_14_loads_with_nothing_applied(tmp_path):
    """0.15 adds the irrigation applied from outside to a saved state (SWXSTATE-8) and changes
    nothing else in it, so a 0.14 state (SWXSTATE-7) loads with none set: the run carries on as
    from the same state saved by 0.17, every output file byte for byte."""
    import shutil
    from test_irrigation import from_source
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-014-a", daily=True, edit=from_source())))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v11")
    m.finalize()
    old = tmp_path / "v7"
    shutil.copytree(snap, old)
    as_0_14(old)
    for name, state in (("v11", snap), ("v7", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-014-{name}", daily=True, edit=from_source())))
        n.load_state(state)
        assert n.get_current_time() == 2000
        n.update_until(n.get_end_time())
        n.finalize()
    assert differences(RUNS / "Osu_1hru-st-014-v11", RUNS / "Osu_1hru-st-014-v7") == []


def test_a_state_saved_by_0_15_loads_with_no_cover_set(tmp_path):
    """0.16 adds the soil cover to a saved state (SWXSTATE-9) and changes nothing else in it, so a
    0.15 state (SWXSTATE-8) loads with none set: the run carries on as from the same state saved
    by 0.17, every output file byte for byte."""
    import shutil
    from test_irrigation import from_source
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-015-a", daily=True, edit=from_source())))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v11")
    m.finalize()
    old = tmp_path / "v8"
    shutil.copytree(snap, old)
    as_0_15(old)
    for name, state in (("v11", snap), ("v8", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-015-{name}", daily=True, edit=from_source())))
        n.load_state(state)
        assert n.get_current_time() == 2000
        n.update_until(n.get_end_time())
        n.finalize()
    assert differences(RUNS / "Osu_1hru-st-015-v11", RUNS / "Osu_1hru-st-015-v8") == []


def test_a_state_saved_by_0_27_loads_with_nothing_withdrawn(tmp_path):
    """0.28 adds the withdrawals to a saved state (SWXSTATE-16) and changes nothing else in it, so
    a 0.27 state (SWXSTATE-15) loads with none set or taken: the run carries on as from the same
    state saved by 0.28, every output file byte for byte."""
    import shutil
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-027-a", daily=True)))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v16")
    m.finalize()
    old = tmp_path / "v15"
    shutil.copytree(snap, old)
    as_0_27(old)
    for name, state in (("v16", snap), ("v15", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-027-{name}", daily=True)))
        n.load_state(state)
        assert n.get_current_time() == 2000
        for var in ("channel_water__withdrawal_volume_flow_rate", "channel_water__pass-by_volume_flow_rate"):
            assert n.get_value(var, np.empty(1))[0] == 0
        n.update_until(n.get_end_time())
        n.finalize()
    assert differences(RUNS / "Osu_1hru-st-027-v16", RUNS / "Osu_1hru-st-027-v15") == []


def test_a_state_saved_by_0_23_loads_with_no_curve_number_set(tmp_path):
    """0.24 adds the daily curve number to a saved state (SWXSTATE-15) and changes nothing else
    in it, so a 0.23 state (SWXSTATE-14) loads with none set and the saved day's reading as none
    computed: the run carries on as from the same state saved by 0.24, every output file byte
    for byte."""
    import shutil
    from test_curve_number import CN
    from test_soil_cover import forest
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-023-a", daily=True, edit=forest)))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v15")
    m.finalize()
    old = tmp_path / "v14"
    shutil.copytree(snap, old)
    as_0_23(old)
    first = {}
    for name, state in (("v15", snap), ("v14", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-023-{name}", daily=True, edit=forest)))
        n.load_state(state)
        assert n.get_current_time() == 2000
        first[name] = n.get_value(CN, np.empty(1))[0]
        n.update_until(n.get_end_time())
        n.finalize()
    assert 30 < first["v15"] < 100 and np.isnan(first["v14"])
    assert differences(RUNS / "Osu_1hru-st-023-v15", RUNS / "Osu_1hru-st-023-v14") == []


def test_a_state_saved_by_0_22_loads_with_the_channels_rain_as_stock(tmp_path):
    """0.23 adds the channel surface option to a saved state (SWXSTATE-14) and changes nothing
    else in it, so a 0.22 state (SWXSTATE-13) loads with the channels taking rain and
    evaporation as SWAT+ does: the run carries on as from the same state saved by this version,
    every output file byte for byte."""
    import shutil
    from test_irrigation import from_source
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-022-a", daily=True, edit=from_source())))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v14")
    m.finalize()
    old = tmp_path / "v13"
    shutil.copytree(snap, old)
    as_0_22(old)
    for name, state in (("v14", snap), ("v13", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-022-{name}", daily=True, edit=from_source())))
        n.load_state(state)
        assert n.get_current_time() == 2000
        n.update_until(n.get_end_time())
        n.finalize()
    assert differences(RUNS / "Osu_1hru-st-022-v14", RUNS / "Osu_1hru-st-022-v13") == []


def test_a_state_saved_by_0_21_loads_with_no_point_source_field_set(tmp_path):
    """0.22 adds a point source's other fields to a saved state (SWXSTATE-13) and changes nothing
    else in it, so a 0.21 state (SWXSTATE-12) loads with none set: the run carries on as from the
    same state saved by 0.22, every output file byte for byte."""
    import shutil
    from test_setting import add_point_source
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-021-a", daily=True, edit=add_point_source)))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v13")
    m.finalize()
    old = tmp_path / "v12"
    shutil.copytree(snap, old)
    as_0_21(old)
    for name, state in (("v13", snap), ("v12", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-021-{name}", daily=True, edit=add_point_source)))
        n.load_state(state)
        assert n.get_current_time() == 2000
        n.update_until(n.get_end_time())
        n.finalize()
    assert differences(RUNS / "Osu_1hru-st-021-v13", RUNS / "Osu_1hru-st-021-v12") == []


def test_a_state_saved_by_0_20_loads_with_nothing_taken(tmp_path):
    """0.21 adds the outflow share to a saved state (SWXSTATE-12) and changes nothing else in it,
    so a 0.20 state (SWXSTATE-11) loads with no share set or taken: the run carries on as from the
    same state saved by 0.21, every output file byte for byte."""
    import shutil
    from test_irrigation import from_source
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-020-a", daily=True, edit=from_source())))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v12")
    m.finalize()
    old = tmp_path / "v11"
    shutil.copytree(snap, old)
    as_0_20(old)
    for name, state in (("v12", snap), ("v11", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-020-{name}", daily=True, edit=from_source())))
        n.load_state(state)
        assert n.get_current_time() == 2000
        assert n.get_value("channel_water__outflow_taken_volume_flow_rate", np.empty(1))[0] == 0
        n.update_until(n.get_end_time())
        n.finalize()
    assert differences(RUNS / "Osu_1hru-st-020-v12", RUNS / "Osu_1hru-st-020-v11") == []


def test_a_state_saved_by_0_17_loads_routed_as_stock(tmp_path):
    """0.18 adds the routing fix option to a saved state (SWXSTATE-11) and changes nothing else in
    it, so a 0.17 state (SWXSTATE-10) loads routed as stock: the run carries on as from the same
    state saved by 0.18, every output file byte for byte."""
    import shutil
    from test_irrigation import from_source
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-017-a", daily=True, edit=from_source())))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v11")
    m.finalize()
    old = tmp_path / "v10"
    shutil.copytree(snap, old)
    as_0_17(old)
    for name, state in (("v11", snap), ("v10", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-017-{name}", daily=True, edit=from_source())))
        n.load_state(state)
        assert n.get_current_time() == 2000
        n.update_until(n.get_end_time())
        n.finalize()
    assert differences(RUNS / "Osu_1hru-st-017-v11", RUNS / "Osu_1hru-st-017-v10") == []


def test_a_state_saved_by_0_16_loads_with_nothing_held(tmp_path):
    """0.17 adds the water table to a saved state (SWXSTATE-10) and changes nothing else in it, so
    a 0.16 state (SWXSTATE-9) loads with no layer held: the run carries on as from the same state
    saved by 0.17, every output file byte for byte."""
    import shutil
    from test_irrigation import from_source
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-016-a", daily=True, edit=from_source())))
    m.update_until(2000)
    snap = m.save_state(tmp_path / "v11")
    m.finalize()
    old = tmp_path / "v9"
    shutil.copytree(snap, old)
    as_0_16(old)
    for name, state in (("v11", snap), ("v9", old)):
        n = SwatPlusBmi()
        n.initialize(str(project("Osu_1hru", f"Osu_1hru-st-016-{name}", daily=True, edit=from_source())))
        n.load_state(state)
        assert n.get_current_time() == 2000
        n.update_until(n.get_end_time())
        n.finalize()
    assert differences(RUNS / "Osu_1hru-st-016-v11", RUNS / "Osu_1hru-st-016-v9") == []


def test_a_state_of_an_unknown_version_is_refused(tmp_path):
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-st-ver-a")))
    m.update_until(10)
    snap = m.save_state(tmp_path / "snap")
    m.finalize()
    data = bytearray((snap / "state.bin").read_bytes())
    data[:16] = b"SWXSTATE-5".ljust(16)
    (snap / "state.bin").write_bytes(bytes(data))
    n = SwatPlusBmi()
    n.initialize(str(project("Osu_1hru", "Osu_1hru-st-ver-b")))
    with pytest.raises(ExchangeError, match="not a saved SWAT\\+ state"):
        n.load_state(snap)
