#include "folders.hxx"

#include <fstream>
#include <stdexcept>
#include <system_error>

namespace fs = std::filesystem;

namespace swatplus_bmi {
namespace {

// SWAT+'s standard error, in every folder either wrapper has run it in
const char* const kRanHere = "exchange.err";

void CheckApart(const fs::path& folder, const fs::path& run_dir) {
  if (Inside(folder, run_dir))
    throw std::invalid_argument(folder.string() + " is inside the run folder " + run_dir.string() +
                                ": keep it somewhere else");
}

void CopyWithoutRuns(const fs::path& from, const fs::path& to) {
  fs::create_directories(to);
  for (const fs::directory_entry& entry : fs::directory_iterator(from)) {
    const fs::path& p = entry.path();
    if (!entry.is_directory()) fs::copy_file(p, to / p.filename(), fs::copy_options::overwrite_existing);
    else if (!fs::exists(p / kRanHere)) CopyWithoutRuns(p, to / p.filename());
  }
}

void MakeAnew(const fs::path& run_dir) {
  CheckReplaceable(run_dir);
  fs::remove_all(run_dir);
  fs::create_directories(run_dir);
  std::ofstream(run_dir / kRanHere);   // first, so a start that fails can be tried again
}

}  // namespace

std::string Quoted(const fs::path& path) {
  const std::string text = path.string();
  if (text.size() > 1024 || text.find_first_of("\"\n") != std::string::npos)
    throw std::invalid_argument("SWAT+ can't be given this path (over 1024 characters, or with a \" in it): " + text);
  return '"' + text + '"';
}

fs::path Resolve(const fs::path& path) {
  const fs::path r = fs::weakly_canonical(fs::absolute(path));
  return r.has_filename() ? r : r.parent_path();
}

bool Inside(const fs::path& path, const fs::path& folder) {
  auto p = path.begin();
  for (auto f = folder.begin(); f != folder.end(); ++f, ++p)
    if (p == path.end() || *p != *f) return false;
  return true;
}

void CheckReplaceable(const fs::path& run_dir) {
  if (fs::exists(run_dir) && !(fs::is_directory(run_dir) && (fs::is_empty(run_dir) || fs::exists(run_dir / kRanHere))))
    throw std::invalid_argument(run_dir.string() + " exists and swatplus-bmi didn't make it, so it isn't replaced: "
                                "give another run folder, or remove it yourself");
}

void CopyProject(const fs::path& project, const fs::path& run_dir) {
  MakeAnew(run_dir);
  CopyWithoutRuns(project, run_dir);
}

void CopySavedRun(const fs::path& saved, const fs::path& run_dir) {
  MakeAnew(run_dir);
  CopyRun(saved, run_dir);
}

void CopyRun(const fs::path& from, const fs::path& to) {
  fs::create_directories(to);
  for (const fs::directory_entry& entry : fs::directory_iterator(from)) {
    const fs::path& p = entry.path();
    if (entry.is_directory()) CopyRun(p, to / p.filename());
    else if (p.filename() != kRanHere)
      fs::copy_file(p, to / p.filename(), fs::copy_options::overwrite_existing);
  }
}

void CheckNew(const fs::path& folder, const fs::path& run_dir) {
  CheckApart(folder, run_dir);
  Quoted(folder / "state.bin");
  if (fs::exists(folder)) throw std::invalid_argument(folder.string() + " already exists");
}

void CheckSaved(const fs::path& state, const fs::path& run_dir) {
  for (const char* part : {"state.bin", "run/file.cio"})
    if (!fs::is_regular_file(state / part))
      throw std::invalid_argument(state.string() + " isn't a saved state: it has no " + part);
  CheckApart(state, run_dir);
  Quoted(state / "state.bin");
}

NewFolder::NewFolder(const fs::path& path) : path_(path) { fs::create_directories(path); }

NewFolder::~NewFolder() {
  std::error_code ignored;
  if (!keep_) fs::remove_all(path_, ignored);
}

}  // namespace swatplus_bmi
