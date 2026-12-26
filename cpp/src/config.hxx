// What Initialize is given: a project folder or a TOML file, as src/swatplus_bmi/bmi.py and settings.py read it.

#ifndef SWATPLUS_BMI_CONFIG_HXX
#define SWATPLUS_BMI_CONFIG_HXX

#include <filesystem>
#include <map>
#include <string>
#include <vector>

namespace swatplus_bmi {

struct Config {
  std::filesystem::path project;
  std::filesystem::path run_dir;      // empty: run in the project folder
  std::filesystem::path executable;
  std::vector<std::string> options;   // SWAT+'s start options for the settings that aren't stock
};

// Throws std::invalid_argument, saying what is wrong, before anything is run or written.
Config ReadConfig(const std::string& config_file);

// The part of TOML the config uses: `key = "string"` or 'string', comments and blank lines. Anything else throws.
std::map<std::string, std::string> ParseToml(const std::string& text, const std::string& where);

// The folder SWAT+ runs in: the project, or run_dir made anew as a copy of it.
std::filesystem::path PrepareRunDir(const Config& config);

}  // namespace swatplus_bmi

#endif
