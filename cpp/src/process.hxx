// A process and the pipes to it (macOS and Linux): a child, on its standard input and output, or a branch that a child
// made of itself, on two named pipes.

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

// A process that isn't a child of this one has ended, whether or not its parent has collected it
bool Gone(pid_t pid);

// Two named pipes in a folder of their own, removed with this. A branch has opened them once it is connected to.
class BranchPipes {
 public:
  BranchPipes();
  ~BranchPipes();
  BranchPipes(const BranchPipes&) = delete;
  BranchPipes& operator=(const BranchPipes&) = delete;
  std::filesystem::path commands() const { return folder_ / "commands"; }
  std::filesystem::path replies() const { return folder_ / "replies"; }

 private:
  std::filesystem::path folder_;
};

class Process {
 public:
  // Starts exe in run_dir, its standard error going to the file err. Throws std::runtime_error if it can't start.
  Process(const std::filesystem::path& exe, const std::vector<std::string>& args,
          const std::filesystem::path& run_dir, const std::filesystem::path& err);
  // Connects to the branch pid, which opens the same pipes, and waits for its first reply. Throws std::runtime_error if
  // it ends before that.
  Process(pid_t pid, const BranchPipes& pipes);
  // Kills a child that is still running. A branch isn't ours to wait for, so its number could be another process's by
  // now: its pipes are closed, which ends SWAT+ at its next pause.
  ~Process();
  Process(const Process&) = delete;
  Process& operator=(const Process&) = delete;

  bool Write(const void* data, std::size_t size);        // false when the process has closed its input
  std::size_t Read(void* data, std::size_t size);        // up to size bytes; 0 at the end
  int Wait();   // the exit code, or minus the signal that ended it; 0 for a branch, whose exit code only init is told
  std::optional<int> WaitFor(std::chrono::milliseconds limit);
  bool child() const { return child_; }

 private:
  void Connect(const BranchPipes& pipes);

  pid_t pid_ = -1;
  bool child_ = true;
  std::optional<char> first_;  // read from a branch while waiting for it
  int in_ = -1;   // our end of its standard input
  int out_ = -1;  // our end of its standard output
  std::optional<int> code_;
};

}  // namespace swatplus_bmi

#endif
