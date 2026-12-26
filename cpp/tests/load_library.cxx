// Loads libswatplusbmi at run time through its two C functions and drives it through bmi::Bmi alone, the way NextGen
// loads a bmi_c++ model, with two models running at once in one program.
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
  if (!create || !destroy) return 1;

  const std::string name = argv[4];
  bmi::Bmi* a = create();
  bmi::Bmi* b = create();
  a->Initialize(argv[2]);
  b->Initialize(argv[3]);
  std::vector<double> qa(a->GetVarNbytes(name) / sizeof(double)), qb(b->GetVarNbytes(name) / sizeof(double));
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
