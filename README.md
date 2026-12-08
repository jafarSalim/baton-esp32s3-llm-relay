<p align="center">
  <img src="assets/hero.gif" alt="Baton: the answer travels from Groq to Gemini to OpenRouter to Claude along one curve, and the sentence below is written in four colours, one per model" width="100%">
</p>

<h1 align="center">Baton</h1>

<p align="center">
  <b>A ChatGPT-class chat app served by a $5 ESP32-S3.<br>
  When a model runs out of quota mid-answer, the chip hands the unfinished sentence to the next model, which continues from the exact word.</b>
</p>

<p align="center">
  <img alt="ESP32-S3" src="https://img.shields.io/badge/ESP32--S3-firmware%20compiles-338ced">
  <img alt="tests" src="https://img.shields.io/badge/tests-24%20passing-00a888">
  <img alt="C++ = Python" src="https://img.shields.io/badge/C%2B%2B%20%3D%20Python-6000%2F6000%20seams-e76624">
  <img alt="licence" src="https://img.shields.io/badge/licence-MIT-9c9c9c">
</p>

---

Free API tiers are generous until they are not. Groq, Gemini, OpenRouter's `:free` models, GitHub Models, Cerebras and a local Ollama box can carry most of a day's questions, but each one stops somewhere: a daily quota, a per-minute rate limit, an output-token cap, a dropped connection. When that happens halfway through a long answer, what you get is half an answer.

Baton is a small board on your router that refuses to accept that. It serves a full chat interface to every phone and laptop on your Wi-Fi, talks to as many model APIs as you give it keys for, and when the model that is writing stops early, it passes the unfinished text to the next model in your list and asks it to carry on from the same word. A seam stitcher on the chip cleans up the join, so what reaches the screen reads as one answer.

<p align="center">
  <img src="assets/demo-chat.gif" alt="The Baton web app: a question about Yagi antennas is answered by three models in turn; a small note appears when Groq runs out of quota and Gemini takes over, and again when Gemini hits its output limit" width="100%">
  <br><sub>The web app, recorded against the PC server with mock models (see <a href="#the-demo-recordings">how the demos were made</a>). The note under the answer is the hand-off; the small dot in the text marks the seam.</sub>
</p>

It uses the official APIs with your own keys. It does not scrape or automate the free web chats of any company.

## Contents

- [What it does, in one minute](#what-it-does-in-one-minute)
- [Why this needs a new trick](#why-this-needs-a-new-trick)
- [How a hand-off works](#how-a-hand-off-works)
- [Results](#results)
- [Build one](#build-one)
- [Models you can use](#models-you-can-use)
- [Research mode](#research-mode)
- [Inside the firmware](#inside-the-firmware)
- [How the results were measured](#how-the-results-were-measured)
- [Every experiment, with figures](#every-experiment-with-figures)
- [How Baton compares](#how-baton-compares)
- [Checking the work, more than once](#checking-the-work-more-than-once)
- [Limitations](#limitations)
- [HTTP API](#http-api)
- [Repository layout](#repository-layout)
- [Reproduce everything](#reproduce-everything)
- [Sources](#sources)

## What it does, in one minute

- **One page, every device.** The ESP32-S3 serves the chat app at `http://baton.local/`. It looks and behaves like the chat apps you already use: a conversation list grouped by day, Markdown with tables and code blocks, a copy button, light and dark themes, a phone layout. The whole page is 10 KB gzipped and lives in the firmware.
- **Any model with an API.** Three wire formats cover practically everything: OpenAI-compatible (`/chat/completions`), Anthropic (`/v1/messages`) and Gemini (`streamGenerateContent`). A model is four fields: format, base URL, model name, key. Ten presets are built in; any other OpenAI-compatible endpoint can be added by hand.
- **Hand-off in the middle of a sentence.** When a stream ends for any reason other than "finished", Baton classifies why (quota, rate limit, output limit, broken connection, server error, bad key, conversation too long) and moves to the next model with the unfinished answer.
- **A clean seam.** The next model is asked to repeat the last six words and continue. Its first characters are held back on the chip until the stitcher has lined them up with what is already on screen, so repeated words, "Sure, continuing from where I left off:", restarts from the top and duplicated code fences are removed before anyone sees them. Models that accept a half-written assistant turn (the Anthropic API does) simply receive the partial answer and keep writing.
- **Research mode.** Flip the Research chip and Baton searches the web (Google Programmable Search, Serper, Brave or your own SearXNG), reads the top pages on the chip, keeps the passages that match the question and writes a report with numbered citations. The report goes through the same relay, so a long report survives a model that runs out.
- **Keys stay on the board.** They are stored in the ESP32's flash (NVS). The page never receives them back; it only learns whether a key is set.

## Why this needs a new trick

LLM gateways have had fallbacks for a long time. OpenRouter's `models` list, LiteLLM's router, Ramp's router and others will send your request to another model if the first one fails. The catch is in *when*. A streamed response commits its HTTP status with the first chunk. After that, the gateway cannot quietly retry: you already have half an answer. OpenRouter's documentation says it plainly: once a provider fails mid-stream, it "cannot silently fail over to another provider because partial content has already been delivered". Ramp's router documents the same boundary: it can switch models until the client receives `200 text/event-stream`, and after that a mid-stream failure ends the stream.

That leaves three options when an answer dies at word 700:

1. **Start over** with another model. The reader watches the answer vanish and begin again, and you pay for every token twice. Free tiers that cut you off at 40 % of an answer will cut you off again at 40 %.
2. **Say "Continue."** and paste whatever comes back. This is what the Continue buttons in chat apps do. Anyone who has used them has seen the result: the last sentence repeated, a cheerful "Sure! Here's the rest:", a code block opened twice, sometimes the whole answer from the top. OpenAI's own forum has threads about the Continue button restarting code from the beginning.
3. **Continue, and fix the join.** Nobody does this carefully, because it needs something sitting between the models and the reader that can hold text back for a moment and decide what to drop.

A couple of gateways have started on option 3 recently, and they are worth naming. API7's AISIX gateway gained a `continue` mode for mid-stream failures in August 2026: it sends the partial answer as a trailing assistant message with an instruction not to repeat itself, and its documentation is honest that this is best effort and "can introduce slight repetition". LiteLLM's router has a mid-stream fallback path that passes the already generated content to the fallback model. Neither documents a step that inspects and repairs the seam, and both are triggered by errors, not by a model that simply hit its output limit.

Baton's contribution is the third option done properly, measured, and small enough to run on a microcontroller:

- it treats a normal finish with `max_tokens` / `MAX_TOKENS` / `length` as a reason to continue, not only errors;
- it uses native continuation (prefill) where the API supports it and an echo request everywhere else;
- it repairs the seam with a stitcher that knows the ways models misbehave when asked to continue, and the stitcher is tested against a Python reference on 6,000 seams;
- and it puts all of that, plus the user interface, on a board that costs less than a sandwich.

## How a hand-off works

<p align="center">
  <img src="assets/seam.gif" alt="Animation: Groq stopped after 'which'. Gemini's raw reply begins with 'Sure, continuing from where I left off:' and repeats 'hands it to the next model, which'. Both parts are marked and fade out; ' continues from the exact word.' slides up and joins the first line at a small dot." width="100%">
</p>

Step by step, for one answer:

1. The browser sends the conversation to `POST /api/chat`. The board opens an HTTPS stream to the first enabled model and forwards every token to the browser as a server-sent event.
2. The stream ends. Baton reads the reason from the stream itself (`finish_reason`, `stop_reason`, `finishReason`, an in-band error event) or from the HTTP status if the request never started.
3. If the reason is "finished", that's it. Otherwise the board sends a `handoff` event (the browser shows the small note under the answer) and builds a continuation request for the next model:
   - **Prefill models** (Anthropic format): the conversation plus the partial answer as the start of the assistant's reply. Trailing whitespace is trimmed because the API rejects it; if the partial answer ended with a space, the first space of the reply is dropped so no double space appears.
   - **Everyone else**: the conversation, the partial answer as an assistant turn, and a short user turn: *"Your previous message was cut off before it was finished. Continue it from exactly where it stops. Begin your reply by repeating, verbatim, these last words of it: «…six words…» and then carry straight on with the rest. Do not start over, do not summarise, do not add any introduction or comment, and keep the same language, tone and formatting."*
4. The first characters of the new stream are held on the chip until there are enough of them to judge (the anchor plus 48 characters). Then the stitcher decides where the real continuation starts, and only that part goes to the browser.
5. If the next model also stops, the same thing happens again, down the list. If every model runs out, the answer ends where the last one stopped and the page says so.

### What the stitcher handles

Matching runs on a normalised view of both texts (ASCII lower case, whitespace collapsed, Markdown emphasis removed) with a map back to the raw characters, so `**bold**` in one model and plain text in the next still line up.

| What the next model does | Example | What the stitcher does |
|---|---|---|
| Repeats the six words, as asked | `hands it to the next model, which continues…` | cuts right after the echo |
| Repeats only the last word or two | `which continues…` | cuts after that tail of the anchor |
| Repeats a clause on its own | `to the next model, which continues…` | longest suffix/prefix overlap (KMP), with word-boundary checks so periodic text such as tables does not fool it |
| Adds a preamble | `Sure! Continuing from where I left off:` | strips acknowledgements and meta phrases, only when punctuation or a line break follows ("Surely" is left alone) |
| Starts the whole answer again | the answer from the top | finds the tail of what is on screen inside the new stream and cuts there; while streaming it keeps waiting until the restart catches up |
| Reopens a code block that is still open | ` ```python ` + the code again | drops the duplicate fence, keeps indentation |
| Retypes a word that was cut in half | `antenn` + `antenna gain` | keeps only the missing letters |
| Drops the space before the next word | `which` + `continues` | decides between "join" and "add a space" from the words already in the answer and a list of common words |

The rules are written in plain loops and ASCII-only character classes on purpose: the same code exists twice, as `baton/stitch.py` and as `firmware/baton_esp32s3/src/stitch.h`, and the two must give identical output.

## Results

The short version, on 400 answers each relayed through a chain of four free-tier-like models plus a paid one at the end (2.7 hand-offs per answer on average):

| Strategy | Answers reproduced exactly | Characters wrong per seam | Median time to a complete answer | Tokens generated per answer token |
|---|---:|---:|---:|---:|
| Restart with the next model (gateway fallback) | 100 % | 0 | 46.8 s | 2.30× |
| "Continue." and append | 6.8 % | 243 | 13.1 s | 1.13× |
| Echo request, no stitcher (ablation) | 0 % | 108 | 12.6 s | 1.03× |
| **Baton** (echo request + stitcher) | **87.0 %** | **2.4** | **12.7 s** | **1.03×** |
| **Baton with prefill models in the chain** | **90.7 %** | **0.5** | **12.6 s** | **1.01×** |

"Exactly" means character for character identical to the right answer; a single missing space counts as a failure. Of Baton's 52 imperfect answers out of 400, 41 are off by 1 to 7 characters.

Restart is always exact for a simple reason: it throws the partial answer away. The price is the wait. In this setup every free model runs out after 15–50 % of the answer, so a restart never gets further than the previous attempt did, and the answer is only finished by the last model in the chain, from scratch.

<p align="center">
  <img src="assets/race.gif" alt="Three rings fill over a replayed 42-second run: Restart drops back to zero at each hand-off and finishes at 41.8 s; 'Continue.' and append stops matching at 24 % with 4,577 characters off; Baton reaches 100 % at 14.0 s." width="100%">
  <br><sub>One answer from the simulator, replayed on its own clock. The ring is the share of the right answer on screen, counted from the start, so text after the first wrong character does not count.</sub>
</p>

Everything below the table is about how those numbers were produced and how far they can be trusted. The most important caveat up front: **the models in these experiments are simulated**. Their speeds come from published measurements and their behaviour when asked to continue is modelled and then swept, because a fair comparison needs the right answer to be known in advance. The [method section](#how-the-results-were-measured) explains this properly, and [Limitations](#limitations) lists what has not been tested yet.

## Build one

### What you need

| Part | Notes |
|---|---|
| ESP32-S3 dev board with PSRAM | an N16R8 module (16 MB flash, 8 MB PSRAM) is the usual choice; PSRAM holds long answers and research pages |
| USB-C cable | for flashing and power; afterwards any USB charger near the router will do |
| One or more API keys | Groq, Gemini (Google AI Studio), OpenRouter, GitHub Models, Cerebras, Mistral and others offer free tiers; check each provider's current limits |
| Optional: a search key | Google Programmable Search (key + engine ID), Serper or Brave; or a SearXNG instance on your network |

### Flash it

```bash
git clone https://github.com/jafarSalim/baton-esp32s3-llm-relay
cd baton-esp32s3-llm-relay/firmware/baton_esp32s3

# Arduino IDE: open baton_esp32s3.ino, board "ESP32S3 Dev Module", PSRAM "OPI PSRAM", upload.
# or with arduino-cli (esp32 core 3.x, ArduinoJson 7):
./build.sh
arduino-cli upload -p /dev/ttyACM0 --fqbn espressif:esp32:esp32s3:PSRAM=opi,CDCOnBoot=cdc --input-dir build
```

The sketch uses 1,141,469 bytes (87 % of the default 1.25 MB app partition) and 45.5 KB of static RAM, leaving 282 KB of internal heap; long answers and research pages go to PSRAM.

### First boot

1. Put your Wi-Fi name and password in `src/config.h` before flashing, or leave them empty. With no Wi-Fi configured the board opens its own network, **Baton-setup** (password `baton1234`), and any page you open redirects to a small form where you enter your Wi-Fi. It saves and restarts.
2. On the same network, open **http://baton.local/** (or the IP address printed on the serial monitor).
3. Open Settings, add the models you have keys for in the order you want them to take over, and save.

<p align="center">
  <img src="assets/demo-settings.gif" alt="The settings dialog: Claude and Cerebras are added from presets, Claude is moved up the list, a key is typed into Claude's row, Cerebras is switched off, the search back-end is changed to Serper, and the list is saved; the header then shows the new chain." width="88%">
</p>

The order matters. Put the fast free tiers first and the most reliable model (perhaps a paid one with a small budget) last, as the floor. A model can be switched off without deleting it.

### Or try it without the board

The PC server speaks the same HTTP API and serves the same page, so you can try everything before buying anything:

```bash
python3 -m baton serve --port 8080        # settings in ~/.baton/settings.json
python3 -m baton ask "Explain a Yagi antenna in 300 words"   # one relayed answer in the terminal
```

It needs Python 3.9 or newer and nothing else; the server uses only the standard library.

<p align="center">
  <img src="assets/demo-mobile.gif" alt="Baton on a phone in dark mode: a question about what happens when a model runs out, answered in a numbered list by three models in turn" width="300">
</p>

## Models you can use

| Preset | Format | Base URL | Default model | Continues natively |
|---|---|---|---|:---:|
| Groq | OpenAI | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` | |
| Gemini | Gemini | `https://generativelanguage.googleapis.com` | `gemini-2.5-flash` | |
| OpenRouter | OpenAI | `https://openrouter.ai/api/v1` | `meta-llama/llama-3.3-70b-instruct:free` | |
| Claude | Anthropic | `https://api.anthropic.com` | `claude-haiku-5-5` | ✓ |
| OpenAI | OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` | |
| Mistral | OpenAI | `https://api.mistral.ai/v1` | `mistral-small-latest` | |
| DeepSeek | OpenAI | `https://api.deepseek.com/v1` | `deepseek-chat` | |
| Cerebras | OpenAI | `https://api.cerebras.ai/v1` | `llama-3.3-70b` | |
| GitHub Models | OpenAI | `https://models.github.ai/inference` | `openai/gpt-4o-mini` | |
| Ollama (LAN) | OpenAI | `http://192.168.1.10:11434/v1` | `llama3.2:3b` | |
| Custom | OpenAI | anything compatible: LM Studio, llama.cpp server, vLLM, Together, Fireworks, xAI, Perplexity… | | |

Model names change often; every field is editable. "Continues natively" means the API accepts a partial assistant message and continues it; those models skip the echo request entirely, which is why the prefill row in the results table is the best one.

How each provider reports the end of a stream, and what Baton makes of it:

| What the stream or the HTTP response says | Baton's reading | What happens next |
|---|---|---|
| `finish_reason: stop`, `stop_reason: end_turn`, `finishReason: STOP` | done | answer complete |
| `finish_reason: length`, `stop_reason: max_tokens`, `finishReason: MAX_TOKENS` | length | continue with the next model |
| HTTP 402, or 429 with "quota", "credit", "billing", `insufficient_quota`, `RESOURCE_EXHAUSTED` | quota | continue with the next model |
| any other 429, or an in-band rate-limit error | rate | continue with the next model |
| connection dropped, stream ended without a finish reason | cut | continue with the next model |
| HTTP 5xx, overloaded, unknown finish reason | error | continue with the next model |
| HTTP 401 / 403 | auth | skip this model |
| HTTP 413, or 400 mentioning the context length | context | skip this model for this conversation |

## Research mode

<p align="center">
  <img src="assets/demo-research.gif" alt="Research mode in dark theme: the question 'What is IEEE 802.11bb, and where does Li-Fi standardisation stand now?' The status line reads 'Searching the web', then 'Reading ieeexplore.ieee.org'; five source cards appear; the report streams in with numbered citations, and a hand-off note appears in the middle." width="100%">
  <br><sub>Recorded with a mock search back-end returning five real pages about IEEE 802.11bb; the report text was written by hand from those pages and checked against them.</sub>
</p>

With the Research chip on, a message goes through four steps before any model sees it:

1. **Search** with the back-end chosen in Settings: Google Programmable Search JSON API (key + engine ID), Serper (Google results, key), Brave Search (key) or a SearXNG instance (its URL, with JSON output enabled). Six results.
2. **Read** the top four pages on the board. The HTML is stripped as it is read: script, style, navigation, header, footer, forms and SVG are skipped, block tags become paragraph breaks, common entities are decoded, and paragraphs shorter than 60 characters are dropped. At most 120 KB of each page is read.
3. **Keep the passages that matter.** Each paragraph is scored by how many of the question's words (three letters or more) it contains, divided by its length, and the best ones are kept up to about 1,400 characters per source.
4. **Write.** The numbered sources and the request go to the relay with a system prompt that asks for citations like `[1]` or `[2][4]`, says to point out disagreement between sources, and to say plainly when the sources do not cover something. The page shows the sources as cards above the report, and every `[n]` in the text links to its source.

Because the report is written through the relay, a 2,000-word report is exactly where hand-offs help most.

## Inside the firmware

<p align="center">
  <img src="assets/architecture.svg" alt="Diagram: the browser talks to the ESP32-S3 over POST /api/chat and receives tokens as server-sent events. Inside the chip: web server, settings in NVS, the relay, the seam stitcher and research. Curved lines run from the relay to Groq, Gemini, OpenRouter, Claude and Ollama, and from research to web search." width="100%">
</p>

| File | What it does |
|---|---|
| `baton_esp32s3.ino` | comments only; Arduino builds everything in `src/` |
| `src/app.cpp` | Wi-Fi (station, or the Baton-setup access point), mDNS `baton.local`, the web server, `/api/state`, `/api/settings`, `/api/chat` streaming as server-sent events, `/wifi` |
| `src/settings.cpp` | providers, keys and search settings as one JSON blob in NVS; the public view never includes keys |
| `src/net.cpp` | a small HTTP/1.1 client that streams the body, plain or chunked, over TLS (`NetworkClientSecure` with a bundle of 15 root certificates) or plain TCP for LAN models |
| `src/llm.cpp` | request building and SSE parsing for the three wire formats; HTTP error classification |
| `src/relay.cpp` | the hand-off loop, the same rules as `baton/relay.py` |
| `src/stitch.h` | the seam stitcher, a line-by-line port of `baton/stitch.py`; decodes UTF-8 to UTF-32 so every length counts characters as Python does |
| `src/research.cpp` | search back-ends, streaming HTML-to-text, passage scoring, the cited prompt |
| `src/web_index.h` | the web app, gzipped; generated by `scripts/build_web.py` |
| `src/roots.h` | root certificates (ISRG X1/X2, GTS R1/R3/R4, DigiCert G2/G3, Amazon 1/3, USERTrust RSA/ECC, GlobalSign R3, Go Daddy G2, Starfield G2, Certum); generated from the Mozilla bundle by `scripts/build_roots.py` |

A few decisions worth explaining:

- **The answer is kept on the board** as it streams, because the next model needs it. The limit is 96 KB per answer, which is far beyond any free tier's output cap and fits easily in PSRAM.
- **The browser drives the conversation.** History lives in the browser's local storage, so the board stays stateless between requests and a phone and a laptop can have different conversations at the same time (one at a time is served; the board is a single-user device).
- **The browser can stop an answer.** When the page aborts the request, the next write to the socket fails, the relay notices and closes the upstream stream, so no tokens are burnt for nobody.
- **Certificates are verified.** The firmware checks every HTTPS server against the bundled roots instead of using `setInsecure()`. If a provider moves to a root that is not in the bundle, add it to `scripts/build_roots.py` and rebuild.

## How the results were measured

Testing a relay on real APIs has a problem: you do not know what the right answer is. If Gemini continues Groq's answer, there is nothing to compare the result with except your own judgement. So the experiments use **simulated models with a known right answer**, and make everything else as realistic as the published data allows.

### The answers

The "right answers" are real technical prose: the Python language reference that ships with CPython (`pydoc_data.topics`), cut into **112 answers of 1,200 to 6,000 characters, 524,065 characters in all**, with the code examples turned into fenced Markdown blocks. It has headings, lists, inline code, long code blocks and tables of operators, which are exactly the things that break naive joins. A tokenizer that splits text roughly the way GPT-style tokenizers do turns each answer into a token stream.

Because the right answer is known, the relayed text can be compared with it character by character (Levenshtein distance, `rapidfuzz`). Anything duplicated or lost at a seam shows up as an edit.

### The models

Each simulated model has a speed and a behaviour.

**Speed** comes from published measurements (time to first token, then tokens per second with ±30 % jitter), on a virtual clock so thousands of runs take minutes:

| Profile | Time to first token | Output speed | Based on |
|---|---:|---:|---|
| `groq-70b` | 0.30 s | 275 tok/s | Groq's model page for `llama-3.3-70b-versatile` (~275 tok/s); Groq's Llama 3 70B launch post (0.3 s to the first chunk) |
| `flash-class` | 0.45 s | 204.5 tok/s | Gemini 2.5 Flash, measured by K. Ganglani (2026) |
| `mini-class` | 2.40 s | 94.5 tok/s | GPT-4.1 Mini, same study |
| `sonnet-class` | 0.90 s | 53 tok/s | Claude Sonnet 4, same study |

Independent trackers report different numbers for the same models depending on prompt length and the day (Artificial Analysis, for example, measures Groq's Llama 3.3 70B at about 0.94 s to the first token with 10,000 input tokens). The conclusions below do not hinge on the exact speeds: exactness does not depend on speed at all, and the time comparison is dominated by how much text has to be generated again.

**Budget.** Each free model stops after a random 15–50 % of the answer's tokens, with status `length`. The last model in the chain has no budget. That is the free-tier situation the project is built for.

**Behaviour when asked to continue** is the part nobody has published numbers for, so it is modelled as probabilities and then swept to see how much the results depend on them:

| What the model does when asked to repeat six words and continue | Default probability |
|---|---:|
| repeats the six words exactly, then continues | 80 % |
| repeats only part of them | 6 % |
| adds a preamble ("Sure, continuing:") and then echoes | 5 % |
| starts the whole answer over | 3 % |
| continues without echoing | the rest |
| reopens a code block that was open at the cut | 50 % of cuts inside code |

| When told only "Continue." | Default probability |
|---|---:|
| repeats a bit of the end | 20 % |
| adds a preamble | 12 % |
| starts over | 8 % |
| keeps the space at the seam | 25 % |

These are assumptions. That is why experiment E2 varies obedience from 0 % to 100 %, E5 runs five very different behaviour profiles, and E4 tests every behaviour on its own.

### What is measured

| Metric | Meaning |
|---|---|
| exact | the final text is identical to the right answer |
| characters wrong per seam | total edit distance divided by the number of hand-offs |
| time to a complete answer | virtual seconds from the request to the last token |
| longest pause | the longest gap between two pieces of text on screen |
| tokens generated per answer token | all output tokens paid for, divided by the tokens in the answer |

## Every experiment, with figures

All figures are drawn as curves: smoothed cumulative distributions, kernel densities, splines through measured points and closed spline radars. Every figure has a light and a dark version and follows your GitHub theme.

### E1 · Five strategies on 400 answers

**How many characters each strategy gets wrong.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/e1-errors-dark.png">
  <img src="figures/e1-errors-light.png" alt="Smoothed cumulative distribution of characters wrong per answer. Baton and Baton with prefill rise to about 87-91 % at zero errors and approach 100 % within ten characters. 'Continue.' and append climbs slowly over tens to hundreds of characters. The echo without stitcher rises only between 50 and 200 characters." width="100%">
</picture>

The curves read left to right: how many answers have at most this many wrong characters. Both Baton curves start high at zero and are nearly complete within ten characters. "Continue." and append spreads over hundreds of characters, because every seam can add a repeated clause, a preamble or a restart. The ablation, which asks for the echo but appends it without stitching, is the most telling curve: almost no answer is right, because the echo itself is a duplicate. The echo request is only useful together with something that removes it.

**How long the reader waits.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/e1-time-dark.png">
  <img src="figures/e1-time-light.png" alt="Kernel density of seconds until the answer is complete. Baton and 'Continue.' peak around 12-13 s; Restart has a broad peak around 47 s." width="100%">
</picture>

Baton finishes at a median of 12.7 s, the same as "Continue." (13.1 s), and 3.7 times sooner than Restart (46.8 s). The 90th percentiles are 20.9 s for Baton and 64.4 s for Restart.

<p align="center">
  <img src="assets/curves.gif" alt="The same three time densities drawn from left to right as an animation" width="100%">
</p>

**How many tokens it costs.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/e1-waste-dark.png">
  <img src="figures/e1-waste-light.png" alt="Kernel density of tokens generated divided by tokens in the answer. Baton is a narrow spike at 1.03; 'Continue.' is centred near 1.1; Restart is a broad hump around 2.3." width="100%">
</picture>

Restart generates 2.3 tokens for every token of the final answer. Baton generates 1.03: the extra 3 % is the six-word echo at each seam. There is a cost the figure does not show: a continuation request sends the partial answer back to the next model as input, about 8,000 characters per answer here. Input tokens are usually cheaper than output tokens and free tiers rarely count them the same way, but they are not free.

**The price of holding the seam back.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/e1-stall-dark.png">
  <img src="figures/e1-stall-light.png" alt="Kernel density of the longest pause while streaming. Restart and 'Continue.' peak sharply near 2.4 s; Baton is wider and centred slightly later, median 2.6 s." width="100%">
</picture>

Baton waits until the next model has sent the anchor plus 48 characters before it shows anything, so its longest pause is about 0.2 s longer at the median (2.61 s against 2.38 s for Restart). Most of every pause is the next model's time to first token, which no strategy can avoid.

### E2 · How much Baton depends on obedient models

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/e2-compliance-dark.png">
  <img src="figures/e2-compliance-light.png" alt="Exactness of Baton against how often a model repeats the six words when asked: a smooth rising curve from 69 % at 0 % obedience to 92 % at 100 %." width="100%">
</picture>

This is the experiment that decides whether the idea is fragile. If models never repeat the six words, Baton still gets 69 % of answers exactly right, because the overlap search, the restart detector and the preamble stripper do not need the echo. At full obedience it reaches 92.5 %. "Continue." and append stays at 8.8 % at every level, since it never asks for an echo; the ablation without a stitcher never rises above 3.1 %.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/e2-seams-dark.png">
  <img src="figures/e2-seams-light.png" alt="Exactness against the number of hand-offs in one answer. Baton falls gently from 99 % at 0.7 hand-offs to 66 % at 8. A dashed fitted curve for independent seams lies almost on top of it. 'Continue.' and the ablation fall to near zero by three hand-offs." width="100%">
</picture>

More free models in the chain means more seams per answer. Baton's exactness falls from 99.4 % with one free model to 66.2 % with eight in a row; the dashed curve is the fit if each seam were an independent 95 % event, and it sits almost on the measurements, so seams do not interfere with each other. "Continue." and append is already down to 1.2 % with three free models, and reaches 0 % at six.

### E3 · Where the first cut lands

One free model, cut at a random point between 3 % and 97 % of the answer, 300 answers per strategy:

| First model stopped after… | Extra tokens, Restart | Extra tokens, "Continue." | Extra tokens, Baton | Median finish, Restart | Median finish, Baton |
|---|---:|---:|---:|---:|---:|
| 0–25 % of the answer | 13.8 % | 1.4 % | 0.6 % | 27.5 s | 23.9 s |
| 25–50 % | 38.4 % | 3.4 % | 0.3 % | 29.2 s | 19.3 s |
| 50–75 % | 61.7 % | 3.2 % | 2.6 % | 28.6 s | 13.9 s |
| 75–100 % | 86.8 % | 8.5 % | 0.4 % | 30.8 s | 8.2 s |

The later the cut, the more a restart wastes, almost one for one. Baton's cost stays flat. (This one is a table because the restart trend is very nearly a straight line, and the figures in this README are curves only.)

### E4 · Each kind of misbehaviour on its own

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/e4-behaviours-dark.png">
  <img src="figures/e4-behaviours-light.png" alt="Radar of the share of seams joined exactly for ten behaviours: echo-exact, fence-reopen and midword-retype at 100 %, repeat-clause 99.8 %, restart 97.8 %, clean with space 95.5 %, echo-partial 93 %, preamble plus echo 92.7 %, clean without space 89.5 %, preamble only 73.3 %." width="100%">
</picture>

4,000 seams were built on purpose, 400 per behaviour (254 for code fences, where the cut has to land inside a code block), and the stitcher's output was compared with the right continuation:

| Behaviour of the next model | Joined exactly |
|---|---:|
| echoes the anchor exactly | 100 % |
| reopens an open code block | 100 % |
| retypes a word that was cut in half | 100 % |
| repeats a clause of 4–14 words | 99.8 % |
| starts the whole answer over | 97.8 % |
| continues cleanly, with the space | 95.5 % |
| echoes only the last 1–3 words | 93.0 % |
| preamble, then the echo | 92.7 % |
| continues cleanly, without the space | 89.5 % |
| preamble, then continues without echoing | 73.3 % |

The weakest case is a preamble with no echo: once "Sure, continuing:" is removed, the stitcher has nothing to align on and must guess the spacing at the join, and sometimes the preamble wording is not one it knows. That is the main thing to improve next.

### E5 · Five model personalities

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/e5-personalities-dark.png">
  <img src="figures/e5-personalities-light.png" alt="Radar over five behaviour profiles. Baton's curve is a near circle between 67 % and 84 %; 'Continue.' and append is a small shape near the centre, at most 15 %." width="100%">
</picture>

| Profile | What it is like | "Continue." + append | Echo, no stitcher | Baton |
|---|---|---:|---:|---:|
| instruction-faithful | echoes 95 % of the time, rarely restarts | 15.0 % | 0 % | 84.0 % |
| chatty | adds a preamble 35 % of the time | 0.5 % | 0 % | 81.0 % |
| stubborn | starts over 35 % of the time | 0.5 % | 0 % | 80.0 % |
| sloppy spacing | echoes only 30 % of the time, drops spaces | 7.0 % | 1.5 % | 67.0 % |
| typical (the defaults above) | | 5.0 % | 0 % | 81.5 % |

The worst profile for Baton is not the chatty or the stubborn one, which the stitcher was built for, but the one that neither echoes nor keeps spaces: spacing decisions at word boundaries are where the remaining errors live.

### E6 · What a seam costs the processor

The stitcher runs once per hand-off. Time per stitch on a PC (median of five cases, 20 repetitions in Python, 200 in C++), against the length of the answer so far:

| Answer so far (characters) | Python, model echoed | C++ (firmware code), echoed | Python, model started over | C++ (firmware code), started over |
|---:|---:|---:|---:|---:|
| 250 | 105 µs | 4.2 µs | 158 µs | 6.9 µs |
| 500 | 149 µs | 5.6 µs | 248 µs | 9.9 µs |
| 1,000 | 181 µs | 6.9 µs | 389 µs | 17.3 µs |
| 2,000 | 182 µs | 9.0 µs | 564 µs | 19.7 µs |
| 4,000 | 178 µs | 10.7 µs | 1,043 µs | 35.2 µs |
| 8,000 | 181 µs | 16.2 µs | 2,885 µs | 62.1 µs |
| 16,000 | 183 µs | 27.2 µs | 3,815 µs | 133 µs |
| 32,000 | 196 µs | 48.5 µs | 8,022 µs | 294 µs |
| 64,000 | 205 µs | 89.8 µs | 19,423 µs | 794 µs |

The common case, a model that echoed the anchor, only matches against the last 800 characters, so the Python time stays flat. The C++ time still grows slowly because the firmware first decodes the whole answer from UTF-8 to UTF-32 (about 1.4 ns per character here); that keeps it identical to Python on non-English text and costs under 0.1 ms even at 64,000 characters. The expensive case is a model that started over, where the whole answer has to be scanned. The C++ code above is the firmware's own `stitch.h` compiled for the PC. It has not been timed on the ESP32-S3 itself; a 240 MHz Xtensa core is many times slower than a desktop core, so expect milliseconds rather than microseconds for a long restart, still far below the hundreds of milliseconds the next model takes to send its first token.

The Python stitcher's peak memory per stitch stays around 57 KB in the echo case and grows to 6,868 KB for a restart of a 64,000-character answer. On the board the work is done in UTF-32, four bytes per character, so the same restart needs about 1 MB, which is why long answers live in PSRAM.

## How Baton compares

### With LLM gateways and routers

| | Baton | OpenRouter model fallbacks | LiteLLM router | AISIX `continue` mode | Ramp router |
|---|---|---|---|---|---|
| Falls back before the stream starts | ✓ | ✓ | ✓ | ✓ | ✓ |
| Falls back after text has been sent | ✓ | ✗ (error arrives in-band) | ✓ (mid-stream fallback path) | ✓ | ✗ (the stream ends) |
| Keeps the partial answer | ✓ | — | ✓ (passes generated content) | ✓ | — |
| Continues when a model only hit its output limit | ✓ | ✗ | not documented | not listed as a trigger | ✗ |
| Native continuation (prefill) where possible | ✓ | — | not documented | ✓ (Anthropic-format targets) | — |
| Repairs the seam (echo, preamble, restart, fences) | ✓ | — | not documented | ✗ ("can introduce slight repetition") | — |
| Measured seam accuracy published | ✓ | — | — | — | — |
| Where it runs | a $5 microcontroller, or any PC | hosted service | Python proxy server | gateway server | hosted service |
| Includes a chat interface | ✓ | ✗ | ✗ | ✗ | ✗ |

"—" means the row does not apply because that system does not continue a partial answer. Descriptions of the other systems come from their public documentation and code as of December 2026; see [Sources](#sources).

The gateways are much more than fallback: load balancing, budgets, logging, caching, hundreds of models. Baton does one thing they don't, in a place they don't run.

### With chat apps and their Continue buttons

ChatGPT used to show a "Continue generating" button; LibreChat, HuggingChat's chat-ui and the llama.cpp web UI have had Continue buttons too, and browser extensions add one to sites that lack it. They all solve a narrower problem: the *same* model stopped, and you press a button to ask it for more. The text that comes back is appended as it is. Baton differs in three ways: it continues with a *different* model when the first one cannot go on, it does so without anyone pressing a button, and it checks the join before showing it.

### With other ESP32 chat projects

Most published ESP32 + LLM projects make the board a client: a button or a microphone, one API key, the answer on a small screen or a speaker. Baton turns it around. The board is the server for a full chat interface, holds several keys, and does the work no browser tab or single-key gadget does: deciding who writes next and cleaning up the seam.

### With the other strategies, side by side

| | Restart | "Continue." + append | Echo, no stitcher | Baton | Baton + prefill |
|---|---|---|---|---|---|
| Reader sees the answer vanish and restart | yes | no | no | no | no |
| Exact answers (E1) | 100 % | 6.8 % | 0 % | 87.0 % | 90.7 % |
| Characters wrong per seam (E1) | 0 | 243 | 108 | 2.4 | 0.5 |
| Median time to complete (E1) | 46.8 s | 13.1 s | 12.6 s | 12.7 s | 12.6 s |
| Output tokens per answer token (E1) | 2.30 | 1.13 | 1.03 | 1.03 | 1.01 |
| Exact with 8 hand-offs (E2) | — | 0 % | 0 % | 66.2 % | — |
| Exact when models never echo (E2) | — | 8.8 % | 3.1 % | 69.4 % | — |
| Extra input sent per hand-off | none | the partial answer | the partial answer | the partial answer | the partial answer |

## Checking the work, more than once

The numbers in this README were produced, checked, and in several cases produced again after a check found something:

1. **Unit tests** (`tests/`, 24 tests): stitcher rules one by one, the three wire formats and HTTP classification, the relay on simulated models (three seams, everyone running out), and the HTTP API end to end with key hiding and server-sent events.
2. **C++ against Python.** `tests/test_stitch_equivalence.py` builds the firmware's `stitch.h` for the PC and feeds the same 6,000 seams (nine behaviours, final and streaming calls, about 10 % of them in Arabic) to both. The first run found one difference in 3,000 English seams: a curly quote counted as three bytes in C++ and one character in Python. Adding Arabic cases then exposed more of the same kind, in windows and thresholds. The firmware stitcher was rewritten to work in UTF-32 and the Python reference was tightened to ASCII-only rules. Result now: **6,000 of 6,000 identical**.
3. **The firmware compiles** for the ESP32-S3 with the esp32 Arduino core 3.0.7 and ArduinoJson 7.2.1, with the web page and the certificate bundle generated from the same sources the PC server uses.
4. **The demo answers survive their own relay.** Before recording, each scripted answer was relayed through three mock models with preambles and echoes and compared with the original text: identical.
5. **The speed profiles were re-grounded.** The first version of the experiments used speeds from scattered sources, one of which (800 tok/s for Groq) described a different model and set-up than the API preset Baton uses. All four profiles were replaced with documented API measurements and every experiment was run again. Exactness did not change (it does not depend on speed); the time results moved by 5–12 %, and the README uses the new numbers.
6. **Charts against tables.** Every figure is drawn from `results/relay.json`, and the tables in this README were copied from the same file, not read off the charts.

## Limitations

- **The models in the experiments are simulated.** Speeds are taken from published measurements, but how real models behave when asked to continue someone else's half-written answer is modelled as probabilities. E2, E4 and E5 show that Baton holds up across wide changes in those probabilities, but a study with real APIs and real free tiers is the next step, and its numbers will differ.
- **The firmware has been compiled, not run on a board** for this release. The HTTP client, the SSE parsers and the relay are the same logic as the PC server, which has been tested end to end with mock models, but bugs that only show on real hardware (TLS memory, Wi-Fi drops mid-stream, mDNS on some routers) may exist.
- **The stitcher is tuned on English.** It treats any non-ASCII character as part of a word and matches it exactly, which works for Arabic and other scripts in the equivalence test, but its list of preambles ("Sure", "Continuing from where I left off") is English only. A model that answers in Arabic and adds an Arabic preamble will leave that preamble in the text.
- **Style can shift at a seam.** Baton makes the join clean; it cannot make Llama write like Claude. A long answer written by three models may change tone at the hand-offs.
- **Continuation costs input tokens.** Each hand-off sends the partial answer back as input. For long answers on paid models this is a real cost.
- **One request at a time.** The board serves one answer at a time; a second device waits.
- **Free-tier limits change.** The presets name current models and endpoints, but providers change limits and model names often. Nothing in this repository depends on a particular free tier existing.

## HTTP API

The ESP32 firmware and the PC server expose the same API, which is what lets the same web page run on both.

| Method and path | Body | Response |
|---|---|---|
| `GET /` | | the web app |
| `GET /api/state` | | `{providers: [{name, format, base_url, model, enabled, has_key}], search: {kind, extra, has_key}, strategy, presets, device}` |
| `POST /api/settings` | `{providers: [{name, format, base_url, model, key, enabled}], search: {kind, key, extra}, strategy}`; an empty `key` keeps the stored one | `{ok: true}` |
| `POST /api/chat` | `{messages: [{role, content}], mode: "chat" \| "research"}` | `text/event-stream`, events below |
| `GET /wifi`, `POST /wifi` | `ssid`, `pass` (form) | firmware only: Wi-Fi setup page |

| Event | Data |
|---|---|
| `token` | `{t}`: the next piece of text |
| `handoff` | `{from, to, reason, detail, at_char}` |
| `reset` | `{}`: Restart strategy only, the text so far is discarded |
| `status` | `{text}`: research progress |
| `sources` | `[{title, url}]` |
| `done` | `{segments: [{provider, chars, status, detail}], seams: [{to, how, dropped}], complete, ms}` |
| `error` | `{message}` |

`strategy` is `baton` (default) or `restart`; the experiments also use `naive` and `anchor-raw`.

## Repository layout

```
baton/                    the reference implementation (Python, standard library only)
  stitch.py               the seam stitcher
  relay.py                the hand-off loop and the four strategies
  providers.py            OpenAI / Anthropic / Gemini streaming, error classification, presets
  research.py             search back-ends, page reading, cited prompt
  server.py, __main__.py  the PC server and CLI
web/index.html            the web app (one file; also embedded in the firmware)
firmware/baton_esp32s3/   the ESP32-S3 firmware (Arduino, esp32 core 3.x)
firmware/host_tests/      the firmware stitcher built for the PC: CLI for the equivalence test, benchmark
emulator/sim.py           corpus, tokenizer, virtual clock, simulated models
experiments/              run_relay.py (E1-E5), run_perf.py (E6), make_figures.py
results/                  relay.json, perf.json, equivalence.txt, firmware_size.txt, logs
figures/                  every chart, light and dark
demo/                     mock-model demo server, scripted answers, GIF recorder, animations
assets/                   GIFs and the architecture diagram
scripts/                  build_web.py (page -> firmware header), build_roots.py (certificates)
tests/                    pytest suite
```

## Reproduce everything

```bash
pip install -r requirements.txt
python3 -m pytest -q tests                  # 24 tests, includes the C++/Python comparison (needs g++)
python3 experiments/run_relay.py            # E1-E5, about 5 minutes, writes results/relay.json
python3 experiments/run_perf.py             # E6 (build firmware/host_tests/stitch_bench.cpp to /tmp first)
python3 experiments/make_figures.py         # figures/*.png
python3 demo/animations.py all; python3 demo/animations.py curves
python3 demo/record.py all                  # the UI GIFs (needs Chrome + Playwright)
cd firmware/baton_esp32s3 && ./build.sh     # the firmware
```

Everything is seeded; the same commands give the same numbers.

### The demo recordings

The four interface GIFs (chat, research, settings, phone) were recorded from the PC server in a headless Chrome. The models behind them are mocks in `demo/demo_server.py` that stream hand-written answers at realistic speeds, stop after a set number of tokens with a quota, length or rate-limit status, and, when asked to continue, add a preamble and echo the last words the way real models often do. The interface, the relay and the stitcher in the recordings are the real ones. The device box in the sidebar says "demo · mock models" so the recordings cannot be mistaken for a board talking to real APIs.

## Sources

Speeds used in the simulation
- Groq, model page for `llama-3.3-70b-versatile` (token generation speed ~275 TPS): https://console.groq.com/docs/model/llama-3.3-70b-versatile
- Groq, "12 hours later, Groq is running Llama 3 Instruct 8 & 70B…" (0.3 s to first chunk for Llama 3 70B): https://groq.com/12-hours-later-groq-is-running-llama-3-instruct-8-70b-by-meta-ai-on-its-lpu-inference-enginge/
- K. Ganglani, "5 LLM APIs Tested for Latency: Real Data [2026]" (Claude Sonnet 4, GPT-4.1 Mini, Gemini 2.5 Flash): https://dev.to/kunal_d6a8fea2309e1571ee7/5-llm-apis-tested-for-latency-real-data-2026-3e4o
- Artificial Analysis, Llama 3.3 Instruct 70B providers (TTFT with 10,000 input tokens): https://artificialanalysis.ai/models/llama-3-3-instruct-70b/providers

Gateways and continuation
- OpenRouter, Model Fallbacks: https://openrouter.ai/docs/guides/routing/model-fallbacks
- OpenRouter, Errors (mid-stream errors cannot fail over): https://openrouter.ai/docs/api-reference/errors
- LiteLLM, Reliability (fallbacks, including mid-stream): https://docs.litellm.ai/docs/proxy/reliability
- API7 AISIX, Mid-Stream Fallback: https://docs.api7.ai/ai-gateway/routing/mid-stream-fallback
- Ramp Router, Add fallbacks: https://router.ramp.com/docs/guides/fallbacks
- OpenAI Developer Community, "ChatGPT 'continue' button, bug with codeblocks": https://community.openai.com/t/chatgpt-continue-button-bug-with-codeblocks/292389
- D. Avila, "Reverse engineering ChatGPT: the Continue generating function" (LibreChat): https://medium.com/@daniel-avila/reverse-engineering-chatgpt-the-continue-generating-function-5cb4194b0ea6
- llama.cpp web UI, `continue_final_message` for the Continue button: https://github.com/ggml-org/llama.cpp

Research-mode demo (the five pages the mock search returns)
- https://en.wikipedia.org/wiki/IEEE_802.11bb
- https://ieeexplore.ieee.org/document/10315104
- https://techblog.comsoc.org/2023/07/13/new-ieee-802-11bb-standard-to-significantly-boost-lifi-market/
- https://www.theregister.com/2023/07/14/lifi_spec_ieee_802_11bb_approved/
- https://www.fierce-network.com/tech/ieee-standardization-shines-spotlight-lifi

## Licence

MIT. See [LICENSE](LICENSE).
