# Content Packs

Content packs are deployment-specific bundles of library material. A partner should be able
to inspect a pack before it is copied onto a hub and answer three questions:

- What is inside it?
- Where did each item come from?
- Why are we allowed to redistribute it in the default image?

The manifest format is JSON and versioned by the `schema` field:

```
enable-ai/content-pack-manifest/1
```

The machine-checkable schema is
[`schemas/content-pack-manifest.schema.json`](../schemas/content-pack-manifest.schema.json).
A constructed example lives at
[`examples/content-packs/demo-public-domain/manifest.json`](../examples/content-packs/demo-public-domain/manifest.json).
That fixture now includes two markdown records and a generated local index at
[`examples/content-packs/demo-public-domain/index.json`](../examples/content-packs/demo-public-domain/index.json).

## Required Shape

Each manifest has:

- `pack`: the pack id, human name, semantic version, description, languages, jurisdictions
  and creation date.
- `contents`: one entry per upstream work or archive.

Each content entry records:

- `upstream.name`: the source project, publisher or archive.
- `upstream.homepage`: the human-facing upstream page, when one exists.
- `upstream.source_url`: the exact URL or canonical location used to retrieve the artifact.
- `upstream.version`: upstream's version, edition, ZIM date or fixture label.
- `upstream.retrieved_at`: when the artifact was fetched.
- `licence.expression`: SPDX id where one exists, otherwise a short project-local expression
  such as `Public-Domain`.
- `licence.url`: the licence text or upstream rights page that was checked.
- `licence.checked_at`: when the licence was checked.
- `licence.redistributable`: whether the pack may be copied to a partner.
- `licence.field_of_use_restriction`: whether the terms restrict use by field, such as
  research-only or non-commercial-only.
- `licence.requires_account_or_clickthrough`: whether retrieving the artifact requires an
  account, token or click-through agreement.
- `licence.default_image_allowed`: the final decision under
  [`LICENSING.md`](LICENSING.md#the-test-a-component-has-to-pass).
- `author`: optional, and the only field here that exists for the reader rather than for the
  person assembling a hub. A library page listing *Anne of Green Gables* without L. M.
  Montgomery is a worse library page, and the title string is the wrong place to put it
  because it is also what a citation prints.
- `artifacts`: every file copied into the pack, with relative path, media type, size and
  SHA-256.

`default_image_allowed` is intentionally explicit even though it can be derived from the other
licence booleans. Someone assembling a hub should not have to reconstruct the policy decision
from first principles while standing next to a bad link.

## Rules

- A content pack may include non-default content only when `default_image_allowed` is `false`
  and the deployment explicitly opted into it. The manifest still records the restriction.
- Artifact paths are relative to the pack root. Absolute paths do not belong in a manifest.
- Hashes are SHA-256 of the exact files copied onto the hub, not hashes from an upstream web
  page unless the bytes were independently checked.
- Licence checks are stale by default. Preparing a release means refreshing `checked_at` for
  every content entry whose upstream terms could have changed.
- Fixtures must say they are fixtures in `pack.notes` or the content `licence.notes`; do not
  let an example look like a shipped archive.

The first retrieval slice supports markdown and plain-text artifacts. It builds heading-based
chunks, splits long sections with overlap, filters stopwords, and returns line-span
citations; see [`RETRIEVAL.md`](RETRIEVAL.md).

## Project Gutenberg packs

The first real pack is `content-packs/gutenberg-starter.json`, built by
[`scripts/build_gutenberg_content_pack.py`](../scripts/build_gutenberg_content_pack.py). Its
measured size and build time are in [`MEASUREMENTS.md`](MEASUREMENTS.md#the-first-real-content-pack).

```sh
make gutenberg-pack OUTPUT=dist/content-packs/gutenberg-starter
```

The pack is build output and is not committed, for the same reason `.gitignore` gives about
every other content archive. What is committed is the definition that selects the titles, the
builder, the manifest it produced and the build record.

### The format question: the pack normalises to text

`RETRIEVAL.md` cites a path and a line span, which needs plain lines to count. The question
was whether a Gutenberg pack forces the citation format to grow a second kind for EPUB and
HTML.

It does not, and the premise was incomplete: **Gutenberg publishes plain text UTF-8 for
essentially every title**, at `https://www.gutenberg.org/cache/epub/<id>/pg<id>.txt`, which is
where `/ebooks/<id>.txt.utf-8` redirects. So the pack takes the text edition, and citations
stay a path and a line span. A title with no plain-text edition is not included; that is the
honest limit of this pass rather than a reason to grow the format.

The text is normalised on the way in, and the normalisation is not cosmetic:

- **Chapter headings are marked as markdown headings.** Retrieval sections on headings. Left
  alone, a novel is one section, and every citation in a 560,000-word book carries the same
  label — a reader following one would have no idea where they had landed. Marked, a citation
  reads `Anne of Green Gables - CHAPTER II. Matthew Cuthbert Is Surprised`. A heading is a
  line that looks like one *and* is followed by prose; the second half is what stops a table
  of contents from becoming three dozen empty sections.
- **Contents entries are marked as list items.** The reader view joins consecutive plain lines
  into a paragraph, which turned a thirty-eight-entry table of contents into one unbroken
  sentence. Nothing is dropped — the entry is still there, as a list.
- **Runs of blank lines are collapsed**, because Gutenberg uses them for page breaks and they
  otherwise pad every line span.

The author is recorded in the manifest and is deliberately *not* written into the artifact:
the index parses headings and plain lines and no inline markdown, so an italicised byline
would be read out with its underscores.

### The licence question: strip the boilerplate, then classify

A Gutenberg text arrives wrapped in a header and a footer carrying the Project Gutenberg
License. That licence governs the trademark and copies that keep the boilerplate, and its
non-commercial terms would be a field-of-use restriction — which fails condition 3 of
[`LICENSING.md`](LICENSING.md#the-test-a-component-has-to-pass) and would keep the pack out of
a default image.

With the boilerplate removed, what remains is the underlying work, which for these titles is
public domain in the United States. That is what the pack ships and what the manifest records:
`Public-Domain`, redistributable, no field-of-use restriction, `default_image_allowed: true`.

Three things keep that record honest rather than merely convenient:

- The builder requires Gutenberg's own public-domain statement in the header. A title
  published with the author's permission rather than out of copyright says something else, and
  is refused.
- The builder refuses a work that still names Project Gutenberg after stripping. Some older
  editions carry a preface inside the work itself; for those the manifest's licence record
  would not be true of the file, so the build fails instead. *The Art of War* and *Moby Dick*
  were both dropped from the starter pack for exactly this, and the definition says so.
- `jurisdictions` is `US`, not `GLOBAL`. Public-domain status elsewhere depends on the
  author's death date and is not asserted here.

### What this pack deliberately leaves out

No health, safety, first-aid, agricultural or other practical reference material — even though
the deployment context is schools and clinics, and even though Gutenberg has plenty of it.

Everything on Project Gutenberg is old enough to be out of copyright, which for medicine and
public health means it is old enough to be wrong. A hub sitting in a clinic offering 1890s
guidance on treating a child's fever is worse than a hub offering nothing, and no amount of
provenance metadata fixes that. Current practical material is licensed material, and choosing
it is a deployment's decision under the rules above, not a default this project can make on a
partner's behalf.

So this pack is books to read and books to learn to read on, and it says so in `pack.notes`.

### Guards, and why each exists

The builder fails rather than producing a pack that is wrong in a way nobody would notice:

| Guard | The failure it prevents |
|---|---|
| Both boilerplate markers must be present | A truncated download. The first fetch written against this API returned a short file with no HTTP error at all. |
| `Content-Length` must match what arrived | The same failure, one layer earlier. |
| The header must carry the public-domain statement | A title used with permission being recorded as public domain. |
| The downloaded title must match the definition | A transposed digit in a Gutenberg id is a different book. |
| No `Project Gutenberg` may remain in the work | A licence record that is not true of the file shipped. |

`--cache-dir` keeps the fetched text locally so that changing the title list or the
normalisation does not mean asking someone else's server for the same twelve books again.
