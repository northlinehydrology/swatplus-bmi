"""The drift test for a warm start with new parameters (docs/warm-start.md).

How far a warm start with one year of warm-up lands from a fresh run with the full warm-up,
both with the new parameters. Four runs, two at a time:

- saved: the saving run, ``--saved``'s config from ``--start`` to ``--save``, saved there;
- fresh: ``--new``'s config from ``--start`` to ``--end``, the reference (the full warm-up);
- warm: ``--new``'s config, warm-started from the saved state on ``--save`` (load_state with
  parameters="own"), to ``--end``;
- short: ``--new``'s config started fresh on ``--save``, to ``--end``: the same years as warm,
  with no warm start.

Each config is a swatplus-bmi TOML (``project``, ``[[parameter]]`` rows, ``routing_fix``...);
its ``run_dir`` is ignored. Every run gets its own copy of the project with time.sim set to
its days. Each day the runner reads the basin's storages (soil, aquifer, snow, channels,
reservoirs; mm over the HRUs' area), its evapotranspiration and the flows of ``--channels``.
It writes one .npz per run and drift.json, and prints the tables in docs/warm-start.md.

    python tools/warm_start_drift.py --saved p0.toml --new p1.toml --start 2010-10-01 \\
        --save 2012-10-01 --end 2014-09-30 --work /scratch/drift --channels cha1029,cha0295
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
import time
import tomllib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

SOIL = "soil_water__depth"                       # m, per HRU
SNOW = "snowpack__liquid-equivalent_depth"       # m, per HRU
ET = "land_surface_water__evapotranspiration_volume_flux"     # m s-1, per HRU
AQU = "aquifer_water__volume"                    # m3, per aquifer
CHA = "channel_water__volume"                    # m3, per channel
RES = "reservoir_water__volume"                  # m3, per reservoir
FLOW = "channel_exit_water_x-section__volume_flow_rate"      # m3 s-1, per channel
LAYER = ("soil_layer_water__depth", "soil_layer_water__field-capacity_depth",
         "soil_layer_water__saturated_depth")   # m, per HRU layer


def set_days(project: Path, first: dt.date, last: dt.date) -> None:
    p = project / "time.sim"
    lines = p.read_text().splitlines()
    f = lines[2].split()
    f[:4] = [str(first.timetuple().tm_yday), str(first.year), str(last.timetuple().tm_yday), str(last.year)]
    lines[2] = "".join(f"{v:>10}" for v in f)
    p.write_text("\n".join(lines) + "\n")


def hru_area(project: Path) -> np.ndarray:
    rows = (project / "hru.con").read_text().splitlines()
    head = rows[1].split()
    return np.array([float(r.split()[head.index("area")]) for r in rows[2:] if r.strip()]) * 1e4   # ha -> m2


def config(cfg: Path, project: Path, run_dir: Path, out: Path) -> Path:
    """``cfg`` with ``project`` and ``run_dir`` replaced."""
    src = tomllib.loads(cfg.read_text())
    lines = [f"project = '{project}'", f"run_dir = '{run_dir}'"]
    for k, v in src.items():
        if k in ("project", "run_dir") or isinstance(v, (list, dict)):
            continue
        lines.append(f"{k} = {json.dumps(v)}")
    for p in src.get("parameter", []):
        lines.append("[[parameter]]")
        lines += [f"{k} = {json.dumps(v)}" for k, v in p.items()]
    out.write_text("\n".join(lines) + "\n")
    return out


def get(m, name):
    return m.get_value(name, np.empty(m.get_var_nbytes(name) // 8))


def run(job: dict) -> dict:
    """One run in its own process: job has name, cfg, project, first, last, and save or warm."""
    from swatplus_bmi import SwatPlusBmi
    work = Path(job["work"])
    name, first, last = job["name"], dt.date.fromisoformat(job["first"]), dt.date.fromisoformat(job["last"])
    if (work / f"{name}.json").exists():                # done before: --resume
        return json.loads((work / f"{name}.json").read_text())
    proj = work / "projects" / name
    if proj.exists():
        shutil.rmtree(proj)
    shutil.copytree(Path(job["project"]), proj, ignore=shutil.ignore_patterns("*.txt", "*.csv", "*.out"))
    set_days(proj, first, last)
    area = hru_area(proj)
    total = area.sum()
    cfg = config(Path(job["cfg"]), proj, work / "runs" / name, work / f"{name}.toml")
    t0 = time.time()
    m = SwatPlusBmi()
    m.initialize(str(cfg))
    info = {"name": name, "startup_s": time.time() - t0}
    if job.get("warm"):
        t0 = time.time()
        report = m.load_state(job["warm"], parameters="own")
        info["warm_start_s"] = time.time() - t0
        shutil.copy(report, work / f"{name}_report.csv")
        st, fc, ul = (get(m, v) * 1000 for v in LAYER)
        info["layers"] = int(st.size)
        info["above_fc"] = int((st > fc + 1e-6).sum())
        info["above_ul"] = int((st > ul + 1e-6).sum())
        info["excess_over_fc_mm"] = float(np.clip(st - fc, 0, None).sum())
    rows = {k: [] for k in ("day", "soil", "snow", "aquifer", "channels", "reservoirs", "et")}
    flows = []
    chan = list(m.get_grid_object_names(m.get_var_grid(FLOW)))
    pick = [chan.index(c) for c in job["channels"]]
    has_res = RES in m.get_output_var_names()
    t0 = time.time()

    def record():
        day = first + dt.timedelta(days=int(m.get_current_time()))      # the day about to run
        rows["day"].append(day.toordinal())
        rows["soil"].append(float(get(m, SOIL) @ area) / total * 1000)
        rows["snow"].append(float(get(m, SNOW) @ area) / total * 1000)
        rows["aquifer"].append(float(get(m, AQU).sum()) / total * 1000)
        rows["channels"].append(float(get(m, CHA).sum()) / total * 1000)
        rows["reservoirs"].append(float(get(m, RES).sum()) / total * 1000 if has_res else 0.0)
        rows["et"].append(float(get(m, ET) @ area) / total * 1000 * 86400)   # the day just run, mm
        flows.append(get(m, FLOW)[pick].copy())

    record()
    stop = job.get("save_day")
    while m.get_current_time() < m.get_end_time():
        if stop is not None and m.get_current_time() == stop:
            break
        m.update()
        record()
    info["run_s"] = time.time() - t0
    info["days"] = int(m.get_current_time())
    if stop is not None:
        m.save_state(work / "state")
        m.finalize()
    else:
        m.finalize()
    np.savez(work / f"{name}.npz", flows=np.array(flows), flow_channels=np.array(job["channels"]),
             **{k: np.array(v) for k, v in rows.items()})
    shutil.rmtree(proj, ignore_errors=True)
    (work / f"{name}.json").write_text(json.dumps(info))
    return info


def storage(d):
    return d["soil"] + d["snow"] + d["aquifer"] + d["channels"] + d["reservoirs"]


def compare(work: Path, save: dt.date, end: dt.date, channels: list[str]) -> dict:
    """The warm and short runs against the fresh one."""
    runs = {n: dict(np.load(work / f"{n}.npz")) for n in ("fresh", "warm", "short")}
    ref = runs["fresh"]
    marks = [dt.date(y, 10, 1) for y in range(save.year, end.year + 1)] + [end + dt.timedelta(days=1)]
    out = {"storage_mm": {}, "flow": {}}
    for n in ("warm", "short"):
        r = runs[n]
        common, ia, ib = np.intersect1d(ref["day"], r["day"], return_indices=True)
        tab = {}
        for mark in marks:
            k = np.searchsorted(common, mark.toordinal())
            if k >= len(common) or common[k] != mark.toordinal():
                continue
            a, b = ia[k], ib[k]
            tab[mark.isoformat()] = {c: float(r[c][b] - ref[c][a])
                                     for c in ("soil", "snow", "aquifer", "channels", "reservoirs")}
            tab[mark.isoformat()]["total"] = float(storage(r)[b] - storage(ref)[a])
        out["storage_mm"][n] = tab
        # flows by water year after the save: the day just run is the row's day - 1
        fl = {}
        for wy in range(save.year + 1, end.year + 1):
            lo, hi = dt.date(wy - 1, 10, 2).toordinal(), dt.date(wy, 10, 1).toordinal()
            sel = (common >= lo) & (common <= hi)
            if sel.sum() < 360:
                continue
            per = {}
            for j, c in enumerate(channels):
                q0, q1 = ref["flows"][ia[sel], j], r["flows"][ib[sel], j]
                per[c] = {"volume_diff_pct": float(100 * (q1.sum() - q0.sum()) / q0.sum()),
                          "nse_vs_fresh": float(1 - ((q1 - q0) ** 2).sum() / ((q0 - q0.mean()) ** 2).sum()),
                          "max_abs_diff_pct_of_mean": float(100 * np.abs(q1 - q0).max() / q0.mean())}
            et0, et1 = ref["et"][ia[sel]], r["et"][ib[sel]]
            fl[f"WY{wy}"] = {"channels": per, "et_diff_mm": float(et1.sum() - et0.sum())}
        out["flow"][n] = fl
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--saved", type=Path, required=True)
    ap.add_argument("--new", type=Path, required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--save", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--channels", required=True)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--compare-only", action="store_true")
    a = ap.parse_args()
    start, save, end = (dt.date.fromisoformat(x) for x in (a.start, a.save, a.end))
    chans = a.channels.split(",")
    work = a.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    proj = lambda cfg: str((cfg.parent / tomllib.loads(cfg.read_text())["project"]).resolve())
    common = {"work": str(work), "channels": chans, "last": end.isoformat()}
    if not a.compare_only:
        if not (work / "saved.json").exists():
            for n in ("state", "saved.json", "warm.json"):
                if (work / n).exists():
                    (shutil.rmtree if (work / n).is_dir() else Path.unlink)(work / n)
        first = [dict(common, name="saved", cfg=str(a.saved.resolve()), project=proj(a.saved), first=start.isoformat(),
                      save_day=(save - start).days),
                 dict(common, name="fresh", cfg=str(a.new.resolve()), project=proj(a.new), first=start.isoformat())]
        second = [dict(common, name="warm", cfg=str(a.new.resolve()), project=proj(a.new), first=start.isoformat(),
                       warm=str(work / "state")),
                  dict(common, name="short", cfg=str(a.new.resolve()), project=proj(a.new), first=save.isoformat())]
        infos = []
        with ProcessPoolExecutor(max_workers=a.jobs) as ex:
            for batch in (first, second):
                for info in ex.map(run, batch):
                    print(json.dumps(info), flush=True)
                    infos.append(info)
        (work / "runs.json").write_text(json.dumps(infos, indent=1))
    res = compare(work, save, end, chans)
    (work / "drift.json").write_text(json.dumps(res, indent=1))
    for n, tab in res["storage_mm"].items():
        print(f"\n{n} - fresh, basin storage (mm), at the start of the day")
        print("| day | soil | snow | aquifer | channels | reservoirs | total |\n|---|---|---|---|---|---|---|")
        for day, v in tab.items():
            print(f"| {day} | " + " | ".join(f"{v[c]:+.1f}" for c in
                                           ("soil", "snow", "aquifer", "channels", "reservoirs", "total")) + " |")
    for n, fl in res["flow"].items():
        print(f"\n{n} against fresh, flows by water year")
        print("| water year | channel | volume | NSE | largest daily difference, % of mean |\n|---|---|---|---|---|")
        for wy, v in fl.items():
            for c, s in v["channels"].items():
                print(f"| {wy} | {c} | {s['volume_diff_pct']:+.2f}% | {s['nse_vs_fresh']:.4f} | "
                      f"{s['max_abs_diff_pct_of_mean']:.1f} |")
            print(f"| {wy} | ET | {v['et_diff_mm']:+.1f} mm | | |")


if __name__ == "__main__":
    sys.exit(main())
