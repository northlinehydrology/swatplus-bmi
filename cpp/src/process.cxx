#include "process.hxx"

#include <fcntl.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <mutex>
#include <stdexcept>
#include <system_error>
#include <thread>

namespace swatplus_bmi {
namespace {

[[noreturn]] void Fail(const std::string& what, int err = errno) {
  throw std::system_error(err, std::generic_category(), what);
}

struct Fd {
  int fd = -1;
  Fd() = default;
  ~Fd() { Close(); }
  Fd(const Fd&) = delete;
  Fd& operator=(const Fd&) = delete;
  void Close() {
    if (fd >= 0) ::close(fd);
    fd = -1;
  }
  int Release() {
    int f = fd;
    fd = -1;
    return f;
  }
};

// Both ends are closed on exec, so another process started later doesn't hold them open, and above 2, so putting
// them on the child's standard streams never lands on one of them.
void Pipe(Fd& read_end, Fd& write_end) {
  int p[2];
  if (::pipe(p) != 0) Fail("pipe");
  read_end.fd = ::fcntl(p[0], F_DUPFD_CLOEXEC, 3);
  int err = errno;
  write_end.fd = ::fcntl(p[1], F_DUPFD_CLOEXEC, 3);
  if (write_end.fd < 0) err = errno;
  ::close(p[0]);
  ::close(p[1]);
  if (read_end.fd < 0 || write_end.fd < 0) Fail("pipe", err);
}

// Writing to a pipe nobody reads raises SIGPIPE, which by default ends the calling program. This holds the signal
// back on this thread for one write and takes it if the write raised it, and leaves the program's own handling alone.
class HoldSigpipe {
 public:
  HoldSigpipe() {
    sigemptyset(&pipe_);
    sigaddset(&pipe_, SIGPIPE);
    sigset_t pending;
    sigpending(&pending);
    was_pending_ = sigismember(&pending, SIGPIPE) == 1;
    pthread_sigmask(SIG_BLOCK, &pipe_, &before_);
  }
  ~HoldSigpipe() {
    if (raised && !was_pending_) {
      sigset_t pending;
      sigpending(&pending);
      int sig = 0;
      if (sigismember(&pending, SIGPIPE) == 1) sigwait(&pipe_, &sig);
    }
    pthread_sigmask(SIG_SETMASK, &before_, nullptr);
  }
  bool raised = false;

 private:
  sigset_t pipe_, before_;
  bool was_pending_ = false;
};

int ExitCode(int status) { return WIFEXITED(status) ? WEXITSTATUS(status) : -WTERMSIG(status); }

std::mutex start_mutex;  // so one thread's new process can't inherit another's pipes before they are marked

}  // namespace

Process::Process(const std::filesystem::path& exe, const std::vector<std::string>& args,
                 const std::filesystem::path& run_dir, const std::filesystem::path& err) {
  // everything the child needs is made before the fork: after it, only system calls are safe
  std::string exe_s = exe.string(), dir_s = run_dir.string(), err_s = err.string();
  std::vector<std::string> words = args;
  std::vector<char*> argv{exe_s.data()};
  for (auto& w : words) argv.push_back(w.data());
  argv.push_back(nullptr);

  std::lock_guard<std::mutex> lock(start_mutex);
  Fd in_read, in_write, out_read, out_write, fail_read, fail_write;
  Pipe(in_read, in_write);
  Pipe(out_read, out_write);
  Pipe(fail_read, fail_write);  // carries errno if the child can't get as far as running exe; closed by exec if it can

  pid_t pid = ::fork();
  if (pid < 0) Fail("fork");
  if (pid == 0) {
    int e = ::chdir(dir_s.c_str()) == 0 ? ::open(err_s.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0666) : -1;
    if (e >= 0 && ::dup2(in_read.fd, 0) == 0 && ::dup2(out_write.fd, 1) == 1 && ::dup2(e, 2) == 2) {
      ::signal(SIGPIPE, SIG_DFL);
      ::execv(exe_s.c_str(), argv.data());
    }
    int why = errno;
    ssize_t ignored = ::write(fail_write.fd, &why, sizeof why);
    (void)ignored;
    ::_exit(127);
  }
  fail_write.Close();
  int why = 0;
  ssize_t n;
  do n = ::read(fail_read.fd, &why, sizeof why);
  while (n < 0 && errno == EINTR);
  if (n > 0) {
    while (::waitpid(pid, nullptr, 0) < 0 && errno == EINTR) {
    }
    Fail("can't run " + exe_s + " in " + dir_s, why);
  }
  pid_ = pid;
  in_ = in_write.Release();
  out_ = out_read.Release();
}

Process::~Process() {
  if (in_ >= 0) ::close(in_);
  if (out_ >= 0) ::close(out_);
  if (!code_) {
    ::kill(pid_, SIGKILL);
    Wait();
  }
}

bool Process::Write(const void* data, std::size_t size) {
  HoldSigpipe hold;
  const char* p = static_cast<const char*>(data);
  while (size > 0) {
    ssize_t n = ::write(in_, p, std::min<std::size_t>(size, 1 << 30));
    if (n < 0) {
      if (errno == EINTR) continue;
      if (errno == EPIPE) {
        hold.raised = true;
        return false;
      }
      Fail("write to SWAT+");
    }
    p += n;
    size -= static_cast<std::size_t>(n);
  }
  return true;
}

std::size_t Process::Read(void* data, std::size_t size) {
  while (true) {
    ssize_t n = ::read(out_, data, std::min<std::size_t>(size, 1 << 30));
    if (n >= 0) return static_cast<std::size_t>(n);
    if (errno != EINTR) Fail("read from SWAT+");
  }
}

int Process::Wait() {
  if (!code_) {
    int status = 0;
    pid_t r;
    do r = ::waitpid(pid_, &status, 0);
    while (r < 0 && errno == EINTR);
    code_ = r == pid_ ? ExitCode(status) : -1;
  }
  return *code_;
}

std::optional<int> Process::WaitFor(std::chrono::seconds limit) {
  auto end = std::chrono::steady_clock::now() + limit;
  while (!code_) {
    int status = 0;
    pid_t r = ::waitpid(pid_, &status, WNOHANG);
    if (r == pid_) {
      code_ = ExitCode(status);
    } else if (r < 0 && errno != EINTR) {
      code_ = -1;
    } else if (std::chrono::steady_clock::now() >= end) {
      break;
    } else {
      std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
  }
  return code_;
}

}  // namespace swatplus_bmi
