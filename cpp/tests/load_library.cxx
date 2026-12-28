// Loads libswatplusbmi at run time through its two C functions and drives it through bmi::Bmi alone, the way NextGen
// loads a bmi_c++ model, with two models running at once in one program. It prints the name of the variable's grid and of
// its objects, from the library's other C functions, then the days run. Halfway the first model is branched and saved, and
// the state loaded into the second; all three have to give the same from there. The branch and the state go beside
// <config>, in <config>-branch and <config>-state.
//
//     load_library <library> <config> <second config> <variable>

#include <dlfcn.h>

#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#include <bmi.hxx>

int main(int argc, char** argv) {
  if (argc != 5) return 2;
  void* library = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
  if (!library) {
    std::cerr << dlerror() << '\n';
    return 1;
  }
  auto create = reinterpret_cast<bmi::Bmi* (*)()>(dlsym(library, "bmi_model_create"));
  auto destroy = reinterpret_cast<void (*)(bmi::Bmi*)>(dlsym(library, "bmi_model_destroy"));
  auto names = reinterpret_cast<const char* (*)(bmi::Bmi*, int)>(dlsym(library, "bmi_model_object_names"));
  auto grid_name = reinterpret_cast<const char* (*)(bmi::Bmi*, int)>(dlsym(library, "bmi_model_grid_name"));
  auto branch = reinterpret_cast<bmi::Bmi* (*)(bmi::Bmi*, const char*)>(dlsym(library, "bmi_model_branch"));
  auto save = reinterpret_cast<void (*)(bmi::Bmi*, const char*)>(dlsym(library, "bmi_model_save_state"));
  auto load = reinterpret_cast<void (*)(bmi::Bmi*, const char*, const char*)>(dlsym(library, "bmi_model_load_state"));
  if (!create || !destroy || !names || !grid_name || !branch || !save || !load) return 1;

  const std::string name = argv[4];
  bmi::Bmi* a = create();
  bmi::Bmi* b = create();
  if (names(a, 0) || grid_name(a, 0)) return 1;      // not running yet
  a->Initialize(argv[2]);
  b->Initialize(argv[3]);
  std::vector<double> qa(a->GetVarNbytes(name) / sizeof(double)), qb(b->GetVarNbytes(name) / sizeof(double));
  if (names(a, -1) || grid_name(a, -1)) return 1;     // no such grid
  std::cout << grid_name(a, a->GetVarGrid(name)) << '\n' << names(a, a->GetVarGrid(name));
  int days = 0;
  const int half = static_cast<int>(a->GetEndTime()) / 2;
  bmi::Bmi* c = nullptr;
  std::vector<double> qc(qa.size());
  while (a->GetCurrentTime() < a->GetEndTime()) {
    a->Update();
    b->Update();
    a->GetValue(name, qa.data());
    b->GetValue(name, qb.data());
    if (qa != qb) {
      std::cerr << "the two models differ on day " << days + 1 << '\n';
      return 1;
    }
    if (c) {
      c->Update();
      c->GetValue(name, qc.data());
      if (qa != qc) {
        std::cerr << "the branch differs on day " << days + 1 << '\n';
        return 1;
      }
    }
    if (++days == half) {
      const std::string beside = argv[2];
      c = branch(a, (beside + "-branch").c_str());
      save(a, (beside + "-state").c_str());
      try {
        load(b, (beside + "-nothing").c_str(), "config");
        return 1;
      } catch (const std::invalid_argument&) {   // b goes on as it was
      }
      b->Update();                               // and off by a day until the state is loaded
      load(b, (beside + "-state").c_str(), "config");
    }
  }
  a->Finalize();
  c->Finalize();
  destroy(c);
  destroy(a);       // b goes on without it, and is stopped by its destructor rather than Finalize
  b->GetValue(name, qb.data());
  destroy(b);
  dlclose(library);
  std::cout << days << " days\n";
  return 0;
}
