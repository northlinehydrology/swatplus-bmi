// The run settings that change what SWAT+ computes, and their record with a saved state (src/swatplus_bmi/settings.py).

#ifndef SWATPLUS_BMI_SETTINGS_HXX
#define SWATPLUS_BMI_SETTINGS_HXX

#include <filesystem>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace swatplus_bmi {

using Settings = std::map<std::string, std::string>;  // every setting, by its key in the config

// What given says, stock where it says nothing. Throws std::invalid_argument for a value a setting doesn't have; keys
// that aren't settings are left out.
Settings SettingsFrom(const std::map<std::string, std::string>& given);

// SWAT+'s start options for the settings that aren't stock, so a stock run starts as it always has.
std::vector<std::string> StartOptions(const Settings& settings);

// settings.toml in a saved state's folder. Read gives nothing if there is none (saved by 0.22 or before).
void WriteRecord(const std::filesystem::path& folder, const Settings& settings);
std::optional<Settings> ReadRecord(const std::filesystem::path& folder);

// One line for each setting the state and the run differ in.
std::vector<std::string> Differences(const Settings& state, const Settings& run);

}  // namespace swatplus_bmi

#endif
