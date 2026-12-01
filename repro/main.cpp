#include <oneapi/tbb/cache_aligned_allocator.h>
#include <oneapi/tbb/tbb_allocator.h>
#include <cstdio>
#include <dlfcn.h>
int main(){
    tbb::cache_aligned_allocator<int> a; int* p = a.allocate(16);           // first TBB allocation -> dlopen(shim)
    void** blk = (void**)dlsym(RTLD_DEFAULT, "g_ctor_block");
    if (blk && *blk) a.deallocate((int*)*blk, 16);                          // free the block made during the reentrant init
    a.deallocate(p, 16);
    tbb::tbb_allocator<int> b; int* q = b.allocate(8); b.deallocate(q, 8);
    std::printf("main: OK, allocator=%s\n", tbb::tbb_allocator<int>::allocator_type() == tbb::tbb_allocator<int>::scalable ? "scalable(shim)" : "malloc");
    return 0;
}
