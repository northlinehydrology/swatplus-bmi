// SWAT+ through the Basic Model Interface (BMI 2.0) in C++, one day per step.
//
//     swatplus_bmi::SwatPlusBmi model;
//     model.Initialize("swatplus.toml");              // or a SWAT+ project folder
//     while (model.GetCurrentTime() < model.GetEndTime()) model.Update();
//     model.Finalize();
//
// SWAT+ runs in its own process, paused before each day, and this class talks to it over its standard input and
// output (docs/design.md, Protocol). It is the same executable the Python wrapper drives, so the two give the same
// numbers. Nothing here needs Python once it is built.

#ifndef SWATPLUS_BMI_HXX
#define SWATPLUS_BMI_HXX

#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#include <bmi.hxx>

namespace swatplus_bmi {

// SWAT+ refused a command or stopped unexpectedly. After a refusal the model is as it was, and can go on.
class ExchangeError : public std::runtime_error {
 public:
  using std::runtime_error::runtime_error;
};

// Errors are exceptions: ExchangeError from SWAT+, std::invalid_argument for a bad name, value or config,
// std::out_of_range for a bad index or grid, std::logic_error for a call the model or its state doesn't allow.
// One object is one run. Different objects can be used from different threads; one object can't.
class SwatPlusBmi : public bmi::Bmi {
 public:
  SwatPlusBmi();
  // A run that wasn't finalized is stopped where it is, its output files incomplete.
  ~SwatPlusBmi() override;
  SwatPlusBmi(const SwatPlusBmi&) = delete;
  SwatPlusBmi& operator=(const SwatPlusBmi&) = delete;

  // config_file is a SWAT+ project folder (the one with file.cio; SWAT+ runs and writes there) or a TOML file with
  // the keys the Python wrapper takes: project, run_dir, executable, held_lateral, routing_fix, channel_surface,
  // channel_routing.
  // The executable is the config's, else $SWATPLUS_EXCHANGE. Parameter changes ([[parameter]]) are refused: they
  // are made by the Python wrapper only, so far.
  void Initialize(std::string config_file) override;
  void Update() override;
  void UpdateUntil(double time) override;
  // Lets SWAT+ complete its outputs if the simulation has ended; otherwise stops it.
  void Finalize() override;

  std::string GetComponentName() override;
  int GetInputItemCount() override;
  int GetOutputItemCount() override;
  std::vector<std::string> GetInputVarNames() override;
  std::vector<std::string> GetOutputVarNames() override;  // the inputs too: a set flux can be read back

  int GetVarGrid(std::string name) override;
  std::string GetVarType(std::string name) override;  // always "double"
  std::string GetVarUnits(std::string name) override;
  int GetVarItemsize(std::string name) override;
  int GetVarNbytes(std::string name) override;
  std::string GetVarLocation(std::string name) override;

  double GetCurrentTime() override;
  double GetStartTime() override;
  double GetEndTime() override;
  std::string GetTimeUnits() override;
  double GetTimeStep() override;

  void GetValue(std::string name, void* dest) override;
  // Not available: the values live in the SWAT+ process. Throws std::logic_error; use GetValue.
  void* GetValuePtr(std::string name) override;
  void GetValueAtIndices(std::string name, void* dest, int* inds, int count) override;

  // Values are for the coming day only. All or nothing: if SWAT+ refuses one, it keeps none. NaN is taken only where
  // GetValue gives NaN, and changes nothing there, so what was read can be set back.
  void SetValue(std::string name, void* src) override;
  void SetValueAtIndices(std::string name, int* inds, int count, void* src) override;

  // Grids are "points" (channels, aquifers, HRUs, ...) or, for objects SWAT+ gives no location, "vector".
  int GetGridRank(const int grid) override;
  int GetGridSize(const int grid) override;
  std::string GetGridType(const int grid) override;
  void GetGridX(const int grid, double* x) override;
  void GetGridY(const int grid, double* y) override;
  void GetGridZ(const int grid, double* z) override;  // soil layers only: mid-depth below the surface, m
  int GetGridNodeCount(const int grid) override;
  int GetGridEdgeCount(const int grid) override;
  int GetGridFaceCount(const int grid) override;

  // These describe other kinds of grid and throw std::logic_error.
  void GetGridShape(const int grid, int* shape) override;
  void GetGridSpacing(const int grid, double* spacing) override;
  void GetGridOrigin(const int grid, double* origin) override;
  void GetGridEdgeNodes(const int grid, int* edge_nodes) override;
  void GetGridFaceEdges(const int grid, int* face_edges) override;
  void GetGridFaceNodes(const int grid, int* face_nodes) override;
  void GetGridNodesPerFace(const int grid, int* nodes_per_face) override;

  // Not part of BMI 2.0.
  std::string GetRunDir() const;                                 // where SWAT+ runs and writes its outputs
  std::string GetGridName(int grid) const;                       // SWAT+'s kind of object: cha, aqu, hru, ...
  std::vector<std::string> GetGridObjectNames(int grid) const;   // SWAT+'s object names, in grid order
  int GetObjectIndex(const std::string& name, const std::string& object) const;  // an object on a variable's grid
  void RunToEnd();  // the rest of the simulation without pausing, outputs completed; the model is then finalized

  // A second model that goes on from this one's state, so a warm-up is run once and every scenario starts from it. The
  // paused SWAT+ process is duplicated. The branch runs in run_dir, made now as a copy of this model's run folder, and
  // each goes on without the other. Refused, with this model as it was, if run_dir is there already or SWAT+ has a file
  // open that can't be carried (docs/design.md, Snapshots).
  std::unique_ptr<SwatPlusBmi> Branch(const std::string& run_dir);

  // This model's state at this pause as a new folder, for LoadState here or load_state in Python. Refused as a branch is.
  void SaveState(const std::string& folder);

  // Replaces this model's run with a saved one: its SWAT+ is stopped, its run folder becomes a copy of the saved run's,
  // and a new SWAT+ goes on from the saved day as the saved run would have, with the saved run's parameters. A state
  // saved with other run settings (held_lateral, routing_fix, channel_surface, channel_routing) is refused, with this
  // model as it was, unless settings is "state": the run then goes on with the state's. If SWAT+ itself refuses the state (one from
  // another build, say) the run it replaced is gone, and the model has to be initialized again.
  void LoadState(const std::string& folder, const std::string& settings = "config");

 private:
  struct Model;
  Model& model() const;
  std::unique_ptr<Model> model_;
};

}  // namespace swatplus_bmi

// For frameworks that load a model from a shared library at run time (NextGen's bmi_c++ formulations).
extern "C" {
bmi::Bmi* bmi_model_create();
void bmi_model_destroy(bmi::Bmi* model);
// GetGridObjectNames for such a program, which has only bmi::Bmi and BMI has no names for a grid's objects: one a line,
// in grid order. Null if there is no such grid or the model isn't running. The text is good until this thread's next
// call. The model has to be one bmi_model_create made.
const char* bmi_model_object_names(bmi::Bmi* model, int grid);
// GetGridName, null and good for as long as above.
const char* bmi_model_grid_name(bmi::Bmi* model, int grid);
// Branch, SaveState and LoadState. Errors are exceptions, as from the model's own functions. A branch is one more model
// for bmi_model_destroy. settings is "config" or "state".
bmi::Bmi* bmi_model_branch(bmi::Bmi* model, const char* run_dir);
void bmi_model_save_state(bmi::Bmi* model, const char* folder);
void bmi_model_load_state(bmi::Bmi* model, const char* folder, const char* settings);
}

#endif
