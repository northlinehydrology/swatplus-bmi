#include "swatplus_bmi.hxx"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <numeric>
#include <optional>
#include <unordered_map>

#include "config.hxx"
#include "exchange.hxx"

namespace swatplus_bmi {
namespace {

// The order of the BMI grid ids, the Python wrapper's (bmi.py, GRID_ORDER). Grids with no objects are left out, and
// so are their variables.
const std::vector<std::string> kGridOrder = {"cha", "aqu", "rec", "pou", "hru", "hly", "pcp",
                                             "tmp", "slr", "hmd", "wnd", "lsu", "bsn", "res"};

bool NoLocation(const Grid& g) { return g.name == "lsu" || g.name == "bsn" || g.name == "pou"; }

const std::string kPointSource = "point-source_water__volume_flow_rate";

bool Leap(int y) { return (y % 4 == 0 && y % 100 != 0) || y % 400 == 0; }

std::string IsoDate(int year, int day_of_year) {
  const int days[] = {31, Leap(year) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  int month = 0;
  while (month < 11 && day_of_year > days[month]) day_of_year -= days[month++];
  char text[48];
  std::snprintf(text, sizeof text, "%04d-%02d-%02d", year, month + 1, day_of_year);
  return text;
}

}  // namespace

struct SwatPlusBmi::Model {
  std::optional<Exchange> exchange;
  std::vector<const Grid*> grids;                          // by grid id
  std::vector<const Variable*> variables;                  // those on a grid with objects, in SWAT+'s order
  std::unordered_map<std::string, const Variable*> named;
  std::unordered_map<std::string, int> grid_ids;
  bool warned_diversion = false;

  const Variable& var(const std::string& name) const {
    auto it = named.find(name);
    if (it == named.end()) throw std::invalid_argument("unknown variable: " + name);
    return *it->second;
  }
  const Grid& grid(int id) const {
    if (id < 0 || id >= static_cast<int>(grids.size()))
      throw std::out_of_range("no grid " + std::to_string(id) + ": they are 0 to " + std::to_string(grids.size() - 1));
    return *grids[static_cast<std::size_t>(id)];
  }
  int size(const std::string& name) const { return grid(grid_ids.at(var(name).grid)).size(); }

  std::vector<std::int32_t> indices(const std::string& name, const int* inds, int count) const {
    const int n = size(name);
    if (count < 0) throw std::invalid_argument(name + ": a count of " + std::to_string(count));
    std::vector<std::int32_t> out(inds, inds + count);
    for (std::int32_t i : out)
      if (i < 0 || i >= n)
        throw std::out_of_range(name + ": index " + std::to_string(i) + " isn't 0 to " + std::to_string(n - 1));
    return out;
  }
};

SwatPlusBmi::SwatPlusBmi() = default;
SwatPlusBmi::~SwatPlusBmi() = default;

SwatPlusBmi::Model& SwatPlusBmi::model() const {
  if (!model_) throw std::logic_error("the model isn't running: call Initialize first");
  return *model_;
}

// -- control ----------------------------------------------------------------------------------------------------

void SwatPlusBmi::Initialize(std::string config_file) {
  if (model_) throw std::logic_error("the model is already running: call Finalize first");
  const Config config = ReadConfig(config_file);
  auto m = std::make_unique<Model>();
  m->exchange.emplace(config.executable, PrepareRunDir(config), config.options, SWATPLUS_BMI_SOURCES);

  const Catalog& catalog = m->exchange->catalog();
  auto add = [&](const Grid& g) {
    if (g.size() == 0 || m->grid_ids.count(g.name)) return;
    m->grid_ids[g.name] = static_cast<int>(m->grids.size());
    m->grids.push_back(&g);
  };
  for (const std::string& name : kGridOrder)
    for (const Grid& g : catalog.grids)
      if (g.name == name) add(g);
  for (const Grid& g : catalog.grids) add(g);   // any the order doesn't name, last
  for (const Variable& v : catalog.variables) {
    if (!m->grid_ids.count(v.grid)) continue;
    m->variables.push_back(&v);
    m->named[v.name] = &v;
  }
  model_ = std::move(m);
}

void SwatPlusBmi::Update() { model().exchange->Run(1); }

void SwatPlusBmi::UpdateUntil(double time) {
  Exchange& x = *model().exchange;
  const double days = time - x.days_done();
  if (!(days == std::floor(days))) throw std::invalid_argument("SWAT+ steps whole days: " + std::to_string(time));
  if (days < 0)
    throw std::invalid_argument("can't go back from day " + std::to_string(x.days_done()) + " to " +
                                std::to_string(time));
  if (time > GetEndTime())
    throw std::invalid_argument(std::to_string(time) + " is past the end of the simulation, " +
                                std::to_string(x.catalog().days));
  if (days > 0) x.Run(static_cast<int>(days));
}

void SwatPlusBmi::Finalize() {
  if (!model_) return;
  const std::unique_ptr<Model> m = std::move(model_);   // finalized whatever happens next
  const int code = m->exchange->ended() ? m->exchange->Finish() : m->exchange->Stop();
  if (code != 0) throw ExchangeError("SWAT+ exited with code " + std::to_string(code));
}

void SwatPlusBmi::RunToEnd() {
  model();
  const std::unique_ptr<Model> m = std::move(model_);
  const int code = m->exchange->Finish();
  if (code != 0) throw ExchangeError("SWAT+ exited with code " + std::to_string(code));
}

// -- the model and its variables --------------------------------------------------------------------------------

std::string SwatPlusBmi::GetComponentName() { return "SWAT+"; }

int SwatPlusBmi::GetInputItemCount() { return static_cast<int>(GetInputVarNames().size()); }

int SwatPlusBmi::GetOutputItemCount() { return static_cast<int>(model().variables.size()); }

std::vector<std::string> SwatPlusBmi::GetInputVarNames() {
  std::vector<std::string> names;
  for (const Variable* v : model().variables)
    if (v->settable) names.push_back(v->name);
  return names;
}

std::vector<std::string> SwatPlusBmi::GetOutputVarNames() {
  std::vector<std::string> names;
  for (const Variable* v : model().variables) names.push_back(v->name);
  return names;
}

int SwatPlusBmi::GetVarGrid(std::string name) { return model().grid_ids.at(model().var(name).grid); }

std::string SwatPlusBmi::GetVarType(std::string name) {
  model().var(name);
  return "double";
}

std::string SwatPlusBmi::GetVarUnits(std::string name) { return model().var(name).units; }

int SwatPlusBmi::GetVarItemsize(std::string name) {
  model().var(name);
  return static_cast<int>(sizeof(double));
}

int SwatPlusBmi::GetVarNbytes(std::string name) { return GetVarItemsize(name) * model().size(name); }

std::string SwatPlusBmi::GetVarLocation(std::string name) {
  model().var(name);
  return "node";
}

// -- time -------------------------------------------------------------------------------------------------------

double SwatPlusBmi::GetCurrentTime() { return model().exchange->days_done(); }

double SwatPlusBmi::GetStartTime() { return 0.0; }

double SwatPlusBmi::GetEndTime() { return model().exchange->catalog().days; }

std::string SwatPlusBmi::GetTimeUnits() {
  const Catalog& c = model().exchange->catalog();
  return "days since " + IsoDate(c.start_year, c.start_day) + " 00:00:00";
}

double SwatPlusBmi::GetTimeStep() { return 1.0; }

// -- values -----------------------------------------------------------------------------------------------------

void SwatPlusBmi::GetValue(std::string name, void* dest) {
  Model& m = model();
  m.exchange->Get(name, static_cast<double*>(dest), static_cast<std::size_t>(m.size(name)));
}

void* SwatPlusBmi::GetValuePtr(std::string) {
  throw std::logic_error("GetValuePtr isn't available: the values live in the SWAT+ process; use GetValue");
}

void SwatPlusBmi::GetValueAtIndices(std::string name, void* dest, int* inds, int count) {
  Model& m = model();
  const std::vector<std::int32_t> i = m.indices(name, inds, count);
  if (!i.empty()) m.exchange->GetAt(name, i, static_cast<double*>(dest));
}

void SwatPlusBmi::SetValue(std::string name, void* src) {
  std::vector<int> all(static_cast<std::size_t>(model().size(name)));
  std::iota(all.begin(), all.end(), 0);
  SetValueAtIndices(name, all.data(), static_cast<int>(all.size()), src);
}

void SwatPlusBmi::SetValueAtIndices(std::string name, int* inds, int count, void* src) {
  Model& m = model();
  if (!m.var(name).settable)
    throw std::invalid_argument(name + " can't be set: it is an output only (see GetInputVarNames)");
  std::vector<std::int32_t> i = m.indices(name, inds, count);
  const double* given = static_cast<const double*>(src);
  std::vector<double> values(given, given + count);

  // NaN where a read gives NaN (no record that day, none computed) means the same thing and isn't sent
  if (std::any_of(values.begin(), values.end(), [](double v) { return std::isnan(v); })) {
    std::vector<double> now(values.size());
    m.exchange->GetAt(name, i, now.data());
    std::size_t kept = 0;
    for (std::size_t k = 0; k < values.size(); ++k) {
      if (std::isnan(values[k]) && std::isnan(now[k])) continue;
      i[kept] = i[k];
      values[kept++] = values[k];
    }
    i.resize(kept);
    values.resize(kept);
  }
  if (!std::all_of(values.begin(), values.end(), [](double v) { return std::isfinite(v); }))
    throw std::invalid_argument(name + ": values must be finite numbers");
  if (name == kPointSource && !m.warned_diversion &&
      std::any_of(values.begin(), values.end(), [](double v) { return v < 0; })) {
    m.warned_diversion = true;
    std::cerr << "swatplus-bmi: a negative point source is a diversion, and SWAT+ 62.0.1 doesn't limit it to the "
                 "water in the channel, so the channel balance may not close. For withdrawals limited to the water "
                 "available, set place-of-use_water__demand_volume_flow_rate instead.\n";
  }
  if (i.empty()) return;
  bool whole = static_cast<int>(i.size()) == m.size(name);
  for (std::size_t k = 0; whole && k < i.size(); ++k) whole = i[k] == static_cast<std::int32_t>(k);
  if (whole) m.exchange->Set(name, values.data(), values.size());
  else m.exchange->SetAt(name, i, values);
}

// -- grids ------------------------------------------------------------------------------------------------------

int SwatPlusBmi::GetGridRank(const int grid) {
  const Grid& g = model().grid(grid);
  return NoLocation(g) ? 1 : g.z.empty() ? 2 : 3;
}

int SwatPlusBmi::GetGridSize(const int grid) { return model().grid(grid).size(); }

std::string SwatPlusBmi::GetGridType(const int grid) { return NoLocation(model().grid(grid)) ? "vector" : "points"; }

void SwatPlusBmi::GetGridX(const int grid, double* x) {
  const Grid& g = model().grid(grid);
  std::copy(g.x.begin(), g.x.end(), x);
}

void SwatPlusBmi::GetGridY(const int grid, double* y) {
  const Grid& g = model().grid(grid);
  std::copy(g.y.begin(), g.y.end(), y);
}

void SwatPlusBmi::GetGridZ(const int grid, double* z) {
  const Grid& g = model().grid(grid);
  if (g.z.empty()) throw std::logic_error("grid " + std::to_string(grid) + " (" + g.name + ") has no z");
  std::copy(g.z.begin(), g.z.end(), z);
}

int SwatPlusBmi::GetGridNodeCount(const int grid) { return GetGridSize(grid); }

int SwatPlusBmi::GetGridEdgeCount(const int grid) {
  model().grid(grid);
  return 0;
}

int SwatPlusBmi::GetGridFaceCount(const int grid) {
  model().grid(grid);
  return 0;
}

namespace {
[[noreturn]] void NotPoints() {
  throw std::logic_error("SWAT+ grids are points or vectors; this applies to other grid types");
}
}  // namespace

void SwatPlusBmi::GetGridShape(const int, int*) { NotPoints(); }
void SwatPlusBmi::GetGridSpacing(const int, double*) { NotPoints(); }
void SwatPlusBmi::GetGridOrigin(const int, double*) { NotPoints(); }
void SwatPlusBmi::GetGridEdgeNodes(const int, int*) { NotPoints(); }
void SwatPlusBmi::GetGridFaceEdges(const int, int*) { NotPoints(); }
void SwatPlusBmi::GetGridFaceNodes(const int, int*) { NotPoints(); }
void SwatPlusBmi::GetGridNodesPerFace(const int, int*) { NotPoints(); }

// -- not part of BMI --------------------------------------------------------------------------------------------

std::string SwatPlusBmi::GetRunDir() const { return model().exchange->run_dir().string(); }

std::vector<std::string> SwatPlusBmi::GetGridObjectNames(int grid) const { return model().grid(grid).names; }

int SwatPlusBmi::GetObjectIndex(const std::string& name, const std::string& object) const {
  const Model& m = model();
  const std::vector<std::string>& names = m.grid(m.grid_ids.at(m.var(name).grid)).names;
  auto it = std::find(names.begin(), names.end(), object);
  if (it == names.end()) throw std::invalid_argument("no " + object + " on the grid of " + name);
  return static_cast<int>(it - names.begin());
}

}  // namespace swatplus_bmi

bmi::Bmi* bmi_model_create() { return new swatplus_bmi::SwatPlusBmi(); }

void bmi_model_destroy(bmi::Bmi* model) { delete model; }

const char* bmi_model_object_names(bmi::Bmi* model, int grid) {
  thread_local std::string lines;
  try {
    lines.clear();
    for (const std::string& name : static_cast<swatplus_bmi::SwatPlusBmi*>(model)->GetGridObjectNames(grid))
      lines += name + '\n';
    return lines.c_str();
  } catch (const std::exception&) {
    return nullptr;
  }
}
