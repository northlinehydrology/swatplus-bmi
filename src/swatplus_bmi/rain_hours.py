"""Hourly rain for ``channel_routing = "hourly"``: which hours of the day each day's rain fell in.

SWAT+ keeps its daily rain and everything it computes from it. The hours only say when a day's
surface runoff reaches the channels (README, Gotchas). ``write`` puts two files where SWAT+ finds
them:

- ``rain_hours.cli`` in the project folder, a title line and the path of the data file;
- the data file, one for all runs of a study: it can sit outside the project, so copies of the
  project (run folders, branches, calibration workers) don't copy it.
"""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import numpy as np

MAGIC = b"SWXRAINHOURS-1  "
INDEX = "rain_hours.cli"
HOURS = 24
_NAME = 50          # SWAT+'s length for a gage's file name


def gages(project: str | os.PathLike) -> list[str]:
    """The project's rain gages, in pcp.cli's order: their file names."""
    return [ln.split()[0] for ln in (Path(project) / "pcp.cli").read_text().splitlines()[2:] if ln.strip()]


def write(project: str | os.PathLike, start: dt.date, names: list[str], rain, data: str | os.PathLike | None = None
          ) -> Path:
    """Write hourly rain for a project; returns the data file's path.

    ``rain`` is (days, gages, 24), mm in each hour from midnight of SWAT+'s day, the first day
    being ``start``; ``names`` are the gages' file names as in pcp.cli. It has to hold every gage
    of the project and every day of the run. A day with no rain in it is all zeros: its surface
    runoff, if SWAT+ has any (snowmelt, runoff held from the day before), comes in evenly.
    ``data`` is where the data file goes; without it, ``rain_hours.bin`` in the project folder.
    """
    project = Path(project)
    if not (project / "file.cio").exists():
        raise FileNotFoundError(f"no file.cio in {project}")
    rain = np.asarray(rain)
    if rain.ndim != 3 or rain.shape[1:] != (len(names), HOURS) or not len(rain) or not names:
        raise ValueError(f"rain is (days, {len(names)} gages, {HOURS} hours), not {rain.shape}")
    if len(set(names)) != len(names):
        raise ValueError("a gage is named twice")
    long = [n for n in names if len(n.encode()) > _NAME or not n.strip()]
    if long:
        raise ValueError(f"a gage's name is 1 to {_NAME} characters: {long[0]!r}")
    lacking = [g for g in gages(project) if g not in names]
    if lacking:
        raise ValueError(f"no hourly rain for {len(lacking)} of the project's gages: {', '.join(lacking[:5])}")
    path = Path(data).resolve() if data is not None else project / "rain_hours.bin"
    index = "rain_hours.bin" if data is None else str(path)
    if len(index.encode()) > 1024:
        raise ValueError("the data file's path is over 1,024 characters")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    try:
        with open(part, "wb") as f:
            f.write(MAGIC)
            np.array([start.year, start.timetuple().tm_yday, len(rain), len(names)], "<i4").tofile(f)
            f.write(b"".join(n.encode().ljust(_NAME) for n in names))
            for day in range(0, len(rain), 366):        # a year at a time: rain can be a memory map
                block = np.asarray(rain[day:day + 366], "<f4")
                if not np.isfinite(block).all() or (block < 0).any():
                    raise ValueError("hourly rain is zero or more, with none missing")
                block.tofile(f)
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)
    (project / INDEX).write_text(f"{INDEX}: hourly rain's data file, for channel_routing = \"hourly\"\n{index}\n")
    return path
