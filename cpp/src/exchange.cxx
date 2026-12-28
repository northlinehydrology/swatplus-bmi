#include "exchange.hxx"

#include <algorithm>
#include <cctype>
#include <cstring>
#include <fstream>
#include <iterator>
#include <limits>
#include <locale>
#include <optional>
#include <sstream>

#include "folders.hxx"
#include "swatplus_bmi.hxx"

namespace fs = std::filesystem;

namespace swatplus_bmi {
namespace {

// SWAT+'s printed unit labels that aren't UDUNITS strings, or that UDUNITS reads as something else ("tons" as the
// U.S. short ton, where SWAT+ means the tonne): exchange.py's UDUNITS, which tests/test_cpp.py holds this to
std::string Udunits(const std::string& label) {
  static const std::unordered_map<std::string, std::string> units = {
      {"kgha", "kg ha-1"}, {"kg/ha_N", "kg ha-1"}, {"kg/ha_P", "kg ha-1"}, {"kgN", "kg"},   {"kgP", "kg"},
      {"tons", "t"},       {"tha", "t ha-1"},      {"mj/m^2", "MJ m-2"},   {"----", "1"},   {"---", "1"},
      {"frac", "1"},
  };
  auto it = units.find(label);
  return it == units.end() ? label : it->second;
}

// Numbers are read in the C locale, whatever the program's is.
std::optional<double> Number(const std::string& word) {
  std::string lower = word;
  std::transform(lower.begin(), lower.end(), lower.begin(), [](unsigned char c) { return std::tolower(c); });
  if (lower == "nan") return std::numeric_limits<double>::quiet_NaN();
  std::istringstream in(word);
  in.imbue(std::locale::classic());
  double v = 0;
  if (!(in >> v) || in.peek() != std::istringstream::traits_type::eof()) return std::nullopt;
  return v;
}

std::vector<std::string> Words(const std::string& line) {
  std::istringstream in(line);
  return {std::istream_iterator<std::string>(in), std::istream_iterator<std::string>()};
}

std::string FirstWord(const std::string& line) { return line.substr(0, line.find(' ')); }

std::string Rest(const std::string& line) {
  std::size_t i = line.find(' ');
  return i == std::string::npos ? std::string() : line.substr(i + 1);
}

// Whole numbers from a reply: exactly count of them
std::vector<int> Integers(const std::string& line, const std::string& rest, std::size_t count) {
  std::istringstream in(rest);
  in.imbue(std::locale::classic());
  std::vector<int> out;
  for (int v; in >> v;) out.push_back(v);
  if (!in.eof() || out.size() != count) throw ExchangeError("a reply that isn't in the protocol: " + line);
  return out;
}

std::string Tail(const fs::path& file, std::size_t size) {
  std::ifstream in(file, std::ios::binary);
  std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  return text.size() > size ? text.substr(text.size() - size) : text;
}

std::vector<std::int32_t> OneBased(std::vector<std::int32_t> indices) {
  for (std::int32_t& i : indices) ++i;
  return indices;
}

std::vector<std::string> Arguments(const Settings& settings) {
  std::vector<std::string> args = StartOptions(settings);
  args.insert(args.begin(), "--exchange");
  return args;
}

}  // namespace

Exchange::Exchange(const fs::path& exe, const fs::path& run_dir, const Settings& settings, const std::string& build)
    : exe_(exe), run_dir_(run_dir), settings_(settings),
      process_(exe, Arguments(settings), run_dir, run_dir / "exchange.err") {
  ReadCatalog(build);
}

Exchange::Exchange(const Exchange& parent, const fs::path& run_dir, pid_t pid, const BranchPipes& pipes)
    : exe_(parent.exe_), run_dir_(run_dir), settings_(parent.settings_), process_(pid, pipes),
      catalog_(parent.catalog_) {
  ReadPause();
}

// -- lines and bytes --------------------------------------------------------------------------------------------

void Exchange::Send(const std::string& line) {
  const std::string text = line + "\n";
  SendBytes(text.data(), text.size());
}

void Exchange::SendBytes(const void* data, std::size_t size) {
  if (!process_.Write(data, size)) Died("SWAT+ closed its input");
}

bool Exchange::Fill() {
  buffer_.resize(1 << 16);
  next_ = 0;
  buffer_.resize(process_.Read(buffer_.data(), buffer_.size()));
  return !buffer_.empty();
}

std::string Exchange::Line() {
  while (true) {
    std::string line;
    while (true) {
      const std::size_t end = buffer_.find('\n', next_);
      if (end != std::string::npos) {
        line.append(buffer_, next_, end - next_);
        next_ = end + 1;
        break;
      }
      line.append(buffer_, next_, std::string::npos);
      if (!Fill()) Died("SWAT+ stopped");
    }
    if (!line.empty() && line.back() == '\r') line.pop_back();
    if (line.rfind("@error", 0) == 0) throw ExchangeError(Rest(line));
    if (!line.empty() && line[0] == '@') return line;
    std::ofstream(run_dir_ / "exchange.log", std::ios::app) << line << '\n';  // a console message
  }
}

std::string Exchange::Expect(const std::string& tag) {
  const std::string line = Line();
  if (FirstWord(line) != tag) throw ExchangeError("expected " + tag + ", got: " + line);
  return Rest(line);
}

// @bin n, then n 8-byte reals as SWAT+ holds them: both ends are on this machine, so in its byte order
void Exchange::ReadArray(double* dest, std::size_t size) {
  const std::string rest = Expect("@bin");
  const std::size_t n = static_cast<std::size_t>(Integers("@bin " + rest, rest, 1)[0]);
  if (n != size)
    throw ExchangeError("SWAT+ sent " + std::to_string(n) + " values where " + std::to_string(size) + " were due");
  char* out = reinterpret_cast<char*>(dest);
  std::size_t left = 8 * n;
  const std::size_t held = std::min(left, buffer_.size() - next_);
  std::memcpy(out, buffer_.data() + next_, held);
  next_ += held;
  out += held;
  left -= held;
  while (left > 0) {
    const std::size_t got = process_.Read(out, left);
    if (got == 0) Died("SWAT+ stopped partway through " + std::to_string(n) + " values");
    out += got;
    left -= got;
  }
}

void Exchange::Died(const std::string& what) {
  const std::optional<int> code = process_.WaitFor(std::chrono::seconds(30));
  std::string text = what;
  if (!code) text += " but is still running";
  else if (process_.child()) text += " (exit code " + std::to_string(*code) + ")";
  const std::string err = Tail(run_dir_ / "exchange.err", 2000);
  if (!err.empty()) {
    text += ":\n" + err;
  } else {
    const std::string log = Tail(run_dir_ / "exchange.log", 2000);
    if (!log.empty()) text += "; the end of exchange.log:\n" + log;
  }
  throw ExchangeError(text);
}

// -- startup ----------------------------------------------------------------------------------------------------

void Exchange::ReadCatalog(const std::string& build) {
  std::string engine_build;
  int protocol = 0;
  while (true) {
    const std::string line = Line(), tag = FirstWord(line), rest = Rest(line);
    auto bad = [&] { return ExchangeError("a reply that isn't in the protocol: " + line); };
    if (tag == "@ready") {
      break;
    } else if (tag == "@hello") {
      protocol = Integers(line, Rest(rest), 1)[0];
      if (protocol != kProtocol)
        throw ExchangeError("SWAT+ speaks exchange protocol " + std::to_string(protocol) + ", this wrapper " +
                            std::to_string(kProtocol));
    } else if (tag == "@build") {
      engine_build = rest;
    } else if (tag == "@start") {
      const std::vector<int> v = Integers(line, rest, 2);
      catalog_.start_year = v[0];
      catalog_.start_day = v[1];
    } else if (tag == "@days") {
      catalog_.days = Integers(line, rest, 1)[0];
    } else if (tag == "@grid") {
      Grid grid;
      grid.name = FirstWord(rest);
      const int n = Integers(line, Rest(rest), 1)[0];
      for (int i = 0; i < n; ++i) {
        const std::string object = Expect("@obj");   // grid index name longitude latitude area [mid-depth]
        const std::vector<std::string> w = Words(object);
        std::vector<double> v;
        for (std::size_t k = 3; k < w.size(); ++k)
          if (auto number = Number(w[k])) v.push_back(*number);
        if (w.size() < 6 || v.size() != w.size() - 3) throw ExchangeError("an object that can't be read: " + object);
        grid.names.push_back(w[2]);
        grid.x.push_back(v[0]);
        grid.y.push_back(v[1]);
        if (v.size() > 3) grid.z.push_back(v[3]);
      }
      catalog_.grids.push_back(std::move(grid));
    } else if (tag == "@var") {
      const std::string after_name = Rest(rest), after_grid = Rest(after_name);
      Variable v;
      v.name = FirstWord(rest);
      v.grid = FirstWord(after_name);
      v.settable = FirstWord(after_grid) == "in";
      v.units = Udunits(Rest(after_grid));   // the rest of the line: units have spaces
      if (v.units.empty()) throw bad();
      catalog_.variables.push_back(std::move(v));
    }  // @model, and anything a later engine adds, isn't needed here
  }
  if (protocol == 0 || catalog_.days <= 0) throw ExchangeError("SWAT+'s catalog is incomplete");
  // SWAT+ ignores a start option it doesn't know, so an older build would quietly run without a setting asked for
  if (engine_build != build)
    throw ExchangeError("the SWAT+ executable was built from other swatplus-bmi sources (build " + engine_build +
                        ", these sources " + build + "): rebuild it with ./build.sh, or use the one from this release");
  ReadPause();
}

void Exchange::ReadPause() {
  const std::string line = Line(), tag = FirstWord(line);
  if (tag == "@paused") {
    days_done_ = Integers(line, Rest(line), 3)[0];  // and the next day's year and day of year
  } else if (tag == "@ended") {
    days_done_ = Integers(line, Rest(line), 1)[0];
    ended_ = true;
  } else {
    throw ExchangeError("expected @paused or @ended, got: " + line);
  }
}

// -- commands ---------------------------------------------------------------------------------------------------

void Exchange::Run(int days) {
  if (ended_) throw ExchangeError("the simulation has ended");
  Send("run " + std::to_string(days));
  ReadPause();
}

void Exchange::Get(const std::string& name, double* dest, std::size_t size) {
  Send("get " + name);
  ReadArray(dest, size);
}

// A command with arrays to follow: SWAT+ checks it and answers @send, or refuses it, and then nothing is sent
void Exchange::GetAt(const std::string& name, const std::vector<std::int32_t>& indices, double* dest) {
  const std::vector<std::int32_t> i = OneBased(indices);
  Send("geti " + name + " " + std::to_string(i.size()));
  Expect("@send");
  SendBytes(i.data(), 4 * i.size());
  ReadArray(dest, i.size());
}

void Exchange::Set(const std::string& name, const double* values, std::size_t size) {
  Send("setv " + name + " " + std::to_string(size));
  Expect("@send");
  SendBytes(values, 8 * size);
  Expect("@ok");
}

void Exchange::SetAt(const std::string& name, const std::vector<std::int32_t>& indices,
                     const std::vector<double>& values) {
  const std::vector<std::int32_t> i = OneBased(indices);
  Send("seti " + name + " " + std::to_string(i.size()));
  Expect("@send");
  SendBytes(i.data(), 4 * i.size());
  SendBytes(values.data(), 8 * values.size());
  Expect("@ok");
}

// -- snapshots --------------------------------------------------------------------------------------------------

std::unique_ptr<Exchange> Exchange::Branch(const fs::path& run_dir) {
  if (ended_) throw ExchangeError("the simulation has ended; nothing left to branch");
  CheckNew(run_dir, run_dir_);
  const BranchPipes pipes;
  const std::string command = "branch " + Quoted(run_dir) + ' ' + Quoted(run_dir_) + ' ' + Quoted(pipes.commands()) +
                              ' ' + Quoted(pipes.replies());
  Send("flush");   // so the files copied are complete up to this pause
  Expect("@ok");
  NewFolder folder(run_dir);
  CopyRun(run_dir_, run_dir);
  Send(command);
  const std::string pid = Expect("@branched");
  std::unique_ptr<Exchange> branch;
  try {
    branch.reset(new Exchange(*this, run_dir, Integers("@branched " + pid, pid, 1)[0], pipes));
  } catch (const std::exception& e) {
    throw ExchangeError("the branch in " + run_dir.string() + " didn't start: " + e.what() + "\n" +
                        Tail(run_dir / "exchange.err", 2000));
  }
  folder.Keep();
  return branch;
}

void Exchange::Save(const fs::path& path) {
  if (ended_) throw ExchangeError("the simulation has ended; nothing left to save");
  CheckNew(path, run_dir_);
  const std::string command = "save " + Quoted(path / "state.bin") + ' ' + Quoted(run_dir_);
  NewFolder folder(path);
  Send(command);   // SWAT+ writes out its open files too
  Expect("@ok");
  CopyRun(run_dir_, path / "run");
  std::ofstream day(path / "day");
  day << days_done_ << '\n';
  day.close();
  if (!day) throw std::runtime_error("can't write " + (path / "day").string());
  WriteRecord(path, settings_);
  folder.Keep();
}

std::unique_ptr<Exchange> Exchange::Load(const fs::path& path, const fs::path& exe, const fs::path& run_dir,
                                         const Settings& settings, const std::string& build) {
  const std::string command = "load " + Quoted(path / "state.bin");
  CopySavedRun(path / "run", run_dir);
  auto x = std::make_unique<Exchange>(exe, run_dir, settings, build);
  x->Send(command);   // SWAT+ runs forward to the saved day without computing it and takes the state
  x->Expect("@restore");
  CopyRun(path / "run", run_dir);   // the output files again, which SWAT+ began anew at startup
  x->Send("restored");
  x->ReadPause();
  return x;
}

// -- the end ----------------------------------------------------------------------------------------------------

int Exchange::Finish() {
  Send("finish");
  return WaitForEnd();
}

int Exchange::Stop() {
  Send("stop");
  Expect("@bye");
  return WaitForEnd();
}

int Exchange::WaitForEnd() {
  while (Fill()) {   // so SWAT+ never waits on a full pipe
  }
  return process_.Wait();
}

}  // namespace swatplus_bmi
