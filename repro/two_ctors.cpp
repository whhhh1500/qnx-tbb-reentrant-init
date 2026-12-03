// The scenario from qnx-ports/build-files#344, written independently: two shared libraries whose constructors make
// their first allocation through TBB, linked into one program together with the real libtbbmalloc.
//   -DREPRO_LIB=1 -> librepro1.so      -DREPRO_LIB=2 -> librepro2.so      no define -> the program (link -lrepro1 -lrepro2 -ltbb)
// On QNX 8.0 the loader runs the second constructor inside TBB's dlopen("libtbbmalloc.so.2") from the first one, so a
// stock TBB hangs before main(). glibc does not run pending constructors inside dlopen, so on Linux this program exits
// normally with either TBB build; use shim.cpp + main.cpp to reproduce the deadlock on Linux.
#include <oneapi/tbb/cache_aligned_allocator.h>
#include <cstdio>

#ifdef REPRO_LIB
#define STR2(x) #x
#define STR(x) STR2(x)
__attribute__((constructor)) static void repro_ctor() {
    std::fprintf(stderr, "librepro" STR(REPRO_LIB) ": constructor allocates through TBB\n");
    tbb::cache_aligned_allocator<double> alloc;
    double* block = alloc.allocate(8);
    alloc.deallocate(block, 8);
    std::fprintf(stderr, "librepro" STR(REPRO_LIB) ": constructor done\n");
}
#if REPRO_LIB == 1
extern "C" { int repro_lib1_marker = 1; }
#else
extern "C" { int repro_lib2_marker = 2; }
#endif
#else
extern "C" int repro_lib1_marker, repro_lib2_marker;
int main() {
    std::printf("main: reached (%d %d)\n", repro_lib1_marker, repro_lib2_marker);
    return 0;
}
#endif
