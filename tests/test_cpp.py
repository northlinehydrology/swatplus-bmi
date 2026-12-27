"""The C++ wrapper (cpp/) against the Python one and against stock SWAT+.

Both wrappers drive the same SWAT+ executable, so everything they give has to be the same: ``cpp/tests/bmi_script``
and ``script_in_python`` run one script of BMI calls and print every answer, doubles as their 64 bits, and the two
texts are compared whole. The output files are compared byte for byte, with stock SWAT+'s where nothing is set. The
failure tests run a stand-in for SWAT+ that misbehaves on purpose.

The library is built here with CMake into build/cpp-tests. Without cpp/ (a copy of tests/ alone, tools/check_wheel.py)
or on Windows, where the C++ wrapper doesn't run yet, these are skipped.
"""

from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
import sys
import time
import warnings

import numpy as np
import pytest

from conftest import (EXCHANGE, ROOT, STOCK, ames_light, differences, fresh, missing, need, project, refdata, run_stock)
from swatplus_bmi import SwatPlusBmi
from swatplus_bmi.bmi import GRID_ORDER
from swatplus_bmi.exchange import PROTOCOL, UDUNITS, ExchangeError
from swatplus_bmi.settings import SETTINGS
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
            out.append(f"grid {g} {m.get_grid_type(g)} {m.get_grid_rank(g)} {n} {m.get_grid_node_count(g)} "
                       f"{m.get_grid_edge_count(g)} {m.get_grid_face_count(g)}")
            out.append(f"x {bits(m.get_grid_x(g, np.empty(n)))}")
            out.append(f"y {bits(m.get_grid_y(g, np.empty(n)))}")
            if m.get_grid_rank(g) == 3:
                out.append(f"z {bits(m.get_grid_z(g, np.empty(n)))}")
            out.extend(f"object {o}" for o in m.get_grid_object_names(g))

    def call(line):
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


REFUSED = (ValueError, IndexError, KeyError, NotImplementedError, ExchangeError)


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


def test_tables_and_protocol_are_the_python_wrappers():
    """What the C++ holds a copy of: the units labels, the grid order, the settings and the protocol number."""
    source = {p.name: p.read_text() for p in (CPP / "src").iterdir()}
    table = re.search(r"units = \{(.*?)\n  \};", source["exchange.cxx"], re.S)[1]
    assert dict(re.findall(r'\{"([^"]+)", "([^"]+)"\}', table)) == UDUNITS
    order = re.search(r"kGridOrder = \{(.*?)\};", source["swatplus_bmi.cxx"], re.S)[1]
    assert re.findall(r'"(\w+)"', order) == GRID_ORDER
    settings = re.findall(r'\{"(\w+)", "(\w+)", "([^"]+)", \{([^}]+)\}\}', source["config.cxx"])
    assert {k: (stock, {v: option + v for v in re.findall(r'"(\w+)"', values)})
            for k, stock, option, values in settings} == SETTINGS
    assert re.search(r"kProtocol = (\d+);", source["exchange.hxx"])[1] == str(PROTOCOL)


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
    """Through dlopen and bmi::Bmi alone, two models at once, one of them destroyed without Finalize; and the names of
    a grid's objects, which bmi::Bmi has no function for."""
    need(EXCHANGE)
    runs = [project("Osu_1hru", f"cpp-load-{k}", years=(2010, 2010)) for k in "ab"]
    library = next(p for p in BUILD.glob("libswatplusbmi.*") if p.suffix in (".dylib", ".so"))
    r = subprocess.run([str(built / "load_library"), str(library), *map(str, runs), QOUT], capture_output=True,
                       text=True, timeout=120, env={**os.environ, "SWATPLUS_EXCHANGE": str(EXCHANGE)})
    assert (r.returncode, r.stdout) == (0, "cha01\n365 days\n"), r.stderr
    assert (runs[0] / "success.fin").exists()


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


def test_an_executable_that_cant_run_is_reported(built, tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "file.cio").write_text("")
    (tmp_path / "exe").write_text("not a program")
    cfg = tmp_path / "c.toml"
    cfg.write_text("project = 'p'\nexecutable = 'exe'\n")
    out, err = script_in_cpp(built, cfg, "")
    assert out == "refused initialize\n" and "can't run" in err and "ermission denied" in err
