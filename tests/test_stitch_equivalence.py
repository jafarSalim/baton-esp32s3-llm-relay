"""The ESP32 stitcher (C++) must give the same output as the reference (Python) on real seams."""
import pathlib, random, shutil, struct, subprocess, sys
import pytest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from baton.stitch import stitch, tail_anchor
from emulator.sim import corpus, tokenize, PREAMBLES

pytestmark = pytest.mark.skipif(not shutil.which("g++"), reason="needs g++")


ARABIC = ("يعمل المرحّل على لوحة ESP32-S3 صغيرة، ويقدّم صفحة دردشة لأي جهاز على الشبكة نفسها. "
          "عندما ينفد رصيد النموذج الأول في منتصف الجواب، يُرسل النص غير المكتمل إلى النموذج التالي "
          "ويطلب منه أن يكرّر آخر ست كلمات ثم يكمل. بعد ذلك يزيل المُخيِّط التكرار والمقدّمات مثل «بالتأكيد، أكمل:» "
          "حتى تتصل الجملة من دون فراغ زائد أو كلمة مكررة. ويعمل الأمر نفسه مع الجداول والقوائم والشيفرة البرمجية، "
          "لأن المقارنة تتم على النص بعد توحيد المسافات وإزالة علامات التنسيق. ") * 4


def cases(n, seed=0):
    D = corpus() + [("arabic", ARABIC)] * 12
    rng = random.Random(seed)
    out = []
    for i in range(n):
        G = D[rng.randrange(len(D))][1]
        toks = tokenize(G, random.Random(i))
        k = rng.randint(5, len(toks) - 30)
        P = "".join(toks[:k])
        rest = "".join(toks[k:k + rng.randint(10, 400)])
        a = tail_anchor(P)
        kind = rng.randrange(9)
        words = P.split()
        C = [rest, rest.lstrip(" "), a + rest, " ".join(words[-rng.randint(1, 10):]) + rest,
             rng.choice(PREAMBLES) + a + rest, rng.choice(PREAMBLES) + rest.lstrip(" "), G[:len(P) + 300],
             "```python\n" + a + rest, "Sure, " + rest][kind]
        out.append((P, C, a if kind not in (0, 1, 3, 5, 8) else "", rng.random() < 0.8))
    return out


def run_cpp(exe, cs):
    buf = b""
    for p, c, a, f in cs:
        for s in (p, c, a, "1" if f else "0"):
            b = s.encode()
            buf += struct.pack("<I", len(b)) + b
    out = subprocess.run([exe], input=buf, capture_output=True, check=True).stdout
    res, i = [], 0
    while i < len(out):
        vals = []
        for _ in range(2):
            n = struct.unpack_from("<I", out, i)[0]
            vals.append(out[i + 4:i + 4 + n].decode("utf-8", "replace"))
            i += 4 + n
        res.append(tuple(vals))
    return res


def test_cpp_matches_python(tmp_path):
    exe = tmp_path / "stitch_cli"
    subprocess.run(["g++", "-std=c++17", "-O2", "-o", str(exe), str(ROOT / "firmware" / "host_tests" / "stitch_cli.cpp")], check=True)
    cs = cases(6000)
    got = run_cpp(str(exe), cs)
    same = 0
    diffs = []
    arabic = sum(1 for p, *_ in cs if any("\u0600" <= ch <= "\u06ff" for ch in p[-50:]))
    for (p, c, a, f), (t, how) in zip(cs, got):
        r = stitch(p, c, a or None, f)
        if r.text == t:
            same += 1
        else:
            diffs.append((r.how, how))
    rate = same / len(cs)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "equivalence.txt").write_text(f"{same}/{len(cs)} identical ({arabic} of them Arabic)\n" + "\n".join(map(str, diffs[:30])))
    assert rate >= 0.995, diffs[:10]
