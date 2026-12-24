# Retrieval

Build an index from one content-pack manifest, then search it and return passages with
citations a reader can open. No embeddings, and no ranking model. The contract that matters is
that local content can be traced back to a local source.

The index is a SQLite database with an FTS5 full-text index over it, versioned
`enable-ai/content-index/3`. `sqlite3` is in the standard library and Debian builds it with
FTS5, so this costs a hub no runtime dependency; CI checks that on the Python a hub image is
built from.

**It replaced a single JSON document, and the reason is measured.** The first index held every
chunk, its term counts and its text in one file that every query loaded into memory. On the
first real content pack that was 40.4 MB for 7.3 MB of books -- 5.6 times the corpus -- and a
hub that also has to hold a model cannot load a library. The same pack now indexes to 5.1 MB,
which is 0.70 times the corpus, opens in no measurable time and answers in about 1.5 ms with a
28 MB resident set. The numbers are in
[`MEASUREMENTS.md`](MEASUREMENTS.md#the-first-real-content-pack).

Two things are deliberately not stored. **The text of a chunk** is already on disk in the
artifact, at the line span the citation names, so it is read back at query time -- which makes
the citation and the passage one fact rather than two copies that can disagree. **Term counts
per chunk** are replaced by FTS5's own posting lists, which hold the same information once
rather than once per chunk.

One thing is stored that version 2 did not store: **how many chunks each common term appears
in**, in a `term_stat` table written at the end of a build. Version 3 is that table and nothing
else, and [Planning a query](#planning-a-query) is what it is for. An index built by the
previous version is refused rather than misread, and is upgraded in place without a rebuild:

```
python3 scripts/backfill_index_term_stats.py /library/pack-full/index.sqlite3
```

## Demo

Build the demo index:

```
PYTHONPATH=tools python3 -m villagewell_content.cli index examples/content-packs/demo-public-domain \
  --output examples/content-packs/demo-public-domain/index.sqlite3
```

Search it:

```
PYTHONPATH=tools python3 -m villagewell_content.cli search examples/content-packs/demo-public-domain/index.sqlite3 \
  "fever headache rash"
```

The index is build output and is not committed: it is derived from the pack beside it, and on
a real pack it is measured in gigabytes.

Or run both:

```
make content-demo
```

The response schema is:

```
enable-ai/retrieval-response/1
```

Each hit includes:

- `text`: the retrieved local passage.
- `citation.title`: the source title from the content manifest.
- `citation.section`: the local heading or section label.
- `citation.path`: the artifact path relative to the content-pack root.
- `citation.line_start` and `citation.line_end`: the local line span.
- `citation.open`: a path-plus-line anchor such as
  `content/example-public-domain-reader.md#L9-L13`.

## Indexing

Markdown and plain-text artifacts are split by headings. Short sections remain one chunk.
Long sections are split into whole-line windows capped at 120 tokens with a 30-token overlap,
so nearby context is not lost at a boundary and every citation still points at real local
lines.

Terms are filtered against a common-English stopword list before they are indexed, and the
same filter is applied to queries, so a query made only of words such as `the`, `should` and
`whether` returns no hits instead of ranking whatever section happens to contain the most
grammar. A word that cannot be searched for is not indexed either.

Ranking is SQLite's BM25 rather than the hand-rolled tf-idf the first index used. That is a
consequence of moving the index into FTS5 rather than a separate decision, and it replaced a
scorer that recomputed each term's index-wide weight once per chunk.

## Planning a query

A query is not handed to FTS5 as it was typed. It is planned first, and the reason is the whole
Project Gutenberg archive: at 49 million chunks the previous path took **17.7 seconds** to
answer *how do you treat a snake bite* with a warm cache, and 36 seconds with a cold one. It
now answers in **22 milliseconds** warm and 0.19 seconds with the page cache emptied first.
The measurements, and the query paths that were tried and rejected, are in
[`measurements/wp3-search-at-scale/`](../measurements/wp3-search-at-scale/search-at-scale.md).

The old path matched *any* of the reader's words and asked bm25 to rank the result. That is
fine until one of those words is `do`, which is in 14 million chunks: FTS5 has no way to stop
ranking a union early, so every one of them is scored to return five. Three facts, all
measured on the archive, decide what to do instead:

- **Requiring every word is 20 to 30 times cheaper than matching any of them**, because
  intersecting posting lists lets FTS5 skip and ranking a union does not.
- **Requiring every word answers only some questions.** Two of six reader questions matched
  nothing at all — but in 12 to 48 milliseconds, which is what makes trying again affordable.
- **Ordinary English has to go before either of those helps.** No amount of query restructuring
  saves a query that contains `do`.

So planning is three steps:

1. **Drop the words the reader built a sentence out of.** A term in more than 5% of the index's
   chunks, and in more than 100,000 of them, is dropped. Both bounds are needed: the share
   protects `snake` in a large corpus, and the absolute count stops a nine-chunk fixture
   reading `fever` as a common word and dropping what the reader came for. This is the
   measured replacement for guessing at a stopword list — the list still runs first, and this
   catches what a fixed English list cannot know, which is what is common *in this library*.

   **5% is where the archive put the gap, not where it looked tidy.** The content words a
   reader would be annoyed to lose stop at `sea` (2.16% of chunks) and `girl` (2.14%); the next
   words up are `long` (7.04%), `did` (8.61%) and `made` (9.58%). Nothing sits between them.
   Timed across nine reader questions, 2% and 5% are within 10 ms of each other and 5% keeps
   `sea` and `girl`; 10% keeps `long` and `made` as well and costs 3.5 times as much.
2. **Order what is left by how rare it is**, cheapest posting list first.
3. **Require all of it, then give up one word at a time.** Each rung matches a superset of the
   one before it, so the first rung that fills the limit is the most selective answer available
   and stopping there loses nothing. The last resort is *any* of the surviving words — never
   any of the words the reader typed.

For `how do you treat a snake bite` that is:

```
AND snake bite treat   ->  AND snake bite  ->  AND snake  ->  OR snake bite treat
```

`do` and `you` appear in none of them.

### The plan is something a reader can be shown

`retrieval_response(query, with_plan=True)` returns the plan beside the hits: the terms in
rarity order, which were kept, which were dropped, the rungs and the one that answered. It is
off by default because the response shape is a contract, and on for the hub's `/search` page,
where the reader is the one who has to see it. Two of the three things that can happen to a
word — dropped as ordinary English before the planner runs, set aside as too common in *this*
library — leave no trace in the results, so a reader who is shown only the passages cannot tell
a bad match from a word that was never searched for.
[`WEB_INTERFACE.md`](WEB_INTERFACE.md#searching-the-books-with-the-reader-holding-the-words)
carries what the page does with it.

Step 1 is why the index carries `term_stat`. FTS5 will not say how common a term is without
walking the posting list the planner is trying to avoid; a capped probe was measured and is
cheap — 0.7 ms — but a cap low enough to be cheap cannot tell `snake` from `do`, because both
exceed it. The count has to be stored, so it is.

## Current Limits

- Markdown and plain text only.
- Lexical scoring only; no embeddings or semantic ranking.
- One index per pack. A hub with several packs searches them one at a time.
- The first query against a large index pays for reading it off disk -- about a second for an
  0.85 GB index -- and every query after it is warm. A hub that cares can touch the index once
  at boot.
- **A one-word query for a common word cannot be planned, and costs what it costs.** `ship`
  takes about a second on the whole archive, because there is no second word to require and
  FTS5 will not stop ranking a posting list early. Planning helps a question; it cannot help a
  word. Nothing here fixes that, and the number is measured rather than hidden.
- Dropping a common word changes what is ranked, not only what it costs. A reader who wants
  the phrase rather than the subject -- `to be or not to be` -- is not served by this index,
  and would need phrase search, which a contentless FTS5 table cannot do.
- Citations use line spans, not EPUB CFIs or ZIM article URLs.
- Stopword filtering is English-only, and so is the shape of the planner's assumption that
  common words are grammar. The `term_stat` counts themselves are whatever the library holds,
  so a library in another language plans against that language's frequencies.

Those limits are useful right now. They keep WP3 focused on provenance and openable citations
before adding heavier ranking machinery.

## Grounded Answer

The next slice builds the model request from the retrieved citations:

```
PYTHONPATH=tools python3 -m villagewell_content.cli answer \
  examples/content-packs/demo-public-domain/index.sqlite3 \
  "what should I ask a fever patient?" \
  --model qwen3-4b-quick \
  --limit 1
```

Without `--endpoint`, this is a dry run: it returns the retrieved citations and the exact
OpenAI-compatible request body that would be sent to the hub model. With an endpoint, it calls
`/v1/chat/completions`:

```
PYTHONPATH=tools python3 -m villagewell_content.cli answer \
  examples/content-packs/demo-public-domain/index.sqlite3 \
  "what should I ask a fever patient?" \
  --model qwen3-4b-quick \
  --endpoint http://127.0.0.1:8081
```

The answer response schema is:

```
enable-ai/grounded-answer/1
```

It includes:

- the original retrieval response,
- the citation list the UI can open,
- the request body sent to the model,
- the model answer and raw response when an endpoint is used.

`quick` mode disables Qwen3 thinking for that request. `think` and `deep-think` leave thinking
enabled and use larger token caps. The user-facing mode choice lives above this CLI, but the
wire contract is now explicit.

If retrieval finds no local sources, the answer path returns `status: no_source_found`,
`request: null`, an empty citation list, and the refusal text without calling the model
endpoint. Generated answers start only from retrieved local citations.

## AWS Smoke Test

The grounded answer path has been run against a live `llama-server` on a disposable AWS
`c6i.xlarge` CPU-only VM using `Qwen3-4B-Q4_K_M.gguf`.

**Recorded on 7 August 2026 against `content-index/1`**, the JSON index this page's first
section describes replacing. The retrieval contract and the citation format are unchanged, so
the transcript still describes the path; the timings are the model's rather than the index's.
It has not been re-run against `content-index/2`.

Artifact:

```
measurements/aws-c6i-xlarge/retrieval-grounded-answer-smoke.json
```

The query was:

```
what should I ask a fever patient?
```

The retriever selected `Fever Checklist` from the demo content pack and the model answered
with `[C1]`. Timings from llama.cpp:

| Prompt Eval | Generated | Wall Clock |
|---:|---:|---:|
| 158 tok at 29.6 tok/s | 69 tok at 7.52 tok/s | 14.5 s |

This is a smoke test, not a quality evaluation. It proves the live path:

```
local index -> citation prompt -> Qwen3 quick answer -> returned openable citation
```
