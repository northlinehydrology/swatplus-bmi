// Whether a process that isn't ours has ended, asked over and over while it ends, as a branch's is. On Linux it can end
// between its /proc file being opened and read, about once in 700 times.

#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>

#include <chrono>
#include <exception>
#include <iostream>

#include "../src/process.hxx"

int main() {
  const int processes = 6000;
  int failed = 0;
  for (int i = 0; i < processes; ++i) {
    int pipe[2];
    if (::pipe(pipe) != 0) return 2;
    const pid_t middle = ::fork();
    if (middle < 0) return 2;
    if (middle == 0) {   // ends at once, so its own child is nobody's here
      const pid_t orphan = ::fork();
      if (orphan == 0) {
        ::close(pipe[0]);
        ::close(pipe[1]);
        ::usleep(static_cast<useconds_t>(i % 300));
        ::_exit(0);
      }
      ::_exit(::write(pipe[1], &orphan, sizeof orphan) == sizeof orphan ? 0 : 1);
    }
    pid_t orphan = -1;
    const bool made = ::read(pipe[0], &orphan, sizeof orphan) == sizeof orphan && orphan > 0;
    ::close(pipe[0]);
    ::close(pipe[1]);
    ::waitpid(middle, nullptr, 0);
    if (!made) return 2;
    const auto end = std::chrono::steady_clock::now() + std::chrono::seconds(30);
    bool gone = false;
    try {
      while (!(gone = swatplus_bmi::Gone(orphan)) && std::chrono::steady_clock::now() < end) {
      }
    } catch (const std::exception& e) {
      if (failed == 0) std::cerr << e.what() << '\n';
    }
    if (!gone) ++failed;
  }
  std::cout << failed << " of " << processes << " not seen to end\n";
  return failed == 0 ? 0 : 1;
}
