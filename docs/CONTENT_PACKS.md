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
That fixture includes two markdown records. Its index is built by `make content-demo` and is
not committed, because an index is derived from the pack beside it.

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

#### The boilerplate inside the markers

Stripping between the two markers is not enough for a quarter of the archive. Older editions
put Gutenberg's own text *inside* its own start and end markers, and the guard above then
refuses the title — correctly, since the licence record would not be true of it, but for a
mechanical reason rather than a licence one. Over the whole archive that was **18,012 refusals,
23.2% of everything fetched**.

Three shapes account for nearly all of it, and the builder now removes them:

| Rule | What it removes | Where it looks |
|---|---|---|
| `production credit` | `E-text prepared by Roger Frank and the Project Gutenberg Online Distributed Proofreading Team` | The run of paragraphs the body opens with |
| `html-version note` | `Note: Project Gutenberg also has an HTML version of this file…` | The same opening run, usually below a credit |
| `closing line` | `End of Project Gutenberg's Medical Essays, by Oliver Wendell Holmes, Sr.` | The last paragraph of the body, and no other |

**Every rule is anchored to a position, not to a phrase**, and that is the whole design. The
two ways of being wrong here are not equally bad: a stripper that removes too little refuses a
title and names it in the build record, and a stripper that removes too much publishes an
edited book under a licence record asserting that nothing was edited — silently, with nothing
downstream able to tell. So each rule reads one place, the guard still runs afterwards, and
anything the rules do not recognise there is refused exactly as before. The same three phrases
in the middle of a book are left where they are and the title is refused.

Two consequences of that choice, both deliberate:

- A closing line longer than three lines is not removed. A closing line is one sentence, and
  wraps onto a second when the title and translator are long; something longer that opens with
  those words is prose, and removing it on the strength of four words would take text out of
  the book.
- The opening run is judged as a run rather than paragraph by paragraph. `E-text prepared by
  Al Haines` names nobody but Al Haines and is unrecognisable as boilerplate on its own; read
  as the first line of a block whose second paragraph names Project Gutenberg, it obviously is
  one. The run is cut no further than the last paragraph in it that names Project Gutenberg.

What each title lost is named in the build record — `boilerplate_removed: ["production credit"]`
— because the licence record asserts the artifact carries no boilerplate, and this is the list
of what had to come out for that to be true.

Measured over a 331-work sample spanning the whole archive, this takes the refusal rate from
**22.7% to 1.2%**; the largest block any rule removed from any book was 301 bytes, 259 bodies
that matched no rule came back byte-identical, and in every body that was edited the text kept
is a contiguous run of the original's own lines
([`measurements/wp3-boilerplate-recovery/`](../measurements/wp3-boilerplate-recovery/boilerplate-recovery.md)).
`make gutenberg-refusal-census MIRROR=/path MACHINE=name` is the instrument: it makes the same
accept-or-refuse decision the build makes and writes no pack, so the rate can be re-measured in
minutes rather than in the 117 minutes a whole-archive build takes.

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

### Bulk: mirrors, not the website

Project Gutenberg's [robot-access policy](https://www.gutenberg.org/policy/robot_access.html)
is unambiguous:

> The Project Gutenberg website is intended for human users only. Any perceived use of
> automated tools to access the Project Gutenberg website will result in a temporary or
> permanent block of your IP address.

So the HTTP fetch above is for hand-sized curated packs only, and the builder refuses more than
fifty titles that way. Anything larger reads from a local mirror, which is the route the policy
itself points at:

```sh
make gutenberg-catalogue                            # the directory: one request, 79,134 works
make gutenberg-fetch MIRROR=mirror LIMIT=1000       # the texts, several rsync jobs at once
make gutenberg-bulk-pack MIRROR=mirror LIMIT=1000   # the pack
```

The `gutenberg-epub` rsync module is rooted at the generated-files tree, so a title's plain
text is `<id>/pg<id>.txt`. `make gutenberg-fetch` resumes: it asks only for what is not on
disk, and remembers which works the mirror said it has no plain-text edition of so it does not
ask twice.

**Only what the mirror said.** A work that did not arrive because a connection dropped is
missing for a reason that will not still be true tomorrow, and writing it onto that list would
mean never asking for it again. A fetch on 12 August 2026 did exactly that to 12,600 works
before the guard existed — see
[`MEASUREMENTS.md`](MEASUREMENTS.md#a-fetch-can-lie-about-what-does-not-exist).

**Which mirror matters more than anything else here.** `ftp.ibiblio.org` measured 10.29 MB/s
against `aleph.gutenberg.org` at 0.25 and `gutenberg.pglaf.org` at 0.23 on the same 40 files,
and serves byte-identical, equally current files. It is the default. The whole archive is a
**208-second** fetch from it.

**The whole plain-text archive is 77,599 works and 30.4 GB** — an exact figure from the
filelist every mirror publishes, not an extrapolation. Fetching it takes roughly five to ten
hours on a domestic connection. Compression does not help, the prepared zips cover only 38% of
the archive, and the circulating torrents are stale third-party snapshots with no provenance;
all three were measured before `--jobs` was settled on. See
[`MEASUREMENTS.md`](MEASUREMENTS.md#what-it-costs-to-fetch-the-whole-archive).

**The fetch refuses a disk that cannot hold what is being asked for.** It weighs the works
still outstanding at the measured 392 kB average, adds what the destination already holds —
measured, because a resumed fetch's pack and index are built over that too — and charges 1.75×
the pair for the normalised text and index that follow. If that is more than the free space at
the destination, nothing is fetched. What that prints, asked for the whole archive on a machine
with 13.1 GB free, is in
[`MEASUREMENTS.md`](MEASUREMENTS.md#what-it-costs-to-fetch-the-whole-archive): an estimated
84.0 GB wanted, and the count that would fit instead named in the same message.

There is no flag to override it, because the failure it prevents is not the fetch running out
of room — that is recoverable — but the index build afterwards dying on a disk the fetch has
already filled. That happened on 11 August 2026, cost 10.8 GB of deleting and a build run
again, and is why `CLAUDE.md` opens the way it does. The count it advises is one the guard
would then accept, so the number in the message is an answer rather than a hint.

At that scale two things change, and both are recorded rather than assumed:

- **Selection becomes a query.** A curated pack is a list somebody wrote and can defend, one
  reason per line. Ten thousand books is `--from-catalogue --language en --limit N`, because a
  definition file with ten thousand hand-written entries is not something anyone can review.
- **A refused title stops the build only when the set is small.** With `--from-catalogue` the
  guards still run, but a title that fails is skipped and named in the build record instead of
  ending the run. The count is printed on stderr, so it is never silent.

One guard is deliberately relaxed for bulk: the title check. When the ebook number came out of
the catalogue it cannot be the transposed digit that check exists to catch, and catalogue
metadata disagrees with a file's own header often enough on punctuation alone -- `Moby Dick;
Or, The Whale` against `Moby-Dick; or, The Whale` -- that enforcing it would discard real books
over typography.

## The catalogue: every work, whether or not the hub has it

A hub cannot carry Project Gutenberg. It can carry the knowledge that a book exists, which is
21 MB of published catalogue against tens of gigabytes of text, and that turns out to be most
of what a reader in front of a small library wants: whether the thing they are after is here,
and if not, what it is called and who wrote it so somebody can bring it next time.

```sh
make gutenberg-catalogue
```

[`scripts/build_gutenberg_catalogue.py`](../scripts/build_gutenberg_catalogue.py) fetches the
catalogue feed -- one request, the route the robot policy points automated users at -- and
builds `enable-ai/content-catalogue/1`: 79,134 works searchable by title, author and subject
in under a millisecond, in a 29 MB database.

The reader view lists the whole catalogue and marks the works the hub actually holds. Which
those are is derived from the pack manifests' own `upstream.source_url`, so the mark cannot
disagree with the library; there is no second list.
