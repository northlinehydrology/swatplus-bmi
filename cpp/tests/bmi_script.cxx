// Runs a script of BMI calls and prints everything they give, doubles as their 64 bits in hex, so tests/test_cpp.py
// can compare it line by line with the same script run through the Python wrapper.
//
//     bmi_script <config> <script>
//
// A call that throws prints "refused <call>" here and its message on standard error, and the script goes on.

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include <swatplus_bmi.hxx>

namespace {

std::string Hex(double v) {
  std::uint64_t bits;
  std::memcpy(&bits, &v, 8);
  if (v != v) return "nan";
  char text[17];
  std::snprintf(text, sizeof text, "%016llx", static_cast<unsigned long long>(bits));
  return text;
}

double FromHex(const std::string& word) {
  if (word == "nan") return std::nan("");
  const std::uint64_t bits = std::strtoull(word.c_str(), nullptr, 16);
  double v;
  std::memcpy(&v, &bits, 8);
  return v;
}

void Print(const std::string& what, const std::vector<double>& values) {
  std::cout << what;
  for (double v : values) std::cout << ' ' << Hex(v);
  std::cout << '\n';
}

using Model = swatplus_bmi::SwatPlusBmi;

std::vector<double> Get(Model& m, const std::string& name) {
  std::vector<double> v(static_cast<std::size_t>(m.GetGridSize(m.GetVarGrid(name))));
  m.GetValue(name, v.data());
  return v;
}

void Info(Model& m) {
  std::cout << "component " << m.GetComponentName() << '\n'
            << "items " << m.GetInputItemCount() << ' ' << m.GetOutputItemCount() << '\n'
            << "time " << Hex(m.GetStartTime()) << ' ' << Hex(m.GetEndTime()) << ' ' << Hex(m.GetTimeStep()) << ' '
            << m.GetTimeUnits() << '\n';
  for (const auto& n : m.GetInputVarNames()) std::cout << "input " << n << '\n';
  int grids = 0;
  for (const auto& n : m.GetOutputVarNames()) {
    const int g = m.GetVarGrid(n);
    if (g >= grids) grids = g + 1;
    std::cout << "output " << n << ' ' << g << ' ' << m.GetVarType(n) << ' ' << m.GetVarItemsize(n) << ' '
              << m.GetVarNbytes(n) << ' ' << m.GetVarLocation(n) << ' ' << m.GetVarUnits(n) << '\n';
  }
  for (int g = 0; g < grids; ++g) {
    std::cout << "grid " << g << ' ' << m.GetGridType(g) << ' ' << m.GetGridRank(g) << ' ' << m.GetGridSize(g) << ' '
              << m.GetGridNodeCount(g) << ' ' << m.GetGridEdgeCount(g) << ' ' << m.GetGridFaceCount(g) << '\n';
    std::vector<double> v(static_cast<std::size_t>(m.GetGridSize(g)));
    m.GetGridX(g, v.data());
    Print("x", v);
    m.GetGridY(g, v.data());
    Print("y", v);
    if (m.GetGridRank(g) == 3) {
      m.GetGridZ(g, v.data());
      Print("z", v);
    }
    for (const auto& n : m.GetGridObjectNames(g)) std::cout << "object " << n << '\n';
  }
}

void Call(Model& m, const std::string& line) {
  std::istringstream in(line);
  std::string call, name;
  in >> call;
  if (call == "info") {
    Info(m);
  } else if (call == "update") {
    m.Update();
  } else if (call == "until") {
    double t;
    in >> t;
    m.UpdateUntil(t);
  } else if (call == "time") {
    Print("time", {m.GetCurrentTime()});
  } else if (call == "getall") {
    for (const auto& n : m.GetOutputVarNames()) Print(n, Get(m, n));
  } else if (call == "get") {
    in >> name;
    Print(name, Get(m, name));
  } else if (call == "geti") {            // geti <name> <index>...
    in >> name;
    std::vector<int> i;
    for (int k; in >> k;) i.push_back(k);
    std::vector<double> v(i.size());
    m.GetValueAtIndices(name, v.data(), i.data(), static_cast<int>(i.size()));
    Print(name, v);
  } else if (call == "set") {             // set <name> <value>...
    in >> name;
    std::vector<double> v;
    for (std::string w; in >> w;) v.push_back(FromHex(w));
    m.SetValue(name, v.data());
  } else if (call == "seti") {            // seti <name> <index> <value> <index> <value>...
    in >> name;
    std::vector<int> i;
    std::vector<double> v;
    std::string w;
    for (int k; in >> k >> w;) {
      i.push_back(k);
      v.push_back(FromHex(w));
    }
    m.SetValueAtIndices(name, i.data(), static_cast<int>(i.size()), v.data());
  } else if (call == "setback") {         // every input set to what it reads as
    for (const auto& n : m.GetInputVarNames()) {
      std::vector<double> v = Get(m, n);
      try {
        m.SetValue(n, v.data());
      } catch (const std::exception& e) {
        std::cout << "refused setback " << n << '\n';
        std::cerr << n << ": " << e.what() << '\n';
      }
    }
  } else if (call == "ptr") {
    in >> name;
    m.GetValuePtr(name);
  } else if (call == "finalize") {
    m.Finalize();
  } else if (call == "runtoend") {
    m.RunToEnd();
  } else if (call == "crash") {           // ends without finalizing or running any destructor
    std::cout.flush();
    std::_Exit(0);
  } else {
    std::cerr << "not a call: " << line << '\n';
    std::exit(2);
  }
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) {
    std::cerr << "bmi_script <config> <script>\n";
    return 2;
  }
  Model m;
  auto attempt = [](const std::string& what, auto&& call) {
    try {
      call();
    } catch (const std::exception& e) {
      std::cout << "refused " << what << std::endl;
      std::cerr << e.what() << '\n';
    }
  };
  attempt("initialize", [&] { m.Initialize(argv[1]); });
  std::ifstream script(argv[2]);
  for (std::string line; std::getline(script, line);) attempt(line, [&] { Call(m, line); });
  return 0;
}
