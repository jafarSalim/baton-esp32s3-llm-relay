// Host build of the firmware stitcher for the equivalence test.
// stdin: records of 4 length-prefixed (uint32 LE) byte strings: prefix, cont, anchor, final("0"/"1")
// stdout: per record, 2 length-prefixed strings: text, how
#include <cstdio>
#include <cstdint>
#include <string>
#include "../baton_esp32s3/src/stitch.h"

static bool rd(std::string& s) {
  uint32_t n;
  if (fread(&n, 4, 1, stdin) != 1) return false;
  s.resize(n);
  return n == 0 || fread(&s[0], 1, n, stdin) == n;
}
static void wr(const std::string& s) { uint32_t n = s.size(); fwrite(&n, 4, 1, stdout); fwrite(s.data(), 1, n, stdout); }

int main() {
  std::string p, c, a, f;
  while (rd(p) && rd(c) && rd(a) && rd(f)) {
    stitch::Result r = stitch::stitch(p, c, a, f == "1");
    wr(r.text);
    wr(r.how);
  }
  return 0;
}
