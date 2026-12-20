"""Every variable's units are a UDUNITS string, as BMI's get_var_units asks.

The generated variables carry the labels SWAT+ prints under its columns; exchange.UDUNITS writes the ones UDUNITS
can't read, and "tons" (the U.S. short ton to UDUNITS, the metric tonne to SWAT+), as UDUNITS strings. Osu_1hru
prints every daily record 62.0.1 has, so its catalog holds every label. Units are checked with gimli.units, which
bmi-tester's unit checks use.
"""

import pytest

from conftest import EXCHANGE, need, project
from swatplus_bmi import SwatPlusBmi
from swatplus_bmi.exchange import UDUNITS

units = pytest.importorskip("gimli").units


def test_translations_are_udunits():
    for label, udunits in UDUNITS.items():
        assert udunits in units, (label, udunits)
    # SWAT+'s tons are metric: 1000 kg, not the short ton UDUNITS takes "tons" to be
    assert units[UDUNITS["tons"]].to(units["kg"])(1.0) == pytest.approx(1000.0)
    assert units[UDUNITS["tha"]].to(units["kg ha-1"])(1.0) == pytest.approx(1000.0)


def test_every_variable_has_udunits_units():
    need(EXCHANGE)
    run = project("Osu_1hru", "units", years=(2000, 2000))
    m = SwatPlusBmi()
    m.initialize(str(run))
    try:
        names = set(m.get_input_var_names()) | set(m.get_output_var_names())
        bad = {n: m.get_var_units(n) for n in names if m.get_var_units(n) not in units}
        labels = {m.get_var_units(n) for n in names}
    finally:
        m.finalize()
    assert not bad
    assert not set(UDUNITS) & labels            # no SWAT+ label left untranslated
    assert len(names) > 400                     # the generated columns are there
