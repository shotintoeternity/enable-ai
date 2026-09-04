# WP3 The music and film shelves, actually filled

Fetched and built on 4 September 2026 on the build machine described in
[`docs/BUILD_MACHINE.md`](../../docs/BUILD_MACHINE.md): `m7g.xlarge`, 4 vCPU aarch64
(Graviton3), Linux 6.1.0 arm64, Python 3.11.2, with the packs written to the 200 GB gp3 volume
`vol-0e6ef9e4df05d279e` at `/library`. Nothing here ran on the development Mac, and the
instance was terminated when the fetch finished -- about thirteen minutes, roughly USD 0.04.

The two manifests are committed beside this file. **The media itself is not**, for the same
reason an index is not: it is 506 MB of derived artifact that anybody can rebuild from the
definitions in [`content-packs/`](../../content-packs/) with

```sh
python3 scripts/build_media_content_pack.py content-packs/music-starter.json --output /library/packs/music-starter
python3 scripts/build_media_content_pack.py content-packs/film-starter.json  --output /library/packs/film-starter
```

| | Music | Film |
|---|---|---|
| Titles kept | **18** | **5** |
| Titles refused | 0 | 0 |
| Size on disk | **45 MB** | **461 MB** |
| Fetch time | 58 s | 30 s |

## The Watching Shelf

| Film | Credited | Licence | Seconds | Size |
|---|---|---|---|---|
| Big Buck Bunny | Unknown | CC-BY-4.0 | 596 | 61.9 MB |
| Elephants Dream | Orange Open Movie Project Studio | CC-BY-4.0 | 654 | 47.1 MB |
| Sintel | Blender Foundation | CC-BY-4.0 | 888 | 77.4 MB |
| Tears of Steel | Ton Roosendaal | CC-BY-4.0 | 734 | 76.1 MB |
| Cosmos Laundromat: First Cycle | Blender Foundation | CC-BY-4.0 | 731 | 220.1 MB |

All five are Blender open movies, all CC BY, all verified against their upstream licence field
at build time. **Big Buck Bunny is first on the shelf because not one word is spoken in it.** On
a hub offering fifty-eight interface languages to readers who may not read well in any of them,
a film that needs no language at all is the rarest thing on the shelf, and it is ten minutes
long.

`Night of the Living Dead` is public domain, famous, important, and graphic horror.
[`PARTNER_BRIEF.md`](../../PARTNER_BRIEF.md) says outright that this project ships no content
filter and that an organisation working with children should know that before deploying. Putting
that film on a default shelf is a choice a partner makes; it is left out and the definition says
so.

## The Listening Shelf

| Recording | Credited | Licence | Seconds | Size |
|---|---|---|---|---|
| Africa - Congo - Traditional | Traditional, Democratic Republic o | CC-BY-SA-3.0 | 63 | 1.4 MB |
| old arabic songs..part no 1 | fatmashatou | CC-BY-4.0 | 337 | 2.7 MB |
| Gabriel Rud | Gabriel Rud | CC-BY-4.0 | 194 | 2.0 MB |
| itation  | itaiton records | CC-BY-4.0 | 342 | 5.5 MB |
| Zezinho Fernandes Samba Brazil | Zezinho Fernandes | CC-BY-4.0 | 279 | 11.2 MB |
| Cherokee Morning Song | Michael Drake | CC-BY-SA-3.0 | 321 | 7.7 MB |
| Mattinata | Enrico Caruso and Ruggiero Leoncav | Public-Domain | 129 | 0.6 MB |
| The Last Rose Of Summer | Adelina Patti | Public-Domain | 173 | 0.8 MB |
| La Paloma | Zelie DeLussen | Public-Domain | 157 | 0.8 MB |
| Southern Blues (Guitar Duet) | Ferera and Paalihu | Public-Domain | 200 | 2.2 MB |
| Dreamy Hawaiian Shore (With Vocal Steel  | Virginia Burt | Public-Domain | 234 | 1.2 MB |
| That Funny Jas Band from Dixieland | Collins and Harlan | Public-Domain | 218 | 1.2 MB |
| Charleston (Fox Trot) | Golden Gate Orchestra | Public-Domain | 242 | 1.2 MB |
| Ball In' The Jack | The National Promenade Band | Public-Domain | 239 | 1.3 MB |
| The Stars and Stripes Forever | John Philip Sousa's Band | Public-Domain | 160 | 0.8 MB |
| Hearts and Flowers | Gilmore's Band | Public-Domain | 162 | 1.4 MB |
| Silent Night | Elizabeth Spencer and Harry Anthon | Public-Domain | 256 | 1.0 MB |
| Pop Goes the Weasel Medley | Dalmaine | Public-Domain | 234 | 3.7 MB |

**Two kinds of free, kept apart on purpose.** Six tracks are CC BY or CC BY-SA: a living rights
holder made a grant, so no date matters and the obligation is attribution, which the manifest
carries and the reading view prints. Twelve are public domain because a US sound recording
published in 1925 or earlier is -- and for each of those, the date on the item **is** the
recording date.

## What was refused, and why it matters more than what was kept

The licence work here is not the job Project Gutenberg was. Gutenberg publishes one licence for
everything it holds. The Internet Archive is a *host*, and the licence on an item is whatever
the uploader typed. Three things followed from that, all found by pointing the builder at real
items.

**Public-domain marks alone produce a museum.** The first pass restricted the shelves to items
carrying an explicit public-domain mark. That yields 51,606 music items, and searching them by
tradition returns opera (2,673) and piano (1,825) and essentially nothing else -- the gamelan
query returned one hit and it was a mislabelled 2025 observation file. It produced no film at
all worth having. CC BY answers all four questions in [`LICENSING.md`](../../docs/LICENSING.md)
and is where the good material actually is, so it is in, and that single change is what turned
an Edwardian museum into a shelf with the Congo, Argentina, Brazil and the Caribbean on it.

**The Internet Archive carries 1927 recordings marked public domain, and they are not.** Under
the Music Modernization Act, US recordings published through 1925 entered the public domain on
1 January 2026; 1926 arrives in 2027 and 1927 in 2028. Two items in an earlier draft of this
pack -- a Blind Lemon Jefferson side and a Carter Family side, both marked
`creativecommons.org/licenses/publicdomain/` -- are in copyright for another sixteen months.
The upstream mark is necessary and never sufficient. Only the date check caught them.

**The best world music on the Archive cannot be verified, and it was refused.**
`InternationalFolkDances` is 555 tracks from about forty countries -- Serbia, Mexico, Israel,
Macedonia, South Africa, the Philippines, Armenia, Lebanon, Argentina -- marked public domain,
and it would have made this shelf a genuine map of the world. Its item date is **2009**, which
is when somebody uploaded it. The description says the contents are 78rpm transcriptions; the
filenames name Columbia, Decca, Jugoton and Kismet, which are mid-century labels. Some of it is
certainly still in copyright and nothing in the item says which.

Refusing it cost this pack its best material. Shipping it would have made every licence record
in the manifest a guess, and a licence record that is a guess is worse than no shelf: it is the
one claim a partner organisation cannot check for themselves and would be relying on.

## What this does not show

The packs have been served through `HubInterface` on the build machine -- both shelves render,
a range probe on `Big Buck Bunny` returns `206 bytes 0-1/61878609` as `video/mp4`, the Congo
track's page carries an audio element and prints its attribution, and no media title leaks onto
the books page. **Nothing has been played.** No sound has come out of a speaker and no film has
been watched, here or anywhere, and neither has happened on a phone.
