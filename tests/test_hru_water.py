"""HRU water: percolation, evapotranspiration, potential ET and soil water (0.6.0); surface
runoff, lateral flow and snowmelt (0.20.0).

Read-only, one value per HRU on the hru grid, each the day just done: what
SWAT+ prints in hru_wb_day.txt as perc, et, pet, sw_final, surq_gen, latq and
snomlt. Percolation is the water leaving the bottom of the soil profile, what
a groundwater model takes as recharge cell by cell; runoff, lateral flow and
snowmelt are what a reach heat balance mixes from the land. Test projects: Osu_1hru (1 HRU, 14 years)
and Ames_sub1 (12 HRUs, one year, so the grid's order is checked against
SWAT+'s names).
"""

import numpy as np

from conftest import EXCHANGE, need, project
from swatplus_bmi import SwatPlusBmi
from test_reading import daily_table

PER_DAY = {"soil_water__percolation_volume_flux": ("perc", 86400000.0),
           "land_surface_water__evapotranspiration_volume_flux": ("et", 86400000.0),
           "land_surface_water__potential_evapotranspiration_volume_flux": ("pet", 86400000.0),
           "soil_water__depth": ("sw_final", 1000.0),            # to SWAT+'s mm
           "land_surface_water__runoff_volume_flux": ("surq_gen", 86400000.0),
           "soil_water__lateral_flow_volume_flux": ("latq", 86400000.0),
           "snowpack__melt_volume_flux": ("snomlt", 86400000.0)}


def read_every_day(name, dest, **kw):
    """Every HRU variable every day, in SWAT+'s units, and the run's hru_wb_day.txt."""
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project(name, dest, daily=True, **kw)))
    grid = m.get_var_grid("soil_water__percolation_volume_flux")
    n = m.get_grid_size(grid)
    names = list(m.get_grid_object_names(grid))
    got = {v: [] for v in PER_DAY}
    while m.get_current_time() < m.get_end_time():
        m.update()
        for v, (_, k) in PER_DAY.items():
            assert m.get_var_grid(v) == grid
            got[v].append(m.get_value(v, np.empty(n)) * k)
    run = m.run_dir
    m.finalize()
    return names, {v: np.array(a) for v, a in got.items()}, daily_table(run / "hru_wb_day.txt")


def check(names, got, wb):
    assert sorted(names) == sorted(wb)
    for v, (col, _) in PER_DAY.items():
        for i, h in enumerate(names):
            np.testing.assert_allclose(got[v][:, i], wb[h][col], rtol=5e-4, atol=5e-4, err_msg=f"{v} {h}")


def test_osu_hru_water_read_is_swats():
    names, got, wb = read_every_day("Osu_1hru", "Osu_1hru-hru-water")
    check(names, got, wb)
    for v in PER_DAY:
        assert got[v].max() > 0, v


def test_ames_hru_water_read_is_swats_hru_by_hru():
    names, got, wb = read_every_day("Ames_sub1", "Ames_sub1-hru-water", years=(1975, 1975))
    assert len(names) == 12
    check(names, got, wb)
    # the HRUs differ, so a mixed-up order would show
    assert len({tuple(got["soil_water__depth"][:, i].round(3)) for i in range(12)}) > 1


def test_new_reads_are_outputs_only():
    """The three 0.20.0 reads are outputs: SWAT+'s own runoff, lateral flow and melt, never set."""
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "Osu_1hru-hru-outputs-only", daily=True, years=(1990, 1990))))
    try:
        for v in ("land_surface_water__runoff_volume_flux", "soil_water__lateral_flow_volume_flux", "snowpack__melt_volume_flux"):
            assert v in m.get_output_var_names() and v not in m.get_input_var_names()
            assert m.get_var_units(v) == "m s-1"
    finally:
        m.finalize()
