"""Research mode: search the web, read the best pages, and write a cited report.

Search back-ends (all optional, set one in Settings):
  google   Google Programmable Search JSON API   (key + search engine id "cx")
  serper   serper.dev Google results              (key)
  brave    Brave Search API                       (key)
  searxng  a self-hosted SearXNG instance         (its URL, JSON output enabled)
The pages are fetched, stripped to readable text and cut to the passages that overlap most with
the question, so the model gets evidence, not boilerplate. The report then streams through the
relay like any answer, so a long report survives a model that runs out half-way."""
import html
import json
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

UA = "Mozilla/5.0 (Baton research mode; +https://github.com/jafarSalim/baton-esp32s3-llm-relay)"

SYSTEM = (
    "You are a careful research assistant. Write a well-structured report that answers the user's "
    "request using the numbered sources provided. Support factual statements with citations in "
    "square brackets, like [1] or [2][4], pointing to those sources. If the sources disagree, say "
    "so. If they do not cover something, say that plainly instead of guessing. Use short sections "
    "with headings. Do not add a list of sources at the end; the interface shows them.")


def _get(url, headers=None, timeout=8.0, limit=600_000):
    req = urllib.request.Request(url, headers={"user-agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = r.headers.get("content-type", "")
        data = r.read(limit)
    enc = (re.search(r"charset=([\w-]+)", ctype) or [None, "utf-8"])[1]
    return data.decode(enc, "replace"), ctype


def search(query, kind, key="", extra="", n=6):
    q = urllib.parse.quote(query)
    if kind == "google":
        j = json.loads(_get(f"https://www.googleapis.com/customsearch/v1?key={key}&cx={urllib.parse.quote(extra)}&q={q}&num={min(n, 10)}")[0])
        return [{"title": i.get("title", ""), "url": i["link"], "snippet": i.get("snippet", "")} for i in j.get("items", [])][:n]
    if kind == "serper":
        req = urllib.request.Request("https://google.serper.dev/search", json.dumps({"q": query, "num": n}).encode(),
                                     {"x-api-key": key, "content-type": "application/json"})
        j = json.loads(urllib.request.urlopen(req, timeout=8).read())
        return [{"title": i.get("title", ""), "url": i["link"], "snippet": i.get("snippet", "")} for i in j.get("organic", [])][:n]
    if kind == "brave":
        j = json.loads(_get(f"https://api.search.brave.com/res/v1/web/search?q={q}&count={n}",
                            {"x-subscription-token": key, "accept": "application/json"})[0])
        return [{"title": i.get("title", ""), "url": i["url"], "snippet": re.sub("<[^>]+>", "", i.get("description", ""))}
                for i in j.get("web", {}).get("results", [])][:n]
    if kind == "searxng":
        j = json.loads(_get(f"{extra.rstrip('/')}/search?q={q}&format=json")[0])
        return [{"title": i.get("title", ""), "url": i["url"], "snippet": i.get("content", "")} for i in j.get("results", [])][:n]
    raise ValueError(f"unknown search back-end {kind}")


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg", "button", "select"}
    BLOCK = {"p", "div", "li", "h1", "h2", "h3", "h4", "tr", "br", "section", "article", "pre", "blockquote", "td"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, a):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def readable(page_html):
    p = _Text()
    try:
        p.feed(page_html)
    except Exception:
        pass
    txt = html.unescape("".join(p.out))
    paras = [re.sub(r"[ \t\r\f\v]+", " ", x).strip() for x in txt.split("\n")]
    return [x for x in paras if len(x) > 60]


def best_passages(paras, query, budget=1400):
    words = set(w for w in re.findall(r"\w{3,}", query.lower()))
    scored = sorted(((sum(w in p.lower() for w in words) / (1 + len(p) / 600), i) for i, p in enumerate(paras)), reverse=True)
    keep, n = [], 0
    for s, i in scored:
        if n >= budget:
            break
        keep.append(i)
        n += len(paras[i])
    return " … ".join(paras[i] for i in sorted(keep))[:budget]


def gather(query, kind, key="", extra="", n=6, read=4, on_status=None):
    say = on_status or (lambda s: None)
    say("Searching the web…")
    results = search(query, kind, key, extra, n)
    sources = []
    for i, r in enumerate(results):
        body = r["snippet"]
        if i < read:
            say(f"Reading {urllib.parse.urlparse(r['url']).netloc}…")
            try:
                page, ctype = _get(r["url"], timeout=6)
                if "html" in ctype:
                    body = best_passages(readable(page), query) or body
            except Exception:
                pass
        sources.append({"title": r["title"] or r["url"], "url": r["url"], "text": body})
    return sources


def research_messages(conv, sources):
    q = conv[-1]["content"]
    block = "\n\n".join(f"[{i + 1}] {s['title']} — {s['url']}\n{s['text']}" for i, s in enumerate(sources))
    prompt = f"Sources:\n\n{block}\n\nRequest: {q}"
    return list(conv[:-1]) + [{"role": "user", "content": prompt}]
