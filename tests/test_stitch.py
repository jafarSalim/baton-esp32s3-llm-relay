"""Seam stitcher: the cases each rule exists for."""
from baton.stitch import stitch, tail_anchor, strip_preamble

P = "The relay keeps the partial answer and hands it to the next model, which"


def join(p, c, a=None):
    return p + stitch(p, c, a).text


def test_clean_continuation_with_space():
    assert join(P, " continues from the exact word.") == P + " continues from the exact word."


def test_missing_space_is_restored():
    assert join(P, "continues from the exact word.") == P + " continues from the exact word."


def test_exact_echo_of_anchor_is_removed():
    a = tail_anchor(P)
    assert join(P, a + " continues from the exact word.", a) == P + " continues from the exact word."


def test_preamble_and_echo_are_removed():
    a = tail_anchor(P)
    out = join(P, "Sure, continuing from where I left off: " + a + " continues here.", a)
    assert out == P + " continues here."


def test_repeated_clause_overlap():
    out = join(P, "it to the next model, which continues here.")
    assert out == P + " continues here."


def test_restart_is_realigned():
    full = P + " continues from the exact word, and nothing is lost or repeated at the seam."
    assert join(P, full) == full


def test_midword_cut_is_rejoined():
    p = "The stitcher compares the two sides of the se"
    assert join(p, "seam character by character.") == "The stitcher compares the two sides of the seam character by character."


def test_reopened_code_fence_is_dropped():
    p = "Example:\n\n```python\nfor i in range(3):\n    print(i"
    a = tail_anchor(p)
    out = join(p, "```python\n" + a + ")\n```\n", a)
    assert out == p + ")\n```\n"


def test_indentation_inside_code_is_kept():
    p = "```python\ndef f(x):\n"
    assert join(p, "    return x\n```") == p + "    return x\n```"


def test_streaming_restart_waits_for_more():
    full = P + " continues from the exact word, and nothing is lost or repeated at the seam."
    assert stitch(full, full[:70], None, final=False).how == "need-more"


def test_ack_only_counts_with_punctuation():
    assert strip_preamble("Sure, the next part", False) == len("Sure, ")
    assert strip_preamble("Surely this is text", False) == 0


def test_tail_anchor_is_last_six_words():
    assert tail_anchor("one two three four five six seven eight") == "three four five six seven eight"
