// Without re-entry: with the real libtbbmalloc on the library path, the patched TBB must still pick the scalable allocator.
#include <oneapi/tbb/tbb_allocator.h>
#include <cstdio>
int main(){ tbb::tbb_allocator<int> b; int* q=b.allocate(8); b.deallocate(q,8);
 std::printf("allocator=%s\n", tbb::tbb_allocator<int>::allocator_type()==tbb::tbb_allocator<int>::scalable?"scalable":"malloc"); }
