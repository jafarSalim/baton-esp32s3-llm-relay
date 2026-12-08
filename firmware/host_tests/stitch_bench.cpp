// Times the firmware stitcher on the host: stdin records like stitch_cli (prefix, cont, anchor, reps);
// stdout: one line per record with microseconds per call.
#include <chrono>
#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <string>
#include "../baton_esp32s3/src/stitch.h"
static bool rd(std::string& s) {
  uint32_t n;
  if (fread(&n, 4, 1, stdin) != 1) return false;
  s.resize(n);
  return n == 0 || fread(&s[0], 1, n, stdin) == n;
}
int main() {
  std::string p, c, a, reps;
  size_t sink = 0;
  while (rd(p) && rd(c) && rd(a) && rd(reps)) {
    int n = atoi(reps.c_str());
    auto t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < n; i++) sink += stitch::stitch(p, c, a, true).text.size();
    auto t1 = std::chrono::steady_clock::now();
    printf("%.3f\n", std::chrono::duration<double, std::micro>(t1 - t0).count() / n);
  }
  fprintf(stderr, "%zu\n", sink);
}
