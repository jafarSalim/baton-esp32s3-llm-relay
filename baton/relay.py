"""The relay: stream an answer from the first available model; when the stream ends for any
reason other than "done", give the unfinished answer to the next model and keep going.

Three strategies, so they can be compared on equal terms:

  restart   what common LLM gateways do on failure: send the same request to the next model
            and start the answer again from nothing (the partial text is thrown away)
  naive     keep the partial text, add the partial answer + a user turn "Continue." and append
            whatever comes back as it is
  anchor-raw  ablation: ask for the echo like baton, but append the reply without stitching
  baton     keep the partial text and continue it:
              - models that can continue an assistant turn natively (prefill) get the partial
                answer as the start of their own reply
              - other models are asked to repeat the last few words verbatim, then go on; the
                first part of their reply is held back until the seam stitcher has aligned it
                (baton/stitch.py), so repeats, preambles and restarts never reach the reader
The relay is a generator of events, so the same code drives the web UI, the CLI and the
experiments."""
from .stitch import stitch, tail_anchor
from .providers import End

CONTINUE_PROMPT = (
    "Your previous message was cut off before it was finished. Continue it from exactly where it "
    "stops. Begin your reply by repeating, verbatim, these last words of it: «{anchor}» "
    "and then carry straight on with the rest. Do not start over, do not summarise, do not add any "
    "introduction or comment, and keep the same language, tone and formatting.")
NAIVE_PROMPT = "Continue."
HOLD_EXTRA = 48             # chars to wait for after the anchor before stitching


def continuation_messages(conv, partial, provider, strategy):
    if strategy == "restart" or not partial:
        return list(conv), None
    if strategy == "naive":
        return list(conv) + [{"role": "assistant", "content": partial}, {"role": "user", "content": NAIVE_PROMPT}], None
    if getattr(provider, "prefill", False) and strategy == "baton":
        return list(conv) + [{"role": "assistant", "content": partial.rstrip()}], None
    anchor = tail_anchor(partial)
    return (list(conv) + [{"role": "assistant", "content": partial},
                          {"role": "user", "content": CONTINUE_PROMPT.format(anchor=anchor)}], anchor)


def relay(conv, providers, system="", strategy="baton", max_hops=None, on_skip=None):
    """Yields ("text", str) | ("reset", None) | ("handoff", dict) | ("end", dict)."""
    out = ""
    segments, seams = [], []
    pool = list(providers)
    hops = 0
    max_hops = max_hops if max_hops is not None else 3 * len(pool)
    i = 0
    while i < len(pool) and hops <= max_hops:
        p = pool[i]
        msgs, anchor = continuation_messages(conv, out, p, strategy)
        if strategy == "restart" and out:
            out = ""
            yield ("reset", None)
        native = strategy == "baton" and out and getattr(p, "prefill", False)
        holding = strategy == "baton" and out and not native
        trailing_ws = out[len(out.rstrip()):] if native else ""
        buf = ""
        got = 0
        end = End("cut", "no end")
        first = True
        for ev in p.stream(system, msgs):
            if isinstance(ev, End):
                end = ev
                break
            got += len(ev)
            if native and first:
                # a prefilled model starts right after the (whitespace-stripped) partial text
                if trailing_ws and ev[:1].isspace():
                    ev = ev.lstrip(" ") if trailing_ws.endswith(" ") else ev
                first = False
            if holding:
                buf += ev
                if len(buf) >= len(anchor or "") + HOLD_EXTRA:
                    s = stitch(out, buf, anchor, final=False)
                    if s.how == "need-more":       # the model started over: wait until it catches up
                        continue
                    seams.append({"to": p.name, "how": s.how, "dropped": s.dropped})
                    out += s.text
                    if s.text:
                        yield ("text", s.text)
                    holding, buf = False, ""
                continue
            if strategy == "naive" and first and out:
                first = False
            out += ev
            yield ("text", ev)
        if holding and buf:
            s = stitch(out, buf, anchor)
            seams.append({"to": p.name, "how": s.how, "dropped": s.dropped})
            out += s.text
            if s.text:
                yield ("text", s.text)
        elif native and got:
            seams.append({"to": p.name, "how": "prefill", "dropped": 0})
        segments.append({"provider": p.name, "chars": got, "status": end.status, "detail": end.detail})
        if end.status == "done":
            yield ("end", {"text": out, "segments": segments, "seams": seams, "complete": True})
            return
        # this provider is finished for this answer; quota/auth/context: never come back to it
        hops += 1
        nxt = pool[i + 1].name if i + 1 < len(pool) else None
        yield ("handoff", {"from": p.name, "to": nxt, "reason": end.status, "detail": end.detail, "at_char": len(out)})
        if on_skip:
            on_skip(p, end)
        i += 1
    yield ("end", {"text": out, "segments": segments, "seams": seams, "complete": False})
