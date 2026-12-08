"""E6: cost of one seam. Time per stitch (Python reference and the firmware C++ code built for the
PC) against the length of the answer so far, for the two common seam kinds: a clean echo of the
anchor and a model that starts over from the beginning (the expensive case). Also the peak
memory the Python stitcher allocates. The ESP32-S3 itself was not available to time, so these are
host numbers; the README discusses what they mean for a 240 MHz core."""
import json, pathlib, random, shutil, struct, subprocess, sys, time, tracemalloc
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from baton.stitch import stitch, tail_anchor
from emulator.sim import corpus

TEXT = "\n\n".join(g for _, g in corpus())
LENS = [250, 500, 1000, 2000, 4000, 8000, 16000, 32000, 64000]


def case(L, kind, rng):
    s = rng.randrange(0, len(TEXT) - L - 2000)
    full = TEXT[s:s + L + 1200]
    P = full[:L]
    a = tail_anchor(P)
    if kind == "echo":
        return P, a + full[L:L + 400], a
    return P, full[:L + 400], a                       # restart: the whole answer again, then new text


def py_time(P, C, a, reps):
    t0 = time.perf_counter()
    for _ in range(reps):
        stitch(P, C, a)
    return (time.perf_counter() - t0) / reps * 1e6


def main():
    rng = random.Random(3)
    out = {"lens": LENS, "python": {}, "cpp": {}, "py_peak_kb": {}}
    exe = shutil.which("/tmp/stitch_bench")
    for kind in ("echo", "restart"):
        cs = [case(L, kind, rng) for L in LENS for _ in range(5)]
        out["python"][kind] = []
        out["py_peak_kb"][kind] = []
        for i, L in enumerate(LENS):
            ts, pk = [], []
            for P, C, a in cs[i * 5:(i + 1) * 5]:
                ts.append(py_time(P, C, a, 20))
                tracemalloc.start()
                stitch(P, C, a)
                pk.append(tracemalloc.get_traced_memory()[1] / 1024)
                tracemalloc.stop()
            out["python"][kind].append(sorted(ts)[2])
            out["py_peak_kb"][kind].append(sorted(pk)[2])
        if exe:
            buf = b""
            for P, C, a in cs:
                for s in (P, C, a, "200"):
                    b = s.encode()
                    buf += struct.pack("<I", len(b)) + b
            us = [float(x) for x in subprocess.run([exe], input=buf, capture_output=True, check=True).stdout.split()]
            out["cpp"][kind] = [sorted(us[i * 5:(i + 1) * 5])[2] for i in range(len(LENS))]
        print(kind, "python us", [round(x) for x in out["python"][kind]], "cpp us", [round(x, 1) for x in out["cpp"].get(kind, [])])
    (ROOT / "results" / "perf.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
