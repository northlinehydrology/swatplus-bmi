#include "config.hxx"

#include <cstdlib>
#include <fstream>
#include <sstream>
#include <stdexcept>

#include "folders.hxx"

namespace fs = std::filesystem;

namespace swatplus_bmi {

std::map<std::string, std::string> ParseToml(const std::string& text, const std::string& where) {
  std::map<std::string, std::string> out;
  std::istringstream lines(text);
  std::string line;
  for (int number = 1; std::getline(lines, line); ++number) {
    auto fail = [&](const std::string& why) -> std::invalid_argument {
      return std::invalid_argument(where + ", line " + std::to_string(number) + ": " + why);
    };
    const char* blank = " \t\r";
    std::size_t i = line.find_first_not_of(blank);
    if (i == std::string::npos || line[i] == '#') continue;
    if (line[i] == '[') {
      if (line.compare(i, 13, "[[parameter]]") == 0)
        throw fail("parameter changes are made by the Python wrapper only, so far: make them there, or in the "
                   "project's calibration.cal");
      throw fail("a table isn't part of this config: " + line.substr(i));
    }
    std::size_t end = line.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-", i);
    std::string key = line.substr(i, end == std::string::npos ? end : end - i);
    i = end == std::string::npos ? end : line.find_first_not_of(blank, end);
    if (key.empty() || i == std::string::npos || line[i] != '=') throw fail("expected key = \"value\"");
    i = line.find_first_not_of(blank, i + 1);
    if (i == std::string::npos || (line[i] != '"' && line[i] != '\'')) throw fail(key + " must be a string in quotes");
    const char quote = line[i];
    if (line.compare(i, 3, std::string(3, quote)) == 0) throw fail("multi-line strings aren't read here");
    std::string value;
    for (++i; i < line.size() && line[i] != quote; ++i) {
      if (quote == '"' && line[i] == '\\') {
        ++i;
        const char c = i < line.size() ? line[i] : '\0';
        if (c == '"' || c == '\\') value += c;
        else if (c == 't') value += '\t';
        else throw fail("the escape \\" + std::string(1, c) + " isn't read here; use 'single quotes' for a path with \\");
      } else {
        value += line[i];
      }
    }
    if (i >= line.size()) throw fail("the string has no closing quote");
    i = line.find_first_not_of(blank, i + 1);
    if (i != std::string::npos && line[i] != '#') throw fail("unexpected text after the value: " + line.substr(i));
    if (!out.emplace(key, value).second) throw fail(key + " is given twice");
  }
  return out;
}

Config ReadConfig(const std::string& config_file) {
  if (config_file.empty()) throw std::invalid_argument("Initialize needs a SWAT+ project folder or a TOML config file");
  const fs::path path = fs::absolute(config_file);
  std::map<std::string, std::string> given;
  if (fs::is_directory(path)) {
    given["project"] = path.string();
  } else {
    std::ifstream file(path);
    if (!file) throw std::invalid_argument("can't read " + path.string());
    std::ostringstream text;
    text << file.rdbuf();
    given = ParseToml(text.str(), path.string());
  }
  auto value = [&](const std::string& key) {
    auto it = given.find(key);
    return it == given.end() ? std::string() : it->second;
  };
  const fs::path base = path.parent_path();   // the config's paths are relative to it

  Config c;
  if (value("project").empty()) throw std::invalid_argument(path.string() + " names no project");
  c.project = Resolve(base / value("project"));
  if (!fs::exists(c.project / "file.cio")) throw std::invalid_argument("no file.cio in " + c.project.string());
  if (!value("run_dir").empty()) {
    c.run_dir = Resolve(base / value("run_dir"));
    if (Inside(c.project, c.run_dir))
      throw std::invalid_argument("run_dir is replaced by a copy of the project, so it can't be the project folder or "
                                  "hold it: " + c.run_dir.string());
    CheckReplaceable(c.run_dir);
  }
  c.settings = SettingsFrom(given);
  const char* env = std::getenv("SWATPLUS_EXCHANGE");
  if (!value("executable").empty()) c.executable = fs::absolute(base / value("executable"));
  else if (env && *env) c.executable = fs::absolute(env);
  else
    throw std::invalid_argument("no SWAT+ exchange executable: set SWATPLUS_EXCHANGE to it, or give executable in the "
                                "config (build it with ./build.sh, or see `swatplus-bmi where`)");
  if (!fs::is_regular_file(c.executable))
    throw std::invalid_argument("the SWAT+ exchange executable isn't there: " + c.executable.string());
  return c;
}

}  // namespace swatplus_bmi
