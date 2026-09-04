# WP3 The World Shelf, downloaded whole

Fetched 4 September 2026 on the build machine in
[`docs/BUILD_MACHINE.md`](../../docs/BUILD_MACHINE.md) -- `m7g.xlarge`, 4 vCPU aarch64
(Graviton3), Debian 12, Python 3.11.2 -- onto `vol-0e6ef9e4df05d279e` at `/library`. Nothing
ran on the development Mac. The instance was terminated when the fetch finished.

**565 tracks, 71 countries and traditions, 1.37 GB, nothing refused.** The manifest is
committed beside this file; the audio is not, for the same reason an index is not -- it is
derived, and [`content-packs/music-world.json`](../../content-packs/music-world.json) rebuilds
it.

## Why this exists and what it rests on

The date guard had refused all of this. `InternationalFolkDances` carries an upstream
public-domain mark and its item date is a **2009 upload**, so no per-track recording date is
checkable; the description calls the contents out-of-print 78rpm transcriptions and the
filenames name Columbia, Decca, Jugoton and Kismet. On 4 September 2026 the project owner
decided to carry it anyway, and that is their call to make: they own the hub and they carry
the risk, and a builder that overrules the owner is a builder deciding what a library may hold.

**The check was overridden, not removed, and every track says so.** All 565 carry
`owner_accepted: true`, the reason is in `licence.notes` after `PROVENANCE:`, and
`default_image_allowed` is **false on all 565** -- so a partner reading this pack can see
exactly which records rest on judgement rather than on a verified date, and can drop those and
keep everything else. What the override does not reach is a licence that forbids the use: an
unverifiable date is missing evidence, while `NC` and `ND` are restrictions somebody wrote down
on purpose, and no flag turns those off.

MP3 rather than the smaller Ogg Vorbis -- 1.37 GB against 843 MB -- because **Ogg Vorbis does
not play on iOS at all** and this is a shelf for phones.

## What came down, to cut from

| Country / tradition | Tracks | Size |
|---|---|---|
| America | 58 | 138 MB |
| Serbia | 38 | 83 MB |
| Sweden | 38 | 89 MB |
| Germany | 31 | 69 MB |
| Russia | 30 | 70 MB |
| Scotland | 28 | 67 MB |
| Austria | 25 | 63 MB |
| Croatia | 25 | 48 MB |
| Mexico | 21 | 48 MB |
| Israel | 19 | 41 MB |
| Poland | 18 | 41 MB |
| Hungary | 16 | 35 MB |
| Switzerland | 15 | 42 MB |
| Italy | 14 | 31 MB |
| Greece | 11 | 24 MB |
| Denmark | 11 | 24 MB |
| Sunda (West Java, Indonesia) | 10 | 101 MB |
| Spain | 9 | 21 MB |
| CzechRep | 9 | 19 MB |
| Macedonia | 9 | 22 MB |
| Romania | 8 | 13 MB |
| England | 8 | 16 MB |
| SAfrica | 8 | 15 MB |
| Ukraine | 6 | 12 MB |
| Scandinavia | 6 | 12 MB |
| Phillipines | 5 | 11 MB |
| Armenia | 5 | 10 MB |
| Estonia | 5 | 10 MB |
| France | 4 | 8 MB |
| Gypsy | 4 | 9 MB |
| AmericanSquareDance | 4 | 9 MB |
| Latin | 4 | 9 MB |
| Portugal | 3 | 6 MB |
| Ireland | 3 | 6 MB |
| Lebanon | 3 | 7 MB |
| Argentina | 3 | 7 MB |
| Slovakia | 2 | 5 MB |
| FrenchCanada | 2 | 8 MB |
| Bosnia | 2 | 3 MB |
| Slovenia | 2 | 4 MB |
| Contra | 2 | 9 MB |
| Netherlands | 2 | 6 MB |
| Vintage | 2 | 5 MB |
| Scandanavia | 2 | 5 MB |
| Swing | 2 | 4 MB |
| Amerida | 2 | 7 MB |
| Japan | 2 | 4 MB |
| Lithuania | 2 | 5 MB |
| PlayParty | 2 | 9 MB |
| Bulgaria | 2 | 5 MB |
| Scandi | 2 | 5 MB |
| tur | 2 | 4 MB |
| Arab | 1 | 3 MB |
| SerbiaCroatia | 1 | 2 MB |
| GreeceChios | 1 | 3 MB |
| step | 1 | 2 MB |
| tam | 1 | 4 MB |
| BrazilPortugal | 1 | 3 MB |
| Hawaii | 1 | 3 MB |
| pokeyTraditional | 1 | 2 MB |
| de | 1 | 2 MB |
| Yugoslavia | 1 | 2 MB |
| Jamaica | 1 | 2 MB |
| Finland | 1 | 2 MB |
| Malay | 1 | 3 MB |
| Latvia | 1 | 2 MB |
| stepMoonWinks | 1 | 2 MB |
| stepLittleSpanish | 1 | 2 MB |
| Hjartero | 1 | 2 MB |
| Norway | 1 | 3 MB |
| Slovernia | 1 | 3 MB |

## Two things the run found

**A 565-track fetch died at track 83 on one `HTTP 500`.** The metadata path had retries and the
download path did not, so a single transient server error threw away twenty minutes and the
183 MB already on disk. The download is retried now, and a file already on disk at the right
size is not fetched again -- which makes the whole build resumable. The restarted run picked up
all 83 instantly and the log distinguishes `resumed` from `ok`.

**The music shelf is now a 130 KB page.** `/music` renders all 583 titles at once, which is the
same defect found on 19 August when `/library` put 59,585 books on one page, and it will be
worse on the phone this has never been read on. The shelf needs paging or grouping by country
before anybody holds it. That is a row in [`TASKS.md`](../../TASKS.md) and not a thing this
measurement fixes.

## What this does not show

The pack has been served through `HubInterface` on the build machine: `/music` answers 200 with
Serbia and Lebanon on the page, and a range probe on the first track returns
`206 bytes 0-1/2642383` as `audio/mpeg`. **Nothing has been played.** No sound has come out of a
speaker, here or anywhere, and not on a phone.
