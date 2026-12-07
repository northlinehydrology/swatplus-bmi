"""The run settings that change what SWAT+ computes go with a saved state (swatplus_bmi.settings).

1. A save records them (settings.toml, beside state.bin), and a branch keeps them.
2. A load into a run started with other settings is refused, naming each setting and both
   values, and the model is left as it was; with the same settings it loads; told to
   (settings="state"), it goes on with the state's, as the saved run would have.
3. A warm start (parameters="own") keeps this run's settings, so a difference is refused there
   whatever ``settings`` says.
4. A state saved before the record (0.22 and before) reads as stock for every setting, with a
   warning. If it was in fact run otherwise, SWAT+ refuses it at the saved day, against what its
   state.bin holds; a record written into its folder saying what it was run with lets it load.

On Osu_1hru as test_channel_surface edits it (2010-2012, a dry spell before a storm), with
channel_surface the setting that differs: it changes the channel's outputs every rainy day.
"""
from __future__ import annotations

import io
import tarfile

import pytest

from conftest import EXCHANGE, RUNS, differences, fresh, need
from swatplus_bmi import ExchangeError, SettingsMismatch, SwatPlusBmi
from swatplus_bmi import settings as run_settings
from test_channel_surface import config, run

DAY = 400
LAND = {"held_lateral": "none", "routing_fix": "muskingum_daily", "channel_surface": "land"}


def saved(dest: str, **opts: str):
    """A run started with ``opts``, saved on DAY, and the saved state's folder."""
    m = SwatPlusBmi()
    m.initialize(config(f"{dest}-saved", **opts))
    m.update_until(DAY)
    snap = m.save_state(fresh(f"{dest}-snap"))
    return m, snap


def finish(m: SwatPlusBmi) -> None:
    m.update_until(m.get_end_time())
    m.finalize()


# -- 1. a save records the settings, a branch keeps them -----------------------------------------

def test_a_save_and_a_branch_record_the_run_settings():
    need(EXCHANGE)
    m, snap = saved("ss-rec", channel_surface="land", routing_fix="muskingum_daily")
    assert m.settings == LAND
    assert run_settings.read(snap) == (LAND, True)
    text = (snap / "settings.toml").read_text()
    assert 'channel_surface = "land"' in text and 'routing_fix = "muskingum_daily"' in text
    b = m.branch(fresh("ss-rec-branch"))
    assert b.settings == LAND
    assert run_settings.read(b.save_state(fresh("ss-rec-branch-snap"))) == (LAND, True)
    with tarfile.open(fileobj=io.BytesIO(m.get_state()), mode="r:gz") as tar:
        assert "state/settings.toml" in tar.getnames()
    for x in (m, b):
        x.finalize()


# -- 2. a load checks them ------------------------------------------------------------------------

def test_a_state_saved_with_other_settings_is_refused_and_the_model_kept():
    need(EXCHANGE)
    run(config("ss-ref-straight"))
    m, snap = saved("ss-ref", channel_surface="land")
    m.finalize()
    n = SwatPlusBmi()
    n.initialize(config("ss-ref-loaded"))
    with pytest.raises(SettingsMismatch) as e:
        n.load_state(snap)
    assert 'channel_surface: the state "land", this run "swat"' in str(e.value)
    assert 'settings="state"' in str(e.value)
    assert "routing_fix" not in str(e.value) and "held_lateral" not in str(e.value)
    with pytest.raises(SettingsMismatch):
        n.set_state(_tar(snap))
    # the model goes on as it was: day 0, stock, the same run as one never asked to load
    assert n.get_current_time() == 0 and n.settings["channel_surface"] == "swat"
    finish(n)
    assert differences(RUNS / "ss-ref-straight", RUNS / "ss-ref-loaded") == []


def test_a_state_saved_with_the_same_settings_loads():
    need(EXCHANGE)
    run(config("ss-same-straight", channel_surface="land"))
    m, snap = saved("ss-same", channel_surface="land")
    m.finalize()
    n = SwatPlusBmi()
    n.initialize(config("ss-same-loaded", channel_surface="land"))
    n.load_state(snap)
    assert n.get_current_time() == DAY
    finish(n)
    assert differences(RUNS / "ss-same-straight", RUNS / "ss-same-loaded") == []


def test_told_to_it_goes_on_with_the_states_settings():
    need(EXCHANGE)
    run(config("ss-acc-straight", channel_surface="land"))
    m, snap = saved("ss-acc", channel_surface="land")
    m.finalize()
    n = SwatPlusBmi()
    n.initialize(config("ss-acc-loaded"))
    n.load_state(snap, settings="state")
    assert n.settings["channel_surface"] == "land"
    again = n.save_state(fresh("ss-acc-again"))
    assert run_settings.read(again)[0]["channel_surface"] == "land"
    finish(n)
    assert differences(RUNS / "ss-acc-straight", RUNS / "ss-acc-loaded") == []
    with pytest.raises(ValueError, match='settings is "config" or "state"'):
        SwatPlusBmi().load_state(snap, settings="mine")


# -- 3. a warm start keeps this run's settings ----------------------------------------------------

def test_a_warm_start_from_a_state_with_other_settings_is_refused():
    need(EXCHANGE)
    m, snap = saved("ss-warm", channel_surface="land")
    m.finalize()
    n = SwatPlusBmi()
    n.initialize(config("ss-warm-loaded"))
    for how in ("config", "state"):
        with pytest.raises(SettingsMismatch, match="a warm start keeps this run's settings"):
            n.load_state(snap, parameters="own", settings=how)
    assert n.get_current_time() == 0
    n.finalize()


# -- 4. a state saved before the record -----------------------------------------------------------

def test_an_old_state_reads_as_stock_for_every_setting():
    """No settings.toml: stock for every setting, with a warning. A stock run loads it; a run
    started otherwise is refused as for any difference."""
    need(EXCHANGE)
    run(config("ss-old-straight"))
    m, snap = saved("ss-old")
    m.finalize()
    (snap / "settings.toml").unlink()
    assert run_settings.read(snap) == (run_settings.STOCK, False)
    n = SwatPlusBmi()
    n.initialize(config("ss-old-land", channel_surface="land"))
    with pytest.warns(UserWarning, match="no record of its run settings.*stock SWAT\\+ for every setting"):
        with pytest.raises(SettingsMismatch, match='channel_surface: the state "swat", this run "land"'):
            n.load_state(snap)
    n.finalize()
    k = SwatPlusBmi()
    k.initialize(config("ss-old-loaded"))
    with pytest.warns(UserWarning, match="no record of its run settings"):
        k.load_state(snap)
    finish(k)
    assert differences(RUNS / "ss-old-straight", RUNS / "ss-old-loaded") == []


def test_an_old_state_run_otherwise_is_refused_by_swat_until_its_record_says_so():
    """A state saved with channel_surface "land" whose record is gone reads as stock, but its
    state.bin says otherwise: SWAT+ refuses it at the saved day. A record written into its folder
    saying "land" lets it load, and the run goes on as the unbroken one."""
    need(EXCHANGE)
    run(config("ss-lie-straight", channel_surface="land"))
    m, snap = saved("ss-lie", channel_surface="land")
    m.finalize()
    (snap / "settings.toml").unlink()
    n = SwatPlusBmi()
    n.initialize(config("ss-lie-loaded"))
    with pytest.warns(UserWarning, match="no record"):
        with pytest.raises(ExchangeError, match="channel_surface land, this run swat"):
            n.load_state(snap)
    (snap / "settings.toml").write_text('channel_surface = "land"\nrouting_fix = "none"\n')
    k = SwatPlusBmi()
    k.initialize(config("ss-lie-loaded"))
    k.load_state(snap, settings="state")
    finish(k)
    assert differences(RUNS / "ss-lie-straight", RUNS / "ss-lie-loaded") == []


def test_a_record_names_only_known_settings_and_values(tmp_path):
    (tmp_path / "settings.toml").write_text('routing_fix = "muskingum_daily"\n')
    got, recorded = run_settings.read(tmp_path)
    assert recorded and got == run_settings.STOCK | {"routing_fix": "muskingum_daily"}
    (tmp_path / "settings.toml").write_text('channel_surface = "lake"\n')
    with pytest.raises(ValueError, match='channel_surface is "swat" or "land"'):
        run_settings.read(tmp_path)
    (tmp_path / "settings.toml").write_text('snow = "on"\n')
    with pytest.raises(ValueError, match="snow is not a run setting"):
        run_settings.read(tmp_path)


def _tar(snap) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        tar.add(snap, arcname="state")
    return buf.getvalue()
