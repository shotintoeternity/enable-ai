# WP3 Making the whole archive searchable rather than stored

Run on 12 August 2026 on the build machine described in
[`docs/BUILD_MACHINE.md`](../../docs/BUILD_MACHINE.md): `m7g.xlarge`, 4 vCPU aarch64
(Graviton3), 16 GiB, Debian 12, Python 3.11, with the Project Gutenberg pack on a 200 GB gp3
volume (`vol-0e6ef9e4df05d279e`) mounted at `/library`. Nothing here ran on the development
Mac. The index is the one
[the archive build produced](../wp3-gutenberg-full-archive/full-archive.md): 59,585 titles,
**49,031,013 chunks**, 16.96 GB.

Storage matters to about half of these numbers and is said so where it does. gp3 at this
volume's settings serves about 3,000 IOPS, which for SQLite's 4 KB pages is **12 MB/s of
random reading** — measured during the run, not quoted from a datasheet. A hub's NVMe is a
different machine.

## What the archive build had actually left behind

The previous measurement reported 0.5–0.6 s warm for an ordinary question and called that the
problem. It had asked the archive six things, and all six were keywords. Asked the way a reader
types, the same index and the same code answer in **seconds to tens of seconds**:

| Query | Warm median | First run |
|---|---:|---:|
| `photosynthesis` | 0.001 s | 0.002 s |
| `zoroastrianism` | 0.003 s | 0.003 s |
| `quinine` | 0.025 s | 0.025 s |
| `ship` | 0.988 s | 0.989 s |
| `steam engine piston` | 0.484 s | 0.484 s |
| `malaria mosquito treatment` | 0.567 s | 0.566 s |
| `how do you treat a snake bite` | **17.705 s** | 36.203 s |
| `what did sailors eat on long voyages` | **11.735 s** | 32.101 s |
| `why does bread rise when you bake it` | **13.866 s** | 15.126 s |
| `how is soap made from ash and fat` | **7.982 s** | 10.919 s |
| `what causes the tides in the sea` | **2.488 s** | 5.236 s |
| `how do bees make honey in the hive` | **12.357 s** | 13.670 s |

Median 2.488 s, slowest 17.705 s. The record is
[`baseline-version-2.json`](baseline-version-2.json), taken with the committed version-2
`ContentIndex.search()` before anything was changed, on this machine, on this index.

**The defect was under-reported because the questions were under-typed.** A keyword query and a
question are not the same query: `how do you treat a snake bite` carries `do`, which is in
about 14 million of the 49 million chunks. The old path matched *any* term and asked bm25 to
rank the union, and FTS5 has no way to stop ranking a union early.

## What was tried

Three candidate query paths, timed back to back against the same index, limit 5, median of 3:

| Query | Any of them, joined then limited (shipped) | Any of them, limited then joined | All of them |
|---|---:|---:|---:|
| `photosynthesis` | 0.0018 s | 0.0007 s | 0.0007 s |
| `quinine` | 0.0264 s | 0.0176 s | 0.0174 s |
| `ship` | 1.016 s | 0.933 s | 0.932 s |
| `steam engine piston` | 0.493 s | 0.436 s | **0.025 s** |
| `malaria mosquito treatment` | 0.577 s | 0.472 s | **0.019 s** |

Two results, and only one of them is large. **Moving the `LIMIT` inside the FTS5 query** so the
document and line span are looked up for the five rows returned rather than for every row
matched is worth 10–20%, and is kept because it is free. **Requiring every word instead of any
word** is worth 20 to 30 times, because intersecting posting lists lets FTS5 skip and ranking a
union does not.

Requiring every word is not sufficient on its own. Asked for the hit count:

| Query | Hits when every word is required | Cost |
|---|---:|---:|
| `steam engine piston` | 200+ | 0.025 s |
| `liberty of thought and discussion` | 174 | 0.216 s |
| `malaria mosquito treatment` | 35 | 0.019 s |
| `how do you treat a snake bite` | 2 | 1.027 s |
| `what did sailors eat on long voyages` | **0** | 0.048 s |
| `orphan girl arrives at the farm` | **0** | 0.012 s |

Two of six reader questions match nothing at all — **but in 12 to 48 milliseconds**, which is
the result that decided the design. Trying again with one fewer word is affordable, so the
query path can be a ladder that gives up a word at a time rather than a single query that has
to be right.

### The measurement that ruled out the cheap version of the fix

The ladder has to know which word to give up, which means knowing which words are common. FTS5
will not say without walking the posting list the whole exercise is trying to avoid, so a
*capped* count was measured — stop after N rows, which answers exactly for a rare term and with
a bound for a common one:

| Term | Count, capped at 10,000 | Cost |
|---|---:|---:|
| `photosynthesis` | 342 | 0.1 ms |
| `zoroastrianism` | 700 | 0.1 ms |
| `quinine` | 7,597 | 0.6 ms |
| `snake` | hit the cap | 0.8 ms |
| `do` | hit the cap | 0.7 ms |
| `you` | hit the cap | 0.7 ms |

**It is cheap and it does not work.** Every content word in the set hits a cap low enough to be
cheap, so the probe cannot tell `snake` from `do` — the one distinction the planner needs. A
cap high enough to separate them costs proportionally more, per term, per query. So the counts
are stored in the index instead, in a `term_stat` table, and version 3 of the index format is
that table.

## Adding the statistics without rebuilding

`term_stat` is derived entirely from the finished index, so an index does not have to be built
again to gain one. `scripts/backfill_index_term_stats.py` reads FTS5's vocabulary and writes
the table and the new schema version in one transaction — an index the script did not finish
is still a version-2 index, and still refused, rather than a version-3 index with no statistics
in it, which would plan every query as though every word were rare.

On this index it read the 16.96 GB file end to end and wrote a table of **41,800 terms** — the
ones appearing in 4,903 chunks or more, which is one chunk in ten thousand. It took **928
seconds**, and the file did not grow: the table fitted in pages SQLite already had. Against a
117-minute rebuild, and for a table measured in megabytes, that is the whole argument for
deriving it rather than regenerating the index.

The pass is I/O-bound, not CPU-bound, and the number is a gp3 number: it read at about
10–12 MB/s, which is 3,000 IOPS against SQLite's 4 KB pages, and used 47 seconds of CPU in the
whole 928. On storage that does not meter IOPS this is minutes.

The record is [`term-stats-backfill.json`](term-stats-backfill.json). What it found at the top
of the archive is the reason the planner exists at all:

| Term | Chunks | Share |
|---|---:|---:|
| `he` | 17,744,602 | 36.19% |
| `but` | 17,329,406 | 35.34% |
| `his` | 16,785,907 | 34.24% |
| `had` | 14,565,264 | 29.71% |
| `you` | 9,435,660 | 19.24% |
| `do` | 5,654,266 | 11.53% |

`do` and `you` are two of the six words in *how do you treat a snake bite*, and between them
they name 15 million chunks. That is what the old path was ranking.

### Choosing the threshold, rather than picking it

The share above which a word is dropped was measured, not chosen. The archive turns out to have
a gap in it: the content words a reader would be annoyed to lose stop at `sea` (2.16%) and
`girl` (2.14%), and the next words up are `long` (7.04%), `did` (8.61%) and `made` (9.58%).
Four values, timed across nine reader questions:

| Threshold | Total, nine questions | What it drops that a reader wanted |
|---|---:|---|
| 2% | 0.254 s | `sea`, `girl` |
| 3% | 0.344 s | — |
| **5%** | **0.341 s** | — |
| 10% | 1.199 s | — (but keeps `long`, `made`, `make`, so it pays for them) |

2% is 10 milliseconds a query faster and drops two words the reader meant. 5% is the setting.

## What a question costs now

Same machine, same index, same twelve queries, limit 5, median of 5 warm runs. The record is
[`search-at-scale.json`](search-at-scale.json); the cold column is a separate run with the page
cache emptied before **every** query ([`search-at-scale-cold.json`](search-at-scale-cold.json)),
which is a harsher test than the baseline got.

| Query | Was (warm) | Now (warm) | Now (cold) | Planned to |
|---|---:|---:|---:|---|
| `photosynthesis` | 0.001 s | 0.001 s | 0.151 s | — |
| `zoroastrianism` | 0.003 s | 0.002 s | 0.289 s | — |
| `quinine` | 0.025 s | 0.017 s | 1.933 s | — |
| `ship` | 0.988 s | **0.920 s** | 34.170 s | — |
| `steam engine piston` | 0.484 s | 0.025 s | 0.673 s | — |
| `malaria mosquito treatment` | 0.567 s | 0.019 s | 0.175 s | — |
| `how do you treat a snake bite` | 17.705 s | **0.022 s** | 0.192 s | dropped `do`, `you` |
| `what did sailors eat on long voyages` | 11.735 s | **0.038 s** | 0.358 s | dropped `long`, `did` |
| `why does bread rise when you bake it` | 13.866 s | **0.055 s** | 0.606 s | dropped `you` |
| `how is soap made from ash and fat` | 7.982 s | **0.022 s** | 0.230 s | dropped `made` |
| `what causes the tides in the sea` | 2.488 s | **0.098 s** | 0.885 s | — |
| `how do bees make honey in the hive` | 12.357 s | **0.023 s** | 0.843 s | dropped `make`, `do` |

Median 2.488 s → **0.023 s**. The index opens in 0.3 ms and the process holds **20.8 MB**
resident, because the index is still opened rather than loaded.

**Every one of the twelve was answered by the first rung.** The ladder that gives up a word at a
time was built because two of six questions matched nothing when every word was required — and
once the common words are dropped first, that stops happening on this query set. The ladder is
still there, still tested, and is the reason a question with an unlucky combination of words
degrades instead of failing.

`ship` is unchanged and is meant to be. One word, in 544,061 chunks, with nothing to require it
alongside: there is no plan for that, and the second-largest number in the table is the honest
price of a one-word query for a common word.

### What it cost in answers, not in time

Requiring words changes what ranks, not only what it costs, and on one of these queries the old
path was better. Asked *how do you treat a snake bite*, version 2's union put
**"CERTAIN CURE FOR BITE OF A SNAKE"**, from *The Farmer's Own Book: A treatise on the numerous
diseases*, first. Version 3 requires `treat` literally, and that book says *cure*, so it is
excluded — the top hit is now a novel that happens to contain all three words. On
*how is soap made from ash and fat* both versions return the *Soap-Making Manual*, twice.

This is the known cost of lexical retrieval with no synonyms, it is not fixed here, and it is
recorded in [`docs/RETRIEVAL.md`](../../docs/RETRIEVAL.md#current-limits) rather than left for
somebody to discover. Trading a better hit on one query for 17.7 seconds on every query is
still the right trade; pretending it was free would not be.

## What this cost

The instance was already running for the archive build. This work added the baseline run, a
928-second backfill, four threshold runs and two benchmark passes — about **1.6 hours** of
`m7g.xlarge` at USD 0.1632/hour, or **USD 0.26**, plus the standing USD 16 a month for the
volume. Nothing was rebuilt: the 16.96 GB index is the one the archive build produced, with a
table added to it.
