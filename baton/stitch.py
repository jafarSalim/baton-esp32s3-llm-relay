"""The seam stitcher: join the text a model produced before it stopped (`prefix`) with what the
next model sends (`cont`), so the reader sees one continuous answer.

What models do when asked to continue a cut answer, and what the stitcher does about it:

  echo the anchor we asked for (the last words), then continue   -> cut right after the echo
  echo only the last word or two of the anchor                   -> cut after that tail of the anchor
  repeat a bit of the end anyway (a clause, the last line)       -> longest suffix/prefix overlap
  start the whole answer over                                    -> find the tail of `prefix` in `cont`
                                                                    (wait for it while streaming)
  put "Sure! Continuing from where I left off:" first            -> strip the preamble
  reopen a code block that is still open                         -> drop the duplicate fence
  retype a word that was cut in half ("antenn" + "antenna")     -> keep only the missing letters
  drop the space before the next word                           -> decide between "join" and "space"

Matching runs on a normalised view (ASCII lower case, collapsed whitespace, markdown emphasis
removed) with a map back to the raw characters, so formatting does not hide a repeat.

This file is written in a deliberately plain style (explicit loops, ASCII rules) because the
ESP32 runs a line-by-line C++ port of it (firmware/baton_esp32s3/src/stitch.h); a test feeds
both thousands of seams and compares the outputs."""

MAX_WIN = 800          # how far back into the prefix we look
MIN_OVERLAP = 12       # normalised characters for an overlap to count without word boundaries
ANCHOR_WORDS = 6       # words the next model is asked to echo
MARKUP = "*_`#>"
SPACES = " \t\n\r\f\v"

ACKS = ["no problem", "absolutely", "certainly", "of course", "alright", "got it", "sure", "okay", "ok"]
META = ["continuing from where i left off", "continuing from where we left off", "continuing from where it stopped",
        "picking up where i left off", "picking up where we left off", "here is the continuation",
        "here's the continuation", "continuing the response", "continuing the answer", "continuing the text",
        "here is the rest", "here's the rest", "i'll continue", "continuing", "...", "…"]

COMMON = set("""a about above after again all also an and any are as at be because been before being below between both
but by can could did do does doing down during each few for from further had has have having he her here hers him his
how i if in into is it its itself just me more most my no nor not now of off on once only or other our out over own
same she should so some such than that the their them then there these they this those through to too under until up
very was we were what when where which while who whom why will with would you your however therefore thus using used
use may must shall one two three new first per via around also""".split())


def _ascii_lower(ch):
    return ch.lower() if ch.isascii() else ch


def _is_space(ch):
    return ch in SPACES


def _is_word(ch):
    if not ch.isascii():
        return True
    return ch.isalnum() or ch in "'-_"


def _lstrip_ws(s, i):
    while i < len(s) and _is_space(s[i]):
        i += 1
    return i


def strip_preamble(c, inside_fence=False):
    """Index in c where the real continuation starts (after acknowledgements / meta phrases)."""
    i = 0
    for _ in range(4):
        j = _lstrip_ws(c, i)
        low = "".join(_ascii_lower(ch) for ch in c[j:j + 48])
        hit = None
        for ph in META:
            if ph in ("...", "…") and inside_fence:
                continue
            if low.startswith(ph):
                e = j + len(ph)
                if ph[0].isalpha() and e < len(c) and _is_word(c[e]):
                    continue
                hit = ("meta", e)
                break
        if not hit:
            for ph in ACKS:
                if low.startswith(ph):
                    e = j + len(ph)
                    if e < len(c) and _is_word(c[e]):
                        continue
                    hit = ("ack", e)
                    break
        if not hit:
            break
        kind, e = hit
        if kind == "meta":
            if c[j].isalpha():
                # "Here is the rest of the text:" -> consume to the colon if it comes before a newline
                k = e
                while k < len(c) and k < e + 60 and c[k] not in ":\n":
                    k += 1
                if k < len(c) and c[k] == ":":
                    e = k + 1
        else:
            # a bare "Sure" only counts when punctuation or a line break follows it
            k = e
            if not (k < len(c) and c[k] in "!.,:\n"):
                break
        while e < len(c) and c[e] in "!.,:":
            e += 1
        i = _lstrip_ws(c, e)
    return i


def _norm(s):
    """Normalised string + map from each normalised char to its raw index in s."""
    out, idx = [], []
    prev_space = True
    for i, ch in enumerate(s):
        if ch in MARKUP:
            continue
        if _is_space(ch):
            if not prev_space:
                out.append(" ")
                idx.append(i)
            prev_space = True
            continue
        out.append(_ascii_lower(ch))
        idx.append(i)
        prev_space = False
    return "".join(out), idx


def longest_overlap(a, b):
    """Length of the longest prefix of b that is a suffix of a (KMP over b + NUL + a)."""
    if not a or not b:
        return 0
    s = b + "\x00" + a
    pi = [0] * len(s)
    k = 0
    for i in range(1, len(s)):
        while k and s[i] != s[k]:
            k = pi[k - 1]
        if s[i] == s[k]:
            k += 1
        pi[i] = k
    return pi[-1]


def tail_anchor(prefix, words=ANCHOR_WORDS):
    """The last `words` whitespace-separated words of the prefix, joined by single spaces."""
    toks, cur = [], ""
    for ch in prefix:
        if _is_space(ch):
            if cur:
                toks.append(cur)
                cur = ""
        else:
            cur += ch
    if cur:
        toks.append(cur)
    return " ".join(toks[-words:])


def _words(s):
    out, cur = [], ""
    for ch in s:
        if _is_word(ch):
            cur += _ascii_lower(ch)
        elif cur:
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def _space_needed(before, frag, word):
    """Both sides of the seam are letters and nothing overlapped: was a word cut in half (join),
    or did the next model drop the space before a new word (add one)?"""
    seen = set(_words(before[-3000:]))
    f, w = "".join(map(_ascii_lower, frag)), "".join(map(_ascii_lower, word))
    if (f + w) in seen:
        return False
    if f in seen or f in COMMON:
        return True
    if w in COMMON and len(word) >= 2 and len(frag) >= 3:
        return True
    return word[:1].isascii() and word[:1].isupper()


def _fence_open_line(s, i):
    """If s[i:] starts with optional spaces + ``` + language + newline, return the end index."""
    j = i
    while j < len(s) and s[j] in " \t\n":
        j += 1
    if s[j:j + 3] != "```":
        return -1
    j += 3
    while j < len(s) and (s[j].isascii() and (s[j].isalnum() or s[j] in "+-_")):
        j += 1
    while j < len(s) and s[j] in " \t":
        j += 1
    return j + 1 if j < len(s) and s[j] == "\n" else -1


class Stitch:
    __slots__ = ("text", "how", "dropped")

    def __init__(self, text, how, dropped):
        self.text, self.how, self.dropped = text, how, dropped

    def __repr__(self):
        return f"Stitch({self.how}, dropped={self.dropped})"


def stitch(prefix, cont, anchor=None, final=True):
    """The part of `cont` to append after `prefix`. With final=False the caller is still receiving
    `cont`; if the next model restarted the answer and has not reached the cut point yet, the
    result is how == "need-more" and the caller keeps holding the stream."""
    inside_fence = prefix.count("```") % 2 == 1
    c0 = strip_preamble(cont, inside_fence)
    c = cont[c0:]
    win = prefix[-MAX_WIN:]
    np_, pmap = _norm(win)
    how = "plain"
    cut = 0
    limit = max(MAX_WIN * 2, len(prefix) + MAX_WIN)

    # 1. restart: the continuation begins like the answer itself -> realign on the prefix tail
    nc, cmap = _norm(c[:limit])
    if len(np_) >= 60 and len(nc) >= 40:
        head = _norm(prefix[:400])[0]
        if nc[:40] == head[:40]:
            full = _norm(prefix)[0]
            tail = np_[-60:]
            j = nc.rfind(tail, 0, len(full) + 120)
            if j >= 0:
                cut = cmap[j + len(tail) - 1] + 1
                how = "restart-realigned"
            elif not final:
                return Stitch("", "need-more", 0)
            elif len(nc) <= len(full) + 20:
                return Stitch("", "restart-dropped", len(cont))
            else:
                k = len(full)
                while k < len(nc) - 1 and not (nc[k] in ".!?:" and nc[k + 1] == " "):
                    k += 1
                cut = cmap[min(k + 1, len(cmap) - 1)]
                how = "restart-approx"
    fence_fixed = False
    if inside_fence and how == "plain":
        e = _fence_open_line(c, 0)
        if e > 0:                                     # an open code block, reopened
            c = c[e:]
            c0 += e
            c = c[strip_preamble(c, True):]
            c0 = len(cont) - len(c)
            fence_fixed = True
            nc, cmap = _norm(c[:limit])
    na = _norm(anchor)[0] if anchor else ""
    # 2a. the anchor, echoed exactly
    if how == "plain" and len(na) >= 4 and nc.startswith(na):
        cut = cmap[len(na) - 1] + 1
        how = "anchor"
    # 2b. only the last word(s) of the anchor echoed
    if how == "plain" and na:
        for st in range(1, len(na)):
            if na[st - 1] != " ":
                continue
            suf = na[st:]
            e = len(suf)
            if nc.startswith(suf) and (e >= len(nc) or not _is_word(nc[e]) or not _is_word(suf[-1])):
                cut = cmap[e - 1] + 1
                how = "anchor-tail"
                break
    # 2c. a spontaneous repeat: longest suffix(prefix) == prefix(cont)
    if how == "plain":
        k = longest_overlap(np_, nc)
        if k:
            sp = len(np_) - k
            p_boundary = sp == 0 or np_[sp - 1] == " " or not _is_word(np_[sp])
            c_boundary = k >= len(nc) or nc[k] == " " or not _is_word(nc[k]) or not _is_word(nc[k - 1])
            alnum = sum(1 for ch in nc[:k] if ch.isalnum() or not ch.isascii())
            ok = alnum >= 3 and (k >= MIN_OVERLAP or (k >= 2 and p_boundary and c_boundary))
            if not ok and prefix and _is_word(prefix[-1]) and p_boundary and k >= 2 and alnum >= 2:
                ok = True                             # a cut word typed again in full
            if ok:
                cut = cmap[k - 1] + 1
                how = "overlap"
    rest = c[cut:]
    if cut and pmap:
        # markup closing the matched words (the '*' of *word*) was skipped by the normalisation
        p_trail = win[pmap[-1] + 1:].strip(SPACES)
        r2 = rest.lstrip(" ")
        if p_trail and r2.startswith(p_trail):
            rest = r2[len(p_trail):]
    if inside_fence:
        e = _fence_open_line(rest, 0)
        if e > 0 and not rest.startswith(" "):
            rest = rest[e:]
            fence_fixed = True
    if fence_fixed:
        how += "+fence"
    # 3. spacing at the seam
    if prefix and rest and not (cut and how != "plain"):
        p_last, c_first = prefix[-1], rest[0]
        add = False
        if _is_word(p_last) and _is_word(c_first):
            j = len(prefix)
            while j > 0 and _is_word(prefix[j - 1]):
                j -= 1
            frag = prefix[j:]
            e = 0
            while e < len(rest) and _is_word(rest[e]):
                e += 1
            add = _space_needed(prefix[:j], frag, rest[:e])
        elif p_last in ".!?:;," and _is_word(c_first) and not inside_fence and not (
                p_last in ".," and c_first in "0123456789" and prefix[-2:-1] in tuple("0123456789")):
            add = True
        elif p_last.isascii() and p_last.isalpha() and c_first in "\"*" and not inside_fence:
            add = True
        elif p_last in "\")]" and c_first.isascii() and c_first.isalpha() and not inside_fence and prefix.count('"') % 2 == 0:
            add = True
        if add:
            rest = " " + rest
            how += "+space"
    if prefix and prefix[-1] in " \n" and rest.startswith(" ") and not inside_fence:
        rest = rest.lstrip(" ")
    return Stitch(rest, how, len(cont) - len(rest))
