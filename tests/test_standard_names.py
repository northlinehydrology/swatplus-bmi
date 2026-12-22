"""Every variable's CSDMS Standard Name status is in docs/standard-names.md, and right.

The catalog SWAT+ sends at startup is the whole list: BMI leaves out a variable whose grid has no
objects in the project, so the names are read from the catalog of a run with the salt module on (every
species there). A curated name passes the CSN grammar, the table lists exactly the curated names with
their direction and units, and each row's status says whether the name is in the CSDMS registry, pinned
in tests/data/csdms_names.txt. The generated reads (`<file>:<column>`, SWAT+'s own names) are not CSN
names; they're checked as a class.
"""

import re
from pathlib import Path

import pytest

from conftest import EXCHANGE, need, project
from salts import with_salts_channel
from swatplus_bmi import SwatPlusBmi

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "standard-names.md"
REGISTRY = Path(__file__).parent / "data" / "csdms_names.txt"

# the CSN grammar (csdms/standard_names): object, `__`, quantity; `_` joins words, no `__` inside either part
CSN = re.compile(r"^[a-z]([a-zA-Z0-9~-]|_(?!_))*(__)[a-z0-9]([a-z0-9~-]|_(?!_))*[a-z0-9]$")
GENERATED = re.compile(r"^[a-z_]+:[A-Za-z0-9_]+$")


def registry() -> set[str]:
    return {n.strip() for n in REGISTRY.read_text().splitlines() if n.strip()}


def table() -> dict[str, dict[str, str]]:
    """The rows of the table in docs/standard-names.md, by BMI name."""
    rows = {}
    head = None
    for line in DOC.read_text().splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if head is None:
            head = cells
            continue
        if set(cells[0]) <= set("-: "):
            continue
        row = dict(zip(head, cells))
        name = row["BMI name"].strip("`")
        assert name not in rows, f"{name} is in the table twice"
        rows[name] = row
    return rows


@pytest.fixture(scope="module")
def catalog():
    need(EXCHANGE)
    m = SwatPlusBmi()
    m.initialize(str(project("Osu_1hru", "standard-names", years=(2000, 2000), edit=with_salts_channel)))
    try:
        cat = m._x.catalog.variables
        names = set(m.get_input_var_names()) | set(m.get_output_var_names())
    finally:
        m.finalize()
    assert names <= set(cat)            # BMI gives a subset of the catalog
    return cat


def test_registry_is_the_pinned_one():
    names = registry()
    assert len(names) == 3066
    assert all(CSN.match(n) for n in names)


def test_curated_names_pass_the_grammar(catalog):
    curated = [n for n in catalog if ":" not in n]
    assert curated
    assert [n for n in curated if not CSN.match(n)] == []


def test_generated_reads_are_swats_names(catalog):
    generated = [n for n in catalog if ":" in n]
    assert len(generated) > 300
    assert [n for n in generated if not GENERATED.match(n)] == []


def test_table_lists_every_curated_name(catalog):
    curated = {n for n in catalog if ":" not in n}
    rows = table()
    assert sorted(set(rows) - curated) == []        # in the table, not in the catalog
    assert sorted(curated - set(rows)) == []        # in the catalog, not in the table


def test_table_direction_and_units(catalog):
    for name, row in table().items():
        v = catalog[name]
        assert row["in/out"] == ("in and out" if v.role == "in" else "out"), name
        assert row["units"] == v.units, name


def test_status_matches_the_registry():
    reg = registry()
    for name, row in table().items():
        assert row["status"] == ("registry" if name in reg else "new"), name
        close = row["closest registry name"].strip("`")
        if row["status"] == "registry":
            assert close == "", name
        elif close:
            assert close in reg, (name, close)
