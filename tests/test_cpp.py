"""The C++ wrapper (cpp/) against the Python one and against stock SWAT+.

Both wrappers drive the same SWAT+ executable, so everything they give has to be the same: ``cpp/tests/bmi_script``
and ``script_in_python`` run one script of BMI calls and print every answer, doubles as their 64 bits, and the two
texts are compared whole. The output files are compared byte for byte, with stock SWAT+'s where nothing is set. The
failure tests run a stand-in for SWAT+ that misbehaves on purpose.

The library is built here with CMake into build/cpp-tests. Without cpp/ (a copy of tests/ alone, tools/check_wheel.py)
or on Windows, where the C++ wrapper doesn't run yet, these are skipped.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pytest

from conftest import (EXCHANGE, ROOT, STOCK, ames_light, differences, fresh, made, missing, need, project, refdata, run_stock)
from swatplus_bmi import SwatPlusBmi, rain_hours
from swatplus_bmi.bmi import GRID_ORDER
from swatplus_bmi.exchange import PROTOCOL, UDUNITS, ExchangeError
from swatplus_bmi.settings import SETTINGS
from test_channel_routing import GAGE, chain, rain_in
from test_setting import add_point_source

CPP = ROOT / "cpp"
BUILD = ROOT / "build" / "cpp-tests"
QOUT = "channel_exit_water_x-section__volume_flow_rate"
SHARE = "channel_water__outflow_taken_fraction"
PS = "point-source_water__volume_flow_rate"
RAIN = "atmosphere_water__precipitation_leq-volume_flux"

pytestmark = [pytest.mark.skipif(sys.platform == "win32", reason="the C++ wrapper runs on macOS and Linux"),
              pytest.mark.skipif(not CPP.is_dir(), reason="no cpp/ beside these tests")]


@pytest.fixture(scope="module")
def built():
    from swatplus_bmi.build import cmake
    if not any(shutil.which(c) for c in (os.environ.get("CXX", "c++"), "g++", "clang++")):
        missing("no C++ compiler")
    subprocess.run([cmake(), "-S", str(CPP), "-B", str(BUILD), "-DCMAKE_BUILD_TYPE=Release",
                    "-DCMAKE_CXX_FLAGS=-Werror", f"-DPython3_EXECUTABLE={sys.executable}"], check=True,
                   capture_output=True, text=True)
    r = subprocess.run([cmake(), "--build", str(BUILD), "-j", "4"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return BUILD


def bits(values) -> str:
    return " ".join("nan" if v != v else struct.pack(">d", v).hex() for v in map(float, values))


def value(word: str) -> float:
    return float("nan") if word == "nan" else struct.unpack(">d", bytes.fromhex(word))[0]


def config(run, name="config.toml", **keys):
    """A config beside the run folder, so it isn't among the run's files."""
    path = run.parent / f"{run.name}-{name}"
    keys = {"project": str(run), "executable": str(EXCHANGE)} | keys
    path.write_text("# a comment\n" + "".join(f'{k} = "{v}"   # another\n' for k, v in keys.items()))
    return path


def script_in_cpp(built, cfg, script, timeout=600):
    """(what it printed, what it said on standard error)"""
    path = cfg.with_suffix(".script")
    path.write_text(script)
    try:
        r = subprocess.run([str(built / "bmi_script"), str(cfg), str(path)], capture_output=True, text=True,
                           timeout=timeout)
    finally:
        path.unlink()
    assert r.returncode == 0, f"exit code {r.returncode}: {r.stderr[-2000:]}"
    return r.stdout, r.stderr


def script_in_python(cfg, script):
    """cpp/tests/bmi_script.cxx in Python, on SwatPlusBmi."""
    out = []
    m = SwatPlusBmi()
    models = [m]

    def folder(word):
        return re.sub("^@", str(models[0].run_dir), word)

    def get(name):
        return m.get_value(name, np.empty(m.get_grid_size(m.get_var_grid(name))))

    def info():
        ins, outs = m.get_input_var_names(), m.get_output_var_names()
        out.extend([f"component {m.get_component_name()}", f"items {m.get_input_item_count()} {m.get_output_item_count()}",
                    f"time {bits([m.get_start_time(), m.get_end_time(), m.get_time_step()])} {m.get_time_units()}"])
        out.extend(f"input {n}" for n in ins)
        for n in outs:
            assert m.get_var_type(n) == "float64"           # C++'s double
            out.append(f"output {n} {m.get_var_grid(n)} double {m.get_var_itemsize(n)} {m.get_var_nbytes(n)} "
                       f"{m.get_var_location(n)} {m.get_var_units(n)}")
        for g in range(max(m.get_var_grid(n) for n in outs) + 1):
            n = m.get_grid_size(g)
            kind = next(k for k, i in m._grid_ids.items() if i == g)
            out.append(f"grid {g} {kind} {m.get_grid_type(g)} {m.get_grid_rank(g)} {n} {m.get_grid_node_count(g)} "
                       f"{m.get_grid_edge_count(g)} {m.get_grid_face_count(g)}")
            out.append(f"x {bits(m.get_grid_x(g, np.empty(n)))}")
            out.append(f"y {bits(m.get_grid_y(g, np.empty(n)))}")
            if m.get_grid_rank(g) == 3:
                out.append(f"z {bits(m.get_grid_z(g, np.empty(n)))}")
            out.extend(f"object {o}" for o in m.get_grid_object_names(g))

    def call(line):
        nonlocal m
        word, *rest = line.split()
        name = rest[0] if rest else None
        if word == "info":
            info()
        elif word == "update":
            m.update()
        elif word == "until":
            m.update_until(float(name))
        elif word == "time":
            out.append(f"time {bits([m.get_current_time()])}")
        elif word == "getall":
            out.extend(f"{n} {bits(get(n))}" for n in m.get_output_var_names())
        elif word == "get":
            out.append(f"{name} {bits(get(name))}")
        elif word == "geti":
            i = np.array(rest[1:], dtype=int)
            out.append(f"{name} {bits(m.get_value_at_indices(name, np.empty(len(i)), i))}")
        elif word == "set":
            m.set_value(name, np.array([value(w) for w in rest[1:]]))
        elif word == "seti":
            m.set_value_at_indices(name, np.array(rest[1::2], dtype=int), np.array([value(w) for w in rest[2::2]]))
        elif word == "setback":
            for n in m.get_input_var_names():
                try:
                    m.set_value(n, get(n))
                except REFUSED:
                    out.append(f"refused setback {n}")
        elif word == "use":
            m = models[int(name)]
        elif word == "branch":
            models.append(m.branch(folder(name)))
        elif word == "save":
            m.save_state(folder(name))
        elif word == "load":
            m.load_state(folder(name), settings=(rest[1:] or ["config"])[0])
        elif word == "ptr":
            m.get_value_ptr(name)
        elif word == "finalize":
            m.finalize()
        elif word == "runtoend":
            m.run_to_end()
        else:
            raise AssertionError(line)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m.initialize(str(cfg))
        for line in script.splitlines():
            try:
                call(line)
            except REFUSED:
                out.append(f"refused {line}")
    return "\n".join(out) + "\n"


REFUSED = (ValueError, IndexError, KeyError, NotImplementedError, ExchangeError, FileExistsError, FileNotFoundError)


def same(cpp: str, python: str) -> None:
    """The two texts are equal; the first line that isn't, if not (a whole diff can be megabytes)."""
    a, b = cpp.splitlines(), python.splitlines()
    for k, (x, y) in enumerate(zip(a, b)):
        assert x[:300] == y[:300] and x == y, f"line {k + 1}: C++ {x[:200]!r}, Python {y[:200]!r}"
    assert len(a) == len(b)


def both(built, name, script, tag, *, daily=False, years=None, edit=None, **keys):
    """The script through each wrapper on its own copy of the project: (C++'s text, C++'s run, Python's run)."""
    need(EXCHANGE)
    a = project(name, f"cpp-{tag}-c", daily=daily, years=years, edit=edit)
    b = project(name, f"cpp-{tag}-py", daily=daily, years=years, edit=edit)
    ca, cb = config(a, **keys), config(b, **keys)
    text, _ = script_in_cpp(built, ca, script)
    same(text, script_in_python(cb, script))
    ca.unlink(), cb.unlink()
    return text, a, b


# -- the same as Python ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["Osu_1hru", "Ames_sub1"])
def test_model_variables_and_grids_are_the_same(built, name):
    text, *_ = both(built, name, "info\nfinalize\n", f"info-{name}", edit=ames_light if name == "Ames_sub1" else None)
    assert text.count("\noutput ") > 200 and text.count("\ninput ") > 10


@pytest.mark.parametrize("name, days", [("Osu_1hru", 120), ("Ames_sub1", 20)])
def test_every_variable_reads_the_same_every_day(built, name, days):
    text, a, b = both(built, name, "getall\n" + "update\ngetall\n" * days + "time\nfinalize\n", f"read-{name}",
                      edit=ames_light if name == "Ames_sub1" else None)
    assert "refused" not in text


def test_every_input_set_back_every_day_is_the_same(built):
    text, a, b = both(built, "Osu_1hru", "update\nsetback\n" * 60 + "getall\nfinalize\n", "setback",
                      edit=add_point_source)
    assert text.count(QOUT) == 1


def test_values_set_give_the_same_run(built):
    """Sets that change the run, to its end: every output file is the one the Python wrapper gives, and not stock's."""
    need(STOCK)
    lines = ["until 100"]
    for d in range(200):
        lines += [f"set {SHARE} {bits([0.1 + 0.8 * (d % 7) / 7])}", f"seti {PS} 0 {bits([0.001 * (1 + d % 5) / 3])}",
                  "update", f"get {QOUT}", f"geti {QOUT} 0 0"]
    text, a, b = both(built, "Osu_1hru", "\n".join(lines) + "\nruntoend\n", "set", daily=True, years=(2010, 2011),
                      edit=add_point_source)
    assert "refused" not in text
    assert (a / "success.fin").exists()
    assert differences(a, b) == []
    stock = project("Osu_1hru", "cpp-set-stock", daily=True, years=(2010, 2011), edit=add_point_source)
    run_stock(stock)
    assert differences(a, stock) != []


def test_the_same_calls_are_refused_and_the_run_goes_on(built):
    refused = ["get no_such_variable", f"geti {QOUT} 5", f"seti {SHARE} 1 {bits([0.5])}", f"set {QOUT} {bits([1.0])}",
               f"set {SHARE} {bits([1.5])}", f"set {SHARE} {bits([float('nan')])}", f"set {SHARE} {bits([float('inf')])}",
               f"ptr {QOUT}", "until 3.5", "until 2", "until 1e9", "until nan"]
    script = "until 5\n" + "\n".join(refused) + f"\nupdate\ntime\nget {QOUT}\nfinalize\n"
    text, *_ = both(built, "Osu_1hru", script, "refused")
    assert [x for x in text.splitlines() if x.startswith("refused")] == [f"refused {x}" for x in refused]
    assert text.splitlines()[-2] == f"time {bits([6])}"


def test_settings_reach_swat_the_same_way(built):
    """channel_surface changes Osu_1hru's outflow on wet days, so every day is read."""
    script = f"update\nget {QOUT}\n" * 400 + "finalize\n"
    land, stock = (both(built, "Osu_1hru", script, f"surface-{v}", channel_surface=v)[0] for v in ("land", "swat"))
    assert land != stock


def test_channels_routed_in_hours_are_the_same(built):
    """channel_routing = "hourly", with the project's hourly rain: the three channels' flows every day, and the files."""
    def edit(run):
        chain()(run)
        rain_hours.write(run, dt.date(2010, 1, 1), [GAGE], rain_in(15, 16, 17))

    script = f"update\nget {QOUT}\n" * 400 + "runtoend\n"
    got = {}
    for v in ("hourly", "daily"):
        got[v], a, b = both(built, "Osu_1hru", script, f"hours-{v}", daily=True, years=(2010, 2011), edit=edit,
                            channel_routing=v)
        assert (a / "success.fin").exists() and differences(a, b) == []
    assert got["hourly"] != got["daily"]


def test_tables_and_protocol_are_the_python_wrappers():
    """What the C++ holds a copy of: the units labels, the grid order, the settings and the protocol number."""
    source = {p.name: p.read_text() for p in (CPP / "src").iterdir()}
    table = re.search(r"units = \{(.*?)\n  \};", source["exchange.cxx"], re.S)[1]
    assert dict(re.findall(r'\{"([^"]+)", "([^"]+)"\}', table)) == UDUNITS
    order = re.search(r"kGridOrder = \{(.*?)\};", source["swatplus_bmi.cxx"], re.S)[1]
    assert re.findall(r'"(\w+)"', order) == GRID_ORDER
    settings = re.findall(r'\{"(\w+)", "(\w+)", "([^"]+)", \{([^}]+)\}\}', source["settings.cxx"])
    assert {k: (stock, {v: option + v for v in re.findall(r'"(\w+)"', values)})
            for k, stock, option, values in settings} == SETTINGS
    assert re.search(r"kProtocol = (\d+);", source["exchange.hxx"])[1] == str(PROTOCOL)


# -- branches and saved states ---------------------------------------------------------------------------------------

def beside(run, *names):
    """The folders a script calls @-<name>, cleaned up after the test."""
    return [fresh(f"{run.name}-{n}") for n in names]


def script_on(built, tag, script, name="Osu_1hru", python=False, edit=None, folders=(), years=(2010, 2012), **keys):
    """The script through one wrapper on a new copy of the project: (text, standard error, run folder)."""
    run = project(name, f"cpp-{tag}", daily=True, years=years, edit=edit)
    beside(run, *folders)
    cfg = config(run, **keys)
    out = (script_in_python(cfg, script), "") if python else script_in_cpp(built, cfg, script)
    cfg.unlink()
    return *out, run


@pytest.fixture(scope="module")
def stock_run():
    need(STOCK, EXCHANGE)
    stock = project("Osu_1hru", "cpp-snap-stock", daily=True, years=(2010, 2012))
    run_stock(stock)
    return stock


@pytest.mark.parametrize("day", [0, 365, 1095])
def test_a_branch_and_its_parent_both_go_on_as_stock(built, stock_run, day):
    """In turn, so a file they shared would show. The last day too."""
    turns = "use 0\nupdate\nuse 1\nupdate\n" * min(200, 1096 - day)
    out, err, run = script_on(built, f"branch{day}", f"until {day}\nbranch @-b\n" + "use 1\ntime\n" + turns +
                              "use 0\nuntil 1096\nfinalize\nuse 1\nuntil 1096\nfinalize\n", folders=["b"])
    assert (out, err) == (f"time {bits([day])}\n", "")
    branch = run.with_name(run.name + "-b")
    assert (branch / "success.fin").exists()
    assert differences(stock_run, run) == [] and differences(stock_run, branch) == []


def test_a_branch_of_a_branch_goes_on_without_the_others(built, stock_run):
    """The first is finalized partway and the second at its end, before the third has run its last years."""
    out, err, run = script_on(built, "branch2", "until 100\nbranch @-b\nfinalize\nuse 1\nuntil 500\nbranch @-c\n"
                              "runtoend\nuse 2\nuntil 600\nruntoend\n",
                              folders=["b", "c"])
    assert (out, err) == ("", "")
    for k in "bc":
        assert differences(stock_run, run.with_name(f"{run.name}-{k}")) == [], k


@pytest.mark.parametrize("day", [0, 365, 1095])
@pytest.mark.parametrize("saver, loader", [("c++", "c++"), ("c++", "python"), ("python", "c++")])
def test_a_saved_state_goes_on_as_stock_in_either_wrapper(built, stock_run, saver, loader, day):
    tag = f"state-{saver[0]}{loader[0]}{day}"
    _, err, first = script_on(built, tag, f"until {day}\nsave @-s\nruntoend\n", python=saver == "python", folders=["s"])
    state = first.with_name(first.name + "-s")
    out, err2, then = script_on(built, tag + "-on", f"until 7\nload {state}\ntime\nruntoend\n", python=loader == "python")
    assert (out, err, err2) == (f"time {bits([day])}\n", "", "")
    assert differences(stock_run, first) == [] and differences(stock_run, then) == []


def test_a_saved_state_has_the_same_files_from_either_wrapper(built):
    states = []
    for python in (False, True):
        *_, run = script_on(built, f"record-{python}", "until 30\nsave @-s\nfinalize\n", python=python, folders=["s"],
                            channel_surface="land")
        states.append(run.with_name(run.name + "-s"))
    c, py = states
    assert {p.relative_to(c) for p in c.rglob("*")} == {p.relative_to(py) for p in py.rglob("*")}
    for name in ("settings.toml", "day"):
        assert (c / name).read_text() == (py / name).read_text(), name
    assert differences(c / "run", py / "run") == []


def test_every_value_is_the_same_after_a_branch_and_a_load(built):
    """What is set for the next day goes with a state: a set made before the snapshot goes in after it. Compared with
    the Python wrapper after each step, and every copy with the first."""
    day = f"set {SHARE} {bits([0.3])}\nseti {PS} 0 {bits([0.002])}\n"
    script = ("until 50\n" + day + "branch @-b\nsave @-s\nupdate\ngetall\nuse 1\nupdate\ngetall\nload @-s\nupdate\n"
              "getall\n" + day + "update\ngetall\nfinalize\nuse 0\n" + day + "update\ngetall\nfinalize\n")
    need(EXCHANGE)
    for k in ("c", "py"):
        fresh(f"cpp-values-{k}-b"), fresh(f"cpp-values-{k}-s")
    text, *_ = both(built, "Osu_1hru", script, "values", edit=add_point_source)
    assert "refused" not in text
    lines = text.splitlines()
    n = len(lines) // 5
    first, branch, loaded, second, first_second = (lines[k * n:(k + 1) * n] for k in range(5))
    assert first == branch == loaded != second and second == first_second


def test_snapshots_are_refused_as_in_python_and_the_run_goes_on(built, stock_run):
    """A folder that is there already or is inside the run folder, and a state that isn't one."""
    refused = ["branch @-s", "save @-s", "branch @/b", "save @/s", "load @-none", "load @-s/run", "load @-s mine"]
    script = "until 20\nsave @-s\n" + "\n".join(refused) + "\ntime\nruntoend\n"
    texts = []
    for python in (False, True):
        out, err, run = script_on(built, f"snap-refused-{python}", script, python=python, folders=["s"])
        texts.append(out)
        assert python or err.count("is inside the run folder") == 2
        assert not (run / "b").exists() and not (run / "s").exists()
        assert differences(stock_run, run) == []
    assert texts[0] == texts[1] == "".join(f"refused {r}\n" for r in refused) + f"time {bits([20])}\n"


def test_a_state_inside_the_run_folder_isnt_deleted_by_loading_it(built, stock_run):
    *_, run = script_on(built, "within", "until 20\nsave @-s\nfinalize\n", folders=["s"])
    state = run.with_name(run.name + "-s")
    run = project("Osu_1hru", "cpp-within-on", daily=True, years=(2010, 2012))
    shutil.copytree(state, run / "states" / "s")
    cfg = config(run)
    out, err = script_in_cpp(built, cfg, "until 3\nload @/states/s\nruntoend\n")
    cfg.unlink()
    assert out == "refused load @/states/s\n" and "is inside the run folder" in err
    assert (run / "states" / "s" / "state.bin").exists()
    shutil.rmtree(run / "states")
    assert differences(stock_run, run) == []


def test_a_path_swat_cant_be_given_is_refused_and_the_run_goes_on(built):
    """SWAT+ reads a path in quotes, up to 1024 characters. A state there is refused before the run is stopped."""
    *_, run = script_on(built, "quote", "until 20\nsave @-s\nfinalize\n", folders=["s"])
    quoted = made(run.with_name('cpp-a"quote'))
    shutil.copytree(run.with_name(run.name + "-s"), quoted, dirs_exist_ok=True)
    out, err, _ = script_on(built, "quote-on", f"until 3\nload {quoted}\nbranch {quoted}2\nsave {quoted}2\nupdate\ntime\n")
    assert out == f"refused load {quoted}\nrefused branch {quoted}2\nrefused save {quoted}2\ntime {bits([4])}\n"
    assert err.count("SWAT+ can't be given this path") == 3


def test_a_process_is_seen_to_end_however_it_is_caught(built):
    """A branch isn't our child, so its end is looked for. Linux can end it with its /proc file open here."""
    r = subprocess.run([str(built / "process_end")], capture_output=True, text=True, timeout=300)
    assert (r.returncode, r.stdout) == (0, "0 of 6000 not seen to end\n"), r.stderr


def test_nothing_is_left_to_branch_or_save_at_the_end(built):
    ends = "until 1096\nbranch @-b\nsave @-s\nfinalize\n"
    out, err, run = script_on(built, "ended", ends, folders=["b", "s"])
    assert out == "refused branch @-b\nrefused save @-s\n"
    assert "nothing left to branch" in err and "nothing left to save" in err
    assert not any(run.with_name(f"{run.name}-{k}").exists() for k in "bs") and (run / "success.fin").exists()


def test_a_state_saved_with_other_settings_is_loaded_only_when_told_to(built):
    """As tests/test_state_settings.py has it for the Python wrapper."""
    *_, land = script_on(built, "set-land", "until 40\nsave @-s\nruntoend\n", folders=["s"], channel_surface="land")
    state = land.with_name(land.name + "-s")
    out, err, run = script_on(built, "set-stock", f"until 3\nload {state}\ntime\nload {state} state\ntime\nsave @-t\n"
                              f"branch @-b\nuse 1\nsave @-u\nfinalize\nuse 0\nruntoend\n", folders=["t", "b", "u"])
    assert out == f"refused load {state}\ntime {bits([3])}\ntime {bits([40])}\n"
    assert 'channel_surface: the state "land", this run "swat"' in err and "routing_fix" not in err
    assert differences(land, run) == []
    for k in "tu":                                  # the settings stay with the run and its branch
        assert 'channel_surface = "land"' in (run.with_name(f"{run.name}-{k}") / "settings.toml").read_text()

    (state / "settings.toml").unlink()              # reads as stock, and SWAT+ finds it isn't
    out, err, run = script_on(built, "set-old", f"load {state}\ntime\nfinalize\n")
    assert out == f"refused load {state}\nrefused time\n"
    assert "no record of its run settings" in err and "channel_surface land, this run swat" in err


def test_a_state_from_another_build_is_refused(built):
    *_, run = script_on(built, "build", "until 5\nsave @-s\nfinalize\n", folders=["s"])
    state = run.with_name(run.name + "-s")
    data = bytearray((state / "state.bin").read_bytes())
    data[16:32] = b"0" * 16                         # the build digest
    (state / "state.bin").write_bytes(bytes(data))
    out, err, run = script_on(built, "build-on", f"load {state}\ntime\nfinalize\n")
    assert out == f"refused load {state}\nrefused time\n" and "different build" in err


# -- the same as stock SWAT+ -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("script", ["update\n" * 730, "update\ngetall\n" * 200 + "until 730\n", "runtoend\n"],
                         ids=["stepped", "read", "run-to-end"])
def test_with_nothing_set_the_output_is_stock(built, script):
    need(STOCK, EXCHANGE)
    stock = project("Osu_1hru", "cpp-stock", daily=True, years=(2010, 2011))
    run_stock(stock)
    run = project("Osu_1hru", "cpp-stepped", daily=True, years=(2010, 2011))
    cfg = config(run)
    text, _ = script_in_cpp(built, cfg, script + "finalize\n")
    cfg.unlink()
    assert "refused" not in text
    assert (run / "success.fin").exists()
    assert differences(stock, run) == []


def test_run_dir_is_a_copy_and_the_project_is_untouched(built):
    need(EXCHANGE)
    src = project("Osu_1hru", "cpp-source")
    before = project("Osu_1hru", "cpp-source-before")
    run = fresh("cpp-copy")
    cfg = config(src, run_dir=run.name)
    script_in_cpp(built, cfg, "until 10\nfinalize\n")
    (run / "left over").write_text("from an earlier run")
    script_in_cpp(built, cfg, "until 10\nfinalize\n")
    cfg.unlink()
    assert (run / "exchange.log").exists() and not (run / "left over").exists()
    assert differences(before, src) == [] and not (src / "exchange.log").exists()


def test_run_folders_can_be_kept_inside_the_project(built):
    need(EXCHANGE)
    src = project("Osu_1hru", "cpp-inside")
    for run in "abb":
        cfg = config(src, run_dir=f"{src.name}/runs/{run}")
        out, err = script_in_cpp(built, cfg, "until 2\nfinalize\n")
        cfg.unlink()
        assert (out, err) == ("", "")
    assert (src / "runs" / "b" / "file.cio").exists() and not (src / "runs" / "b" / "runs" / "a").exists()


def test_loaded_as_a_framework_loads_it(built):
    """Through dlopen and bmi::Bmi alone, two models at once, one of them destroyed without Finalize; and the library's
    own functions for what bmi::Bmi has none for: a grid's name and objects, a branch, and saving and loading."""
    need(EXCHANGE)
    runs = [project("Osu_1hru", f"cpp-load-{k}", years=(2010, 2010)) for k in "ab"]
    beside(runs[0], "branch", "state")
    library = next(p for p in BUILD.glob("libswatplusbmi.*") if p.suffix in (".dylib", ".so"))
    r = subprocess.run([str(built / "load_library"), str(library), *map(str, runs), QOUT], capture_output=True,
                       text=True, timeout=120, env={**os.environ, "SWATPLUS_EXCHANGE": str(EXCHANGE)})
    assert (r.returncode, r.stdout) == (0, "cha\ncha01\n365 days\n"), r.stderr
    assert (runs[0] / "success.fin").exists()
    assert differences(runs[0], runs[0].with_name("cpp-load-a-branch")) == []


@pytest.mark.parametrize("name", ["Osu_1hru", "Ames_sub1"])
def test_csdms_conformance(built, name):
    """CSDMS's bmi-tester, every stage, on the C++ wrapper itself."""
    need(EXCHANGE)
    pytest.importorskip("bmi_tester")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "bmi_conformance.py"), str(refdata() / name), "--cpp",
                        str(built)], capture_output=True, text=True, timeout=900,
                       env={**os.environ, "SWATPLUS_EXCHANGE": str(EXCHANGE)})
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert "every stage, C++" in r.stdout and r.stdout.count(" passed") == 4, r.stdout[-4000:]


def passby(built, *args) -> tuple[float, ...]:
    r = subprocess.run([str(built / "passby"), *map(str, args)], capture_output=True, text=True, timeout=120,
                       env={**os.environ, "SWATPLUS_EXCHANGE": str(EXCHANGE)})
    assert r.returncode == 0, r.stderr
    return tuple(map(float, re.fullmatch(
        r"(\S+) days: took (\S+) m3 of (\S+) m3 wanted, at most (\S+) m3/s in a day\n"
        r"cut back on (\S+) days; (\S+) days ended below the pass-by flow with water taken\n", r.stdout).groups()))


@pytest.mark.parametrize("pass_by, demand", [("0.001", "0.002"), ("0.0001", "0.0002"), ("0", "0.0002")])
def test_example_intake(built, pass_by, demand):
    """It takes no more than it wants on any day, a rising river's among them (a share of the flow set from the day
    before would), and going by today's flow it never leaves the reach below the pass-by flow."""
    need(EXCHANGE)
    run, copy = (project("Osu_1hru", f"cpp-passby{n}", years=(2010, 2011)) for n in ("", "-untouched"))
    yesterday = passby(built, run, pass_by, demand)
    today = passby(built, run, pass_by, demand, copy)
    for days, took, wanted, most, cut, _ in (yesterday, today):
        assert days == 730 and 0 < took < wanted and 0 < cut < days
        assert 0 < most <= float(demand) * (1 + 1e-5)      # printed to six digits
    assert today[-1] == 0
    assert (yesterday[-1] > 0) == (float(pass_by) > 0)     # a river that drops overnight
    assert today[1] > yesterday[1]


def test_example_needs_a_copy_of_its_own(built):
    run = project("Osu_1hru", "cpp-passby", years=(2010, 2011))
    r = subprocess.run([str(built / "passby"), str(run), "0.001", "0.002", f"{run}/."], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 2 and "has to be another folder" in r.stderr


# -- configs ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, says", [
    ('project = "nowhere"\n', "no file.cio in"),
    ('run_dir = "x"\n', "names no project"),
    ('project = "{run}"\nrun_dir = "{run}"\n', "it can't be the project folder or hold it"),
    ('project = "{run}"\nrun_dir = "."\n', "it can't be the project folder or hold it"),
    ('project = "{run}"\nrun_dir = "{run}-before"\n', "swatplus-bmi didn't make it"),
    ('project = "{run}"\nrouting_fix = "yes"\n', 'routing_fix is "none" or "muskingum_daily", not "yes"'),
    ('project = "{run}"\n[[parameter]]\nname = "cn2"\n', "line 2: parameter changes are made by the Python wrapper"),
    ('project = {run}\n', "line 1: project must be a string in quotes"),
    ('project = "{run}\n', "no closing quote"),
    ('project = "{run}" x\n', "unexpected text after the value: x"),
    ('project = "a"\nproject = "b"\n', "line 2: project is given twice"),
    ('project = "{run}"\nexecutable = "missing"\n', "the SWAT+ exchange executable isn't there"),
])
def test_a_config_that_cant_be_followed_is_refused_before_anything_runs(built, text, says):
    run = project("Osu_1hru", "cpp-config")
    before = project("Osu_1hru", "cpp-config-before")
    cfg = run.parent / "cpp-config.toml"
    cfg.write_text(text.replace("{run}", str(run)))
    out, err = script_in_cpp(built, cfg, "")
    cfg.unlink()
    assert out == "refused initialize\n" and says in err
    assert differences(before, run) == [] and not (run / "exchange.log").exists()


# -- a SWAT+ that misbehaves -----------------------------------------------------------------------------------------

FAKE = """#!{python}
import os, struct, sys, time
def say(*lines):
    for x in lines: os.write(1, (x + "\\n").encode())
def line():
    out = b""
    while not out.endswith(b"\\n"):
        c = os.read(0, 1)
        if not c:
            open("input closed", "w").close()
            sys.exit(3)
        out += c
    return out.decode().strip()
def start(protocol=6, build="{build}"):
    say(f"@hello swatplus-exchange {{protocol}}", "@model fake", f"@build {{build}}", "@start 2012 366", "@days 10",
        "@grid cha 2", "@obj cha 1 a 1.0E+00 2.0E+00 3.0E+00", "@obj cha 2 b 1.5E+00 NaN 3.0E+00",
        "@grid rec 0", "@var q cha in m3 s-1", "@var none rec out m", "@ready", "@paused 0 2012 366")
{body}
"""


def fake(built, tmp_path, body, script="", timeout=60):
    from swatplus_bmi.bmi import sources_hash
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "file.cio").write_text("")
    exe = tmp_path / "fake"
    exe.write_text(FAKE.format(python=sys.executable, build=sources_hash(), body=body))
    exe.chmod(0o755)
    cfg = tmp_path / "c.toml"
    cfg.write_text("project = 'project'\nexecutable = 'fake'\n")
    return script_in_cpp(built, cfg, script, timeout)


def test_a_fake_works_when_it_behaves(built, tmp_path):
    """Console lines go to exchange.log, a grid with no objects is left out, and a leap year's last day is right."""
    out, err = fake(built, tmp_path, "say('starting up')\nstart()\nline()\nsay('a message')\n"
                    "os.write(1, b'@bin 2\\n' + struct.pack('=2d', 1.5, float('nan')))\nline()\nsay('@bye')\n",
                    "info\nget q\nfinalize\n")
    assert err == "" and "none" not in out
    assert "days since 2012-12-31 00:00:00" in out and out.endswith(f"q {bits([1.5, float('nan')])}\n")
    assert (tmp_path / "project" / "exchange.log").read_text() == "starting up\na message\n"


@pytest.mark.parametrize("body, script, says", [
    ("start(protocol=5)", "", "speaks exchange protocol 5, this wrapper 6"),
    ("start(build='0' * 32)", "", "was built from other swatplus-bmi sources"),
    ("say('@error exchange mode does not run with soft or hard calibration')\nsys.exit(2)", "",
     "does not run with soft or hard calibration"),
    ("sys.stderr.write('no such file: soils.sol')\nsys.exit(7)", "", "SWAT+ stopped (exit code 7):\nno such file: soils.sol"),
    ("say('Error reading plants.plt')\nsys.exit(1)", "", "the end of exchange.log:\nError reading plants.plt"),
    ("start()\nline()\nos.kill(os.getpid(), 9)", "update\n", "SWAT+ stopped (exit code -9)"),
    ("start()\nline()\nos.write(1, b'@bin 2\\n12345678')\nsys.exit(4)", "get q\n", "partway through 2 values (exit code 4)"),
    ("start()\nline()\nsay('@bin 3')\ntime.sleep(60)", "get q\n", "sent 3 values where 2 were due"),
    ("start()\nline()\nsay('@ok')\ntime.sleep(60)", "update\n", "expected @paused or @ended, got: @ok"),
])
def test_a_swat_that_goes_wrong_is_reported(built, tmp_path, body, script, says):
    start = time.monotonic()
    out, err = fake(built, tmp_path, body, script)
    assert out == f"refused {script.strip() or 'initialize'}\n" and says in err
    assert time.monotonic() - start < 20                        # the process left behind isn't waited for


def test_writing_to_a_swat_that_is_gone_doesnt_end_the_program(built, tmp_path):
    """No SIGPIPE: each call is an exception, and the program goes on."""
    out, err = fake(built, tmp_path, "start()\nline()\nsys.exit(9)", "update\nupdate\nget q\nfinalize\ntime\n")
    assert out == "".join(f"refused {c}\n" for c in ("update", "update", "get q", "finalize", "time"))
    assert "exit code 9" in err


def test_swat_stops_when_the_program_driving_it_is_gone(built, tmp_path):
    fake(built, tmp_path, "start()\nwhile True: line()", "crash\n")
    end = time.monotonic() + 10
    while not (tmp_path / "project" / "input closed").exists():
        assert time.monotonic() < end, "SWAT+ is still waiting"
        time.sleep(0.05)


BRANCH = """import shlex, subprocess
start()
assert line() == "flush"
say("@ok")
_, new, old, commands, replies = shlex.split(line())
code = "import os, sys, time; new, commands, replies = sys.argv[1:]\\n" + CHILD
say("@branched %d" % subprocess.Popen([sys.executable, "-c", code, new, commands, replies], start_new_session=True).pid)
signal = __import__("signal"); signal.signal(signal.SIGCHLD, signal.SIG_IGN)
while True:
    if line() == "stop": say("@bye"); break
    say("@paused 1 2013 1")
"""


@pytest.mark.parametrize("child, says", [
    ("open(new + '/exchange.err', 'w').write('no such folder'); sys.exit(4)", "didn't start: the branch ended as it started\nno such folder"),
    ("f = open(commands); sys.exit(4)", "didn't start: the branch ended as it started"),
    ("f = open(commands); g = open(replies, 'w'); sys.exit(4)", "didn't start: the branch ended as it started"),
    ("f = open(commands); g = open(replies, 'w'); g.write('@pau'); g.close()", "didn't start: SWAT+ stopped"),
])
def test_a_branch_that_ends_as_it_starts_is_reported(built, tmp_path, monkeypatch, child, says):
    """It isn't waited for, its folder and pipes are gone, and the run it was made from goes on."""
    (tmp_path / "tmp").mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    began = time.monotonic()
    out, err = fake(built, tmp_path, f"CHILD = {child!r}\n" + BRANCH, "branch @-b\nupdate\ntime\nfinalize\n")
    assert out == f"refused branch @-b\ntime {bits([1])}\n" and says in err
    assert time.monotonic() - began < 20
    assert not (tmp_path / "project-b").exists() and list((tmp_path / "tmp").iterdir()) == []


def test_a_slow_branch_is_waited_for(built, tmp_path, monkeypatch):
    (tmp_path / "tmp").mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    child = ("time.sleep(1); f = open(commands); time.sleep(1); g = open(replies, 'w'); time.sleep(1)\n"
             "g.write('@paused 0 2012 366\\n'); g.flush(); f.readline(); g.write('@paused 1 2013 1\\n'); g.flush()\n"
             "f.readline(); g.write('@bye\\n')")
    out, err = fake(built, tmp_path, f"CHILD = {child!r}\n" + BRANCH,
                    "branch @-b\nuse 1\nupdate\ntime\nfinalize\nuse 0\nfinalize\n")
    assert (out, err) == (f"time {bits([1])}\n", "")
    assert (tmp_path / "project-b").exists() and list((tmp_path / "tmp").iterdir()) == []


def running_in(folder) -> list[str]:
    """The processes whose working folder it is."""
    if sys.platform == "darwin":
        r = subprocess.run(["lsof", "-a", "-d", "cwd", "-t", "--", str(folder)], capture_output=True, text=True)
        return r.stdout.split()
    found = []
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if os.readlink(p / "cwd") == str(folder):
                found.append(p.name)
        except OSError:         # gone, or another user's
            pass
    return found


def test_a_branch_is_waited_for_when_it_is_finalized(built, tmp_path):
    """SWAT+ writes the last of its files after its replies have closed."""
    child = ("f = open(commands); g = open(replies, 'w'); g.write('@paused 0 2012 366\\n'); g.flush(); f.readline()\n"
             "g.write('@bye\\n'); g.close(); time.sleep(1); open(new + '/last file', 'w')")
    out, err = fake(built, tmp_path, f"CHILD = {child!r}\n" + BRANCH, "branch @-b\nuse 1\nfinalize\n")
    assert (out, err) == ("", "") and (tmp_path / "project-b" / "last file").exists()


@pytest.mark.parametrize("end", ["use 1\nfinalize\n", "", "crash\n"], ids=["finalized", "destroyed", "crashed"])
def test_a_branch_ends_with_its_model_or_the_program(built, end):
    """No SWAT+ is left running, however the program lets go of it: closing its pipes ends it."""
    began = time.monotonic()
    *_, run = script_on(built, "let-go", "until 10\nbranch @-b\n" + end, folders=["b"])
    assert time.monotonic() - began < 8             # a model that is destroyed waits 10 s at most
    until = time.monotonic() + 10
    while left := running_in(run.with_name(run.name + "-b")):
        assert end == "crash\n" and time.monotonic() < until, left      # the others have waited for it
        time.sleep(0.05)


def test_an_executable_that_cant_run_is_reported(built, tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "file.cio").write_text("")
    (tmp_path / "exe").write_text("not a program")
    cfg = tmp_path / "c.toml"
    cfg.write_text("project = 'p'\nexecutable = 'exe'\n")
    out, err = script_in_cpp(built, cfg, "")
    assert out == "refused initialize\n" and "can't run" in err and "ermission denied" in err
