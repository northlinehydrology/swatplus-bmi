"""CSDMS's BMI conformance tests (bmi-tester) on SwatPlusBmi, run on one of SWAT+'s example projects.

    uv run python tools/bmi_conformance.py [Osu_1hru | Ames_sub1 | path/to/TxtInOut] [--cpp <build folder>]

With --cpp, on the C++ wrapper built in that folder (cpp/README.md), every call going to the C++ function of the same
name (cpp/tests/bmi_from_cpp.py); tests/test_cpp.py runs it on both example projects.

Runs every stage of bmi-tester (bootstrap, then 1 to 3: info, time, variables, values and grids), nothing left
out, with its unit checks (gimli.units, UDUNITS), from CSDMS's main branch at the commit pinned in pyproject.toml:
the latest release, 0.5.10, predates BMI 2.0's `points` grid type, which every SWAT+ object grid here is. A name is
a project in SWAT+'s refdata/ at the tag being built (build.sh fetches it). Each initialize runs its own copy of the
project (run_dir), so the example itself isn't written to. Needs the exchange build (./build.sh).
BMI_CONFORMANCE_ARGS adds arguments to pytest's.

bmi-tester checks each variable name against CSDMS Standard Names (standard_names 0.2.9), and warns on a name that
isn't one. That check's regular expression backtracks exponentially on a name it doesn't match (2 s at 30
characters, 109 s at 36). It is swapped, for the run, for one that accepts exactly the same names in linear time
(`linear_standard_names`).
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = os.environ.get("SWATPLUS_TAG", "62.0.1")


def linear_standard_names() -> None:
    """standard_names' name pattern, written so a name it doesn't match fails in linear time.

    standard_names 0.2.9 writes each half of `<object>__<quantity>` as `[a-z]+(?:[-~_]?[a-zA-Z0-9]+)*`: with the
    separator optional, a run of letters splits between the groups in exponentially many ways, all tried before a
    name fails. `[a-z][a-zA-Z0-9]*(?:[-~_][a-zA-Z0-9]+)*` is the same set of strings (a lowercase letter, then
    letters and digits, any separator followed by at least one of them) with one way to match each. Checked equal on
    every string of up to seven characters over a-, Z, 1, _, -, ~ and : (960,799 strings).
    """
    import standard_names.regex
    import standard_names.standardname

    part = r"[a-z][a-zA-Z0-9]*(?:[-~_][a-zA-Z0-9]+)*"
    pattern = re.compile(rf"^{part}__{part}$")
    standard_names.regex.STANDARD_NAME_REGEX = pattern
    standard_names.standardname.STANDARD_NAME_REGEX = pattern


def project(arg: str) -> Path:
    if Path(arg).is_dir():
        return Path(arg).resolve()
    for src in (os.environ.get("SWATPLUS_SRC"), ROOT / "build" / TAG / "swatplus", ROOT / ".cache" / f"swatplus-{TAG}"):
        if src and (Path(src) / "refdata" / arg / "file.cio").exists():
            return (Path(src) / "refdata" / arg).resolve()
    raise SystemExit(f"no SWAT+ project {arg!r}: give a project folder, or run ./build.sh for refdata/")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    model, wrapper = "swatplus_bmi:SwatPlusBmi", "Python"
    if "--cpp" in argv:
        k = argv.index("--cpp")
        os.environ["SWATPLUS_BMI_CPP_BUILD"] = str(Path(argv[k + 1]).resolve())
        del argv[k:k + 2]
        sys.path.insert(0, str(ROOT / "cpp" / "tests"))
        model, wrapper = "bmi_from_cpp:CppBmi", "C++"
    proj = project(argv[0] if argv else "Osu_1hru")
    from bmi_tester import __version__
    from bmi_tester.api import check_bmi

    linear_standard_names()
    args = ["-q", "-p", "no:cacheprovider", *os.environ.get("BMI_CONFORMANCE_ARGS", "").split()]
    with tempfile.TemporaryDirectory(prefix="swatplus-bmi-conformance-", ignore_cleanup_errors=True) as tmp:
        # bmi-tester copies the manifest (here the config alone) into a folder of its own for the tests that stage
        # inputs; run_dir is relative to the config, so each initialize runs its own copy of the project
        (Path(tmp) / "swatplus.toml").write_text(f"project = '{proj.as_posix()}'\nrun_dir = 'run'\n")
        print(f"bmi-tester {__version__}, every stage, {wrapper}, {proj.name}", flush=True)
        prev = os.getcwd()
        os.chdir(tmp)
        try:
            return int(check_bmi(model, input_file="swatplus.toml", extra_args=args))
        finally:
            os.chdir(prev)


if __name__ == "__main__":
    sys.exit(main())
