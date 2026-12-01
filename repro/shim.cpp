// Fake libtbbmalloc.so.2. Its constructor allocates through TBB, which reproduces on Linux the QNX 8.0 loader behaviour
// from qnx-ports/build-files#344: a constructor that runs *inside* TBB's dlopen("libtbbmalloc.so.2") and allocates via TBB.
// It also tracks every block it hands out and aborts if asked to free a foreign pointer (allocator mismatch).
#include <oneapi/tbb/cache_aligned_allocator.h>
#include <cstdio>
#include <cstdlib>
#include <set>
#include <mutex>
static std::set<void*>* live; static std::mutex mu;
static void track(void* p){ std::lock_guard<std::mutex> g(mu); if(!live) live=new std::set<void*>; live->insert(p); }
static void untrack(void* p){ if(!p) return; std::lock_guard<std::mutex> g(mu); if(!live||!live->erase(p)){ std::fprintf(stderr,"MISMATCH: shim asked to free foreign pointer %p\n",p); std::abort(); } }
extern "C" {
void* scalable_malloc(size_t n){ void* p=std::malloc(n); track(p); return p; }
void  scalable_free(void* p){ untrack(p); std::free(p); }
void* scalable_aligned_malloc(size_t n,size_t a){ void* p=nullptr; if(posix_memalign(&p,a,n)) return nullptr; track(p); return p; }
void  scalable_aligned_free(void* p){ untrack(p); std::free(p); }
}
void* g_ctor_block;
__attribute__((constructor)) static void shim_ctor(){
    std::fprintf(stderr,"shim: constructor inside dlopen, allocating through TBB\n");
    tbb::cache_aligned_allocator<int> a; g_ctor_block = a.allocate(16);
    std::fprintf(stderr,"shim: constructor allocation returned\n");
}
