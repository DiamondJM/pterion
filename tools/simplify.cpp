// The simplifier behind tools/build_lite.py: meshoptimizer's meshopt_simplify, run over meshes
// read from stdin. meshoptimizer (MIT, https://github.com/zeux/meshoptimizer) is not kept here;
// with its source in MESHOPT, build this with
//   clang++ -O2 -std=c++17 -I$MESHOPT/src tools/simplify.cpp $MESHOPT/src/simplifier.cpp \
//     $MESHOPT/src/vcacheoptimizer.cpp $MESHOPT/src/allocator.cpp -o simplify
// (if the newest macOS SDK will not link, add -isysroot with an older one from
// /Library/Developer/CommandLineTools/SDKs).
//
// Reads meshes from stdin, writes simplified index buffers to stdout.
// In, per mesh:  u32 vcount, u32 icount, f32 ratio, f32 error_mm, f32[vcount*3], u32[icount]
// Out, per mesh: u32 count, f32 achieved_error_mm, u32[count]
#include "meshoptimizer.h"
#include <cstdio>
#include <vector>
#include <cstdint>
static bool rd(void* p, size_t n) { return fread(p, 1, n, stdin) == n; }
int main() {
  for (;;) {
    uint32_t vc, ic; float ratio, err;
    if (!rd(&vc, 4)) break;
    rd(&ic, 4); rd(&ratio, 4); rd(&err, 4);
    std::vector<float> pos(vc * 3); rd(pos.data(), pos.size() * 4);
    std::vector<unsigned int> idx(ic); rd(idx.data(), ic * 4);
    std::vector<unsigned int> out(ic);
    size_t target = size_t(ic * ratio) / 3 * 3;
    float got = 0;
    size_t n = meshopt_simplify(out.data(), idx.data(), ic, pos.data(), vc, 12, target, err, meshopt_SimplifyErrorAbsolute, &got);
    out.resize(n);
    meshopt_optimizeVertexCache(out.data(), out.data(), n, vc);
    uint32_t n32 = uint32_t(n);
    fwrite(&n32, 4, 1, stdout); fwrite(&got, 4, 1, stdout); fwrite(out.data(), 4, n, stdout);
  }
  return 0;
}
