# Retrieval

The first retrieval path is deliberately small: build a JSON index from one content-pack
manifest, then search it lexically and return passages with citations a reader can open.

It has no embeddings and no database. That is intentional. The first contract to prove is
that local content can be traced back to a local source.

## Demo

Build the demo index:

```
PYTHONPATH=tools python3 -m enable_ai_content.cli index examples/content-packs/demo-public-domain \
  --output examples/content-packs/demo-public-domain/index.json
```

Search it:

```
PYTHONPATH=tools python3 -m enable_ai_content.cli search examples/content-packs/demo-public-domain/index.json \
  "fever headache rash"
```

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

The index stores lexical term counts after filtering common English stopwords. The same
filter is applied to queries, so a query made only of words such as `the`, `should`, and
`whether` returns no hits instead of ranking whatever section happens to contain the most
grammar.

## Current Limits

- Markdown and plain text only.
- Lexical scoring only; no embeddings or semantic ranking.
- Citations use line spans, not EPUB CFIs or ZIM article URLs.
- Stopword filtering is English-only.

Those limits are useful right now. They keep WP3 focused on provenance and openable citations
before adding heavier ranking machinery.

## Grounded Answer

The next slice builds the model request from the retrieved citations:

```
PYTHONPATH=tools python3 -m enable_ai_content.cli answer \
  examples/content-packs/demo-public-domain/index.json \
  "what should I ask a fever patient?" \
  --model qwen3-4b-quick \
  --limit 1
```

Without `--endpoint`, this is a dry run: it returns the retrieved citations and the exact
OpenAI-compatible request body that would be sent to the hub model. With an endpoint, it calls
`/v1/chat/completions`:

```
PYTHONPATH=tools python3 -m enable_ai_content.cli answer \
  examples/content-packs/demo-public-domain/index.json \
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
