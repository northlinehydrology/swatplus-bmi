// The protocol with a SWAT+ process in exchange mode (docs/design.md, Protocol), as src/swatplus_bmi/exchange.py
// speaks it. Knows nothing about BMI.

#ifndef SWATPLUS_BMI_EXCHANGE_HXX
#define SWATPLUS_BMI_EXCHANGE_HXX

#include <cstdint>
#include <filesystem>
#include <string>
#include <unordered_map>
#include <vector>

#include "process.hxx"

namespace swatplus_bmi {

struct Grid {
  std::string name;
  std::vector<std::string> names;  // SWAT+'s object names
  std::vector<double> x, y;        // longitude and latitude, degrees; NaN for an object with no location
  std::vector<double> z;           // soil layers: mid-depth below the surface, m; empty on the other grids
  int size() const { return static_cast<int>(names.size()); }
};

struct Variable {
  std::string name, grid, units;
  bool settable = false;
};

struct Catalog {
  int start_year = 0;
  int start_day = 0;  // day of year of the first simulated day
  int days = 0;
  std::vector<Grid> grids;          // in the order SWAT+ sends them
  std::vector<Variable> variables;
};

class Exchange {
 public:
  static constexpr int kProtocol = 6;

  // Starts SWAT+ in run_dir and reads its catalog; it is then paused before its first day. Throws ExchangeError if
  // SWAT+ stops, speaks another protocol, or was built from other swatplus-bmi sources than build.
  Exchange(const std::filesystem::path& exe, const std::filesystem::path& run_dir,
           const std::vector<std::string>& options, const std::string& build);

  const Catalog& catalog() const { return catalog_; }
  const std::filesystem::path& run_dir() const { return run_dir_; }
  int days_done() const { return days_done_; }
  bool ended() const { return ended_; }

  void Run(int days);
  // The values go straight into dest, which holds as many as the variable's grid (or indices).
  void Get(const std::string& name, double* dest, std::size_t size);
  void GetAt(const std::string& name, const std::vector<std::int32_t>& indices, double* dest);  // indices 0-based
  void Set(const std::string& name, const double* values, std::size_t size);
  void SetAt(const std::string& name, const std::vector<std::int32_t>& indices, const std::vector<double>& values);
  int Finish();  // runs to the end without pausing, outputs completed; the exit code
  int Stop();    // stops where it is, outputs incomplete; the exit code

 private:
  void Send(const std::string& line);
  void SendBytes(const void* data, std::size_t size);
  std::string Line();                         // the next reply; throws what an @error says
  std::string Expect(const std::string& tag);  // the rest of the next reply, which must start with tag
  bool Fill();
  void ReadArray(double* dest, std::size_t size);
  void ReadCatalog(const std::string& build);
  void ReadPause();
  int WaitForEnd();
  [[noreturn]] void Died(const std::string& what);

  std::filesystem::path run_dir_;
  Process process_;
  std::string buffer_;      // read from SWAT+ and not yet used, from next_ on
  std::size_t next_ = 0;
  Catalog catalog_;
  int days_done_ = 0;
  bool ended_ = false;
};

}  // namespace swatplus_bmi

#endif
