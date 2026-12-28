"""What swatplus-bmi deletes: only folders it made.

``run_dir`` is made anew by every initialize and ``load_state`` remakes the run folder, so a folder named by mistake
must be refused before anything in it is touched. Every case runs on its own copy of Osu_1hru.
"""

from __future__ import annotations

import shutil

import pytest

from conftest import EXCHANGE, need, refdata
from swatplus_bmi import SwatPlusBmi
from swatplus_bmi.exchange import Exchange


@pytest.fixture
def home(tmp_path):
    """A folder with a project, a config's place, and something else the user keeps there."""
    need(EXCHANGE)
    shutil.copytree(refdata() / "Osu_1hru", tmp_path / "proj")
    (tmp_path / "notes.txt").write_text("mine")
    return tmp_path


def files(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def model(home, run_dir, executable=EXCHANGE):
    (home / "c.toml").write_text(f"project = 'proj'\nrun_dir = '{run_dir}'\nexecutable = '{executable}'\n")
    m = SwatPlusBmi()
    m.initialize(str(home / "c.toml"))
    return m


@pytest.mark.parametrize("run_dir", ["proj", ".", "proj/.", "proj/../proj"])
def test_a_run_dir_that_is_or_holds_the_project_is_refused(home, run_dir):
    (home / "c.toml").touch()
    before = files(home)
    with pytest.raises(ValueError, match="the project folder"):
        model(home, run_dir)
    after = files(home)
    assert {k: v for k, v in after.items() if k.name != "c.toml"} == \
           {k: v for k, v in before.items() if k.name != "c.toml"}


def test_a_folder_swatplus_bmi_didnt_make_is_refused(home):
    """A typo that names some other folder: nothing in it is lost."""
    (home / "results").mkdir()
    (home / "results" / "year.csv").write_text("1,2")
    with pytest.raises(FileExistsError, match="swatplus-bmi didn't make it"):
        model(home, "results")
    assert (home / "results" / "year.csv").read_text() == "1,2"


def test_a_run_folder_is_replaced_and_an_empty_one_used(home):
    (home / "run").mkdir()
    model(home, "run").finalize()
    (home / "run" / "left over").write_text("")
    model(home, "run").finalize()
    assert not (home / "run" / "left over").exists() and (home / "run" / "file.cio").exists()


def test_a_start_that_failed_can_be_tried_again(home):
    (home / "not swat").write_text("")
    with pytest.raises(Exception):
        model(home, "run", executable="not swat")
    model(home, "run").finalize()


def test_run_folders_inside_the_project_arent_copied_into_themselves(home):
    for run in ("proj/runs/a", "proj/runs/b", "proj/runs/b"):
        model(home, run).finalize()
    b = home / "proj" / "runs" / "b"
    assert (b / "file.cio").exists() and not (b / "runs" / "b").exists()


def test_a_state_inside_the_run_folder_isnt_deleted_by_loading_it(home):
    m = model(home, "run")
    m.update_until(5)
    m.save_state(home / "state")
    shutil.copytree(home / "state", home / "run" / "state")
    with pytest.raises(ValueError, match="inside the run folder"):
        m.load_state(home / "run" / "state")
    assert files(home / "run" / "state") == files(home / "state")
    m.update()                                      # the run it would have replaced goes on
    assert m.get_current_time() == 6
    with pytest.raises(ValueError, match="inside the run folder"):
        Exchange.load_state(EXCHANGE, home / "run" / "state", home / "run")
    m.finalize()


def test_saving_or_branching_into_the_run_folder_is_refused(home):
    m = model(home, "run")
    m.update_until(5)
    with pytest.raises(ValueError, match="inside the run folder"):
        m.save_state(home / "run" / "state")
    with pytest.raises(ValueError, match="inside the run folder"):
        m.branch(home / "run" / "branch")
    assert not (home / "run" / "state").exists() and not (home / "run" / "branch").exists()
    m.update()
    m.finalize()


@pytest.mark.parametrize("left", [(), ("state.bin",), ("run",)], ids=["nothing", "no run folder", "no state.bin"])
def test_loading_what_isnt_a_saved_state_leaves_the_run_alone(home, left):
    """A mistyped path, or a state only partly there: the run folder, here the project itself, was deleted before the
    state was looked for (0.29 and before). Refused, and the run goes on."""
    m = SwatPlusBmi()
    m.initialize(str(home / "proj"))
    m.update_until(5)
    state = home / "state"
    if left:
        m.save_state(state)
        for p in state.iterdir():
            if p.name not in left:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
    before = set(files(home / "proj"))
    with pytest.raises(FileNotFoundError, match="isn't a saved state"):
        m.load_state(state)
    assert set(files(home / "proj")) == before
    m.update()
    assert m.get_current_time() == 6
    m.finalize()
