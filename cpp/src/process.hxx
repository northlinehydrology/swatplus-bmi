// A child process with pipes on its standard input and output (macOS and Linux).

#ifndef SWATPLUS_BMI_PROCESS_HXX
#define SWATPLUS_BMI_PROCESS_HXX

#include <sys/types.h>

#include <chrono>
#include <cstddef>
#include <filesystem>
#include <optional>
#include <string>
#include <vector>

namespace swatplus_bmi {

class Process {
 public:
  // Starts exe in run_dir, its standard error going to the file err. Throws std::runtime_error if it can't start.
  Process(const std::filesystem::path& exe, const std::vector<std::string>& args,
          const std::filesystem::path& run_dir, const std::filesystem::path& err);
  ~Process();  // kills the process if it is still running
  Process(const Process&) = delete;
  Process& operator=(const Process&) = delete;

  bool Write(const void* data, std::size_t size);        // false when the process has closed its input
  std::size_t Read(void* data, std::size_t size);        // up to size bytes; 0 at the end
  int Wait();                                            // the exit code, or minus the signal that ended it
  std::optional<int> WaitFor(std::chrono::seconds limit);

 private:
  pid_t pid_ = -1;
  int in_ = -1;   // our end of its standard input
  int out_ = -1;  // our end of its standard output
  std::optional<int> code_;
};

}  // namespace swatplus_bmi

#endif
