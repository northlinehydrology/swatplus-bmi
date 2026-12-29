#include "settings.hxx"

#include <algorithm>
#include <fstream>
#include <sstream>
#include <stdexcept>

#include "config.hxx"

namespace fs = std::filesystem;

namespace swatplus_bmi {
namespace {

struct Setting {
  std::string key, stock, option;
  std::vector<std::string> values;
};

// settings.py's SETTINGS: a setting that changes what SWAT+ computes goes to it as a start option
const std::vector<Setting>& Table() {
  static const std::vector<Setting> table = {
      {"held_lateral", "none", "--held-lateral=", {"none", "swat"}},
      {"routing_fix", "none", "--routing-fix=", {"none", "muskingum_daily"}},
      {"channel_surface", "swat", "--channel-surface=", {"swat", "land"}},
      {"channel_routing", "daily", "--channel-routing=", {"daily", "hourly"}},
  };
  return table;
}

const char* const kRecord = "settings.toml";

}  // namespace

Settings SettingsFrom(const std::map<std::string, std::string>& given) {
  Settings out;
  for (const Setting& s : Table()) {
    auto it = given.find(s.key);
    const std::string value = it == given.end() ? s.stock : it->second;
    if (std::find(s.values.begin(), s.values.end(), value) == s.values.end()) {
      std::string allowed;
      for (const std::string& v : s.values) allowed += (allowed.empty() ? "\"" : " or \"") + v + "\"";
      throw std::invalid_argument(s.key + " is " + allowed + ", not \"" + value + "\"");
    }
    out[s.key] = value;
  }
  return out;
}

std::vector<std::string> StartOptions(const Settings& settings) {
  std::vector<std::string> out;
  for (const Setting& s : Table())
    if (settings.at(s.key) != s.stock) out.push_back(s.option + settings.at(s.key));
  return out;
}

void WriteRecord(const fs::path& folder, const Settings& settings) {
  std::ofstream out(folder / kRecord);
  out << "# The run settings that change what SWAT+ computes, as this state was saved with them\n"
         "# (swatplus-bmi " SWATPLUS_BMI_VERSION "). A load checks them against the loading run's: see\n"
         "# SwatPlusBmi.load_state and SWATPLUS_FIXES.md. SWAT+ checks them against state.bin\n"
         "# when it loads.\n";
  for (const Setting& s : Table()) out << s.key << " = \"" << settings.at(s.key) << "\"\n";
  out.close();
  if (!out) throw std::runtime_error("can't write " + (folder / kRecord).string());
}

std::optional<Settings> ReadRecord(const fs::path& folder) {
  const fs::path path = folder / kRecord;
  if (!fs::exists(path)) return std::nullopt;
  std::ifstream in(path);
  std::ostringstream text;
  text << in.rdbuf();
  if (!in) throw std::runtime_error("can't read " + path.string());
  const std::map<std::string, std::string> given = ParseToml(text.str(), path.string());
  const Settings settings = SettingsFrom(given);
  for (const auto& [key, value] : given)
    if (!settings.count(key)) throw std::invalid_argument(path.string() + ": " + key + " is not a run setting");
  return settings;
}

std::vector<std::string> Differences(const Settings& state, const Settings& run) {
  std::vector<std::string> out;
  for (const Setting& s : Table())
    if (state.at(s.key) != run.at(s.key))
      out.push_back(s.key + ": the state \"" + state.at(s.key) + "\", this run \"" + run.at(s.key) + "\"");
  return out;
}

}  // namespace swatplus_bmi
