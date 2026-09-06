# WP3 The Watching Shelf, from five films to thirty-six

Fetched 6 September 2026 on the build machine in
[`docs/BUILD_MACHINE.md`](../../docs/BUILD_MACHINE.md) -- `m7g.xlarge`, 4 vCPU aarch64
(Graviton3), Debian 12 -- onto `vol-0e6ef9e4df05d279e` at `/library`. Nothing ran on the
development Mac, and the instance was terminated when the fetch finished.

**36 films, 6.96 GB, nothing refused.** The manifest is committed beside this file; the video
is not, because it is derived and
[`content-packs/film-starter.json`](../../content-packs/film-starter.json) rebuilds it.

## Why the first version had five films

Not because the Internet Archive is short of them. **The first build required an explicit free
`licenseurl` on every item**, and that is the wrong test for film: a Creative Commons URL is
something an uploader types, and a film whose copyright expired has nobody to type one. The
Archive holds **5,093 pre-1931 features and 3,489 silent films**, and that requirement excluded
almost all of them.

The search was wrong too, and independently. The first pass went to the Prelinger collection and
to keyword queries like *how to* and *first aid*, and came back with 1950s American industrial
films -- *Protecting Poultry Profits*, *Practicing Democracy in the Classroom* -- from which the
honest conclusion was drawn that there was nothing worth having. `collection:feature_films` was
never queried at all. Eight of the thirty-six titles here carry **no licence field whatsoever**
and are on the shelf because a US work published in 1930 or earlier is public domain in 2026,
which is the same evidence a court would use.

**There are two cutoffs and confusing them is expensive in both directions.** A published work
gets 95 years, so 1930 and earlier is free. A *sound recording* was carved out of ordinary
copyright until the Music Modernization Act and runs on its own schedule, where the line is
1925. A 1928 film is free and a 1928 recording is not. A pack now declares which it is in
`public_domain_year`, and the two music packs say 1925 while this one says 1930.

## Silent film is the answer to the language problem, at scale

Big Buck Bunny was on this shelf alone because not one word is spoken in it, and that was the
right instinct with a catalogue of one. Thirty-one silent films have the same property.
`Man With A Movie Camera` (1929) has no intertitles at all -- a day in a Soviet city, no story,
no actors, nothing to read. The rest need only the reading a seven-year-old manages, and the
Chaplin and Keaton shorts do not need even that.

For a hub offering fifty-eight interface languages to readers who may not read well in any of
them, that is worth more than resolution.

## What is on it

| Film | Licence | Length | Size |
|---|---|---|---|
| Fantasmagorie | Public-Domain | 1:17 | 5 MB |
| Collectie Filmcollectief - Felix the Cat - All | Public-Domain | 3:46 | 15 MB |
| Namakura Gatana 1917 | Public-Domain | 4:19 | 94 MB |
| Charlie Chaplin's "Kids Auto Race At Venice" | Public-Domain | 5:59 | 26 MB |
| Winsor McCay - How A Mosquito Operates | Public-Domain | 6:14 | 33 MB |
| Mutt and Jeff: On Strike | Public-Domain | 7:19 | 370 MB |
| The Karnival Kid (1929) | Public-Domain | 7:41 | 45 MB |
| Felix the Cat in April Maze | Public-Domain | 9:38 | 37 MB |
| Big Buck Bunny | CC-BY-4.0 | 9:56 | 62 MB |
| Elephants Dream | CC-BY-4.0 | 10:54 | 47 MB |
| Felix in Hollywood | Public-Domain | 11:29 | 44 MB |
| Cosmos Laundromat: First Cycle | CC-BY-4.0 | 12:11 | 220 MB |
| Tears of Steel | CC-BY-4.0 | 12:14 | 76 MB |
| Frankenstein | Public-Domain | 12:41 | 41 MB |
| Sintel | CC-BY-4.0 | 14:48 | 77 MB |
| Charlie Chaplin's "One A.M." | Public-Domain | 16:49 | 73 MB |
| Charlie Chaplin's "The Floorwalker" | Public-Domain | 19:30 | 85 MB |
| Charlie Chaplin's "The Rink" | Public-Domain | 19:30 | 85 MB |
| Charlie Chaplin's "The Immigrant" | Public-Domain | 20:00 | 87 MB |
| Charlie Chaplin's "The Count" | Public-Domain | 20:11 | 88 MB |
| Charlie Chaplin's " The Pawnshop" | Public-Domain | 20:22 | 89 MB |
| West of Hot Dog | Public-Domain | 30:35 | 133 MB |
| Sherlock Jr. | Public-Domain | 45:37 | 232 MB |
| Chelovek s kinoapparatom (Man With A Movie Cam | Public-Domain | 66:49 | 258 MB |
| The Lost World | Public-Domain | 68:05 | 297 MB |
| Charlie Chaplin's "Tillies Punctured Romance" | Public-Domain | 71:32 | 312 MB |
| The Iron Mask | Public-Domain | 72:17 | 315 MB |
| Bronenosets Potyomkin (Battleship Potemkin) | Public-Domain | 73:01 | 317 MB |
| Mark of Zorro | Public-Domain | 74:18 | 324 MB |
| The Cabinet Of Dr. Caligari (1920) 1994 Restor | Public-Domain | 74:23 | 339 MB |
| The General (complete & clearer) (1926) | Public-Domain | 78:44 | 303 MB |
| Nosferatu, eine Symphonie des Grauens (A Symph | Public-Domain | 93:22 | 395 MB |
| 20,000 Leagues Under the Sea | Public-Domain | 98:42 | 430 MB |
| Haxan | Public-Domain | 104:53 | 457 MB |
| The Phantom of the Opera | Public-Domain | 106:29 | 464 MB |
| Intolerance | Public-Domain | 176:27 | 680 MB |

## What is deliberately not on it

**`The Birth of a Nation`** is public domain, is among the most-downloaded films on the Archive,
and is a recruiting film for the Ku Klux Klan. No shelf assembled for schools and clinics
carries it by default. `Intolerance` is here instead, which Griffith made in answer to the
outrage at it.

**`Night of the Living Dead`** is public domain, famous and important, and is graphic horror.
[`PARTNER_BRIEF.md`](../../PARTNER_BRIEF.md) says outright that this project ships no content
filter and that an organisation working with children should know that before deploying. Putting
that on a default shelf is a partner's choice, not ours.

Both are one line in the definition for a site that wants them.

## What this does not show

**Nothing has been watched.** No film has been played, here or anywhere, and not on a phone. The
pack has been served through `HubInterface` on the build machine and the range route answers
correctly, which is the machinery working and not the film playing.

**The shelf will be a long page.** `/music` already renders 583 titles in 130 kB; thirty-six
films is smaller but the same defect, and it is the one found on 19 August when `/library` put
59,585 books on one page. Paging comes before anybody holds a phone with this.
