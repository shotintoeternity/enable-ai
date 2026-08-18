# WP5 What a follow-up question costs

Run on 17 August 2026 on the build machine described in
[`docs/BUILD_MACHINE.md`](../../docs/BUILD_MACHINE.md): `m7g.xlarge`, 4 vCPU aarch64
(Graviton3), 15.3 GiB, Debian 12, Python 3.11, corpus and index on the 200 GB gp3 volume at
`/library`. Real hardware, not a fixture — and **CPU-only**, which is the number that matters
most here, because everything this measures is prompt processing.

The library was the whole Project Gutenberg pack, **59,585 titles** behind the 16.96 GB
version-3 index. The model was `Qwen3-4B-Q4_K_M`,
`sha256 7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5` — the same file the
[c6i control run](../aws-c6i-xlarge/) used — started as:

```sh
/library/llama.cpp/build/bin/llama-server \
  -m /library/models/Qwen3-4B-Q4_K_M.gguf \
  -c 4096 -ngl 0 --no-webui --host 127.0.0.1 --port 8081
```

It reported **4 slots, 4,096 tokens of context each, `kv_unified = true`**, which turns out to
be the fact this measurement is about. The command line is written here rather than in the JSON
because nothing the measuring process can see reports it; `measure_follow_up_wait.py` now takes
`--server-command` so the next run carries it in the record.

Command:

```sh
python3 scripts/measure_follow_up_wait.py \
  --library-root /library --endpoint http://127.0.0.1:8081 \
  --question 'how do you treat a snake bite' \
  --follow-up 'what about for a child' \
  --model-file /library/models/Qwen3-4B-Q4_K_M.gguf \
  --output follow-up.json
```

Full record: [`follow-up.json`](follow-up.json). The model service's own per-request timings:
[`llama-server-timings.log`](llama-server-timings.log).

One correction to read the JSON with: its `prompt_attribution.grounded_first_question` field was
taken with an **empty** context block, so it reports a 77-token prompt for a pass that really
costs 750. Every grounded number quoted below comes from the server log, which recorded the real
requests. The script has been fixed to pass the retrieved passages; this record was written
before that and is not re-run, because re-running it warm would measure the cache rather than
the work.

## What changed after this was taken

**A follow-up no longer retrieves anything.** On the day this was run the hub answered a
follow-up by searching the whole conversation and running a grounded pass over what came back;
at the owner's direction that was removed, and a follow-up is now answered by the model alone
([`docs/WEB_INTERFACE.md`](../../docs/WEB_INTERFACE.md#a-follow-up-does-not-go-near-the-books)).

Which of the numbers below still describe the hub:

- **The first question's, all of them.** A first question is unchanged.
- **The follow-up's first word and its 8.4-second penalty.** That is the model pass, which is
  what a follow-up now consists of.
- **Not the grounded follow-up.** The 767-token prompt, the 40.5 s, the *uncovered* verdict:
  the hub does not do this any more. They are kept here because they are the measurement that
  settled the decision — forty seconds of a reader's time, spent on terms the hub invented and
  never showed them, to be told the library had nothing.

## What a reader waits for

Both questions asked through the same `AnswerDesk` the interface uses, against the whole
archive, model attached:

| | First question | Follow-up | The follow-up's words with no thread |
|---|---:|---:|---:|
| *how do you treat a snake bite* | | *what about for a child* | *what about for a child* |
| Passages found | 0.204 s | 0.263 s | 27.199 s (see below) |
| **First word on screen** | **2.121 s** | **10.486 s** | 2.039 s |
| Model's answer finished | 18.2 s | 31.5 s | 10.4 s |
| The grounded pass, once it starts | 39.9 s | 40.5 s | 50.8 s |
| Citations on the page, from asking | 58.1 s | 72.0 s | 61.3 s |

The two passes are serialised, so the last row is the sum of the two above it: the grounded
pass does not start until the model's own answer is finished.

**A follow-up costs 8.4 seconds more before its first word, and every one of those seconds is
prompt.** From `llama-server`'s own timings:

| Request | Prompt | Prompt time |
|---|---:|---:|
| First question, model alone | 74 tokens | 2.11 s (35.0 tok/s) |
| Follow-up, model alone, one turn of history | **327 tokens** | **10.47 s** (31.2 tok/s) |
| First question, grounded | 750 tokens | 29.06 s |
| Follow-up, grounded, carrying the earlier question | **767 tokens** | 29.43 s |

## The two decisions this measurement settles

**Carrying the conversation into the grounded pass costs 17 tokens.** 750 against 767 — about
0.65 s on a 29-second pass, because what it carries is the earlier *questions* and not the
model's earlier prose. The same history in the model's own prompt costs 253 tokens and 8.4 s.
The rule that an unsourced answer never enters the prompt of the answer that claims to be
sourced was made for honesty; it happens to be nearly free, and the alternative would not have
been.

**Searching the conversation is the only version of conversational retrieval that works — and
the hub does not do it any longer.** The decision went the other way for a reason this
measurement cannot settle: a search the reader never sees is the wrong shape, however well it
performs. What the numbers do settle is that the alternative on the table was not "search the
follow-up instead". *What about for a child* asked alone retrieves *The Child and Childhood in
Folk-Thought*, *Jed, the Poorhouse Boy* and a *Treatise on Parents and Children*, and the model
answers it with advice about toys, screen time and choking hazards. Asked inside the
conversation, the planner keeps `bite`, `snake`, `treat` **and** `child` — rarest first, and
`child` is in 948,873 of 49 million chunks, well under the 5% ceiling — and the answer is snake
bite first aid for a child.

It is also faster. The combined query is answered in 0.036 s warm; the follow-up's own words
alone took **27.2 s on their first touch** and 0.73 s warm, because `child` and `about` have
posting lists of 0.95 and 5.1 million chunks and nothing had read them before. A one-word query
for a common word costing what it costs is already recorded in
[`measurements/wp3-search-at-scale/`](../wp3-search-at-scale/search-at-scale.md); this is the
cold-cache end of it.

## The KV cache did not help, and the log says why

The hope was that `llama-server` would still hold the conversation's prefix when its next turn
arrived. It did not, and the reason is in the slot assignments:

| Task | Slot | Prompt | Time |
|---|---:|---:|---:|
| First question, model alone | 3 | 74 | 2.11 s |
| First question, grounded | 2 | 750 | 29.06 s |
| Follow-up, model alone | **1** | 327 | 10.47 s |
| Follow-up, grounded | 0 | 767 | 29.43 s |

Four slots, selected by least-recently-used, and two prompt families alternating through them:
by the time the follow-up's model pass arrives, the slot holding the first question's prefix is
not the slot it lands on, so all 327 tokens are read again. The 10.486 s the desk measured with
caching on is the same 10.46 s a call with `cache_prompt: false` measured — the cache bought
nothing.

The cache is working; it is being asked the wrong question. When the *same* address was asked
again over HTTP a few minutes later and did land on a slot holding it, the prompt cost **1
token and 65 ms**. What would make a conversation cheap is the turns of one thread landing on
one slot, which is a slot-routing decision `llama-server` makes and this hub does not currently
influence.

## Over the served interface

The same conversation driven over the public interface on loopback, the way a browser would:

| | |
|---|---|
| `/ask?q=how+do+you+treat+a+snake+bite` | 200 in 0.048 s |
| Follow-up form on the finished page | offers `after=6bc68d7db2abd6a0`, two boxes |
| `/ask?q=what+about+for+a+child&after=…&on=model` | 200 in 0.039 s, shows the thread |
| The thread block links back to the first turn | yes |
| The same address again, after the answer landed | 0.001 s, byte-identical answer |
| The answer names both the child and the bite | yes |

The timings in that run are cache-warm repeats of the questions above and are recorded as proof
that the path works, not as a second set of numbers.

## What this does not show

- **A phone.** Loopback on the machine itself, again. Nobody has held one.
- **A hub.** Four Graviton3 cores with no accelerator. A prompt rate of ~31 tok/s is what makes
  a conversation expensive here; the machine `docs/HARDWARE.md` designs for should be
  substantially faster, and neither number is claimed for it.
- **A long thread.** One follow-up, one turn of history, 1,124 characters of it against the
  4,000-character cap. A thread at the cap would cost proportionally more — about 1,000 tokens,
  or 32 s of prompt at this rate, which is what the cap exists to bound.
- **Two readers.** Still one question at a time.
- **A better library.** The grounded pass reported *uncovered* for the follow-up: the archive is
  mostly pre-1929 literature, the snake-bite question retrieves a Victorian novel, and that is
  the same finding [`docs/WEB_INTERFACE.md`](../../docs/WEB_INTERFACE.md#what-this-costs-stated-plainly)
  already records rather than anything new about follow-ups.
