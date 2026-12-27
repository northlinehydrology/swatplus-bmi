// Loads libswatplusbmi at run time through its two C functions and drives it through bmi::Bmi alone, the way NextGen
// loads a bmi_c++ model, with two models running at once in one program. It prints the names of the variable's objects,
// from the library's third C function, then the days run.
//
//     load_library <library> <config> <second config> <variable>

#include <dlfcn.h>

#include <iostream>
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
  if (!create || !destroy || !names) return 1;

  const std::string name = argv[4];
  bmi::Bmi* a = create();
  bmi::Bmi* b = create();
  if (names(a, 0)) return 1;      // not running yet
  a->Initialize(argv[2]);
  b->Initialize(argv[3]);
  std::vector<double> qa(a->GetVarNbytes(name) / sizeof(double)), qb(b->GetVarNbytes(name) / sizeof(double));
  if (names(a, -1)) return 1;     // no such grid
  std::cout << names(a, a->GetVarGrid(name));
  int days = 0;
  while (a->GetCurrentTime() < a->GetEndTime()) {
    a->Update();
    b->Update();
    a->GetValue(name, qa.data());
    b->GetValue(name, qb.data());
    if (qa != qb) {
      std::cerr << "the two models differ on day " << days + 1 << '\n';
      return 1;
    }
    ++days;
  }
  a->Finalize();
  destroy(a);       // b goes on without it, and is stopped by its destructor rather than Finalize
  b->GetValue(name, qb.data());
  destroy(b);
  dlclose(library);
  std::cout << days << " days\n";
  return 0;
}
