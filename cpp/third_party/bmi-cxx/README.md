`bmi.hxx` is CSDMS's C++ specification of the Basic Model Interface, unchanged, from
https://github.com/csdms/bmi-cxx at commit 856e0a1ac8c4afc1a88fb1a3ace7b88008ec9bd6 (June 24, 2024; MIT, see LICENSE).

It is pinned past the v2.0.2 tag because the tagged headers have no virtual destructor. The class layout has to match
the header a framework was compiled with, and NextGen's (`include/bmi.hpp`) has one.
