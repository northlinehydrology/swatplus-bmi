"""The protocol between Python and a SWAT+ process in exchange mode.

SWAT+ is started with ``--exchange`` in its project folder. It sends a
catalog, then pauses before each day and answers commands on standard input.
Every reply line starts with ``@``. Lines that don't are SWAT+ console
messages (only seen where SWAT+ can't move them to ``exchange.log``) and are
appended to that log here.

Arrays cross as raw 8-byte reals in this machine's byte order, right after
the line that gives their length: SWAT+ sends ``@bin n`` and the values; for
an array going to SWAT+, the command gives the count, SWAT+ answers ``@send``
(or refuses with ``@error``, and then nothing is sent) and the bytes follow.
So a value crosses exactly as it is held, and an array costs a few system
calls whatever its length.

This module knows nothing about BMI; ``swatplus_bmi.bmi`` builds on it.
"""

from __future__ import annotations

import copy
import dataclasses
import filecmp
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from . import settings as run_settings

PROTOCOL = 6
RAN_HERE = "exchange.err"       # SWAT+'s standard error, in every folder swatplus-bmi has run it in


def clear_run_dir(run_dir: Path) -> None:
    """Remove a run folder so it can be made anew: only one swatplus-bmi has run SWAT+ in (RAN_HERE), or
    an empty one. Any other folder is refused with everything in it left alone."""
    if not run_dir.exists():
        return
    if not run_dir.is_dir() or (any(run_dir.iterdir()) and not (run_dir / RAN_HERE).exists()):
        raise FileExistsError(f"{run_dir} exists and swatplus-bmi didn't make it, so it isn't replaced: "
                              f"give another run folder, or remove it yourself")
    shutil.rmtree(run_dir)


def check_apart(path: Path, run_dir: Path) -> None:
    """Refuse a saved state's or a branch's folder inside the run folder: the run folder is copied into
    it, and is removed when the state is loaded."""
    if path.resolve().is_relative_to(run_dir.resolve()):
        raise ValueError(f"{path} is inside the run folder {run_dir}: keep it somewhere else")


def check_saved(path: Path) -> None:
    """Refuse a folder that isn't a whole saved state, before the run a load replaces is stopped and its folder
    removed."""
    for part in ("state.bin", "run/file.cio"):
        if not (path / part).is_file():
            raise FileNotFoundError(f"{path} isn't a saved state: it has no {part}")


def _wait_gone(pid: int, timeout: float | None) -> None:
    """Wait until the process pid has exited. A branch's replies can close before it has
    finished: at exit gfortran can close the reply pipe before SWAT+'s output files, and
    the last of SWAT+'s buffered writes, the average annual summaries among them, reach
    the files after that (seen on macOS runners: a comparison made when the replies
    closed found aquifer_aa.txt different from stock, and the file the same a moment later). A branch is never
    left a zombie (its parent ignores SIGCHLD, or it has gone to init), but one shown as
    a zombie on Linux counts as gone."""
    end = None if timeout is None else time.monotonic() + timeout
    stat = Path(f"/proc/{pid}/stat")
    while True:
        try:
            os.kill(pid, 0)
        except (ProcessLookupError, PermissionError):
            return
        try:
            if stat.read_text().rsplit(") ", 1)[1].startswith("Z"):
                return
        except (OSError, IndexError):
            pass
        if end is not None and time.monotonic() > end:
            raise TimeoutError(f"SWAT+ branch {pid} still running after {timeout} s")
        time.sleep(0.005)


class ExchangeError(RuntimeError):
    """SWAT+ refused a command or stopped unexpectedly."""


def _indices(name: str, indices) -> np.ndarray:
    """0-based indices as SWAT+ takes them: 1-based 4-byte integers."""
    i = np.asarray(indices).ravel()
    if not np.issubdtype(i.dtype, np.integer):
        whole = i.astype(np.int64)
        if (whole != i).any():
            raise TypeError(f"{name}: indices must be whole numbers")
        i = whole
    if i.size and (i.min() < 0 or i.max() >= 2**31 - 1):
        raise IndexError(f"{name}: indices must be 0 or more")
    return (i + 1).astype(np.int32)


@dataclasses.dataclass
class Grid:
    name: str
    names: list[str]
    x: np.ndarray        # longitude, degrees
    y: np.ndarray        # latitude, degrees
    area_ha: np.ndarray
    z: np.ndarray | None = None      # soil layers: mid-depth below the surface, m

    @property
    def size(self) -> int:
        return len(self.names)


@dataclasses.dataclass
class Variable:
    name: str
    grid: str
    role: str            # "in" (settable) or "out"
    units: str


# SWAT+'s printed unit labels (a generated variable's units are the ones printed under its column) as UDUNITS
# strings, which BMI's get_var_units gives: the labels UDUNITS can't read, and "tons", which it reads as the U.S.
# short ton (907.18474 kg) where SWAT+ means the metric tonne. kgN and kgP are kilograms of nitrogen and phosphorus,
# kg/ha_N and kg/ha_P kilograms of them per hectare; "----", "---" and "frac" are dimensionless. The values are
# unchanged. Every label 62.0.1's printed daily columns use is here or already a UDUNITS string (tests/test_units.py)
UDUNITS = {"kgha": "kg ha-1", "kg/ha_N": "kg ha-1", "kg/ha_P": "kg ha-1", "kgN": "kg", "kgP": "kg",
           "tons": "t", "tha": "t ha-1", "mj/m^2": "MJ m-2", "----": "1", "---": "1", "frac": "1"}


@dataclasses.dataclass
class Catalog:
    protocol: int
    model: str
    build: str           # hash of the swatplus-bmi sources the executable was built from
    start_year: int
    start_day: int       # day of year of the first simulated day
    days: int
    grids: dict[str, Grid]
    variables: dict[str, Variable]


# Components a warm start took from the saved state although the two start-ups differ
# (warm_start.csv's saved_over_own) on the projects and platforms tested, each read in SWAT+
# 62.0.1's source (docs/warm-start.md): a state that starts from a parameter, a value SWAT+
# recomputes before using it, or memory SWAT+ never sets (which ones show depends on the platform
# and build, so this part of the list is never complete). unreviewed_merges lists the others,
# for a person to read on a new project; nothing checks it automatically.
REVIEWED_MERGES = {
    "soil_module::soil_physical_properties%st": "a layer's water, started at ffc times its field capacity",
    "soil_module::soil_profile%sw": "the profile's water, the layers' sum",
    "output_landscape_module::output_waterbal%sw_init": "the printed balances' soil water at a period's start, set from sw",
    "soil_module::soil_physical_properties%hk": "swr_percmicro recomputes it from ul, fc and k before each use",
    "sd_channel_module::channel_rating_curve_parameters%ttime": "the routing step's working rating curves",
    "sd_channel_module::channel_rating_curve_parameters%flo_rate": "the routing step's working rating curves",
    "sd_channel_module::channel_rating_curve_parameters%vel": "the routing step's working rating curves",
    "water_allocation_module::water_transfer_data%ddown_days": "never set by SWAT+: uninitialized memory",
    "plant_data_module::pl_class": "never set by SWAT+: uninitialized memory",
    "plant_data_module::plts_bsn": "set only up to the basin's plant count: the rest is uninitialized memory",
    "water_allocation_module::water_treatment_use_data%lag_days": "never set by SWAT+: uninitialized memory",
    "soil_module::soilayer%bmix": "declared without a value, set only down to the mixing depth "
                                  "(docs/upstream-issue-bmix.md): the rest is uninitialized memory",
    # allocated (0:0) when the project has no such file, and never set: uninitialized memory
    "hydrograph_module::om_init_name": "allocated (0:0) without the file and never set: uninitialized memory",
    "water_allocation_module::om_treat_name": "allocated (0:0) without the file and never set: uninitialized memory",
    "water_allocation_module::om_use_name": "allocated (0:0) without the file and never set: uninitialized memory",
    "water_allocation_module::om_osrc_name": "allocated (0:0) without the file and never set: uninitialized memory",
    "constituent_mass_module::constituents%pests": "allocated (0:0) without the file and never set: uninitialized memory",
}


def merge_report(path: str | os.PathLike) -> dict[str, dict[str, int]]:
    """A warm start's report (warm_start.csv) as {component: {column: count}}."""
    import csv
    with open(path, newline="") as f:
        return {r["name"]: {k: int(v) for k, v in r.items() if k != "name"} for r in csv.DictReader(f)}


def unreviewed_merges(path: str | os.PathLike) -> dict[str, int]:
    """The components a warm start took from the saved state where the two start-ups differ that
    aren't in REVIEWED_MERGES, with their counts: a state that starts from a parameter, or a
    parameter SWAT+ changed after its start-up, which keeps the saved run's value."""
    return {name: r["saved_over_own"] for name, r in merge_report(path).items()
            if r["saved_over_own"] > 0 and name not in REVIEWED_MERGES}


class Exchange:
    """One SWAT+ process in exchange mode.

    ``days_done`` counts completed days. Between commands SWAT+ is paused
    before day ``days_done + 1`` (or has ended, once ``ended`` is true).
    """

    def __init__(self, executable: str | os.PathLike, run_dir: str | os.PathLike,
                 settings: dict[str, str] | None = None):
        """SWAT+ started in ``run_dir`` with the run ``settings`` (``swatplus_bmi.settings``;
        stock where None or silent)."""
        self.run_dir = Path(run_dir)
        self.executable = Path(executable)
        self.settings = run_settings.STOCK | (settings or {})
        self.options = run_settings.options(self.settings)
        options = self.options
        self.days_done = 0
        self.ended = False
        self.year = 0
        self.day_of_year = 0
        self.pid = None
        self._fifos = None
        self._log = self.run_dir / "exchange.log"
        self._err = open(self.run_dir / "exchange.err", "wb")
        self.proc = subprocess.Popen(
            [str(self.executable.resolve()), "--exchange", *options],
            cwd=self.run_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self._err)           # buffered: replies are read a line at a time, commands flushed
        self._in, self._out = self.proc.stdin, self.proc.stdout
        self.pid = self.proc.pid
        self.catalog = self._read_catalog()

    # -- low level ------------------------------------------------------

    def _send(self, line: str) -> None:
        self._write((line + "\n").encode())

    def _write(self, data: bytes) -> None:
        try:
            self._in.write(data)
            self._in.flush()
        except BrokenPipeError:
            raise ExchangeError(self._died("SWAT+ closed its input")) from None

    def _send_arrays(self, line: str, *arrays: np.ndarray) -> None:
        """A command with arrays to follow: the line, then, once SWAT+ answers @send,
        the arrays' bytes. A command SWAT+ refuses raises before any are sent."""
        self._send(line)
        self._expect("@send")
        self._write(b"".join(a.tobytes() for a in arrays))

    def _array(self) -> np.ndarray:
        """An array SWAT+ sends: @bin n, then n 8-byte reals."""
        rest = self._expect("@bin")
        n = int(rest[0])
        data = self._out.read(8 * n) if n else b""
        if len(data) != 8 * n:
            raise ExchangeError(self._died(f"SWAT+ stopped partway through {n} values"))
        return np.frombuffer(data, dtype=np.float64).copy()

    def _line(self) -> str:
        while True:
            raw = self._out.readline()
            if not raw:
                raise ExchangeError(self._died("SWAT+ stopped"))
            line = raw.decode(errors="replace").rstrip("\r\n")
            if line.startswith("@"):
                if line.startswith("@error"):
                    raise ExchangeError(line[len("@error"):].strip())
                return line
            with open(self._log, "a") as f:     # console message on a shared stdout
                f.write(line + "\n")

    def _expect(self, tag: str) -> list[str]:
        line = self._line()
        word, *rest = line.split()
        if word != tag:
            raise ExchangeError(f"expected {tag}, got: {line}")
        return rest

    def _died(self, what: str) -> str:
        code = self.proc.wait(timeout=30) if self.proc else "unknown: a branch"
        msg = f"{what} (exit code {code})"
        err = self.run_dir / "exchange.err"
        if err.exists() and err.stat().st_size:
            msg += ":\n" + err.read_text(errors="replace")[-2000:]
        elif self._log.exists():
            msg += "; last lines of exchange.log:\n" + "".join(
                self._log.read_text(errors="replace").splitlines(True)[-15:])
        return msg

    def _read_catalog(self) -> Catalog:
        grids: dict[str, Grid] = {}
        variables: dict[str, Variable] = {}
        info: dict[str, list[str]] = {}
        while True:
            word, *rest = self._line().split(maxsplit=1)
            rest = rest[0] if rest else ""
            if word == "@ready":
                break
            if word == "@grid":
                gname, n = rest.split()
                rows = []
                for _ in range(int(n)):
                    _, obj = self._line().split(maxsplit=1)
                    g, _i, name, *xyz = obj.split()
                    rows.append((name, *map(float, xyz)))
                col = lambda k: np.array([r[k] for r in rows], dtype=float)
                grids[gname] = Grid(gname, [r[0] for r in rows], col(1), col(2), col(3),
                                    col(4) if rows and len(rows[0]) > 4 else None)
            elif word == "@var":
                name, grid, role, units = rest.split(maxsplit=3)
                variables[name] = Variable(name, grid, role, UDUNITS.get(units, units))
            else:
                info[word] = rest.split()
        protocol = int(info["@hello"][1])
        if protocol != PROTOCOL:
            raise ExchangeError(f"SWAT+ speaks exchange protocol {protocol}, this wrapper {PROTOCOL}")
        self._paused()
        return Catalog(protocol=protocol, model=" ".join(info.get("@model", [])),
                       build=info["@build"][0],
                       start_year=int(info["@start"][0]), start_day=int(info["@start"][1]),
                       days=int(info["@days"][0]), grids=grids, variables=variables)

    def _paused(self) -> None:
        word, *rest = self._line().split()
        if word == "@paused":
            self.days_done, self.year, self.day_of_year = map(int, rest)
        elif word == "@ended":
            self.days_done = int(rest[0])
            self.ended = True
        else:
            raise ExchangeError(f"expected @paused or @ended, got: {word} {' '.join(rest)}")

    # -- commands -------------------------------------------------------

    def run(self, days: int = 1) -> None:
        """Run ``days`` days, then pause again (or end)."""
        if self.ended:
            raise ExchangeError("the simulation has ended")
        self._send(f"run {int(days)}")
        self._paused()

    def get(self, name: str) -> np.ndarray:
        """Every object's value on the variable's grid, in grid order."""
        self._send(f"get {name}")
        return self._array()

    def get_at(self, name: str, indices) -> np.ndarray:
        """The values at ``indices`` (0-based), in the order given; only those cross."""
        i = _indices(name, indices)
        self._send_arrays(f"geti {name} {len(i)}", i)
        return self._array()

    def echo(self, values) -> np.ndarray:
        """``values`` sent to SWAT+ and back as they are, NaN included: a check of the
        channel itself."""
        v = np.ascontiguousarray(values, dtype=np.float64).ravel()
        self._send_arrays(f"echo {len(v)}", v)
        return self._array()

    def set(self, name: str, index: int, value: float) -> None:
        """Set one value (0-based index) for the next day only. SWAT+ refuses, with an
        ExchangeError, a value it would not use as given."""
        v = float(value)
        if not np.isfinite(v):
            raise ExchangeError(f"{name}: a value must be a finite number, not {v}")
        self._send(f"set {name} {int(index) + 1} {v!r}")
        self._expect("@ok")

    def set_all(self, name: str, values) -> None:
        """Set every object on the variable's grid for the next day, in one command.
        All or nothing: if SWAT+ refuses any value, it keeps none."""
        v = np.ascontiguousarray(values, dtype=np.float64).ravel()
        if not np.isfinite(v).all():
            raise ExchangeError(f"{name}: values must be finite numbers")
        self._send_arrays(f"setv {name} {len(v)}", v)
        self._expect("@ok")

    def set_records(self, name: str, year: int, day: int, values) -> None:
        """Write weather records (SWAT+'s units converted from the variable's) for
        ``len(values)`` days from day ``day`` of ``year``, one row per day with a value
        for every gage in grid order. All or nothing, as for ``set_all``."""
        v = np.ascontiguousarray(values, dtype=np.float64)
        if v.ndim != 2:
            raise ValueError(f"{name}: values must be one row per day, one column per gage")
        if not np.isfinite(v).all():
            raise ExchangeError(f"{name}: values must be finite numbers")
        self._send_arrays(f"setr {name} {int(year)} {int(day)} {v.shape[0]} {v.shape[1]}", v)
        self._expect("@ok")

    def set_at(self, name: str, indices, values) -> None:
        """Set the objects at ``indices`` (0-based) for the next day, in one command;
        all or nothing, as for ``set_all``."""
        i = _indices(name, indices)
        v = np.ascontiguousarray(values, dtype=np.float64).ravel()
        if len(i) != len(v):
            raise ValueError(f"{name}: {len(i)} indices and {len(v)} values")
        if not np.isfinite(v).all():
            raise ExchangeError(f"{name}: values must be finite numbers")
        self._send_arrays(f"seti {name} {len(v)}", i, v)
        self._expect("@ok")

    def branch(self, run_dir: str | os.PathLike) -> "Exchange":
        """A copy of this paused SWAT+ process that goes on in ``run_dir``.

        SWAT+ writes out its buffers, the run folder is copied to
        ``run_dir``, and the process is duplicated with fork. Both copies
        are paused at the same point with the same state; each continues on
        its own and writes its own outputs. Refused, as for ``save_state``,
        when a file SWAT+ has open couldn't be carried.

        Windows has no fork, so there the state is saved and loaded in
        ``run_dir`` by a new process instead (``save_state``, ``load_state``):
        the same branch, slower to make.
        """
        if sys.platform == "win32":
            return self._branch_by_loading(run_dir)
        if self.ended:
            raise ExchangeError("the simulation has ended; nothing left to branch")
        new = Path(run_dir).resolve()
        check_apart(new, self.run_dir)
        if new.exists():
            raise FileExistsError(f"{new} already exists")
        self._send("flush")
        self._expect("@ok")
        shutil.copytree(self.run_dir, new, ignore=shutil.ignore_patterns("exchange.err"))
        fifo_dir = Path(tempfile.mkdtemp(prefix="swatplus-branch-"))
        f_in, f_out = fifo_dir / "commands", fifo_dir / "replies"
        os.mkfifo(f_in)
        os.mkfifo(f_out)
        q = lambda p: '"' + str(p).replace('"', '') + '"'
        self._send(f"branch {q(new)} {q(self.run_dir.resolve())} {q(f_in)} {q(f_out)}")
        try:
            pid = int(self._expect("@branched")[0])
        except ExchangeError:
            shutil.rmtree(new, ignore_errors=True)
            shutil.rmtree(fifo_dir, ignore_errors=True)
            raise

        b = copy.copy(self)
        b.run_dir, b.proc, b.pid, b._err = new, None, pid, None
        b._log = new / "exchange.log"
        b._fifos = fifo_dir
        b._in = open(f_in, "wb")                    # same order the branch opens them
        b._out = open(f_out, "rb")
        b._paused()
        return b

    def _branch_by_loading(self, run_dir: str | os.PathLike) -> "Exchange":
        new = Path(run_dir).resolve()
        check_apart(new, self.run_dir)
        if new.exists():
            raise FileExistsError(f"{new} already exists")
        with tempfile.TemporaryDirectory(prefix="swatplus-branch-") as tmp:
            saved = self.save_state(Path(tmp) / "state")
            return Exchange.load_state(self.executable, saved, new, self.settings)

    def save_state(self, path: str | os.PathLike) -> Path:
        """Save SWAT+'s state at this pause to the folder ``path``.

        The folder holds ``state.bin`` (every module variable, written by
        the generated serializer, and the values set for the next day) and
        ``run/``, a copy of the run folder with every output file complete
        up to this pause, and ``settings.toml``, the run settings it was started
        with (``swatplus_bmi.settings``). SWAT+ refuses to save when a file it has open
        couldn't be carried: one outside the run folder, or one it reads a
        day at a time (gwflow's chan_depth.gw and pond_div.gw).
        """
        if self.ended:
            raise ExchangeError("the simulation has ended; nothing left to save")
        out = Path(path).resolve()
        check_apart(out, self.run_dir)
        if out.exists():
            raise FileExistsError(f"{out} already exists")
        out.mkdir(parents=True)
        q = lambda p: '"' + str(p).replace('"', '') + '"'
        self._send(f"save {q(out / 'state.bin')} {q(self.run_dir.resolve())}")
        try:
            self._expect("@ok")
        except ExchangeError:
            shutil.rmtree(out, ignore_errors=True)
            raise
        shutil.copytree(self.run_dir, out / "run", ignore=shutil.ignore_patterns("exchange.err"))
        (out / "day").write_text(f"{self.days_done}\n")
        from . import __version__
        run_settings.write(out, self.settings, __version__)
        return out

    @classmethod
    def load_state(cls, executable, path: str | os.PathLike, run_dir: str | os.PathLike,
                   settings: dict[str, str] | None = None) -> "Exchange":
        """A new SWAT+ process in ``run_dir`` with the state saved in ``path``, started with the
        run ``settings`` the state was saved with: SWAT+ refuses the state at the saved day if
        ``state.bin`` holds others (``swatplus_bmi.settings``).

        ``run_dir`` becomes a copy of the saved run folder (``clear_run_dir``: it replaces only a
        folder swatplus-bmi has run SWAT+ in). SWAT+ starts
        there, runs forward to the saved day without computing it, reads the
        saved state over its own, and the saved output files are put back,
        so it carries on exactly as the saved run would have.
        """
        src = Path(path).resolve()
        run = Path(run_dir).resolve()
        check_saved(src)
        check_apart(src, run)
        clear_run_dir(run)
        shutil.copytree(src / "run", run)
        x = cls(executable, run, settings)
        q = lambda p: '"' + str(p).replace('"', '') + '"'
        x._send(f"load {q(src / 'state.bin')}")
        x._expect("@restore")
        for f in (src / "run").rglob("*"):          # put back the saved files SWAT+ rewrote at startup,
            if f.is_file() and f.name != "exchange.err":     # in out_path's folder too
                dest = run / f.relative_to(src / "run")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest)
        x._send("restored")
        x._paused()
        return x

    @classmethod
    def startup_state(cls, executable, path: str | os.PathLike,
                      settings: dict[str, str] | None = None) -> Path:
        """The state the run saved in ``path`` had right after its startup, as a saved state folder.

        Made once, by starting SWAT+ on a copy of the saved run folder's input files (the same
        build, so the same start-up) and saving at its first pause, and kept in ``path/startup``
        for the next warm start from ``path``. The saved run folder holds the inputs the saving
        run started from: SWAT+ doesn't write its inputs.
        """
        src = Path(path).resolve()
        out = src / "startup"
        if (out / "state.bin").exists() and (out / "day").read_text().strip() == "0":
            return out
        with tempfile.TemporaryDirectory(prefix="swatplus-startup-", dir=src) as tmp:
            run = Path(tmp) / "run"
            shutil.copytree(src / "run", run, ignore=shutil.ignore_patterns("exchange.err", "startup"))
            x = cls(executable, run, settings)
            try:
                made = x.save_state(Path(tmp) / "startup")
            finally:
                x.stop()
            try:
                os.replace(made, out)               # another process may have made it meanwhile
            except OSError:
                if not (out / "state.bin").exists():
                    raise
        return out

    def warm_start(self, path: str | os.PathLike, startup: str | os.PathLike) -> Path:
        """Carry on from the state saved in ``path`` with this run's own parameters.

        Only right after startup. ``startup`` is the state the saving run had right after its own
        startup (``startup_state``). SWAT+ runs forward to the saved day like a load, then merges
        the three states element by element: a value the saved run changed after its startup
        comes from the saved state, one it never changed from this run's startup, so this run's
        parameters and everything SWAT+ derived from them at startup stay (docs/warm-start.md).
        The saved run's output files come back, those it wrote after its startup; this run's
        input files stay. Returns the merge's report, ``warm_start.csv`` in the run folder.
        """
        if self.days_done != 0 or self.ended:
            raise ExchangeError("a warm start only right after startup, before the first day has run")
        src, base = Path(path).resolve(), Path(startup).resolve()
        report = self.run_dir.resolve() / "warm_start.csv"
        q = lambda p: '"' + str(p).replace('"', '') + '"'
        self._send(f"merge {q(src / 'state.bin')} {q(base / 'state.bin')} {q(report)}")
        self._expect("@restore")
        for f in (src / "run").rglob("*"):          # the saved run's outputs: what it wrote after startup
            if not f.is_file() or f.name == "exchange.err":
                continue
            rel = f.relative_to(src / "run")
            b = base / "run" / rel
            if b.is_file() and filecmp.cmp(f, b, shallow=False):
                continue
            dest = self.run_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest)
        self._send("restored")
        self._paused()
        return report

    def finish(self, timeout: float | None = None) -> int:
        """Let SWAT+ run to the end without pausing and complete its outputs."""
        if self.proc is not None and self.proc.poll() is not None:
            return self.proc.returncode
        self._send("finish")
        return self._wait(timeout)

    def stop(self, timeout: float | None = 30) -> int:
        """Stop SWAT+ where it is; its output files stay incomplete."""
        if self.proc is not None and self.proc.poll() is not None:
            return self.proc.returncode
        self._send("stop")
        self._expect("@bye")
        return self._wait(timeout)

    def _wait(self, timeout):
        # read anything left (console lines on a shared stdout) so SWAT+ never blocks on a full pipe
        while self._out.readline():
            pass
        if self.proc is not None:
            code = self.proc.wait(timeout=timeout)
        else:                    # a branch is not our child: wait for its process to go
            _wait_gone(self.pid, timeout)
            code = 0
        self._close()
        return code

    def _close(self):
        for f in (self._in, self._out, self._err):
            try:
                if f:
                    f.close()
            except OSError:
                pass
        if self._fifos is not None:
            shutil.rmtree(self._fifos, ignore_errors=True)
            self._fifos = None

    def __del__(self):
        try:
            if self.proc is not None and self.proc.poll() is None:
                self.proc.kill()
        except Exception:
            pass
