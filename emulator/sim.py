"""Simulated providers with a known right answer, for measuring the relay.

Every simulated answer is a real piece of technical prose (the Python language reference that
ships with CPython, pydoc_data.topics, cut into 112 answers of 1.2-6 k characters, 524 k characters
in all, with code examples turned into fenced blocks). Because the right answer is known, a relayed answer can be compared with it
character by character: anything duplicated or lost at a seam shows up as an edit.

A simulated provider has
  * a speed profile: time to first token and tokens per second (with jitter), parameterised from
    published API measurements (see README), and
  * a continuation behaviour profile: what it does when asked to continue a cut answer. The
    probabilities are assumptions, chosen to cover what LLMs are commonly seen to do (repeat the
    tail, add "Sure, continuing:", restart, drop the space, reopen a code block); the experiments
    sweep them rather than trust them.
Time is virtual (a shared clock that the providers advance), so thousands of relays run in
seconds and timings are exact."""
import random
import re
from dataclasses import dataclass, field
from baton.providers import End

# ----------------------------------------------------------------------------- corpus


def _fence(text):
    """pydoc marks code as indented blocks after '::' or as '>>>' sessions; fence them."""
    out, lines, i = [], text.split("\n"), 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("   ") and ln.strip() and (out and (out[-1].strip() == "" or out[-1].rstrip().endswith("::"))):
            block = []
            while i < len(lines) and (lines[i].startswith("   ") or not lines[i].strip()):
                block.append(lines[i][3:] if lines[i].startswith("   ") else "")
                i += 1
            while block and not block[-1].strip():
                block.pop()
            out += ["```python"] + block + ["```", ""]
            continue
        out.append(ln.replace("::", ":") if ln.rstrip().endswith("::") else ln)
        i += 1
    return "\n".join(out)


def corpus(min_chars=1200, max_chars=6000, seed=0):
    import pydoc_data.topics as t
    docs = []
    for k in sorted(t.topics):
        txt = _fence(t.topics[k].strip())
        paras = re.split(r"\n\s*\n", txt)
        cur = ""
        for p in paras:
            if len(cur) + len(p) > max_chars and len(cur) >= min_chars:
                docs.append((k, cur.strip()))
                cur = ""
            cur += p + "\n\n"
        if len(cur) >= min_chars:
            docs.append((k, cur.strip()))
    random.Random(seed).shuffle(docs)
    return docs


_TOK = re.compile(r"\s*[\w]+|\s*[^\w\s]|\s+")


def tokenize(text, rng):
    """GPT-like pieces: leading whitespace attached to the next word; long words split in two."""
    toks = []
    for m in _TOK.finditer(text):
        t = m.group(0)
        w = t.lstrip()
        if len(w) > 8 and w.isalpha() and rng.random() < 0.6:
            k = len(t) - len(w) + rng.randint(3, len(w) - 3)
            toks += [t[:k], t[k:]]
        else:
            toks.append(t)
    assert "".join(toks) == text
    return toks


# ----------------------------------------------------------------------------- clock


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@dataclass
class Speed:
    ttft: float = 0.6          # s
    tps: float = 80.0          # tokens/s
    jitter: float = 0.25       # relative std of per-token time


@dataclass
class Behaviour:
    """Probabilities of what the model does when asked to continue (rest = clean continuation).
    'anchor' is used when asked to echo the last words; 'naive' when just told 'Continue.'"""
    anchor_comply: float = 0.80
    anchor_partial: float = 0.06
    anchor_preamble: float = 0.05
    anchor_restart: float = 0.03
    naive_repeat: float = 0.20
    naive_preamble: float = 0.12
    naive_restart: float = 0.08
    naive_keep_space: float = 0.25    # otherwise the first word loses its leading space
    fence_reopen: float = 0.5         # reopen a code block that was open at the cut


PREAMBLES = ["Sure! Continuing from where I left off:\n\n", "Certainly. Here is the rest:\n\n", "Continuing:\n\n",
             "...", "Okay, continuing the text:\n\n"]


class SimProvider:
    def __init__(self, name, clock, answer, speed=Speed(), behaviour=Behaviour(), budget=None, prefill=False,
                 fail_at_start=None, stop_status="length", seed=0):
        """answer: the ground-truth text; budget: output tokens this provider will give before it
        stops (None = unlimited); fail_at_start: status to fail with before any token (e.g. 'quota')."""
        self.name, self.clock, self.answer = name, clock, answer
        self.speed, self.beh, self.budget, self.prefill = speed, behaviour, budget, prefill
        self.fail_at_start, self.stop_status = fail_at_start, stop_status
        self.rng = random.Random(seed)
        self.toks = tokenize(answer, random.Random(seed + 7))
        self.starts = [0]
        for t in self.toks:
            self.starts.append(self.starts[-1] + len(t))
        self.calls = []                          # (kind, in_chars, out_chars, start_t)
        self.out_tokens = 0
        self.in_chars = 0

    # where in the right answer does this partial answer stop?
    def _position(self, partial):
        n = len(partial)
        if self.answer.startswith(partial):
            return n
        tail = partial[-40:]
        j = self.answer.rfind(tail, 0, n + 400)
        return j + len(tail) if j >= 0 else min(n, len(self.answer))

    def _token_index(self, pos):
        # first token that starts at or after pos (cuts are at token boundaries)
        lo, hi = 0, len(self.starts) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if self.starts[mid] < pos:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def _emit_plan(self, system, messages):
        """Returns (list of output pieces, kind) for this request."""
        last = messages[-1]
        if last["role"] == "user" and len(messages) >= 3 and messages[-2]["role"] == "assistant":
            partial = messages[-2]["content"]
            prompt = last["content"]
            kind = "anchor" if "verbatim" in prompt else "naive"
        elif last["role"] == "assistant":
            partial, kind = last["content"], "prefill"
        else:
            return self.toks[:], "fresh"
        pos = self._position(partial)
        k = self._token_index(pos)
        rest = self.toks[k:]
        r = self.rng.random()
        b = self.beh
        open_fence = partial.count("```") % 2 == 1
        pre = []
        if kind == "prefill":
            # native continuation: the API stripped trailing whitespace from the partial; the
            # model's next token carries its own leading whitespace
            return rest, kind
        if kind == "anchor":
            anchor = " ".join(partial.rstrip().split()[-6:])
            if r < b.anchor_comply:
                pre = [anchor]
            elif r < b.anchor_comply + b.anchor_partial:
                pre = [" ".join(anchor.split()[-self.rng.randint(1, 3):])]
            elif r < b.anchor_comply + b.anchor_partial + b.anchor_preamble:
                pre = [self.rng.choice(PREAMBLES), anchor]
            elif r < b.anchor_comply + b.anchor_partial + b.anchor_preamble + b.anchor_restart:
                return self.toks[:], "anchor-restart"
            else:
                rest = self._drop_space(rest)
        else:
            if r < b.naive_repeat:
                words = partial.rstrip().split()
                pre = [" ".join(words[-self.rng.randint(2, 12):])]
            elif r < b.naive_repeat + b.naive_preamble:
                pre = [self.rng.choice(PREAMBLES)]
                rest = self._drop_space(rest)
            elif r < b.naive_repeat + b.naive_preamble + b.naive_restart:
                return self.toks[:], "naive-restart"
            elif self.rng.random() > b.naive_keep_space:
                rest = self._drop_space(rest)
        if open_fence and self.rng.random() < b.fence_reopen:
            pre = ["```python\n"] + pre
        return pre + rest, kind

    @staticmethod
    def _drop_space(rest):
        if rest and rest[0][:1] in (" ",):
            rest = [rest[0].lstrip(" ")] + rest[1:]
        return rest

    def stream(self, system, messages):
        t0 = self.clock.t
        in_chars = sum(len(m["content"]) for m in messages) + len(system)
        self.in_chars += in_chars
        if self.fail_at_start:
            self.clock.t += 0.15
            self.calls.append(("fail", in_chars, 0, t0))
            yield End(self.fail_at_start, "simulated")
            return
        pieces, kind = self._emit_plan(system, messages)
        self.clock.t += max(0.05, self.rng.gauss(self.speed.ttft, self.speed.ttft * 0.15))
        n = 0
        out_chars = 0
        for p in pieces:
            if self.budget is not None and self.out_tokens >= self.budget:
                self.calls.append((kind, in_chars, out_chars, t0))
                yield End(self.stop_status, "output budget used up")
                return
            dt = max(0.0, self.rng.gauss(1.0 / self.speed.tps, self.speed.jitter / self.speed.tps))
            self.clock.t += dt
            self.out_tokens += 1
            n += 1
            out_chars += len(p)
            yield p
        self.calls.append((kind, in_chars, out_chars, t0))
        yield End("done")
