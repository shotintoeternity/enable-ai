# WP3 Recovering the library the stripper was throwing away

The whole-archive build of 12 August 2026 refused **18,012 of 77,597 works — 23.2%** — for
still naming Project Gutenberg after stripping, and recorded that most of those refusals were
mechanical boilerplate rather than books with a licence problem
([`measurements/wp3-gutenberg-full-archive/full-archive.md`](../wp3-gutenberg-full-archive/full-archive.md)).
This is what handling that boilerplate does, measured before the archive is rebuilt.

**Machine and sample.** Development Mac, Darwin arm64, Python 3.11, over **331 works** rsynced
from `ftp.ibiblio.org::gutenberg-epub` on 12 August 2026. It is the union of three id ranges —
every 7th below 200, every 1,700th from 1,000, every 293rd from 3 — drawn that way because the
first fetch was too small to carry a variant the archive says is there, and widened rather than
redrawn. What matters about it is that it spans the whole archive rather than its oldest
corner. **[`sample-ids.txt`](sample-ids.txt) is the authoritative record of which 331 works
these are**, and the run is reproducible from it. **This is
real mirror data and not the whole archive**; the archive-wide number needs the build machine
and is the clause still open on the task.

The sample's own credential is that it reproduces the number it is standing in for: **22.7%
refused**, against the archive's 23.2%.

## Before and after, from the same instrument

Both rows are `scripts/measure_gutenberg_refusals.py` over the same 331 works. The *before* row
is that script with the new rules switched off, so the two numbers differ by the change and
nothing else.

| | Works | Accepted | Refused |
|---|---:|---:|---:|
| Before ([`sample-before.json`](sample-before.json)) | 331 | 256 | **75 (22.7%)** |
| After ([`sample-after.json`](sample-after.json)) | 331 | 327 | **4 (1.2%)** |

**Four titles in 331 still refuse, and all four are right to.** They are books whose text
genuinely names Project Gutenberg where no positional rule can reach: Gutenberg's own history
of its first etext, a cross-reference to the other volume of the same work, an editor's note
about a detailed-notes section. Nothing mechanical is left in the sample.

## What was removed to get there

| Rule | Titles | Largest block removed |
|---|---:|---|
| closing line | 63 | 141 bytes over 2 lines (work 8793) |
| production credit | 8 | 297 bytes over 5 lines (work 25494) |
| html-version note | 7 | 301 bytes over 6 lines (work 31354) |

The largest thing any rule took out of any book is **301 bytes**. That is the number worth
watching: the risk of this change is not that it recovers too few titles but that it silently
edits one, and a rule that removed a chapter would show up here as a block measured in
kilobytes.

Two properties were checked over the same 331 works, and both hold:

- **259 bodies matched no rule and came back byte-identical.** The 79% of the archive that
  needs none of this is untouched by it.
- **In all 72 bodies that were edited, the text kept is a contiguous run of the original's own
  lines.** Nothing is reordered, rewritten or dropped from the middle; a prefix and a suffix
  come off and the work between them is the file's own bytes.

## The census undercounted one of the variants

The full-archive measurement grouped the leftover lines by hand and put transcriber credits at
*~400* of 18,012, against *~2,990* HTML-version notes. In this sample the credits are not a
minor third variant: **six of the seven works carrying an HTML-version note carry a production
credit above it**, and recognising only the note would have recovered one of the seven. Why the
archive-wide count came out an order of magnitude below the note's is not something this sample
can say — that grouping was done by hand and the run is not repeatable — but the two counts
cannot both describe the same archive if the credit sits above the note as often as it does
here. The rebuild's census settles it.

That is why the recovery here is larger than the task's "26% of the library" estimate. The real
archive-wide figure is the rebuild's to give.

## Reproducing this

```sh
rsync -a --files-from=measurements/wp3-boilerplate-recovery/sample-ids.txt \
      ftp.ibiblio.org::gutenberg-epub sample/
make gutenberg-refusal-census MIRROR=sample MACHINE="whatever this is"
```

The census makes the same accept-or-refuse decision `make gutenberg-bulk-pack` makes, and
writes no pack. Over the whole archive that is the difference between minutes and the 117
minutes a build takes, which is the point of it: the refusal rate is a property of the guards,
not of the 38 GB they produce.
