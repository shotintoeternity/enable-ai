# What a reader has to get through

Taken 19 August 2026 on the development Mac — `macOS-26.2-arm64-arm-64bit-Mach-O`, Python
3.14.6 — over `examples/content-packs`: **a fixture of two titles and nine chunks, with no
model attached.** Nothing here is a measurement of the archive, and no model was asked
anything. What is counted is the interface's own furniture, which is the same on a fixture as
on 59,585 books.

Run with `make reader-path-measure`. Raw numbers in [`before.json`](before.json) and
[`after.json`](after.json); the machine block in each file is where the two lines above come
from.

## Why it was counted

Every page in this interface was argued for on its own, and every one of those arguments was
good. Nothing had ever counted what a reader meets across all of them at once. The reader this
is for may never have used an interface before, may be reading their second or third language,
and is holding a phone in a room with one bulb.

Counting also stopped being optional on 19 August, when the interface got a language dropdown:
**every word on a page is a word that has to be translated**, once per language, by somebody
who speaks it. The size of the interface is a price paid over and over.

## What is counted, and what is not

- **Interface words** — the hub's own text. Headings, labels, buttons, notices, the sentence
  saying where an answer came from. What a reader must get through *before* reaching what they
  came for. This is the number that should be small.
- **Content words** — what they came for: the answer, the passages, a book, a title and its
  author, and their own question printed back at them. Cutting these would not be
  simplification; it would be removing the answer.
- **Choices** — links, buttons and boxes a reader must decide between. Two pages with the same
  word count are not equally easy if one asks a reader to pick between nineteen things and the
  other between nine. **A `<select>` counts once and its options count for nothing**, corrected
  on 19 August after fifty-eight `<option>` elements made the language picker the most
  expensive thing on the hub: a collapsed select shows one value until somebody opens it, and
  counting the options pointed the budget at *offer fewer languages*, which is the opposite of
  what it is for.

Every page is counted in **every language the hub offers**. CJK is counted by character, because it
is written without spaces and splitting on whitespace would report the Chinese front page as a
third the size of the English one — making the language with the least room on a small screen
look like the cheapest. One Han character is not one word, but it is far closer than one
sentence is, and it is why every Chinese figure below runs about a third above its English one.

## The ten pages measured both times

| Page | English words | Still English |
|---|---|---|
| front | 77 → 77 | 0 → 0 |
| ask, waiting | 32 → 22 | 21 → **0** |
| ask, part written | 37 → 29 | 26 → **0** |
| ask, answered | 86 → 81 | 69 → **0** |
| ask, uncovered | 72 → 67 | 57 → **0** |
| ask, no model | 39 → 32 | 25 → **0** |
| library | 24 → 20 | 13 → **0** |
| reading | 39 → 39 | 28 → **0** |
| not found | 44 → 37 | 33 → **0** |
| search | 66 → 66 | 50 → 50 |
| **total** | **516 → 470** | **322 → 50** |

**322 of 516 interface words on the reader's path were English whatever language a reader
picked.** They are now 50, and all fifty are on `/search`, which was deliberately left for a
later pass: it is the page for a reader who wants to hold the words themselves rather than the
one every reader lands on. Every page on the reader's own path is at zero.

The interface also got smaller — 516 English interface words to 470 — without removing a word
of any answer, passage or book.

**Three caveats on that comparison, all real.**

- About eight of the forty-six-word drop is reclassification rather than cutting:
  `class="packname"` and `class="booktitle"` were added to the markup between the two runs, so
  a pack's name and a book's title moved from *interface* to *content*, which is where they
  always belonged.
- The `ask, answered` row nets two opposing changes rather than showing one: cuts took it down,
  and the longer follow-up label described below put two words back.
- **The content-word counts are not comparable across the two runs either**, and for a
  different reason: duplicated section headings no longer render inside a quote, so a figure
  like `/search`'s 413 → 393 is words that stopped being printed twice rather than passages
  getting shorter. No passage lost a word.

The "still English" column is the one to trust throughout, because it compares two renders of
the same page to each other rather than to an earlier definition of anything.

## The five pages only the second run measured

These are states nothing had ever rendered in a measurement, which is exactly why they are
here — **a string is only guarded on a page some state actually produces.** Adding them to the
measurement is what made two of them translatable at all.

| Page | English words (worst) | Choices |
|---|---|---|
| front, in the sign-in window | 104 (142 zh) | 26 |
| ask, following an earlier answer | 111 (173 zh) | 19 |
| ask, could not be written | 32 (44 zh) | 12 |
| ask, stopped part-way | 49 (68 zh) | 12 |
| ask, nothing found and nothing to write with | 48 (71 zh) | 9 |

Two of these were carrying English in all twelve languages, and neither could have been found
by reading the source with an eye for it:

- **The sign-in window sentence** is the first thing a reader ever reads from this hub — the
  note that the window is about to close and where to type the hub's address instead. Nothing
  had ever rendered the front page in that state.
- **The refusal** — what a reader is told when the hub has neither a passage nor a model — was
  worse than untranslated: the sentence was written into the *record* by `ask.py` at the moment
  the question was asked. A record is cached per question and handed to every reader who asks
  it, in whatever language each of them picked, so a sentence stored there can never be
  translated at render time no matter how many tables it is added to. The page now writes its
  own refusal and never reads that field.

The most expensive page a reader can reach is the conversation one: an answer, the books'
answer, the passages, the turn it follows, and the note that its parent has been forgotten.

## How "still English" is decided

Not from a list somebody wrote. Each page is rendered twice, in English and in Kiswahili, and
compared run by run: Kiswahili is written in the Latin alphabet and shares no vocabulary with
English, so a sentence that comes out identical in both is one still sitting in the markup
instead of in `words.py`. A hand-written list of what to translate is how a string gets missed.

Three kinds of run are allowed to match and are not counted: the hub's own name, the
language names in the dropdown — written in their own script precisely so they do *not* change
with the interface — and citation markers like `C1`, which have to match what the model wrote
in the paragraph above.

## What was cut, and why each

- **`lines 3–7` under every citation.** A coordinate into a normalised file. It means nothing
  in any other copy of the book, the link beside it already opens at exactly those lines and
  highlights them, and it cost six English words on every answer page. **Found by the budget
  rather than by reading the page**: adding its translation pushed four pages over their
  ceilings, which forced the question of whether it deserved a row in the table at all.
- **The lede under the empty `/ask` box** — a paragraph explaining what the box is for, above
  the box that says what it is for.
- **The second clause after *Look in the books yourself*** — an explanation of the sentence
  before it.
- **A section name printed twice under every citation.** The label over a quote names the
  section it came from, and a passage starting at the top of that section starts with its
  heading — so *Clean Water* appeared, then *Clean Water* again, on every citation on every
  answer page. Only a heading on the first line saying the same words is dropped; anything the
  label does not already say is the passage telling the reader something and stays. This is
  content rather than interface, so the budget never saw it: it was found by reading a page.
- **The reading view's provenance and licence records are now closed when the page arrives.**
  Seventeen field labels were the last thing under every book on the hub, in front of a reader
  who followed a citation to read one paragraph. They are one tap away and the obligation in
  `docs/CONTENT_PACKS.md` is unchanged; whoever inherits a hub and has to check a licence is
  not the reader who tapped a citation, and only one of them was being served.

## What the budget refused, and what it let through

The `lines 3-7` cut above is the budget refusing something. It also let something through, and
that is worth recording because the point of a ceiling is that raising it is a decision:

**`ask-answered` went from 80 to 85 English words, and `ask-threaded` from 110 to 115.** The
follow-up box under the grounded answer read *Ask more about the books*, which is shorter than
what replaced it and wrong — it offers a reader something this hub does not do, since a
follow-up continues an *answer* and this hub cannot be asked about the books in general. *Ask
more about what the books say* costs two English words on two pages. The check refused it, the
ceilings were raised deliberately, and the reason sits next to the numbers in
`scripts/validate_reader_path.py` rather than in a commit message nobody will find.

## The archive says something the fixture cannot

Run again on the build machine (`Linux 6.1.0-52-cloud-arm64`, Python 3.11.2, 4 cores) against
the real 59,585-title pack and its 16 GB index, on 19 August 2026:

| Page | Choices, fixture | Choices, archive |
|---|---|---|
| library | 10 | **59,593** |
| search | 13 | 18 |

**`/library` puts every title on one page** — 59,593 links and 909,547 words of it. The
interface-word count is unchanged at 20, correctly: those are the books' names, not the hub's
words, and cutting them would not be simplification. The *choices* number is the one that
matters, and it is the number a fixture of two titles can never show. The check fails it
against a ceiling of 10, which is the check working.

That is now a row in [`TASKS.md`](../../TASKS.md). `/catalogue` already solves the same problem
for a larger set with a paginated `GET` form, so the shape exists.

Two smaller things the archive showed: `/search` runs 73 English interface words against the
fixture's 66, because ten real results carry more furniture than two, and its untranslated
count is 52 rather than 50 for the same reason. Both are over the fixture-set ceilings, and
both are `/search`, which is the page already recorded as untranslated and awaiting its turn.

**The refusal state had to be provoked differently.** `soap` finds nothing in a nine-chunk
fixture and obviously finds a great deal in 59,585 books, so the first archive run stopped
rather than quietly measuring an answered page under the refusal's name. The question is now
nonsense that no book can match at any scale.

## 23 August 2026: `/search` translated, and the three states nothing rendered

Same machine, same fixture, same command. `/search` was the one page deliberately left in
English under a translated navigation, and it is the last one.

| Page | English words (worst) | Choices | Still English |
|---|---|---|---|
| search | 69 (98 zh) | 15 | 50 → **0** |
| search, empty box | 71 (87 zh) | 11 | — → **0** |
| search, nothing found | 70 (104 zh) | 10 | — → **0** |
| search, books not indexed | 44 (57 zh) | 9 | — → **0** |

**0 of 946 interface words on the reader's path are still English after a reader picks another
language.** Every page the check knows about is in `MUST_BE_TRANSLATED` now; there is no
exception left to write down.

**Three of these four states had never been rendered by anything.** The measurement only ever
asked `/search` for a page of hits, so the empty box, the no-results advice and the
not-yet-indexed notice were English in every language the whole time, guarded by nothing —
which is the same weak point that had left the sign-in window sentence and the refusal English
in the run above. Adding a state to this measurement is what makes its words translatable in
practice rather than in principle.

**Two English sentences were rewritten rather than translated, and both for the same reason.**

- The count line was assembled from *Only 3 passages has all of* plus *the words, so this also
  shows passages with any one of them* — one sentence built out of two fragments in English
  word order, which no other language survives. It is two whole sentences now, *Passages with
  all of these words: 3.* and *So this also shows passages with any one of them.*, and the
  first is left out entirely when the hub does not have the count rather than degrading into a
  third fragment. It also takes a bare integer, so one row per language covers zero, one and
  many in languages whose plurals do not work like English's.
- The no-results advice ended *so `lockjaw` finds what `tetanus prophylaxis` may not*. That is
  a good sentence and it is two English medical words. Choosing the equivalent pair in Bengali
  is authorship rather than translation, and getting it wrong teaches a reader the wrong word
  for a disease. The advice stands without the example.

`/search` cost 66 English words in the 19 August run and 69 here. Six of that is the fourth and
fifth rungs of furniture the translated page needs; the worst-language number is what actually
moved, 75 to 98, because Chinese is counted by character and there was three times as much
Chinese on the page as there had been. **The English column did not move meaningfully, which is
the column that catches real growth.**

## What this does not show

- **Nobody has read any of these pages on a phone**, in any language. They have been rendered
  headless at 390 px, which found the Arabic layout running twenty thousand pixels wide; a
  headless browser on this Mac is not a device somebody is holding, and it has this Mac's fonts
  rather than an old Android's. A script the device lacks still shows as boxes, and that is
  still the largest untested thing about this interface.
- **No translation has been read by anyone who speaks the language.** They are written to be
  plain rather than clever, which is not the same as being right.
- **These are fixture counts.** A `/library` listing 59,585 works has more words on it than one
  listing two — but they are the books' words, not the interface's, and the interface's
  furniture is what is budgeted here.
- `/catalogue` is not in either table. The fixture carries no catalogue, so the hub answers 404
  there; the measurement says so on stderr rather than reporting the not-found page twice under
  two names.

## The four pages the shelves added, 24 August 2026

Same machine, same fixture library, one pack heavier: `examples/content-packs` now carries
`demo-media` beside `demo-public-domain`, so the shelves have something on them and can be
counted full as well as empty. Raw numbers in [`shelves.json`](shelves.json). The path is
**24 pages** rather than 18, and `make reader-path-check` holds all of them.

| Page | English words | Worst language | Choices |
|---|---|---|---|
| music | 14 | 21 (zh) | 9 |
| music-empty | 22 | 31 (zh) | 8 |
| film | 14 | 21 (zh) | 9 |
| film-empty | 22 | 31 (zh) | 8 |
| listening | 43 | 74 (zh) | 10 |
| watching | 43 | 74 (zh) | 10 |
| reading | 41 | 66 (zh) | 11 |

**Both shelves are the cheapest pages on the hub**, and that is the point of them rather than an
accident: a shelf is a heading, a list of things, and the navigation. A page that explains a list
of songs to somebody who came looking for songs is charging them for the privilege.

**The empty shelf costs more than the full one** -- 22 English words against 14 -- because saying
*there is no music on this hub yet* takes a sentence and listing what is there takes none. That
is the right way round: the hub with nothing owes the reader an explanation, and the hub with
something owes them the things.

`listening` and `watching` come in under `reading` because a media title has no back link; its
shelf is one tap away in the navigation on every page, and a second route to the same place is a
choice the budget charges for and the reader gains nothing from.

**What this run found, which is the reason to keep taking it.** The empty shelf was hard-coded
English in the markup -- the last untranslated page on a hub that had counted its untranslated
words to zero the day before. It survived because this check only guards a page some state
renders, and until this run nothing had ever rendered a shelf. That is the same weak point that
kept the phone's sign-in sentence and three of `/search`'s four states English, named twice in
this file already, and it had one more page in it than anybody had found.

It also caught a defect nobody was looking for. A pack with no text in it gets an empty index,
and an empty index is not harmless: it made `/search` print *what the hub searched for* twice,
the second time under the name of a pack that could never have answered, because two indexes
with different term statistics are two plans.

And the run had to be told which pack to read from. It took `packs[0]` for the reading view,
`demo-media` sorts ahead of `demo-public-domain`, and it quietly measured a page with a player
on it and called it `reading` -- with a ceiling moving as the only symptom. Each page asks for
the kind of title it is a page for now.
