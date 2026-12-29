"""The run settings that change what SWAT+ computes, and their record with a saved state.

Each setting is a key of the TOML config (``SwatPlusBmi.initialize``), passed to SWAT+ as a
start option. A run keeps its settings through a save, a load and a branch: SWAT+ saves them in
``state.bin``, and swatplus-bmi writes them beside it as ``settings.toml``, a record a person or
a coupling (Basin Ledger's restart check) can read without starting SWAT+. A load compares the
state's record with the settings the loading run was started with and refuses a difference
unless told to go on with the state's (``SwatPlusBmi.load_state``, ``settings="state"``). SWAT+
then checks the same at the saved day, against what ``state.bin`` holds.

A state saved before swatplus-bmi kept this record (0.22 and before) has none: it reads as
stock for every setting. A record without a key, saved before that key existed, reads as stock
for it. Either way SWAT+ refuses the load if the state was in fact run otherwise; a record
written by hand into the state's folder, saying what it was run with, lets it load. A new
opt-in fix adds its key here (SWATPLUS_FIXES.md).
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

RECORD = "settings.toml"

# key: (stock value, {value: SWAT+ start option})
SETTINGS: dict[str, tuple[str, dict[str, str]]] = {
    "held_lateral": ("none", {"none": "--held-lateral=none", "swat": "--held-lateral=swat"}),
    "routing_fix": ("none", {"none": "--routing-fix=none",
                             "muskingum_daily": "--routing-fix=muskingum_daily"}),
    "channel_surface": ("swat", {"swat": "--channel-surface=swat", "land": "--channel-surface=land"}),
    "channel_routing": ("daily", {"daily": "--channel-routing=daily", "hourly": "--channel-routing=hourly"}),
}
STOCK = {k: stock for k, (stock, _) in SETTINGS.items()}


class SettingsMismatch(ValueError):
    """A saved state was run with other settings than the run loading it."""


def _check(key: str, value) -> str:
    if key not in SETTINGS:
        raise ValueError(f"{key} is not a run setting (one of {', '.join(SETTINGS)})")
    values = SETTINGS[key][1]
    if value not in values:
        raise ValueError(f"{key} is " + " or ".join(f'"{v}"' for v in values) + f", not {value!r}")
    return value


def from_config(cfg: dict) -> dict[str, str]:
    """The run settings a config asks for, stock where it says nothing."""
    return {k: _check(k, cfg.get(k, stock)) for k, stock in STOCK.items()}


def options(settings: dict[str, str]) -> tuple[str, ...]:
    """SWAT+'s start options for ``settings``: only those that aren't stock, so a stock run
    starts as it always has."""
    return tuple(SETTINGS[k][1][v] for k, v in settings.items() if v != STOCK[k])


def write(folder: str | os.PathLike, settings: dict[str, str], version: str) -> Path:
    path = Path(folder) / RECORD
    path.write_text(
        f"# The run settings that change what SWAT+ computes, as this state was saved with them\n"
        f"# (swatplus-bmi {version}). A load checks them against the loading run's: see\n"
        f"# SwatPlusBmi.load_state and SWATPLUS_FIXES.md. SWAT+ checks them against state.bin\n"
        f"# when it loads.\n"
        + "".join(f'{k} = "{settings[k]}"\n' for k in SETTINGS))
    return path


def read(folder: str | os.PathLike) -> tuple[dict[str, str], bool]:
    """A saved state's settings, and whether it has a record. With none (saved by 0.22 or before),
    every setting reads as stock; a key the record lacks (saved before that key) reads as stock."""
    path = Path(folder) / RECORD
    if not path.exists():
        return dict(STOCK), False
    saved = tomllib.loads(path.read_text())
    for k, v in saved.items():
        _check(k, v)
    return STOCK | saved, True


def differences(state: dict[str, str], run: dict[str, str]) -> list[str]:
    """One line per setting the state and the run differ in."""
    return [f'{k}: the state "{state[k]}", this run "{run[k]}"' for k in SETTINGS if state[k] != run[k]]
