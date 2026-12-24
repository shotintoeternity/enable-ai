# Web Interface

Status as of 11 August 2026: decided, and built as far as the pages listed below. It has been
served from this development machine and read in a desktop browser. **It has not been opened
on a phone, and the access point it is meant to be reached through does not exist yet**; see
[What has not been proved](#what-has-not-been-proved).

This is the reader-facing half of WP5. [`CLIENT.md`](CLIENT.md) covers the other half, the
offline-first spool that device clients wrap; the two share the hub's API and nothing else.

## What the interface is made of

**Decision, 13 August 2026 (reverses the rule below): script and images are allowed. Whole
pages, rendered on the hub and sent complete, stay the base; script improves them rather than
being what makes them work.**

Until today this document ruled out both — no JavaScript required for anything a reader could
do, and no images in the interface at all. That is lifted at the owner's direction, and the
front page is the first thing built under the new rule.

**What did not move is the constraint the old rule was often mistaken for: every byte is still
served by this hub.** At read time there is no CDN, no font host and no package registry, and
frequently no internet within a day's travel. A script is a file in `assets/`, and an image
would be one. [Nothing here reaches for the internet](#nothing-here-reaches-for-the-internet)
is the rule that carries that, and it is enforced by a check rather than by a paragraph.

**Whole pages rendered on the hub also stay**, because that half of the old decision was
reasoned about where a page is built rather than about what a reader may depend on. The
audience includes a phone several Android versions behind and an e-ink reader that redraws in
seconds, and under those conditions a server-rendered page and a JavaScript application are
still different products, not two ways of building one:

- **A JavaScript application** ships its runtime before it shows anything. On a hub that
  means shipping and updating that runtime through the signed image, and it means the first
  screen a reader sees is blank until it parses. When it fails — an old browser, a broken
  build, a reader who has scripting off — it fails to nothing at all. There is no support
  desk to call, and the failure looks identical to the hub being broken.
- **A server-rendered page** costs a request per navigation. On this network that request
  travels a few metres to a machine in the same room, which is the one kind of latency this
  project can be confident about. The failure mode is a page that loads slowly, not a page
  that does not exist.

The second is the right product here. The first would be the right product if the hub were
far away and the network expensive, which is the opposite of this deployment.

This also settles the smaller questions that usually get argued separately. There is no
bundler, because there is nothing to bundle. There is no dependency on a package registry,
which the rest of this repository already refuses. And the interface can be read, in full, as
HTML and CSS by whoever inherits a hub — which matters more than it sounds, because the
people maintaining a deployment in five years are not the people who wrote this.

### What a reader gets when JavaScript is unavailable or broken

As much as the hub can give them without it, which today is still everything: every page is
complete when it arrives, every navigation is a link, and every input is a form — the
catalogue search over 79,134 works is a `GET` form with server-rendered, paginated results,
and it works with scripting off.

That is no longer a rule. It is where the interface stands, and it is worth holding while
holding it stays cheap, because there is no support desk to call and a reader whose browser
cannot run our script has no way to tell that apart from a hub that has broken. A page that
needs script should need it for something a reader gains, not for something that already
worked without it.

The hub serves two scripts, `/ask.js` and `/lang.js`, and both were built under the old rule —
script may improve a page that already works, and may never be what makes it work. Both still
hold to it, because the fallback is worth keeping on its own merits:

- The answer page is rendered whole on the hub, exactly as it was before. With scripting off it
  carries a `meta refresh` and the entire answer arrives a reload at a time, which is what it
  did before this existed.
- The script asks for `/ask.json` once a second and swaps one element. That fragment is
  rendered by `pages.answer_region`, **the same function that renders it into the page**, so the
  scripted reader and the unscripted reader cannot be served different HTML.
- The first thing it checks is that `fetch` exists. A browser too old for the enhancement never
  loses the fallback.
- After five consecutive failed polls it reloads the page, which puts the reader back on the
  unscripted path rather than in front of a frozen answer.
- `/lang.js` submits the language picker when a reader changes it and **removes** the button
  that would otherwise have to be pressed. Removed rather than hidden: a hidden button is still
  in the accessibility tree, so a screen reader would announce a control that does nothing.
  With scripting off the button is there and works.

### The fallback ran for everybody, invisibly, for two days

`ask.js` used to remove the `<meta refresh>` tag and a comment in it claimed that cancelled the
pending reload. **It does not.** A meta refresh is acted on when it is parsed; removing the
element afterwards changes nothing. So every answer page hard-reloaded on the timer whether or
not the script was running, for as long as the grounded pass took — which over the whole archive
is minutes. Each reload threw away whatever the reader had typed into the follow-up box and
wherever they had scrolled, and the tag was gone from the DOM every time anybody looked for it.

The fix belongs in the markup rather than in the script: the hub emits the tag inside
`<noscript>`, which browsers honour at parse time. With script it is never parsed at all.

**And the fallback backs off, because one interval is wrong.** Four seconds while the answer
itself is still being written costs a reader nothing — there are no words on the page yet. Once
the answer is there and only the books' pass is outstanding, a reload interrupts somebody who is
reading, so it goes to twenty and stops when the record is done.

`Content-Security-Policy` moves from `script-src 'none'` to `script-src 'self'`. That still
refuses every inline script and every other origin, so a reflected `<script>` is as dead as it
was. The origin check grew a matching tooth: `validate_no_external_origins.py` now reads served
JavaScript for absolute and protocol-relative addresses, because a script is the one thing the
hub serves that can fetch without a tag in the markup to find. A planted
`fetch("https://…")` fails the build.

Asking, reading, browsing, searching the catalogue and following a citation are all forms and
links, and nothing has been given a scripted-only path since. The first thing that takes one
should be named here rather than discovered by a reader who cannot use it.

### How it is set

Chrome is set in the device's own sans face, and anything out of the library is set in its
serif. Nothing is downloaded, and a reader can tell what the hub said from what a book said
without being told which is which. Line spans and upstream addresses are set in the device's
monospace face, because they are strings to be compared and typed rather than read.

**Colour means exactly one thing: a book on this hub backs this.** That is the only fact a
reader has to understand here and the only one they cannot check for themselves, so it takes
the whole colour budget and nothing else gets any. The hub's answer and the books' answer are
the same shape — a rule down the inside edge, same width, same indent — differing only in
whether that rule is lit. One lit and one not, side by side, is a comparison the eye makes
before it reads a word, and the citations carry the lit rule too because they are the same
claim. Links are underlined rather than coloured: a coloured link would spend the signal on
navigation.

The accent is lamplight (`#e8b063`) rather than a signal colour, which is what the room this is
read in actually looks like. Contrast survives being rendered in grey, because some of these
screens have no colour at all — see [both palettes](#dark-by-default-light-when-the-device-asks)
for what carries the same distinctions without hue.

**The question is the hero.** The page's head used to be a name, four shelves and a dropdown
stacked above the box — three decisions in front of somebody who came to ask something — and is
now one line of small type. The question is set in the reading face as large as the screen
allows, over a field with a heavy underline: a line to write on is a thing a reader recognises
without ever having used a search engine. The four tappable questions are full-width rows whose
rule lights on hover, which teaches the page's one idea before a reader has asked anything. Only
the hero button is full width; the follow-up is a field and a button on one line, at the size of
a control rather than a call to action.

There are no animations beyond a focus ring, no gradient, no shadow, and no large flooded dark
areas. That is for the e-ink readers: an animation on a display that redraws in seconds is a
page that flickers for a minute, and a full-bleed dark band is a slow, ugly refresh. Neither is
a sacrifice on a phone. Every target is at least 48 px, and there is a print stylesheet, because
somebody will carry an answer to someone who cannot come to the hub.

The only graphic is the icon, a few hundred bytes of SVG served by the hub. Images are allowed
now and would be served the same way, out of `assets/`, but none has been added: a decorative
image is disk on a hub, bytes over the radio, and a slow redraw on a reflective screen, so one
should arrive because a reader needs it rather than because the rule no longer forbids it.

## Joining the hub, and finding the page

**Decision: the hub answers the captive-portal probes, so the interface opens by itself when
a reader joins the network. Once a reader has seen the front page, that device's probes are
answered as success, so the phone stops asking and stays on the network.**

A phone that joins a Wi-Fi network immediately asks a fixed address on the internet whether
it can reach the world. On this network every name resolves to the hub, so those requests
arrive here. What the hub answers decides whether joining the network produces a sign-in
prompt that opens the library, or a "no internet" warning and nothing else.

Leaving them unanswered was the alternative, and it is worse. A reader who has been told
nothing has to know to type a name into a browser, on a phone that has just displayed a
warning suggesting the network is broken. The prompt is the only moment when the device
itself will hand a reader the page.

### What each platform asks, and what it is told

| Platform | Probe | Before the reader has seen the page | After |
|---|---|---|---|
| Android 11+, iOS 14+ | `/captive-portal`, advertised by DHCP option 114 ([RFC 8908](https://www.rfc-editor.org/rfc/rfc8908), [RFC 8910](https://www.rfc-editor.org/rfc/rfc8910)) | `{"captive": true, "user-portal-url": ...}` | `{"captive": false, ...}` |
| Android | `/generate_204`, `/gen_204` | `302` to the portal | `204` |
| iOS, macOS | `/hotspot-detect.html` | `302` to the portal | `200` with the `Success` body it looks for |
| Windows | `/connecttest.txt`, `/ncsi.txt` | `302` to the portal | the body each expects |
| Firefox | `/success.txt` | `302` to the portal | `success` |

Anything else — another platform, another probe path, a browser asking for a site by name —
is covered by the general rule rather than by a list: a request whose `Host` is not this
hub's own name is answered with a redirect to the front page. A request to the hub's own name
for a page it does not have gets an ordinary 404, because that is a reader who mistyped
something and telling them "not found" is more honest than moving them.

### The redirect points at the numeric address

The portal redirect sends readers to `http://192.168.4.1/?from=portal` and not to
`http://enable-ai-hub.local/`. A captive sign-in window is not a full browser and is not
guaranteed to resolve an mDNS name; a numeric address always resolves. The page then tells
the reader the name to type from a real browser, which is the form worth remembering.

### Why the probes stop being answered as captive

A network that reports itself captive forever is one the phone keeps arguing with. Android
re-prompts, warns, and will prefer mobile data over a Wi-Fi network it believes is unusable —
which on a hub deployment means the reader's phone quietly leaves the only network that has
anything on it.

So the hub treats seeing the front page as the end of the sign-in: from then on, that
device's probes are answered the way an ordinary connected network answers them. The prompt
has done its work, and the phone settles.

**The cost, stated plainly: the phone then believes it has internet, and other apps will try
to use it and fail.** That is accepted here, because on a hub deployment there usually is no
internet on any interface, and a phone that has quietly dropped the hub's network is a worse
outcome than a mail app that cannot sync. It is not accepted quietly — it is the reason this
paragraph exists, and the reason the state is per device and not global: a device that never
loaded the page is still offered the portal.

If a reader dismisses the prompt without opening the page, nothing is marked, and the next
probe offers the portal again. An e-ink reader that never probes at all is unaffected either
way; it reaches the interface by name, like any other browser.

### The sign-in window closes

Both Android and iOS open the portal in a cut-down window that is destroyed when it is
dismissed. A reader who starts reading in it loses the page and, on iOS, cannot easily do
much else in it. So a page reached through the portal — the `?from=portal` marker — carries
one extra line telling the reader to type the hub's name into their usual browser to keep it.
The page reached directly does not carry that line, because it would be false.

### The interface owns port 80 on a hub

Every probe in the table above is an ordinary HTTP request to port 80, and wildcard DNS
redirects a name rather than a port. The front page also tells a reader to type
`enable-ai-hub.local` into a browser, which is port 80 as well. So on a hub the interface
listens on 80, and that is a condition of the captive-portal design rather than a preference:
a service wired to any other port answers no probes and is not at the address the page tells
readers to type.

`:8080` stays the OpenAI-compatible API's, which is what [`CLIENT.md`](CLIENT.md) already
tells device clients to sync against. The two are different services and must not be given
the same port when the row below installs them. `villagewell-web` defaults to 8080 because on a
workstation binding 80 needs root and the default is for development; the unit in the image
is what has to say 80.

### What still has to exist for any of this to happen

The access point, the DHCP server that advertises option 114, and the wildcard DNS that makes
every name resolve to the hub. None of them is in the image yet. This document decides what
the hub answers; the row in [`TASKS.md`](../TASKS.md) that puts a radio and a name service
into the build is what makes anything ask.

## The front page asks a question

**Decision, 17 August 2026 (sharpens the decision of 13 August; the language dropdown was added
on 19 August): the front page is the question, the box, and four questions a reader can tap.
Everything else on it is one line long.**

The 13 August page had already put the box first. What it kept was furniture: a tinted band, the
hub's name at 28 px, the nav, the box, four questions, a heading and two panels for the library
and the catalogue, and a heading and a paragraph about coming back — **seven headings before the
reader had done anything**. Each was defensible on its own and together they made a page to be
understood rather than used.

What is on it now, in order: the hub's name and the shelves, the language dropdown, the
question, the box, four questions to tap, and one link that says *Read books*. On a 390 px
screen that is one screen, and there is no second one.

The dropdown was added on **19 August 2026**, at the owner's direction, and it is the only
thing that has gone back onto this page. It earns the space the removed furniture did not: a
reader who cannot read the page cannot use anything else on it.
[The reader picks the language](#the-reader-picks-the-language-and-the-interface-changes-words)
records what it changes and what it deliberately does not.

**The question is the page's `<h1>` and the box's `<label>`, and it is one element doing one
job.** *What do you want to know?* replaces *Ask anything!*: it asks the reader something rather
than telling them what the product allows, and it puts them in the position of answering. The
label being the heading is what keeps the sentence a screen reader announces the same as the one
on the screen.

**It is set in the reading face.** Everywhere else on this interface, sans is the hub talking and
serif is what people and books say. A question in serif therefore reads as somebody asking the
reader something rather than as a feature label, and this is the only place the largest size is
used. There are no new typefaces to reach for — the hub ships none and fetches none — so scale
and face-as-voice are the whole of the typographic vocabulary here.

**Four questions are offered as links that fill the box in.** A blank box with a placeholder
tells a reader who has used a search engine what to do, and tells one who has not nothing at
all. `/ask?q=How%20is%20soap%20made%20from%20ash%20and%20fat%3F` is an ordinary link, so tapping
it runs the whole loop — the question, an answer, and the passages underneath it — with no
keyboard opened and nothing spelled. They are practical questions rather than literary ones on
purpose: the first thing a reader learns about this box should be that a real question is worth
putting in it. The placeholder is a fifth one rather than a repeat of a tappable one.

**The box is not focused.** Autofocus would raise the phone's keyboard across the bottom of the
screen, which is exactly where those four questions are, and the reader who most needs them is
the one who would lose them. `/ask` still focuses its box, because a reader who has got there
has already asked once and knows what it is for.

**One link, and it is deliberately not shaped like the four questions above it.** *Read books*
is a bordered button set apart from them: those are things to ask, this is somewhere else to go,
and a reader should see that difference without reading either. It carries no count, because a
reader deciding whether to open the library is not deciding on a number.

**Everything else was removed at the owner's direction on 17 August 2026**, and each is
recorded here with what it was for, so that putting one back is a decision rather than a
rediscovery:

| Removed | What it was for |
| --- | --- |
| *No internet on this network, and none needed* | Answering the warning the phone has just shown. See below. |
| The Wi-Fi name | Telling a reader which network they had joined. `--network-name` is still taken and is what the access-point work will advertise; no page prints it. |
| *Catalogue*, in the shelves and as a panel | Searching the 79,134-work directory. **The page is still served at `/catalogue` and still works — nothing links to it.** |
| Title and work counts | Saying how much was on the hub before a reader tapped through. |
| *While you are on this network, type…* | The name to type to come back, for a reader who closed the tab. |
| The footer, on every page | The hub's name, the interface version, and *served entirely by this hub*. |

Two of those are worth naming as losses rather than tidying.

**The network reassurance.** *No internet on this network, and none needed* was the first line on
this page from the day it was built, because a reader arrives from a phone that has just told
them the network is broken. Nothing says it now, so the only answer to the phone's warning is
that the page plainly works. What would reverse this is a reader in front of a real hub saying
the warning is what stopped them.

**The promise about where the bytes come from.** *Served entirely by this hub. No part of this
page is fetched from the internet* went with the footer. The promise itself has not weakened —
[the check that enforces it](#nothing-here-reaches-for-the-internet) runs in CI and fails the
build over a single external reference — but no page makes it to a reader any more. It is now a
property of the software rather than a claim on the screen.

### What has been checked here, and what has not

Read in Chrome on this development Mac, in both palettes, at a 390 px layout width: the
document lays out in 390 and does not scroll sideways — `scrollWidth` equals `clientWidth` —
the four questions and the two rows below them keep their arrows in the narrow column, and the
hostname wraps rather than pushing the page wide. Headless Chrome on macOS will not open a window below 500 px, so that
was measured in a 390 px frame inside a wider window rather than in a 390 px window; it is a
desktop browser being made narrow either way, which is the thing to hold against it.

What has not been checked is the phone. This page is still under [what has not been
proved](#what-has-not-been-proved), and for a design whose whole argument is about a first-time
reader holding one, that is the measurement that matters.

## Pages served

| Path | What it is |
|---|---|
| `/` | The front page. The question, the box, four questions to tap, one link to the books, and the language dropdown. `?lang=` puts the interface into any of fifty-eight languages. |
| `/ask?q=` | One question: its passages, and its answer when the hub has written one. Translated with the rest of the interface, in every state it can be reached in. |
| `/search?q=` | The words in the books themselves: the passages that match, the terms the hub actually searched for, and no model. |
| `/library` | Every content pack on the hub and every title in it. |
| `/music`, `/film` | Sections this hub holds nothing for, saying so. |
| `/catalogue` | Every work Project Gutenberg has, searchable, with the ones this hub holds marked. Served only when the hub carries a catalogue. |
| `/library/<pack>/<title>` | One title and its text, with its provenance and licence a tap below. |
| `/style.css`, `/icon.svg` | The interface's own bytes. |

**A passage does not repeat the section name printed above it.** A citation prints the section
it came from in the line over the quote, and a passage that begins at the top of that section
begins with its heading — so a reader was shown *Clean Water* and then *Clean Water* again, on
every citation on every answer page. Only a heading, on the first line, saying the same words
is dropped: a heading further down, a heading that says something the label does not, and a
plain paragraph that happens to read like the section name are all the passage telling the
reader something, and they stay. A passage that is *only* its heading keeps it, because a
citation with an empty quote under it reads as a hub that has broken. This is the same argument
the reading view already makes about a book whose first line repeats its own title.

The reading view keeps the line numbers of the file it came from, so the
`content/example-public-domain-reader.md#L9-L13` anchor that
[`RETRIEVAL.md`](RETRIEVAL.md) returns can land on the passage that was cited rather than
near it. `?lines=L9-L13` marks that passage; `#cited` scrolls to it.

Provenance and licence are shown for the title being read, which
[`CONTENT_PACKS.md`](CONTENT_PACKS.md) requires the manifest to record. **They are closed when
the page arrives**, as of 19 August 2026 — a `<details>` needing no script, one summary line
each, open to anyone who came for exactly this. The obligation is unchanged and the records are
complete; what changed is that seventeen field labels are no longer the last thing under every
book on the hub, in front of a reader who followed a citation to read one paragraph. The
upstream address is shown as text and never as a link: on a hub with no internet, a link to the web is a dead
end dressed up as a way out. The address is still worth printing, because a reader who wants
to check a source can write it down and check it somewhere that has a connection.

## Running it

```sh
make web-ui-serve                      # http://0.0.0.0:8080 over this machine's network
make web-ui-serve PORT=8099 LIBRARY=/library
make web-ui-render PAGE=/library       # one page to stdout, no socket
```

With a certificate, HTTPS comes up beside HTTP rather than instead of it:

```sh
villagewell-web serve --library-root /library \
  --domain hub.example.org --tls-dir /library/tls --https-port 8443
```

`--tls-dir` defaults to `<library-root>/tls`, so a hub with a certificate in the usual place
needs only `--domain`. Without a certificate the same command serves HTTP and says so.

`--network-name` puts the Wi-Fi name a reader tapped on the front page, under the hub's name.
It is the line that proves the page is about the room they are standing in.

## Nothing here reaches for the internet

[`scripts/validate_no_external_origins.py`](../scripts/validate_no_external_origins.py) asks
the interface for every page and asset it serves and fails if a browser would have to fetch
any of it from somewhere else — scripts, styles, fonts, images, icons, form targets, CSS
`@import` and `url()`, and `<meta http-equiv="refresh">`. It runs as `make
web-external-origin-check` and in CI.

It reads what a browser would request, not what a page says. A licence record that prints
`https://example.org/…` as text is fine; the same address in an `href` is not. That
distinction is what lets the interface record provenance honestly without breaking the
promise.

## Two answers, and why the model's comes first

**Decision (reverses the grounded-only rule): the hub answers from the model straight away and
says so, and the answer written from books arrives underneath it.** Until now a question with
no good passages behind it got a refusal, and every answer waited on the library. Both of those
were wrong for a reason that only became visible once the whole archive existed.

### What the measurement showed

Taken on the build machine, `m7g.xlarge`, four Graviton cores, CPU-only `llama-server`
(`-ngl 0`), Qwen3-4B-Q4_K_M, against the whole 59,585-title archive:

| Stage | Cost | Share of the wait |
| --- | --- | --- |
| Finding the passages | 0.5 s | 1% |
| Reading them into the model | 25.5 s (~690 prompt tokens at 26.7 tok/s) | **72%** |
| Writing the answer | 9.5 s (~125 tokens at 13.3 tok/s) | 27% |

The same model, same machine, same question **with no passages in the prompt** starts writing
in about **one second**: 41 prompt tokens instead of 690. Grounding is not most of the wait —
grounding is *the* wait. Retrieval, the thing that took all the engineering, is 1% of it.

### Why a relevance threshold cannot rescue it

The obvious fix — only pay the 25 seconds when the library actually covers the question —
does not work, and the archive says so. Retrieval scores for a good match and a useless one
overlap completely:

| Question | Top hit | Score |
| --- | --- | --- |
| how do you treat a snake bite | *Cradock Nowell: A Tale of the New Forest* | 23.48 |
| how should a broken arm be splinted | *Backwoods Surgery & Medicine* (3rd) | 23.82 |

A threshold anywhere between those keeps the novel and drops the surgery manual. The only
judge of "does this library cover the question" is a model that has read the passages — and
that judgement *is* the 25 seconds. **So relevance cannot sit on the critical path to the first
word.** Everything below follows from that one sentence.

### What the hub does instead

1. Retrieval runs (46 ms) and the passages are kept.
2. The model is asked the question **alone**, and that answer streams immediately under the
   label *From the model.*
3. The grounded pass runs behind it, with the passages in front of the model, and appends
   underneath when it lands — *From the books on this hub*, with the citations.
4. If the grounded pass reports the sources do not answer the question, the page says
   **Nothing on this hub covers this closely enough to quote**, shows the closest passages
   anyway, and leaves the model's answer standing and labelled.

The two passes are serialised on purpose: four CPU cores are compute-bound on one of these
prompts already, so overlapping them would make neither finish sooner and would put a second
reader behind both. (An earlier version of this paragraph said `llama-server` is given one
slot. It is not — the [follow-up measurement](#a-follow-up-and-what-it-costs-to-remember-one)
found it running four by default. The reason for serialising survives the correction; the fact
did not.)

Measured end to end over the public interface, on the archive, after the change:

| | Before | After |
| --- | --- | --- |
| First word on screen | 25.5 s | **under 1 s** |
| Answer finished | ~35 s | 13 s |
| Citations on the page | ~35 s | 42 s |

### Two labels, and what a model's Markdown becomes

**The two answers are told apart by a label each: *No book here says this* and *From the books
on this hub*.**

The first has now been through two revisions and they pulled in different directions, so both
are recorded. It began as *Answered from the model, not from a book on this hub* — a sentence
that said the same thing twice, in the register of an apology, above every answer a reader
would ever get — and was shortened to *From the model* on 17 August 2026 at the owner's
direction. **On 19 August it changed again, and this time not for length: the word *model*
went.** It names a piece of machinery to a reader who has no reason to know there is any, and
what they actually have to understand is not that a machine wrote a paragraph. It is that one
of these two answers can be checked against a book in the room and the other cannot. *No book
here says this* is that sentence, and it is the same number of words.

The honesty requirement is unchanged throughout and is met better by a pair of labels than by
a disclaimer over one of them: a reader compares two sources rather than reading an excuse.

**And the label is now true of the markup, not only of the sentence.** The unsourced answer no
longer turns `[C1]` into a link. It is the direct pass — asked with no passages in front of it,
so there is nothing it could legitimately be citing — and `direct_request_body` telling the
model not to invent citations is an instruction rather than a guarantee. Until 19 August a
model that wrote `[C1]` anyway got a working link to a real passage, directly underneath the
label denying that any book said it. Plain text reads as the model's mistake; a live link read
as the hub's claim. The grounded answer still links, because there the passages are real and
were in the prompt.

**And a model writes Markdown, so the hub renders it.** Asked for first aid, a 4B model answers
with `### For a child`, `1. **Stay calm.**` and bullet lists, and printing that verbatim shows a
reader the model's transport instead of its answer. `pages._paragraphs` renders a small, closed
set: paragraphs, `h3`, `ol`, `ul`, `li`, `strong`, `em`, `code`, and the citation link. Three
things make it safe rather than a parser to be nervous about:

- **Escaping happens first, line by line, on the way in.** Nothing a model writes can arrive as
  markup; the tags on the page are all inserted by the hub afterwards, which is the same order
  the citation linking has always used.
- **Every inline marker needs its pair.** The answer region re-renders about once a second while
  the model types, and an unclosed `**` stays two asterisks until the closing one arrives rather
  than turning the rest of the answer bold.
- **A blank line does not end a list.** Models put one between numbered steps as often as not,
  and closing there would turn six steps into six lists of one.

Headings come back as `h3` whatever level the model wrote, because an answer sits under this
page's `h1` and above its `h2`, and a model's own heading level says nothing about this page.
Tables are the one common thing not handled: a pipe table lands as text in a paragraph.

### What this costs, stated plainly

An answer now appears that no book on this hub backs up. That is a real loss and the reason the
old rule existed: a reader with no internet cannot check a claim that came from nowhere. Three
things hold the line instead of a refusal — the label is on every unsourced answer, in the
reading face and not tucked in a footer; the grounded answer still arrives and is still the one
carrying citations; and when the library has nothing, the page says so rather than implying the
passages beneath support the paragraph above.

What would reverse this back: a library that actually covers what people ask. The archive is
59,585 works of mostly pre-1929 literature, which is why a first-aid question retrieves a
Victorian novel. An encyclopaedia on the hub changes that arithmetic, and this decision should
be revisited when one exists.

## Asking, when finding is instant and answering is not

The two halves of a grounded answer are nothing like the same speed. Measured on the whole
Project Gutenberg archive, on the build machine's four CPU cores: finding the passages takes
**0.022 s**, and writing a paragraph about them takes **62.6 s** — nearly half of that spent
reading the passages into the model before the first word comes back. The numbers are in
[`measurements/wp5-ask-page/`](../measurements/wp5-ask-page/ask-page.md).

Three and a half thousand times is not a ratio to design one page around, and
[what the interface is made of](#what-the-interface-is-made-of) has already ruled out solving
it with a script. So **asking does not wait for the answer**:

1. `/ask?q=` returns in about 30 ms with the question and the passages it found, each linked
   to the book it came from at the lines it came from.
2. While the answer is being written the page carries `<meta http-equiv="refresh" content="4">`
   and says so in words. The refresh names no address — it reloads this page on this hub —
   and each reload costs 2 ms, because the hub answers from the record it already has rather
   than searching again.
3. When the answer lands, the refresh is gone and the paragraph appears above its sources.

**The ordering is also the order of trust.** The passages are what the library holds; the
paragraph is written from them. A reader who reads only the top of the page has read the
sourced part, and the four states where no paragraph ever arrives — no model attached, nothing
in the library to cite, the model failed, still working — all leave the passages standing.
None of them is an error page, because in none of them has the reader lost anything the hub
could actually give them.

A hub with no model attached is the normal state of one whose accelerator has not arrived, and
it says so plainly rather than hiding the box.

### The answer is read from the model as it is written

The model is asked for `stream: true` and the hub keeps what has arrived so far, so each of
those reloads carries **the answer as far as it has got** rather than another
apology for not having one. It is server-sent events read with nothing but the standard
library, because this package declares no runtime dependencies and the image keeps that
promise.

This changes what a dropped connection costs. Before, a phone that slept mid-answer came back
to a page that had thrown the paragraph away and had to ask again. Now the words live in the
hub's record and the reload collects them, which is what makes a partial answer worth having.
The same fact covers the model dying halfway: what it wrote is kept and the page says the
model stopped before finishing, because half an answer beside the passages it was drawn from
is something a reader can judge, and passing it off as a whole one is not.

**Streaming does not make the first word arrive sooner, and the page must not pretend it
does.** Reading 707 tokens of passages into a 4B model on four CPU cores costs **28.3 s**
before a single word exists. So the waiting state is two states, not one: *reading the
passages below into the model*, and then the text itself, growing. A blank space for half a
minute is indistinguishable from a hub that has broken, and the reader has no way to tell
which one they have.

Observed end to end on the whole archive over the public interface: the first words appeared
between the second and third reload, and the finished answer was marked *written on this hub
in 57 seconds*.

### A citation is a link to the passage it claims

`[C1]` in an answer is an anchor to that passage further down the page, and the passage
highlights when a reader lands on it. The marker is the one place in an answer a reader
doubts it, so it is the one place that should take them to the source rather than making them
find C2 by eye past two other books on a phone.

Only ids the hub actually retrieved become links. Models invent citation ids, and a link to
an anchor that is not on the page takes a reader nowhere and reads as a broken hub; plain
text at least reads as the model's mistake. The linking runs over already-escaped text and
checks each id against the retrieved list, so nothing the model writes can put markup on the
page.

## Searching the books, with the reader holding the words

The hub carries a full-text index over 59,585 books, and until `/search` existed a reader
could not touch it. `/catalogue` searches titles, authors and subjects — a directory lookup,
which finds a book by its name and never a sentence inside one. The text index was reachable
only through `/ask`, where the hub picks the search terms, never shows them, and makes the
reader wait on a model before they can see what those terms matched. That is a search feature
hiding inside an answer.

`/search?q=` is the same index, the same planner, the same passages and the same citation
links, with two things taken out and one put in.

**No model is in the path at all.** Nothing is generated, nothing is filed and nothing is
waited for: the passages are found and rendered in the same request. Finding three passages in
the archive was measured at **22 ms** and writing a paragraph about them at **62.6 s**
([`measurements/wp5-ask-page/`](../measurements/wp5-ask-page/ask-page.md)), so a page with no
model on it is not a lesser version of the answer page — it is the fast one, and it is the only
way to correct a search and try again at the speed a reader actually thinks.

**Ten passages, not three.** `AnswerDesk.limit` is 3 because that is what fits in a 4B model's
prompt without pushing the wait past the 25 seconds the two-answer design exists to keep off
the critical path. A reader is not a prompt. They are scanning for the one passage that is
about their problem, and a page offering three of 49 million chunks reads as a broken search
rather than a selective one.

**Ten is not three's cost, and how much more it is has not been measured.** The `LIMIT` is
inside the FTS5 query, so returning ten rows rather than three is not itself work — but the
planner widens whenever a rung returns *fewer* than the limit, so asking for ten walks further
down the rungs and reaches the `OR` last resort on questions where three stopped at an `AND`.
`OR` over the surviving terms is the path measured at 20 to 30 times the cost of requiring them
([`RETRIEVAL.md`](RETRIEVAL.md#planning-a-query)), so the ten-result search has to be timed on
the archive before any number in this section is claimed for it.
`make search-page-measure LIBRARY=/library` is what takes it. Until that has been run on the
build machine, everything above about speed is the three-passage measurement and an argument,
not a measurement of this page.

**The words the hub searched for are on the page.** This is the part the row exists for.

### Three things can happen to a word between the box and the index

Only the first is visible in the results:

- It is **searched for**.
- It is **dropped before the planner sees it**. `index_tokens` removes a fixed list of
  ordinary English — `how`, `a`, `and`, `the` — and single letters. A reader who types *how do
  I treat a snake bite* loses `how`, `i` and `a` here, and nothing in the results says so.
- It is **set aside by the planner**, because it appears in more than 5% of this index's
  chunks. `do` survives the fixed list and goes at this step on the archive, where it sits in
  14 million chunks. The threshold is a property of the library rather than of English, so the
  same word can be searched for on one hub and set aside on another
  ([`RETRIEVAL.md`](RETRIEVAL.md#planning-a-query) carries where 5% came from).

The page says all three, in that order, above the passages:

> Searched for `snake`, `bite`, `treat`.
> Not searched for: `how`, `i`, `a` — ordinary words that appear in almost every book, and so
> cannot tell one from another.
> Set aside as too common in the books here to narrow anything down: `do`.

A reader who cannot see this cannot tell a bad match from a dropped word, and will conclude the
library does not have something it has.

### How hard the search had to work is also said

The planner requires every word first and gives them up one at a time, rarest kept longest,
ending at *any of them* ([`RETRIEVAL.md`](RETRIEVAL.md) and
[`measurements/wp3-search-at-scale/`](../measurements/wp3-search-at-scale/) carry why). Which
rung answered is the difference between *these passages are all about your words* and *these
are the closest thing there was*, so the page says which:

> Every passage below has all of them.

> Passages with all of these words: 1. So this also shows passages with any one of them.

A reader shown the widened set as though it were the strict one concludes the library is worse
than it is. A count is used rather than an adjective because the planner widens whenever the
strict rung returns fewer than the limit, which on a ten-result page is most of the time — it
is a normal thing that happened, not a failure, and it should read like one.

**The count is its own sentence because of translation, and the English is better for it.** It
used to read *Only 1 passage has all of the words, so this also shows…* — one sentence built
from two fragments assembled in English word order, which no other language survives. Splitting
it also removed the plural agreement: *Passages with all of these words: 1.* takes a bare
integer, so one row per language covers zero, one and many in languages whose plurals do not
work like English's. When the hub does not have the count, the sentence is simply left out
rather than degrading into a third fragment.

### Where the box is, and where it is not

On [`/library`](#pages-served) and under an answer, and **not on the front page**. The front
page was reduced to the question and nothing else at the owner's direction, and two boxes side
by side — one that answers, one that finds — is exactly the choice a reader who has never used
an interface like this should not have to make in their first three seconds. A reader who wants
the books themselves goes to the books, and the box is the first thing on that page. Under an
answer there is a quiet line offering the same words searched plainly, which is for the reader
who has read what came back and wants the passages without a paragraph written over them.

Search results are numbered `1`, `2`, `3` rather than `C1`, `C2`, `C3`. On an answer page the
`C1` label is the join between a passage and the `[C1]` in the prose above it; here there is no
prose and nothing refers to them, so the label is the position in the results, which is what it
means on this page.

## A follow-up, and what it costs to remember one

Until now every question was asked from nothing. A record was filed under a hash of the
question text alone, so two readers asking the same words shared one record and there was
nowhere for *what about for a child?* to mean anything — a reader narrowing an answer had to
retype the whole question, which on a phone keyboard in a room with one bulb is the thing least
likely to happen.

A conversation is now four decisions, and every one of them is a decision about the prompt
rather than about the plumbing.

### A thread is a URL and nothing else

`/ask?q=…&after=<key>&on=model|books` is the whole of it. No session, no cookie, nothing kept
on the reader's side. The key a turn is filed under is a hash of the question **and** the turn
it follows, which is what makes the two waiting paths agree: the scriptless page reloads itself
on its own timer and `ask.js` polls `/ask.json` once a second, and both resolve the same
address to the same record instead of starting a second answer. A bookmark and the back button
land there too.

`ask.js` now forwards the page's whole query string rather than just `q`. Sending only the
question would have polled a *different* record from the one on screen, and asked the model
again to build it.

### The conversation is copied into the turn, not pointed at

Records are evicted oldest-first, and the oldest record in a long conversation is that
conversation's own first turn. A thread built out of pointers would come apart from the back
while the reader was still in it. So the turns are **materialised into the follow-up when it is
asked**: a few kilobytes, and a turn that holds everything needed to render and re-ask it.

If the turn being followed is gone by the time the follow-up is asked, the question is answered
as a new one and the page says so. Answering *what about for a child?* as though nothing were
missing would produce a confident reply with no idea what the child is for.

### A follow-up does not go near the books

**Decision, 17 August 2026, at the owner's direction: a follow-up is answered by the model
alone. Nothing is retrieved for it, no grounded pass runs, and the page says so.**

The version this replaces searched the whole conversation — *how do you treat a snake bite* plus
*what about for a child* as one query — because a follow-up has nothing of its own to search
for. It worked, in the narrow sense: the planner kept `bite snake treat child` and returned
snake-bite passages in 36 ms. But look at what the hub was doing. It was **inventing search
terms on a reader's behalf, never showing them, and charging a forty-second grounded pass for
the result** — which on the archive came back *nothing on this hub covers this closely enough
to quote*. That is a search feature hiding inside an answer, and a search feature should be a
search feature: a reader typing words, seeing what they match, and correcting them. The hub does
not have one yet ([`TASKS.md`](../TASKS.md) carries the row), and the honest thing in the
meantime is to stop guessing rather than to guess out of sight.

A first question is unchanged: it retrieves, it gets both answers, and its citations are the
same ones. What a reader loses is the second answer on a continuation, and what they get back is
forty seconds and a page that does not imply a book stands behind a paragraph.

There are still two answers to follow up *from*, so a thread still names which it is on and the
page still prints it — *You followed the answer written from the model*, or *…from the books on
this hub*. Either way the continuation is the model's own, labelled as it always is.

### The thread is trimmed, and the trim is a limit on the wait

A thread resends its history every turn and every character of it is read into the model again
before the next word appears. `MAX_HISTORY_CHARS = 4000` — about a thousand tokens — is set by
what a reader will wait for, not by the 4,096-token context window: at the 26.7 tok/s prompt
rate measured on the build machine's four CPU cores, a thousand tokens is 37 seconds of silence.
Oldest turns are dropped first and the newest is always kept whole, because a follow-up with the
thing it is following removed from it is not a follow-up. The page shows exactly the turns the
model was given, not a fuller list kept for display.

**The KV cache does not pay for any of this, and the reason is slot routing rather than
capacity.** Measured on the build machine: a follow-up's first word cost **8.4 s more** than a
first question's — 74 prompt tokens against 327 — and a run with the cache explicitly off cost
the same, so nothing was reused. `llama-server` came up with **four slots selected
least-recently-used**, and with the grounded pass running between the two turns, a conversation's
next turn lands on a slot that has never seen it. The cache works when it is asked the right
question: the *same* address asked again a few minutes later landed on a slot still holding it
and cost **1 token and 65 ms**. The lever, if a conversation ever has to be cheaper here, is
getting a thread's turns onto the slot that holds its prefix — a routing decision the hub does
not currently influence. All of it is in
[`measurements/wp5-follow-up/`](../measurements/wp5-follow-up/follow-up.md).

### One box, at the end, continuing one conversation

**Reversed on 19 August 2026.** The answer page carried three forms: ask again at the top, and
a follow-up box under each of the two answers. Every reply was a decision about which thread to
continue, which is not what anybody means by a follow-up.

One of the three could not have worked even in principle. `ask.py` decided on 17 August that
[a follow-up never searches the books](#a-follow-up-does-not-go-near-the-books) — so the box
labelled *Ask more about what the books say* was offering something this hub does not do, and
had been from the day it was added. The argument that there had to be two boxes because a
single one would be ambiguous about which answer it continued was answered by removing the
fork, not by labelling it better.

> **Ask more about this answer**

It sticks to the bottom of the screen, because somebody who has just read an answer should not
scroll back past three passages to reply. The top form went with the other two: the question is
already the `h1` directly above it, and the way to start over is the same navigation that was
always there.

The books are support for the answer rather than a second answer beside it. They keep the lit
rule, because that is still the one thing colour means on this page, and they sit under the
answer at reading size instead of competing with it.

**The budget went down, which it had not done before**: fifteen fewer interface words and four
fewer things to choose between, on the page a reader spends all their time on.

The `<summary>` over an earlier turn still says which answer that turn followed — *Following the
answer above*, *Following what the books said* — because an address bookmarked before this
change carries `on=books` and the reader is entitled to know which of the two they are reading
back.

### The box only appears once nothing is still moving

While anything is being written, the answer region is replaced once a second by the script and
on the fallback's timer by the page's own reload. A follow-up box rendered into that would be
wiped mid-word for a reader typing into it, so it appears when the whole record is done — which
is the same `done` the poller stops on. A **half-written** answer gets the box too, because a
model that stopped halfway still wrote something worth asking about.

### How the top box was found to be broken before it was removed

Worth keeping, because the report is the only reason the fork above was looked at at all.

It came in as *the enter key isn't even working*, and that is exactly what it looked like. The
box at the top of an answer page arrived **pre-filled with the question just asked**, so a
reader pressed Enter and navigated to the identical address: the page reloaded, nothing
changed, and the reasonable conclusion is that the key is broken. The mechanism was never
broken — Enter submits in both Chromium and WebKit at 390 px, before and after. What was broken
was handing somebody a control whose obvious use is a no-op.

Emptying it fixed that. Removing it, a few hours later, was the better answer: the question is
already the heading above the box, so pre-filling it was also saying it twice, and a page
already inside a conversation does not need a second way to leave one.

### What the hub keeps, said where a reader can see it

> This hub keeps only the last 64 questions anyone asked, and none of them once it is switched
> off.

**Shortened on 19 August 2026**, from a three-clause sentence about where bytes live — *this
conversation is only in this hub's memory, it is not written down anywhere…* — written for
somebody who knows a hub has memory. **Both halves of the promise survived the shortening, and
that was the constraint.** The count is not decoration: the desk keeps the last
`MAX_REMEMBERED` questions asked by *anyone*, so a busy hub forgets a reader's thread while it
is still switched on, which is why `forgotten_note` exists at all. A shorter sentence saying
only *gone when the hub is switched off* would have been a comfort that is not true.

The honest statement is a count and a power cycle, not a duration. The front page already
promises that nothing a reader types leaves the room; a retained conversation is a bigger
promise than a single question was, so it is stated next to the box that starts one rather than
in a policy nobody opens.

## What a reader has to get through, and the ceiling on it

Every page here was argued for on its own, and every one of those arguments was good. Nothing
counted what a reader meets across all of them at once until 19 August 2026, and by then the
interface had a language dropdown — which made the count urgent for a second reason. **Every
word on a page is a word that has to be translated, once per language, by somebody who speaks
it.** The size of this interface is a price paid over and over.

So it is counted, and there is a ceiling, and the ceiling is a check rather than a paragraph
asking the next person to be careful. `make reader-path-check` fails a page that has grown past
what it was measured at; the numbers are in
[`measurements/wp5-reader-path/`](../measurements/wp5-reader-path/reader-path.md) and the
ceilings are in [`scripts/validate_reader_path.py`](../scripts/validate_reader_path.py).

### Two numbers, and what is deliberately not counted

**Interface words** are the hub's own text — headings, labels, buttons, the sentence saying
where an answer came from. **Choices** are the links, buttons and boxes a reader has to decide
between; two pages with the same word count are not equally easy if one asks a reader to pick
between nineteen things and the other between nine.

**A `<select>` counts once, and its options count for nothing.** That was a correction, and it
mattered more than the numbers it changed. The counter had been reading every `<option>` as a
word on the page and a decision in front of the reader, which is not what a collapsed select
is: it shows one value until somebody opens it. With fifty-eight languages that made the
language picker the single most expensive thing on the hub, and put the budget's pressure on
exactly the wrong lever — *offer fewer languages* — to satisfy a check whose entire purpose is
protecting readers. The front page went from 77 interface words to 63 the moment it was fixed.

What is *not* counted is what the reader came for: the answer, the passages, a book, a title
and its author, and their own question printed back at them. Cutting those would not be
simplification, it would be removing the answer — so the budget must not create pressure to.
The seam is in the markup: the hub classes everything it says itself, and `class="packname"`,
`class="booktitle"` and `class="byline"` were added for exactly this, to say that those words
came off a pack manifest rather than out of this interface.

### The ceiling is set on English *and* on the worst language

Two numbers per page, and the second one was not enough on its own — which was found by trying
it rather than by reasoning about it. CJK is counted by character, because it is written
without spaces and counting whitespace-separated words would report the Chinese front page as a
third the size of the English one, making the language with the least room on a small screen
look like the cheapest. That inflation is real but it is also headroom: a ceiling generous
enough for the Chinese front page let **twenty-one English words** be added to it without the
check complaining.

Growth starts in the English string and every translation follows it there, so English is the
number that catches it early. The worst-language number is still needed, because a translation
that runs away on its own is a page somebody reads too.

Every ceiling is a measurement rounded up to the next five. Nothing is padded and nothing is
aspirational, because a ceiling with slack in it is slack that gets spent. Raising one is
allowed and is meant to be a decision recorded here, not a number nudged to make a check go
quiet.

**The worst language changed when the pool did.** These ceilings were set when the most
expensive of twelve was Chinese; the most expensive of fifty-eight is Japanese, which is denser
still. No page got wordier — the pool it is measured against got harder — and the English
column, which is the one that catches real growth, did not move except where a raise is written
down beside it. The raises on record since are the language picker landing on every page (two
words and one choice, everywhere) and the answer pages carrying the sentence that says this hub
has not been measured to write in the reader's language.

### A string is only guarded on a page some state renders

The check walks the pages a reader actually reaches, and that list is the weak point rather
than the counting. Two things were found by growing it:

- **The sentence in the phone's sign-in window** — the first thing a reader ever reads from
  this hub, and the one that tells them the window is about to close — was English in every
  language, because nothing had ever rendered the front page in that state.
- **The refusal**, which a reader gets when the hub has neither a passage nor a model, was
  worse than untranslated. The sentence was written into the *record* by `ask.py` when the
  question was asked, and a record is cached per question and handed to every reader who asks
  it, whatever language each of them picked — so it could never have been translated at render
  time no matter how many tables it was added to. The page now writes its own refusal and never
  reads that field. **Any sentence of the hub's stored in a record has this problem**, and that
  is the general rule the specific bug leaves behind.
- The conversation block, the forgotten-parent note and the two failure notices were
  translated and checked by nothing, for the same reason.

Both are now states in the measurement. The lesson is written here rather than fixed and
forgotten: adding a page or a state to the interface means adding it to
`measure_reader_path.py`, or it is a page nobody counts.

### What the budget has already cut

The first thing it refused was a translation. `lines 3-7` under every citation was English on
every answer page; translating it pushed four pages over their ceilings, which forced the
question of whether it belonged at all. It does not — it is a coordinate into a normalised
file, it means nothing in any other copy of the book, and the link beside it already opens at
exactly those lines and highlights them. Six words per answer page, saying to a reader who has
never used an interface something only a maintainer could act on.

Also gone: the paragraph explaining what the ask box is for, above the ask box; the clause
after *Look in the books yourself* explaining what looking in the books means; and the reading
view's provenance and licence records, which are now closed when the page arrives. That last
one changes nothing about the obligation in [`CONTENT_PACKS.md`](CONTENT_PACKS.md) — the
records are one tap away and complete — but seventeen field labels were the last thing under
every book on the hub, in front of a reader who followed a citation to read one paragraph.
Whoever inherits a hub and has to check a licence is not that reader, and only one of the two
was being served.

## The reader picks the language, and the interface changes words

**Decision, 19 August 2026, at the owner's direction: the front page carries a language
dropdown, English is the default, and picking a language changes the hub's own words.**

This is the one control that has been added back to a page everything else was taken off. It
earns the space, because a reader who cannot read the page cannot use anything else on it.

### What it changes, and what it does not

It changes **the interface**: the question the front page asks, the hint and the button under
the box, the four questions a reader can tap, the shelves in the navigation, and the skip link
at the top of every page. It sets `lang` and `dir` on the document, which is what tells a
browser which dictionary to hyphenate with, a screen reader which voice to read in, and the
layout which way round to be.

It does **not** change what language a model answers in. That is a change to two prompts and,
more to the point, a measurement of whether the model obeys them — the system prompts in
[`answer.py`](../tools/villagewell_content/answer.py) say nothing about answer language today,
and nobody has asked a hub a question in Kiswahili to find out what happens. It is its own row
in [`TASKS.md`](../TASKS.md). A reader who picks Kiswahili gets a Kiswahili interface and
whatever the model does, and no page claims otherwise.

The seam between the two is the four tappable questions. They are translated with the rest of
the page, because four English sentences under a Kiswahili heading is a page that looks
half-broken and because they are where a reader learns what the box is for. Tapping one
therefore sends a non-English question to the model — which is exactly the unmeasured
behaviour above, arrived at from the interface side.

### Fifty-eight languages, in two tiers, each named in its own script

**Twelve until 19 August 2026, and the reasoning that held it at twelve was wrong twice over.**

The first error was structural. *Reading the interface* and *the model writing prose* are
different promises, and they were conflated. `Qwen3-4B` was measured writing badly in Kiswahili
and the conclusion drawn was that the hub should not offer Kiswahili — which punishes a reader
for a limitation in a subsystem they were not asking to use. Somebody with a Kiswahili
interface can navigate, search the books, open a title and read it. Somebody without one cannot
use the hub at all. The thing that makes answers pretty was given a veto over the thing that
decides whether the door opens.

The second was the font argument now struck from this section. Stock Android and iOS render
Devanagari, Bengali, Tamil, Telugu, Kannada, Malayalam, Sinhala, Thai, Khmer, Burmese, Ethiopic,
Arabic, Hebrew, CJK and Hangul with nothing downloaded, and a large share of the world's
most-spoken languages are Latin-script anyway. A handful of genuinely rare scripts had been
generalised into a blanket blocker.

So there are two tiers, and they are the same table read at two depths:

- **`words.STRINGS` holds the whole interface in twelve languages** — every sentence a reader
  can reach, down to a licence field label.
- **`more_languages.CORE` holds the words a reader touches in forty-six more** — the
  navigation, the question, the box, the button, the four examples, the two answer labels.

Anything missing falls back to English, which is what the fallback has always been for. A
reader gets their own language for everything they touch and English for a field label behind a
fold, instead of English for all of it.

**Never the English name of a language.** A reader who cannot read the interface cannot read
`Arabic` written in English either, and can read `العربية`. The endonym is the one string on
the page guaranteed to be legible to the person looking for it.

The type they are set in is still the device's own — the hub serves no web font, and `--sans`
and `--serif` are the platform stacks — so a script the phone has renders and one it has not
shows boxes. Shipping a font per script is megabytes against a 512 MiB `/library`. That is a
real cost for the scripts stock devices genuinely lack; it is not a reason to withhold the
fifteen writing systems above, which they do not.

### Both promises are now kept, rather than one refused

Every language record carries the answer capability this hub was **measured** at:
`measured`, `poor` or `untested`, from
[`measurements/wp5-answer-language/`](../measurements/wp5-answer-language/answer-language.md).
Where this hub has not been measured to write well, the answer page says so over the answer —
it can still find books. A smaller promise, kept, rather than a bigger one implied and broken.

None of the forty-six has been read by somebody who speaks it. Neither have the twelve. That is
a reason to get them reviewed, and not a reason to leave a reader with a page they cannot read
at all.

### The choice lives in the URL and nowhere else

**Changed on 7 December 2026.** `lang` in the URL still wins and nothing is stored, but when
the URL says nothing the hub now uses the phone's `Accept-Language`, and on `/ask` the script
of the typed question when only one offered language is written in it.

`?lang=sw` is the whole of it. No cookie, no session, nothing kept on the reader's side — the
same rule [a conversation](#a-thread-is-a-url-and-nothing-else) is held to. So a language
survives a bookmark, the back button, the scriptless reload and a hub restart, and
a hub that keeps no record of what anyone read has nothing new to keep.

It costs two things, and both are paid rather than avoided:

- **Every internal link carries it.** `Words.link` is what puts it there. A link that dropped
  it would put the reader back in English one tap after they left it. English adds nothing, so
  an English hub's addresses are byte for byte what they were before this existed.
- **Every form carries it as a hidden field.** A GET form replaces the whole query string with
  its own fields, so the ask box, the follow-up box, the search box and the catalogue box each
  carry `lang` or lose it the moment a reader submits anything.

A `lang` nobody recognises — a typo, a stale bookmark, something hostile — is answered with
English rather than with an error. It is a value that arrived over the network, and the page a
reader would have got without it is the only sane answer to all three.

### The dropdown is a form with a button, and the script only takes the button away

A `<select>` that submits itself on change needs JavaScript, and a picker that *only* worked
that way would be the one control on this hub a reader without script could not use. The rule
this project set for script in advance is that it may improve a page that already works and may
never be what makes it work — so the picker is a plain GET form with a submit button, and
`/lang.js` is the improvement layered on top: picking a language submits immediately, and the
button is **removed** rather than hidden, because a hidden button is still in the accessibility
tree and a screen reader would announce a control that does nothing. With scripting off the
button is there and works.

The word *Language* above the control is for a screen reader only. The control is a list of
language names in their own scripts: it says what it is to anyone who can see it, and the label
was one more English word on a page a reader may not read English on.

**It is on every page, as of 19 August 2026.** It was on the front page alone, and the reason
written down for that was that a GET form on a page whose address already carries a question
would throw that question away when it submitted — *unless it carried a copy of every parameter
the page arrived with*. That last clause is the answer rather than the objection. The parameters
are in the request; copying them into hidden fields is four lines, and nobody had written them.

What it cost in the meantime: a reader who landed on an answer, a book or a search in a language
they could not read had no way to change it. They had to find their way back to the front page
and start over, in a language they could not read. With twelve languages that was a nuisance.
With fifty-eight it is the difference between the interface being translated and the translation
being reachable. `lang` is the one parameter the picker does not copy, because the `<select>` is
the field that carries it. Two words and one choice on every page, and the budget records it as
worth paying.

### What has been checked here, and what has not

Every language has been rendered and asserted in tests: the words change, the links and forms
carry the choice, `lang` and `dir` land on the document, and an unrecognised `lang` comes back
in English.

**The pages have now been looked at, at 390 px, in a browser** — which is how the
right-to-left defect in the next section but one was found, in the first minute. What has not
happened is a phone: a real device, held by a person, with the mobile data off. That waits on
the same access point everything else in this document waits on. Nor has any translation been
read by somebody who speaks the language.

### What is translated: all of it

**Every page a reader can reach, as of 23 August 2026.** The front page and the sentence that
arrives before it in a phone's sign-in window; `/ask` in all nine states a reader can land on it
in, including the two failures, the refusal, and a page carrying a conversation; `/library`; the
reading view, down to the provenance and licence field labels; the page a reader gets at an
address the hub does not serve; and `/search` in all four of its states.

`/search` was the exception until then, and it was a decision rather than an oversight — it is
the page for a reader who wants to hold the words themselves rather than the one every reader
lands on, so it went last. Its fifty English words were counted and had a ceiling so they could
not grow while they waited.

That claim is not a reading of the source. It is
[measured](../measurements/wp5-reader-path/reader-path.md): each page is rendered in English
and in Kiswahili and compared run by run, and a sentence that comes out identical in two
languages that share no vocabulary is one still sitting in the markup. **322 of 516 interface
words on the reader's path were English whatever language a reader picked on 19 August. It is
now 0 of 946.** A hand-written list of what to translate is how a string gets missed; this
cannot miss one, and `make reader-path-check` fails if one comes back.

**Two English sentences on `/search` were rewritten rather than translated.** The count line was
assembled from *Only 3 passages has all of* plus *the words, so this also shows…* — one sentence
built out of two fragments in English word order, which no other language survives. It is two
whole sentences now, and the count one takes a bare integer so a single row per language covers
zero, one and many. And the no-results advice ended *so `lockjaw` finds what `tetanus
prophylaxis` may not*: a good sentence made of two English medical words, where choosing the
equivalent pair in Bengali is authorship rather than translation and getting it wrong teaches a
reader the wrong word for a disease. The advice stands without the example.

**Three of `/search`'s four states had never been rendered by anything**, so their words were
guarded by nothing — the same weak point recorded above under
[a string is only guarded on a page some state renders](#a-string-is-only-guarded-on-a-page-some-state-renders).
The empty box, the no-results advice and the not-yet-indexed notice are all in the measurement
now, which is what makes their words translatable in practice rather than in principle.

The strings live in `words.py` **one row per sentence, with its renderings under it**, rather
than one dictionary per language. That is for the job the table has rather than the one a
program wants: somebody has to read every one of these in a language they speak, and they
should not have to find a sentence in a dozen places two hundred lines apart to check it.

**None of these translations has been reviewed by a native speaker.** They are written to be
plain rather than clever. Every one of them should be read by somebody who speaks it before
this is called finished, and that is a row in [`TASKS.md`](../TASKS.md) rather than a note here
hoping somebody remembers.

### Rendering it is a check nothing else replaces

Every check in this repository passed for the whole of 19 August while the Arabic interface was
unusable. The skip link was hidden with `left: -9999px`, which is the ordinary trick and is
wrong in a right-to-left document: the inline start is the right edge, so an element pushed
9999px to the left creates ten thousand pixels of scrollable page. On a phone in Arabic the
whole interface was a strip down the right of a **20,778-pixel-wide** document.

Nothing caught it because nothing rendered anything. The tests assert on markup, the
external-origin check parses documents, and the reader-path budget counts words — all three are
true statements about a page nobody had looked at. It was found in the first minute of
screenshotting the real pages at 390 px, along with an answer page carrying three full-width
buttons in a column, none of which was the answer.

The lesson is cheap to state and was expensive to learn: **a page that has not been rendered at
the size a reader holds has not been checked.** Chrome headless at 390 px against a running hub
is the whole of what it took.

## Dark by default, light when the device asks

**Reversed on 7 December 2026.** Light is now the default and dark is for a device that asks
for it. The owner chose the light design with the new front page. The reasoning below is the
record of the earlier decision.

The interface is dark unless a device explicitly asks for light, which is the opposite of the
usual arrangement and is a decision about where these hubs go: a room lit by one bulb or
none, a phone at night, a screen someone is reading beside a sleeping child. A device set to
light gets the light palette from `prefers-color-scheme: light`; nothing here needs
JavaScript, and there is no toggle, because a toggle without a script is a round trip and a
stored preference this hub does not yet have anywhere to keep.

**This costs the e-ink reader, and the cost is recorded rather than hidden.** Reflective
screens want ink on paper, and an e-reader that reports no colour preference now lands on the
dark palette. What would reverse this decision is a real e-ink device in front of a real hub
saying so; that capture does not exist yet, and until it does this is a choice made for the
larger half of the audience rather than a claim about the smaller half.

Two things hold across both palettes:

- **Nothing carries hierarchy by hue alone.** An e-ink reader renders the whole stylesheet in
  grey, so what the hub said against what a book said, a finished answer against a
  half-written one, and a citation against the prose around it are each carried by face,
  weight, rule or indent as well. Remove the colour and the page still reads.
- **The light palette is neutral, not cream.** Warm paper with a serif is the house style of
  every generated page on the internet at the moment, and this is a library that should look
  like somebody made it on purpose. Neutral also greys down more evenly, which is what the
  reader on the reflective screen actually receives.

## Serving over HTTPS

> **13 December 2026.** HTTPS is no longer optional polish: the live microphone needs it.
> The domain is `villagewellproject.org` and a box's name is `box.villagewellproject.org`,
> one name and so one certificate and one private key shared by every box. A key taken off
> one box lets someone imitate any box to a phone on a network they control. That is accepted for now.
> [`scripts/issue_certificate.sh`](../scripts/issue_certificate.sh) wraps the certbot
> command below. It was run on the AWS build machine that day: a real Let's Encrypt
> certificate, valid to 13 March 2027, is in `/library/tls` on the kept volume, and the web
> tool on that machine answered `https://box.villagewellproject.org:8443/` with it, verified
> by curl against the system's trusted authorities with the name pointed at 127.0.0.1. Not
> tried from a phone or on a box. The self-signed test certificate that was in `/library/tls`
> is now in `/library/tls-selfsigned-test-2026-08`.
>
> Two things below are out of date. USB update bundles, named as the renewal channel, are
> parked, so there is currently **no** way to renew a box that is never online. And the
> lifetime is shrinking: 90 days now, 64 days from 10 February 2027, 45 days from
> 16 February 2028 ([Let's Encrypt](https://letsencrypt.org/2026/10/07/64-day-certs)).
>
> **The plain page now points at the HTTPS one, for the microphone only.** This changes the
> rule below that no page advertises HTTPS. HTTP is still never redirected. A box serving a
> certificate under `--domain` writes its HTTPS address on the microphone button
> (`data-secure`), and the front page's policy allows one picture from that address.
> `talk.js` loads the box's icon from there; only if it arrives does a tap go to the HTTPS
> page. A certificate that has run out fails that check and the recorder button stays.
> `--public-https-port` (default 443) is the port written into that address. Run in headless
> Chromium on the build machine; not on a phone. Whether an iPhone allows the microphone
> inside its Wi-Fi sign-in sheet has not been tried.
>
> Renewal: [`scripts/box_install_certificate.sh`](../scripts/box_install_certificate.sh) puts
> a newer certificate on a box from a stick or a web address and restarts the web service,
> which reads the certificate once at start. Nothing yet issues on a schedule.

**Decision: the hub serves HTTPS when a certificate is present and HTTP always. The
certificate is a Let's Encrypt certificate obtained by DNS-01 somewhere with internet, and
delivered to the hub like content. The hub never speaks ACME, and HTTP is never redirected.**

A reader reaches this through a browser, and a browser has opinions about plain HTTP. But a
hub cannot obtain a certificate the ordinary way, and the reasons are worth stating because
they rule out most of what people reach for first:

- **No public certificate authority will issue for `enable-ai-hub.local` or `192.168.4.1`.**
  Reserved names and private addresses are prohibited to publicly-trusted CAs. This is policy,
  not configuration, and no amount of trying will move it.
- **HTTP-01 and TLS-ALPN-01 need Let's Encrypt to reach the hub.** It cannot: the hub is on a
  Wi-Fi network with no route to the internet, which is the entire point of the hub.
- **DNS-01 does not need the hub to be reachable at all.** It needs control of a domain's TXT
  records, which is exercised by whoever runs the deployment, wherever they happen to be.

So a hub that wants HTTPS needs **a real domain name**, and resolves that name locally to its
own address. The hub already answers DNS for its own network, so `hub.example.org` pointing at
`192.168.4.1` is a record it serves — a reader's browser gets a publicly-trusted certificate
for a name that resolves to a machine in the room.

### The hub consumes certificates; it never requests them

Issuance happens on a machine with internet — an operator's laptop, a build machine — and the
result is copied onto the hub:

```sh
certbot certonly --dns-<provider> -d hub.example.org      # wherever there is internet
# then deliver /etc/letsencrypt/live/hub.example.org/ to the hub's /library/tls/
```

The file names the hub looks for are `fullchain.pem` and `privkey.pem`, which are certbot's
own output names, so an operator copies the directory rather than renaming anything.
`fullchain` rather than `cert` matters: Android builds its chain from what the server sends,
and a leaf without its intermediates fails there while working fine on a laptop.

This split is what keeps the promise in [`../pyproject.toml`](../pyproject.toml) that this
package has no runtime dependencies. An ACME client on the hub would be a dependency tree on
a machine that cannot reach a registry to install it, in service of a protocol it cannot
speak. Hub-side, HTTPS is `ssl` from the standard library and about ninety lines.

### The ninety-day problem, stated rather than solved

A Let's Encrypt certificate lasts ninety days, and **a hub cannot renew its own**. A hub
deployed for a year needs four certificates delivered to it, and an expired certificate
produces the same full-page browser warning as no certificate — worse, because it reads as
something having broken rather than never having been set up.

The delivery channel already exists: [`UPDATE_BUNDLES.md`](UPDATE_BUNDLES.md) describes signed
bundles arriving on a USB stick, which is how everything else reaches a hub with no network.
A certificate is a small, signed, dated thing that has to reach an offline machine
periodically, which is exactly what that mechanism is for.

**This is a real operational cost and it is not hidden.** A deployment that cannot get a stick
to a hub every ninety days should not choose HTTPS on the strength of this section; it should
put WPA2/WPA3 on the access point, which encrypts the link for every device with nothing to
renew and nothing to install.

### What does not change

**HTTP is never redirected to HTTPS, and every page is served over both.** This is not
politeness:

- The captive-portal probes in the table above are plain HTTP by design. A portal that
  intercepts HTTPS is indistinguishable from an attacker, and the platform refuses it. Redirect
  them and the library stops opening by itself.
- A certificate that has expired, or was never delivered, must leave a working library rather
  than an unreachable one.

`tests/test_web_tls.py` asserts both: the probes still answer over HTTP with a certificate
present, and no page advertises an upgrade.

A hub with no certificate serves HTTP and is not broken. That is the normal state of one that
has no domain, and it is not reported as an error.

### What has been verified

On the build machine, against the whole 59,585-title archive
([`measurements/wp5-ask-page/`](../measurements/wp5-ask-page/ask-page.md) describes the same
setup): both listeners up, TLS 1.3 negotiated, TLS 1.1 refused, the front page and a question
answered over HTTPS in 0.056 s, and HTTP plus `/generate_204` still answering 200 and 204
unredirected.

That was done with a **self-signed certificate for a reserved name**, because it proves the
serving path and nothing else was available. **No Let's Encrypt certificate has been issued or
served yet** — that needs a domain, and until one has been through the flow above the DNS-01
route is a design rather than a measurement.

## Music and Film, which the navigation had been offering since the day it was drawn

`Music` and `Film` were in the navigation and held nothing. Leaving them out until something
filled them was the alternative, and it was worse: a reader looking for music finds out in one
tap that this hub has none, rather than hunting for a section that is not there and concluding
they looked in the wrong place, or that the hub is broken. What the nav must never do is offer
a shelf and then 404 it.

**Both shelves are real as of 24 August 2026**, and the thing that made it small was that
almost nothing had to be invented.

### The format already spoke audio and video, and nothing had ever read it

[`CONTENT_PACKS.md`](CONTENT_PACKS.md) was said here to describe text only. It does not, and
never did: `kind` in
[`content-pack-manifest.schema.json`](../schemas/content-pack-manifest.schema.json) has carried
`audio` and `video` since the schema was written, beside `ebook` and `reference`, with the same
per-title provenance and licence records as everything else. What was missing was a reader:
`library.py` classified nothing, so a hub could have held a recording, listed it on the books
page, offered a reader a page that said it could not open it, and still shown an empty Music
shelf. One field decides now — `SHELF_KINDS` maps `audio` to music and `video` to film, and
everything else is a book, because the reading view is what opens it.

The one thing the format gained is `duration_seconds` on an artifact, which is optional and
which text has no use for. A reader deciding whether to spend the next hour, on a hub they
share, is owed the number before they tap rather than after.

### The bytes are a separate address, because a player asks for the middle of them

A page is at `/library/<pack>/<title>` and its bytes are at `/media/<pack>/<title>`. **Range
requests are a requirement rather than polish.** A browser asked to play a video opens with
`Range: bytes=0-1` to find out whether the server serves ranges at all, and a server that
answers `200` is treated as unseekable — on iOS Safari that means the element refuses to play
rather than degrading to a download. It is also what makes a film usable on a hub in the first
place: a reader who wants the last two minutes should not move the first fifty-eight over one
Wi-Fi radio to get there.

Single ranges only. RFC 9110 permits asking for several at once and answering with a multipart
body; no media element sends one, the code to build that response would be larger than the
whole player, and the specification permits answering as though no range had been asked for. A
suffix range (`bytes=-500`) is supported because it is a different shape from every other range
and it is how a player finds the index at the end of a container.

`preload="none"` on every element. The browser default is to start fetching metadata for
everything on the page, and a shelf of films on a hub served by one radio must not move a byte
for anything nobody has asked to watch.

### A recording gets the page a book gets

Same view, same provenance record, same licence record, same field labels. The obligation
[`CONTENT_PACKS.md`](CONTENT_PACKS.md) puts on a title does not care whether the artifact is
read or played, and a reader owed *where did this come from* for a book is owed it for a song.
Only the middle of the page differs: prose, or a player. A media title has no back link,
because its shelf is one tap away in the navigation on every page and a second route to the
same place is a choice the reader-path budget charges for and the reader gains nothing from.

Length is shown as `0:03` rather than *3 seconds*. A clock face is what every media player a
reader has ever seen already shows; the words would be one string times fifty-eight languages
plus a plural rule in each.

### The empty shelf was the last English page on the hub

This is the part worth writing down. On 23 August the interface finished counting its
untranslated words down to zero, and the sentence a reader got on `/music` — *Nothing on this
hub is music yet. The library is text: books from Project Gutenberg* — was **hard-coded English
in the markup**, in a `dict` two hundred lines above the function that rendered it. It survived
because the reader-path check only guards a page some state renders, and nothing had ever
rendered a shelf. That is the same weak point that kept the phone's sign-in sentence and three
of `/search`'s four states English, named in this document twice already, and it had one more
page in it than anybody had found.

Four pages are counted now where none were: each shelf full and each shelf empty. **The empty
one costs more than the full one** — 22 English words against 14 — because saying *there is no
music on this hub yet* takes a sentence and listing what is there takes none. That is the right
way round: the hub with nothing owes the reader an explanation and the hub with something owes
them the things.

### What an empty index turned out to cost

A music pack is a real pack with a real manifest and no text in it at all, so a build that
indexes every pack it is given produces an empty index — and an empty index is not harmless. It
answers every question with nothing, and `/search` then prints a second copy of *what the hub
searched for* under the name of a pack that could never have answered, because two indexes with
different term statistics are two plans and the page names the pack only when they diverge. A
reader made to read the same sentence twice concludes the second one says something different.
`open_indexes` refuses an index with no chunks in it now. The defect was found by the word
budget, on a page nobody had changed.

## What is not built yet

- Choosing Quick, Think or Deep Think, and reader-facing copy for the five admission outcomes
  in [`REQUEST_MODES.md`](REQUEST_MODES.md). Every question is asked in Quick.
- Keeping a conversation across a restart. A thread lives in the hub's memory and is written
  nowhere, which is [what the page promises](#what-the-hub-keeps-said-where-a-reader-can-see-it);
  a hub that kept one on disk would be making a different promise and should say so first.
- Playing an answer aloud; there is no speech service on the hub. The audio element the
  shelves now have is the one this needs, so what is left of it is Piper and a per-voice
  licence review, not a player.
- Asking by speaking. A reader who cannot type has no way in, and `getUserMedia` needs a
  secure context, which is the HTTPS row.
- Any real music or film. Both shelves are proved against a generated fixture; choosing what a
  hub should carry is a licence review per track and a decision about disk, and neither has
  been made.
- A second reader. `llama-server` was given one slot and one question was asked at a time;
  what the second reader sees while the first is being answered is not designed or measured.
- Anything on the hub that installs or supervises the model. The interface takes
  `--model-endpoint` and an operator points it at something.
- A unit and a health-check entry, so a slot whose web service does not start fails.

## What has not been proved

The interface has been served from this development machine and read in a desktop browser at
phone width. It has not been read on a phone, because reaching it the way a reader would
requires the hub's own access point, and an access point is a radio that neither this machine
nor qemu has.

Two things therefore remain claims rather than measurements: that these pages are legible and
usable on an actual phone browser several Android versions behind, and that the captive-portal
behaviour decided above is the behaviour a real phone produces. Both are one row in
[`TASKS.md`](../TASKS.md) under *Blocked on hardware*, and neither should be written down as
working until someone has held the phone.

**A whole-file media response is buffered in memory.** A request with no `Range` on it reads
the artifact into memory before answering, which is what a straight download does and what
nothing this project has served so far made worth thinking about. At 20 kB of fixture it is
invisible; a 225 MB film on a 2 GB Pi is a different fact, and streaming is not built. Ranged
requests read only the range, so a player is unaffected -- it is the download that is untested.

**`/search` has not been run against the archive.** It is built and tested against the demo
pack, whose index is nine chunks and cannot tell anyone what a ten-result search costs when the
posting lists are 49 million chunks long. `make search-page-measure LIBRARY=/library` on the
build machine is what closes that, and until it has been run this page has no measured
latency of its own.
