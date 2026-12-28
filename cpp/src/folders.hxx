// The folders SWAT+ runs in and saves to: which may be replaced, and how they are copied. Paths given are absolute.

#ifndef SWATPLUS_BMI_FOLDERS_HXX
#define SWATPLUS_BMI_FOLDERS_HXX

#include <filesystem>
#include <string>

namespace swatplus_bmi {

// absolute, links and .. resolved, no trailing slash
std::filesystem::path Resolve(const std::filesystem::path& path);

// A path as SWAT+ reads it from a command: in quotes. Throws std::invalid_argument for one it can't be given, over 1024
// characters or with a quote in it.
std::string Quoted(const std::filesystem::path& path);

// path is folder, or somewhere in it
bool Inside(const std::filesystem::path& path, const std::filesystem::path& folder);

// Throws std::invalid_argument unless run_dir isn't there, is empty, or is a folder SWAT+ was run in before.
void CheckReplaceable(const std::filesystem::path& run_dir);

// run_dir made anew as a copy of the project. Run folders in the project are left out, this one among them, so they can
// be kept there.
void CopyProject(const std::filesystem::path& project, const std::filesystem::path& run_dir);

// run_dir made anew as the run folder of a saved state.
void CopySavedRun(const std::filesystem::path& saved, const std::filesystem::path& run_dir);

// Everything in from, over what is in to, but SWAT+'s standard error.
void CopyRun(const std::filesystem::path& from, const std::filesystem::path& to);

// Throws std::invalid_argument for a branch's or a saved state's folder that is there already, or is inside the run
// folder that is copied into it, or can't be given to SWAT+.
void CheckNew(const std::filesystem::path& folder, const std::filesystem::path& run_dir);

// Throws std::invalid_argument for a folder that isn't a whole saved state, is inside the run folder a load removes, or
// can't be given to SWAT+.
void CheckSaved(const std::filesystem::path& state, const std::filesystem::path& run_dir);

// A folder being made: removed again unless it is kept.
class NewFolder {
 public:
  explicit NewFolder(const std::filesystem::path& path);
  ~NewFolder();
  NewFolder(const NewFolder&) = delete;
  NewFolder& operator=(const NewFolder&) = delete;
  void Keep() { keep_ = true; }

 private:
  std::filesystem::path path_;
  bool keep_ = false;
};

}  // namespace swatplus_bmi

#endif
