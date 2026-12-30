# SWAT+ through BMI in C++

`swatplus_bmi::SwatPlusBmi` is a BMI 2.0 model written against CSDMS's C++ interface
([bmi.hxx](https://github.com/csdms/bmi-cxx)). It drives the same SWAT+ executable as the Python wrapper, with the same
variables, grids and config file, and gives the same numbers to the last bit. It needs a C++17 compiler and nothing
else: no Python at run time and no other libraries. macOS and Linux.

```cpp
#include <iostream>
#include <swatplus_bmi.hxx>

int main() {
  swatplus_bmi::SwatPlusBmi swat;
  swat.Initialize("swatplus.toml");          // or a SWAT+ project folder
  int reach = 0;
  while (swat.GetCurrentTime() < swat.GetEndTime()) {
    swat.Update();                           // one day
    double flow;
    swat.GetValueAtIndices("channel_exit_water_x-section__volume_flow_rate", &flow, &reach, 1);
    std::cout << flow << '\n';               // m3 s-1
  }
  swat.Finalize();
}
```

[examples/passby.cxx](examples/passby.cxx) is a river intake that keeps a pass-by flow. It goes by today's flow, from a
second copy of the basin that runs each day first, or by yesterday's, as some permits do.

## Build

From the root of the repository, with SWAT+'s exchange executable built first (`./build.sh`; see the main README):

```bash
cmake -S cpp -B build/cpp -DCMAKE_BUILD_TYPE=Release
cmake --build build/cpp
SWATPLUS_EXCHANGE=$PWD/bin/swatplus-62.0.1-exchange build/cpp/passby path/to/TxtInOut 0.001 0.002 path/to/copy
```

Configuring needs Python 3.11 or later, for the hash that ties the library to its SWAT+ executable (below). The
executable inside an installed Python wheel works too, if it is the same release: `swatplus-bmi where` prints its path.

To use it in a CMake project, install it (`cmake --install build/cpp --prefix <folder>`) and

```cmake
find_package(swatplusbmi REQUIRED)
target_link_libraries(my_model PRIVATE swatplusbmi::swatplusbmi)
```

or `add_subdirectory` this folder from a checkout of the whole repository.

## Config

A SWAT+ project folder, or a TOML file with the Python wrapper's keys:

```toml
project = "path/to/TxtInOut"
run_dir = "runs/scenario-a"          # optional: run a copy made here, replacing the last run
executable = "bin/swatplus-62.0.1-exchange"   # optional: else $SWATPLUS_EXCHANGE
held_lateral = "none"                # optional settings, as in the Python wrapper
routing_fix = "none"
channel_surface = "swat"
channel_routing = "daily"
```

Paths are relative to the file.

## What it does and doesn't do

- **Every BMI 2.0 function** that applies to SWAT+'s grids. `GetValuePtr` throws, as in Python: the values live in the
  SWAT+ process. So do the functions for other kinds of grid.
- **Errors are exceptions.** If SWAT+ refuses a value it says why, keeps none of that call's values, and the run can go
  on. If SWAT+ stops, the message has its exit code and the end of its own error output.
- **A build check.** SWAT+ ignores a start option it doesn't know, so an older build could run without a setting it was
  asked for. The library carries the hash of the sources it was built beside and refuses an executable built from others.
- **Several models at once** in one program, each with its own SWAT+ process. One object is for one thread at a time.
- **Branches and saved states**, below.
- **Not here yet:** parameter changes (`[[parameter]]`), weather series, a warm start (a saved state taken with this run's
  own parameters), and Windows. The Python wrapper has them.

## Branches and saved states

```cpp
swat.UpdateUntil(365);                                  // a warm-up, run once
auto dry = swat.Branch("runs/dry");                     // a second model that goes on from here, in its own folder
dry->Update();                                          // each goes on without the other

swat.SaveState("states/warm");                          // or keep the state in a folder
other.LoadState("states/warm");                         // and go on from it in another run, or another program
```

Both go on exactly as an unbroken run would, every output file byte for byte, and a state saved by either wrapper loads in
the other. `Branch` duplicates the paused SWAT+ process, so it takes the time of copying the run folder. `LoadState`
starts a new SWAT+ and replaces this model's run folder with the saved one.

- `Branch` and `SaveState` want a folder that isn't there yet, outside the run folder.
- A state saved with other run settings (`held_lateral`, `routing_fix`, `channel_surface`, `channel_routing`) is refused
  unless it is loaded with `LoadState(folder, "state")`, which goes on with the state's settings.
- If a snapshot is refused the model goes on as it was. The exception is a state SWAT+ itself refuses, such as one from
  another build: by then the run it replaces is gone, and the model has to be initialized again.
- The exit code of a branch isn't known, since its process isn't a child of the program.

## Loading it at run time

The library exports `bmi_model_create` and `bmi_model_destroy`, the two C functions
[NextGen](https://github.com/NOAA-OWP/ngen/blob/master/doc/BMI_MODELS.md) looks for in a `bmi_c++` model.
`tests/load_library.cxx` loads it that way. It hasn't been run inside NextGen, which assigns models to catchments, where
a SWAT+ project is a whole basin.

A program that loads it that way has only BMI's functions, so the library exports the ones BMI doesn't have:

| function | in the header |
|---|---|
| `bmi_model_object_names(model, grid)` | `GetGridObjectNames`: SWAT+'s names for the grid's objects, one a line in grid order |
| `bmi_model_grid_name(model, grid)` | `GetGridName`: the kind of object, `cha`, `aqu`, `hru` and so on |
| `bmi_model_branch(model, run_dir)` | `Branch`: one more model, for `bmi_model_destroy` |
| `bmi_model_save_state(model, folder)` | `SaveState` |
| `bmi_model_load_state(model, folder, settings)` | `LoadState`, with `"config"` or `"state"` |

The two that give names give null if there is no such grid or the model isn't running. The other three throw, as the
model's own functions do.

## Tests

`tests/test_cpp.py` builds the library and runs with the rest of the suite (`uv run pytest`). It runs the same script of
calls through both wrappers and compares every value's 64 bits, checks the output files against stock SWAT+ byte for
byte, branched and loaded runs too, and runs stand-ins for SWAT+ that crash, stop halfway through an array, speak another
protocol or fail as they branch.

CSDMS's conformance tests, [bmi-tester](https://github.com/csdms/bmi-tester), run on the C++ wrapper there too, every
stage, on both of SWAT+'s example projects. bmi-tester is written for Python models, so `tests/bmi_bridge.cxx` and
`tests/bmi_from_cpp.py` pass each of its calls to the C++ function of the same name. To run it alone on a build:

```bash
uv run python tools/bmi_conformance.py Osu_1hru --cpp build/cpp-tests
```

The variable names are the Python wrapper's, so their CSDMS Standard Names status is in
[docs/standard-names.md](../docs/standard-names.md).
