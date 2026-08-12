# WP1/WP3 The whole Project Gutenberg archive, fetched, packed and indexed

Run on 12 August 2026 on the build machine described in
[`docs/BUILD_MACHINE.md`](../../docs/BUILD_MACHINE.md): `m7g.xlarge`, 4 vCPU aarch64
(Graviton3), 16 GiB, Debian 12, Python 3.11, with the corpus on a 200 GB gp3 volume
(`vol-0e6ef9e4df05d279e`) mounted at `/library`. Nothing here ran on the development Mac.

Every number below is measured on that machine. Where storage speed is part of the result it is
said so, because gp3 is not the NVMe a hub would use.

## The fetch

| | |
|---|---:|
| Works asked for (catalogue `kind='Text'`, all languages) | 77,883 |
| **Present after the fetch** | **77,597** |
| Works the mirror does not have | 286 |
| Works that did not transfer and were not explained | **0** |
| Size on disk | **30.7 GB** |
| Wall clock, 6 rsync jobs, `ftp.ibiblio.org` | **208 s**, plus 32 s to close a gap |

77,597 works in 30.7 GB against Project Gutenberg's published filelist of 77,599 plain-text
ebooks in 30.4 GB. The archive is here.

### The mirror is the fetch

The same 40 files, 4 rsync jobs, each mirror in turn, measured back to back:

| Mirror | Files | Time | Rate |
|---|---:|---:|---:|
| `aleph.gutenberg.org::gutenberg-epub` | 39/40 | 45.6 s | 0.25 MB/s |
| `gutenberg.pglaf.org::gutenberg-epub` | 39/40 | 49.8 s | 0.23 MB/s |
| **`ftp.ibiblio.org::gutenberg-epub`** | **39/40** | **1.1 s** | **10.29 MB/s** |
| `mirrors.xmission.com::gutenberg` | 0/40 | — | does not carry the generated tree at this path |
| `mirror.csclub.uwaterloo.ca::gutenberg` | 0/40 | — | as above |

The aleph and pglaf figures were taken while our own six-stream fetch was running against aleph,
so aleph's is contended; the earlier uncontended measurement of the same host was 0.79 MB/s,
which does not change the conclusion. Forty times is not a tuning difference.

Two checks before trusting the fast one, because a mirror that is quick and wrong is worse than
a mirror that is slow:

- **Not stale.** ibiblio carries `pg79322.txt`, `pg79320.txt` and `pg79319.txt` — the three
  highest-numbered text works in the catalogue — timestamped 9 August 2026, two days before the
  fetch.
- **Not different.** `pg1342.txt`, `pg2600.txt` and `pg30000.txt` are sha256-identical between
  ibiblio and aleph, including the 4 MB one.

`DEFAULT_MIRROR` is now ibiblio, with aleph recorded as `FALLBACK_MIRROR`.

### The defect this speed exposed

The first complete run reported **12,911 works with no plain-text edition**. The mirror had said
that about **291**.

The other ~12,600 were works whose rsync process died — one io timeout after 120 s, five more
exiting "some files/attrs were not transferred" — before it reached them. `main()` was writing
*everything still missing* to `no-plain-text.txt`, the list that exists to stop a resumed fetch
asking again. Those works would never have been requested again. The library would have been
**16% short and looked complete**, with nothing in any manifest to show it.

rsync's exit status cannot tell "that file does not exist" from "the connection died", but its
stderr can. Only a work rsync explicitly named —

```
rsync: [sender] link_stat "/40/pg40.txt" (in gutenberg-epub) failed: No such file or directory (2)
```

— goes on the absent list now. Anything else that fails to arrive is reported as not
transferred, and the run exits non-zero so the next one asks again. After the fix, the same
fetch: **286 absent, 0 unexplained.**

A related trap sits next to it, and the fix walked into it first: rsync exits 23 whenever it was
asked for a file the mirror lacks, which on this archive is *every* run. Treating a non-zero
exit as failure reported "6 of 6 rsync processes failed" on a run where nothing had. The test of
a good fetch is what did not arrive and was not explained.

## The pack and the index

| | |
|---|---:|
| Titles built | **59,585** |
| Titles refused by the guards | **18,298** |
| Normalised text | 21.78 GB |
| **Index** | **16.96 GB** (0.78× the text) |
| **Chunks** | **49,031,013** |
| Manifest | 105 MB |
| Pack total | 38.85 GB |
| Fetch and normalise | 1,139 s |
| Index build | 5,765 s |
| Whole build | 117 minutes |

0.78× matches the 0.77× measured at 2,954 books, so the index ratio holds over a 20× increase in
corpus size.

**The disk estimate was conservative, which is the right direction.** The fetch guard prices a
build at 1.75× the text. The measured build came to 1.26× — 38.85 GB of pack over 30.7 GB of
text — because normalisation strips boilerplate and 23% of titles never became pack content at
all. The whole archive plus everything built over it is **66 GB**, against the 84 GB the guard
reserved and the 200 GB provisioned.

## The refusal rate, against the whole archive

This is the number the task asked for, and it contradicts the assumption it was measured
against. `MEASUREMENTS.md` had 35 refusals in 200 titles — 17.5% — and called the archive's
oldest files "the worst case".

**The whole-archive rate is 23.2%** (18,012 refusals over the 77,597 works that had text; 18,298
counting the 286 with none). The oldest corner of the archive is not the worst of it.

What the refusals are:

| Reason | Count | Share |
|---|---:|---:|
| The work still mentions Project Gutenberg after stripping | 18,012 | 98.4% |
| No text at the mirror | 286 | 1.6% |

And what those leftover mentions actually say:

| Leftover line | Approx. count |
|---|---:|
| `End of Project Gutenberg's <title>, by <author>` — a footer the stripper does not remove | ~12,800 |
| `Note: Project Gutenberg also has an HTML version of this file` — a header note after the start marker | ~2,990 |
| Transcriber credits naming the Project Gutenberg Online Distributed Proofreading Team | ~400 |

So the guard is working exactly as designed — it refuses to record a licence claim that is not
true of the file — but **roughly 15,700 of the 18,012 refusals are two mechanical boilerplate
variants the stripper misses, not books with a licence problem.** That is 26% more library
sitting behind a stripping fix. It is recorded as its own task rather than fixed here, because a
stripper that removes too much is a worse failure than one that removes too little.

## Search, at 49 million chunks

`ContentIndex.search()` against the finished 17 GB index, on the build machine:

| | |
|---|---:|
| Open the index | 3 ms |
| First touch of a term's posting lists, from gp3 | **9–73 s** |
| Same query repeated, pages cached | **0.5–0.6 s** |
| Resident memory | **17 MB** |

Per-term, warm:

| Query | Time |
|---|---:|
| `the` | 0 ms (a stopword, filtered before the query) |
| `photosynthesis` | 15 ms |
| `zoroastrianism` | 55 ms |
| `quinine` | 245 ms |
| `ship` | 1,895 ms |
| `steam engine piston` | 506 ms |
| `malaria mosquito treatment` | 598 ms |

**This does not hold at archive scale.** The measurement at 2.83 million chunks was 23 ms warm;
at 49 million it is 0.5–0.6 s for an ordinary question, and a common term alone costs nearly two
seconds. The query is `OR` across terms ranked by bm25, so a common term makes SQLite rank
millions of rows before returning five.

Two things this measurement does **not** say. The cold 9–73 s is largely gp3 reading a 17 GB
file and is not a claim about a hub with NVMe. And memory is not the problem: 17 MB resident,
lower than the 69 MB measured at 2.83 M chunks, because the index is opened rather than loaded.
What does not depend on the storage is the warm cost, and a Pi 5's cores are slower than this
machine's.

The retrieval path needs work before the whole archive is a searchable library rather than a
stored one. Recorded as its own task.

## What this cost

Two hours of `m7g.xlarge` at USD 0.1632/hour: **about USD 0.35**, plus the standing USD 16 a
month for the volume that now holds the archive. The instance was terminated afterwards; the
library is still there.
