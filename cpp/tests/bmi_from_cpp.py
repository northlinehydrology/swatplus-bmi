"""The C++ wrapper as a Python BMI, for CSDMS's bmi-tester (``tools/bmi_conformance.py --cpp``). For the tests only:
in Python, use ``swatplus_bmi``.

Each method calls the C++ function of the same name in libswatplusbmi, made by its ``bmi_model_create`` as a framework
makes it, through bmi_bridge.cxx. Nothing is answered here: C++'s ``double`` is given as numpy's ``float64``, and a
function BMI lets a model decline, which C++ declines with ``std::logic_error``, raises NotImplementedError."""

from __future__ import annotations

import ctypes as ct
import os
from pathlib import Path

import numpy as np
from bmipy import Bmi

BUILD = Path(os.environ["SWATPLUS_BMI_CPP_BUILD"])      # where cpp/ was built, with its tests
DTYPES = {"double": "float64"}
MAY_DECLINE = {"GetValuePtr", "GetGridShape", "GetGridSpacing", "GetGridOrigin", "GetGridZ", "GetGridEdgeNodes",
               "GetGridFaceEdges", "GetGridFaceNodes", "GetGridNodesPerFace"}
RAISED = {1: RuntimeError, 2: ValueError, 3: IndexError, 4: RuntimeError}     # bmi_bridge.cxx's kinds
LOGIC_ERROR = 4


def _library(stem: str) -> ct.CDLL:
    return ct.CDLL(str(next(p for p in BUILD.glob(f"{stem}.*") if p.suffix in (".dylib", ".so"))))


_model, _bridge = _library("libswatplusbmi"), _library("libbmi_bridge")
_model.bmi_model_create.restype = ct.c_void_p
_model.bmi_model_destroy.argtypes = [ct.c_void_p]
_bridge.bridge_text.restype = ct.c_char_p


def _array(a: np.ndarray, dtype) -> ct.c_void_p:
    if a.dtype != dtype or not a.flags.c_contiguous:
        raise TypeError(f"C++ takes a contiguous array of {np.dtype(dtype)}, not {a.dtype}")
    return a.ctypes.data_as(ct.c_void_p)


class CppBmi(Bmi):
    def __init__(self):
        self._m = ct.c_void_p(_model.bmi_model_create())

    def __del__(self):
        if getattr(self, "_m", None):
            _model.bmi_model_destroy(self._m)
            self._m = None

    def _call(self, function: str, *args) -> None:
        kind = getattr(_bridge, function)(self._m, *(a.encode() if isinstance(a, str) else a for a in args))
        if kind:
            error = NotImplementedError if kind == LOGIC_ERROR and function in MAY_DECLINE else RAISED[kind]
            raise error(_bridge.bridge_text().decode())

    def _number(self, function: str, *args, type=ct.c_int):
        out = type()
        self._call(function, *args, ct.byref(out))
        return out.value

    def _text(self, function: str, *args) -> str:
        self._call(function, *args)
        return _bridge.bridge_text().decode()

    def _fill(self, function: str, grid: int, a: np.ndarray, dtype) -> np.ndarray:
        self._call(function, ct.c_int(grid), _array(a, dtype))
        return a

    def _values(self, name: str, a: np.ndarray) -> ct.c_void_p:
        return _array(a, self.get_var_type(name))

    # control
    def initialize(self, config_file): self._call("Initialize", str(config_file))
    def update(self): self._call("Update")
    def update_until(self, time): self._call("UpdateUntil", ct.c_double(time))
    def finalize(self): self._call("Finalize")

    # information
    def get_component_name(self): return self._text("GetComponentName")
    def get_input_item_count(self): return self._number("GetInputItemCount")
    def get_output_item_count(self): return self._number("GetOutputItemCount")
    def get_input_var_names(self): return tuple(self._text("GetInputVarNames").splitlines())
    def get_output_var_names(self): return tuple(self._text("GetOutputVarNames").splitlines())
    def get_var_grid(self, name): return self._number("GetVarGrid", name)
    def get_var_type(self, name): return DTYPES[self._text("GetVarType", name)]
    def get_var_units(self, name): return self._text("GetVarUnits", name)
    def get_var_itemsize(self, name): return self._number("GetVarItemsize", name)
    def get_var_nbytes(self, name): return self._number("GetVarNbytes", name)
    def get_var_location(self, name): return self._text("GetVarLocation", name)

    # time
    def get_current_time(self): return self._number("GetCurrentTime", type=ct.c_double)
    def get_start_time(self): return self._number("GetStartTime", type=ct.c_double)
    def get_end_time(self): return self._number("GetEndTime", type=ct.c_double)
    def get_time_units(self): return self._text("GetTimeUnits")
    def get_time_step(self): return self._number("GetTimeStep", type=ct.c_double)

    # values
    def get_value(self, name, dest):
        self._call("GetValue", name, self._values(name, dest))
        return dest

    def get_value_ptr(self, name): return self._number("GetValuePtr", name, type=ct.c_void_p)

    def get_value_at_indices(self, name, dest, inds):
        i = np.ascontiguousarray(inds, dtype="int32")
        self._call("GetValueAtIndices", name, self._values(name, dest), _array(i, "int32"), ct.c_int(i.size))
        return dest

    def set_value(self, name, src): self._call("SetValue", name, self._values(name, src))

    def set_value_at_indices(self, name, inds, src):
        i = np.ascontiguousarray(inds, dtype="int32")
        self._call("SetValueAtIndices", name, _array(i, "int32"), ct.c_int(i.size), self._values(name, src))

    # grids
    def get_grid_rank(self, grid): return self._number("GetGridRank", ct.c_int(grid))
    def get_grid_size(self, grid): return self._number("GetGridSize", ct.c_int(grid))
    def get_grid_type(self, grid): return self._text("GetGridType", ct.c_int(grid))
    def get_grid_shape(self, grid, shape): return self._fill("GetGridShape", grid, shape, "int32")
    def get_grid_spacing(self, grid, spacing): return self._fill("GetGridSpacing", grid, spacing, "float64")
    def get_grid_origin(self, grid, origin): return self._fill("GetGridOrigin", grid, origin, "float64")
    def get_grid_x(self, grid, x): return self._fill("GetGridX", grid, x, "float64")
    def get_grid_y(self, grid, y): return self._fill("GetGridY", grid, y, "float64")
    def get_grid_z(self, grid, z): return self._fill("GetGridZ", grid, z, "float64")
    def get_grid_node_count(self, grid): return self._number("GetGridNodeCount", ct.c_int(grid))
    def get_grid_edge_count(self, grid): return self._number("GetGridEdgeCount", ct.c_int(grid))
    def get_grid_face_count(self, grid): return self._number("GetGridFaceCount", ct.c_int(grid))
    def get_grid_edge_nodes(self, grid, a): return self._fill("GetGridEdgeNodes", grid, a, "int32")
    def get_grid_face_edges(self, grid, a): return self._fill("GetGridFaceEdges", grid, a, "int32")
    def get_grid_face_nodes(self, grid, a): return self._fill("GetGridFaceNodes", grid, a, "int32")
    def get_grid_nodes_per_face(self, grid, a): return self._fill("GetGridNodesPerFace", grid, a, "int32")
