# Tasks

Living task list for the implementation work behind [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Scope, as of 7 December 2026

The owner cut the project back to five things. Work on these, and on the two pieces a hub
cannot ship without.

1. **Identify the reader's language.** Built on 7 December 2026 for the phone's own setting
   (`Accept-Language`) and for a typed question in a script only one offered language uses.
   The reader's pick always wins. Not built: telling Latin-script languages apart from what
   is typed. A spoken question takes the language Whisper reports when the reader has
   not picked one, once Whisper is running.
   Run in tests only, never on a phone.
2. **A small or large model, chosen by the hardware.** Built as `villagewell-detect`; never run
   on target hardware. Compared on 23 December 2026 (AWS r7g.xlarge, 4 Graviton3 cores, the
   hub's own prompt, eight questions): **Gemma 4 26B-A4B** (14.6 GB) was right where Qwen3 4B
   invented facts and collapsed into repetition in Swahili, and wrote faster (17-19 tokens/s
   against 11-14); Qwen4 35B-A3B (33 GB) was thorough but read three times slower. Chosen by
   the owner the same day and now in `villagewell_detect`: Gemma 4 on boxes with about 32 GB
   (and 24 GB cards), Qwen3 4B below; the CPU ceiling counts what a token reads, not total
   size. Whisper medium from 8 GB, small below (`box_install_voice.sh`). Speeds there are not box speeds;
   the machine's memory is several times faster than an RK3588's. No GPU test: the account's
   G-instance quota is 0 and a raise has been requested.
3. **Books, films and music.** Defined in [`content-packs/`](content-packs/). The films are on
   three shelves since 23 December 2026 (full-length, short, cartoons), best-known first,
   with clean titles and directors; rebuilt on the kept volume without fetching again.
4. **File upload.** Built on 7 December 2026 as a Files shelf: photos, sound, video, PDF and
   text up to 25 MB each, kept under `uploads/` in the library. Everyone on the hub sees every
   file and the page says so. Nobody can delete one from the interface. Run in tests and over
   a loopback socket, never from a phone.
5. **A very simple interface for people new to phones and the internet.** Every page now has
   the front page's look (13 December 2026): a home button and the language pill, a sans
   heading, one pill to type in with one blue button, and a white rounded card for anything
   that can be tapped. Book rows show the title and author only; line numbers are hidden in
   the reading view; the film player fits the screen. The Files tile, the Files page and the
   microphone label are translated in all 58 languages (unreviewed, like the rest). Since
   23 December 2026 the 46 word-only languages have every interface string, not 26 of 99
   (`more_strings.py`, unreviewed); Japanese is written tighter than literal to fit the page
   budgets. Titles, authors and collection descriptions are still in their own language.
   Looked at as 390 px screenshots from headless Chromium on the build machine, against the
   real library, in English, Arabic, Zulu and dark mode. **Never on a phone.** Japanese could
   not be checked there (the machine has no CJK font). Still English everywhere: the
   browser's own "Choose File" button, and the word "hub" in several sentences.
6. **Talking and hearing.** The hub's side is built (7 December 2026): a microphone on the
   front page that opens the phone's recorder, `/listen`, and a player on finished answers.
   **Whisper and Piper first ran on 23 December 2026**, on the AWS build machine, installed by
   `scripts/box_install_voice.sh` onto a machine set up by `setup_box.sh`. A recording posted
   to the box's own service, over HTTP and over HTTPS with the real certificate, opened the
   question page in its language: English, French (from a phone-style video) and Arabic were
   heard word for word, in about 4 s each for a 3-second question (Whisper small, q8_0, 4
   Graviton3 cores). Silence and noise went back to the front page as "didn't hear". The
   model answered and Piper read the answer aloud (30 s of speech in 4.3 s). The questions were
   spoken by Piper, not people, and not on a phone. Only one English voice is licence-cleared,
   so answers are spoken in English only. Found on the way: whisper.cpp's SVE code made it
   2.4x slower, and without voice-activity detection silence was heard as "you".
   **First real iPhone try, the same day** (Safari, the owner's voice, the build machine as the
   box at `box.villagewellproject.org`, reached over the internet rather than its own Wi-Fi):
   the plain page worked, and HTTPS did once a fault was fixed (one silent connection, which
   Safari opens ahead of need, stopped HTTPS for everyone). Found and fixed: the answer's
   player reset every second while the books were searched; the player now a round button;
   "Where this came from" folded; the follow-up box shown before the books are done; the
   reader's chosen language handed to Whisper (Vietnamese "cảm ơn bạn" was heard as
   "command-bun"); the 46 word-only languages now answered in their own language, not English.
   Not fixed: the 4B model named Howard Zinn as the author of *Silent Spring* and defended it
   (its instructions now say to admit a mistake; the model is still small), and a follow-up
   waits 25 s or more on four cores because the conversation is read again each time. Whisper
   small misheard short Vietnamese; medium heard it right in 6.5 s against 2.3 s.
   Tried by the owner on an iPhone on 7 December 2026 (from a test page, not a hub): the
   microphone button opened the **video camera**, not a sound recorder. The hub accepts the
   clip and keeps its sound as a fallback. The owner's direction: a real button. `talk.js` now
   makes a live tap-to-talk microphone on an HTTPS page; it has not been run in a browser.
   **HTTPS is therefore no longer parked.** The hub already serves it when given a
   certificate ([`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#serving-over-https)); what is
   missing is a certificate and a way to renew it on a box with no internet.
   **The domain is `villagewellproject.org`**, bought by the owner on 13 December 2026; every
   box answers as `box.villagewellproject.org` on its own Wi-Fi. `scripts/issue_certificate.sh`
   gets the certificate on a machine with internet. It was run on the AWS build machine on
   13 December 2026: the certificate is in `/library/tls` on the kept volume, **runs out on
   13 March 2027**, and the web tool served the front page with it there (checked with curl
   on the same machine, not from a phone). No box has it.
   Built and run on the build machine the same day (Debian 12, headless Chromium 156, a fake
   microphone, a stand-in for Whisper):
   - **The way from the plain page to the microphone.** A box serving a certificate puts its
     HTTPS address on the microphone button. `talk.js` asks that address for the box's icon
     first; only if it arrives does a tap go to the HTTPS page, which starts listening at
     once. Tap, tap again, and the question page opened. With an HTTPS address that did not
     answer, the plain page stayed as it was. Nothing is redirected.
   - **`scripts/setup_box.sh`**: plain Debian to a box. Run with `WIFI=no`: the web service,
     the firewall rules and the certificate timer came up. **The access point and name
     service part has never run**; there is no machine with a radio. It answers every name
     with the box, which is how `box.villagewellproject.org` resolves offline.
   - **`scripts/box_install_certificate.sh`**: a box takes a newer certificate from a stick
     or, when it happens to be online, from a web address, checks it and restarts the web
     service. Run: installed, refused a certificate for another name, did nothing for one no
     newer, opened a sealed file, and treated "not online" as normal.
   **Renewal, as decided by Claude on the owner's "just make this happen":** certificates are
   issued in one place with `issue_certificate.sh` (`SEAL_WITH=` makes the sealed copy); boxes
   only receive them and never hold the Cloudflare token. **Not done: nothing runs the
   issuing on a schedule or publishes the sealed file anywhere**, so the certificate still
   ends on 13 March 2027 unless someone runs it. Not tried: a phone, Safari, an iPhone's Wi-Fi
   sign-in window (which may not allow the microphone at all).
   The lifetimes: Let's Encrypt certificates last 90 days today, 64 days from
   10 February 2027 and 45 days from 16 February 2028, and no public authority may issue
   longer than 47 days from March 2029. A box that is never online needs a new certificate
   carried to it that often.
   Not tried on Android.
7. **Chat between people on the box.** Added by the owner on 24 December 2026. One shared
   room (`/messages`): typed or spoken, no accounts, names unchecked, everyone sees everything.
   Kept under `messages/` in the library: the newest 1,000. A recording waits for Send, and
   ffmpeg keeps only its sound. The keeper removes messages at `/messages/keeper` with the code
   in `messages/keeper-code.txt`. Run on the AWS build machine in headless Chromium with a fake
   microphone, two phones' worth of pages at once. **Never on a phone or a box.** Words in all
   58 languages, unreviewed. Not built: private messages, which would need accounts.

Also required: the Wi-Fi access point, and a setup script that installs the services on
plain Debian. Both are
rows under [The product UI](#the-product-ui).

**Parked.** The code stays; nobody works on it until the five things above exist:

- LoRa text tier and data-tier mesh sync (`tools/villagewell_mesh`)
- the terminal client shell and its Termux and Linux install notes (`tools/villagewell_client`)
- Quick / Think / Deep Think request admission (`tools/villagewell_runtime`)
- the immutable A/B OS image, slot rollback and USB update bundles (plain Debian and a
  setup script instead; see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md))
- hardware beyond the two reference boxes, and the model API for third-party clients
- reproducible-build proofs
- capture plans and validators for hardware that has not been bought

Rows for parked work further down this file are kept as a record, not as a to-do list.

## Now

Everything here can be picked up today, on a development machine, with no hardware this project
does not already have — **but several rows below no longer *finish* here.** Speaking a question,
hearing an answer and watching somebody use the interface all end on a phone this project does
not own, which is a row under [Blocked on hardware](#blocked-on-hardware). Build here, prove
there, and say which is which in the row, the way the access point already does.

### The product UI

The thing a reader touches, and what all the rest of it is for. There is now a first one:
[`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md) records what it is made of and what the hub
answers when a phone asks whether it can reach the internet, and `tools/villagewell_web` serves
a front page, a library and a reading view. **The front page is the question, the box, four
questions a reader can tap and a language dropdown**, and everything else on it is one line
long: the seven headings a reader used to get past are down to two, and one link goes to the
books. A hub whose main capability is that it will answer you should not open by describing
itself. The dropdown is the only thing that has gone back onto the page, because a reader who
cannot read it cannot use anything else on it — and it is now on every page rather than that one,
so a reader who lands somewhere in a language they cannot read can change it where they are. The
pages have been read in a desktop browser and rendered at 390px, which is how the Arabic layout
was found to be ten thousand pixels wide; none of them has been read on a real phone.
`villagewell-client` remains a terminal shell rather than something to hand a reader.

The whole section is done when a phone with no internet connection, joined to the hub's
network, can open a page and ask a question **in a language its owner reads** — **by speaking
it, if they cannot type it** — receive an answer with citations it can open and read, **hear
that answer read aloud in the same language**, browse the library, and **play a piece of music
and watch a film off the two shelves the navigation has been offering since the day it was
drawn** — with the whole interface served from the hub, no CDN and no web font fetched from
anywhere. Every row below is one part of that sentence, and none of them is done on a
description: each names what has to be served, run or demonstrated before it counts.

**That sentence grew on 23 August 2026, at the owner's direction, and both additions are
corrections rather than new scope.**

The first is the reader. This interface has never had anything but a text box, and the person it is
for may be unable to use one: a first-language keyboard on a cheap Android, in a script they were
taught to read and never to type, held by somebody who has not used a computer before.
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) has named Whisper a default model since the first
draft — *Speech to text — matters enormously for low-literacy users*, which is the table cell
verbatim — and [`docs/LICENSING.md`](docs/LICENSING.md) cleared it on 6 August 2026 as MIT for the
code **and** the weights, which is the rare case where nothing is in the way. Until today nothing
in this file asked for it. A hub only usable by somebody who can type is a hub for the part of this
audience that needs it least.

The second is the shelves. The navigation offers **Ask, Books, Music and Film**, the goal has
always been all four, and only two of them were being built. Music and Film were written here as
*decide whether* rows; the owner decided, so they became build rows — and on 24 August 2026 both
were built. Both shelves serve, both play, and what is on them is a generated fixture, which is
where the remaining work in those two rows is. That leaves the
outward-facing documents behind the navigation: neither [`FUNDING_BRIEF.md`](FUNDING_BRIEF.md),
nor [`PARTNER_BRIEF.md`](PARTNER_BRIEF.md), nor the README's problem statement mentions music
or film anywhere. Three outward-facing documents describing half a project.

These rows are not in dependency order, because they do not all have the same dependency. They
are in **reader order** as of 23 August 2026 — the sentence above, read left to right. Somebody
joins the network, reaches a page, asks it something in whatever way they can manage, gets an
answer they can hear as well as read, and opens what it cited. The rows that gate all of it —
the access point and the names, and the web service in the image — come first, because nothing
below them is reachable by anybody until they exist. The answering rows still wait on the API
row in [Making the hub serve something](#making-the-hub-serve-something); the reading and
browsing rows can still start today against the retrieval and grounded-answer paths `tools/`
already has on a workstation.

**HTTPS moved from the top of this list to the bottom, and that is a recommendation rather than
a decision already taken.** The row is unchanged apart from where it sits. It was first because
it constrained everything; it is last because what remains of it needs a public domain name and
a DNS service that do not exist, while no reader is kept off this hub by the absence of a
padlock and several are kept off it by the absence of a radio. Move it back if the certificate
is wanted before the shelves.

- [ ] WP1/WP4/WP5: Let a reader join the hub and find the page. The Service Set names a Wi-Fi
      access point and nothing builds one, so the first sentence of this section's acceptance
      test — a phone joined to the hub's network — has nothing behind it. A name has to be
      settled too: `docs/CLIENT.md` already tells clients to sync against
      `http://enable-ai-hub.local:8080`, which needs mDNS to be answered by something on the
      hub, and a phone that joins an access point with no internet will raise a captive-portal
      prompt that has to be answered or deliberately left alone. Done when the image carries the
      access point and the name service, both start on a boot the boot test can see, and the
      captive-portal decision is recorded with its reasoning. **The captive-portal half is
      decided and built**: the hub answers the probe every platform sends, so joining the
      network opens the interface by itself, and a device that has seen the front page is
      answered as connected from then on so the phone stops arguing with a network it thinks
      is broken. The reasoning, the per-platform answers and the cost of that choice are in
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#joining-the-hub-and-finding-the-page).
      What is left is the radio and the names: hostapd, a DHCP server that advertises the
      portal in option 114, wildcard DNS, and mDNS for `enable-ai-hub.local`, none of which the
      build installs. Nothing asks the hub anything until those exist. The join itself cannot be proved
      here — an access point is a radio, and neither this machine nor qemu has one — so it is a
      companion row under [Blocked on hardware](#blocked-on-hardware) rather than a condition on
      this one.
- [ ] WP5: Serve the interface from the image, as a service the health check can see. The
      [Service Set](docs/OS_IMAGE.md#service-set) names an OpenAI-compatible API and a retrieval
      service; a hub also has to serve the pages themselves, and nothing in the build installs a
      web service or a unit for one. Done when the image carries the service, the boot test
      fetches the page from the console over the loopback, the health check fails a slot whose
      web service does not start, and a promotion carries the interface into the other slot
      without carrying `/library` with it.
- [ ] WP5: Decide what the interface is made of, and record why. The constraint is unusual
      enough to settle before anything is built: every byte is served by the hub, at read time
      there is no CDN, no font host and no package registry, and the audience includes a phone
      several Android versions behind and an e-ink reader that redraws in seconds. A
      server-rendered page and a JavaScript application are different products under that
      constraint, not two ways to build one. Done when the decision is recorded with its
      reasoning, states what a reader gets when JavaScript is unavailable or broken, and one
      page built the chosen way is served from a workstation on the local network and read on a
      phone browser with the phone's mobile data off. **The decision is recorded** in
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md) — whole pages rendered on the hub, no
      framework and no build step — and `make web-ui-serve` serves those pages on the local
      network. The clause about JavaScript being unavailable was **reversed on 13 August
      2026**: script and images are allowed, the hub still serves every byte of both, and no
      page has been given a scripted-only path yet. A second script joined `ask.js` on 19
      August — `lang.js`, which submits the language picker and removes the button underneath
      it — and it is held to the same rule: the form works without it. What is left is the last
      clause and only that clause: **nobody has read one on a phone.** The pages have now been
      rendered headless at 390px, which found a right-to-left defect in its first minute and is
      still not a device somebody is holding — it uses this Mac's fonts, not an old Android's.
- [ ] WP5: Ask a question and get an answer that cites the library. **Built and run against
      the whole archive, on a real model, with one clause left.** `/ask?q=` returns the
      passages in **30 ms** and the answer when it is ready; a Qwen3-4B on the build machine's
      four CPU cores took **62.6 s** to write one, so the page does not wait for it — it shows
      the citations immediately, carries a `meta refresh` while the model works, and each
      reload costs 2 ms. The ordering is the order of trust: the passages are what the library
      holds and the paragraph is written from them, so the four states with no paragraph — no
      model attached, nothing to cite, the model failed, still working — all leave the reader
      the library rather than an error page. A citation opens the book at its cited lines,
      checked end to end on the archive
      ([`tools/villagewell_web/ask.py`](tools/villagewell_web/ask.py),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#asking-when-finding-is-instant-and-answering-is-not),
      [`measurements/wp5-ask-page/`](measurements/wp5-ask-page/ask-page.md)). **The answer is
      now streamed**: the model is read as it writes, each four-second reload carries the
      answer as far as it has got, and a phone that slept mid-answer collects the words from
      the hub's record instead of starting again — which also covers a model that dies
      halfway, whose half-answer is kept and labelled as one. Streaming does not make the
      first word arrive sooner and the page does not pretend it does: 28.3 s of reading the
      passages into the model comes first, so the wait is two states rather than one, and a
      blank half-minute would be indistinguishable from a broken hub. A citation in the prose
      is now a link to the passage it claims, and only for ids the hub actually retrieved.
      Watched end to end over the public interface on the whole archive: first words between
      the second and third reload, finished at 57 seconds
      ([`tools/villagewell_web/ask.py`](tools/villagewell_web/ask.py),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#the-answer-is-read-from-the-model-as-it-is-written)).
      **The grounded-only rule has now been reversed, on a measurement.** Reading three
      passages into the model cost **25.5 s of the 35 s wait** — 72% of it, with nothing on
      screen — while the same question asked with no passages started writing in about a
      second. A relevance threshold cannot rescue that, because across the archive a good match
      and a useless one score the same: a snake-bite question pulls a Victorian novel at 23.48
      and a splinting question pulls `Backwoods Surgery & Medicine` at 23.82, so any threshold
      between them keeps the wrong one. The only judge is a model that has read the passages,
      and that judgement *is* the 25 seconds — so it cannot sit in front of the first word.
      The hub now answers from the model immediately, labelled *Answered from the model, not
      from a book on this hub*, and appends the grounded answer with its citations underneath
      when it lands. Measured end to end on the archive: **first word under 1 s** against
      25.5 s, answer finished at 13 s, citations at 42 s. A question the library cannot cover
      is no longer refused — it is answered and labelled, and the page says outright that
      nothing on the hub backs it up
      ([`tools/villagewell_web/ask.py`](tools/villagewell_web/ask.py),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#two-answers-and-why-the-models-comes-first)).
      **The answer is now streamed to the reader as well as from the model**: `/ask.js` polls
      `/ask.json` once a second and swaps the answer region, so words appear as they are
      written rather than in four-second jumps. It is held to the rule this project set for
      script in advance — it may improve a page that already works and may never be what makes
      it work — so the `meta refresh` fallback is unchanged, the fragment is rendered by the
      same function that renders the page, and `script-src` moves from `'none'` to `'self'`.
      The origin check now reads served JavaScript for addresses too, because a script is the
      one thing the hub serves that can fetch with no tag in the markup to find
      ([`tools/villagewell_web/assets/ask.js`](tools/villagewell_web/assets/ask.js),
      [`scripts/validate_no_external_origins.py`](scripts/validate_no_external_origins.py)).
      **A model's Markdown is now rendered rather than printed**: headings, numbered steps,
      bullets, bold and inline code come back as a small closed set of tags, escaped line by
      line on the way in, with every inline marker needing its pair so a half-written answer
      never turns bold halfway. Two labels tell the answers apart — *From the model* and
      *From the books on this hub* — replacing a disclaimer sentence over the first of them.
      **Asking is now one conversation with one box.** The answer page carried three forms —
      ask again at the top, follow the hub's answer, follow the books' answer — so every reply
      was a decision about which thread to continue, which is not what anybody means by a
      follow-up; and one of the three could not have worked even in principle, because
      `ask.py` decided on 17 August that a follow-up never searches the books. There is one box
      now, at the end, stuck to the bottom of the screen so somebody who has just read an
      answer does not scroll back past three passages to reply. **The budget went down, which
      it had not done before**: fifteen fewer interface words and four fewer choices on the
      page a reader spends all their time on
      ([`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#one-box-at-the-end-continuing-one-conversation)).
      That fork was looked at at all because of a report — *the enter key isn't even working* —
      against the box at the top, which arrived pre-filled with the question just asked, so
      pressing Enter navigated to the identical address. The key was fine in both Chromium and
      WebKit at 390px; what was broken was handing somebody a control whose obvious use is a
      no-op. **And the page no longer reloads itself on top of the reader.** It hard-reloaded
      every four seconds, with or without JavaScript, for as long as the grounded pass ran —
      minutes, over the whole archive — throwing away whatever had been typed and wherever the
      reader had scrolled. The cause was a false statement in a comment: `ask.js` removed the
      `<meta refresh>` tag and claimed that cancelled the pending reload, and it does not, so
      the scriptless fallback was running for everybody, invisibly, with the tag gone from the
      DOM every time anybody looked. The tag is emitted inside `<noscript>` now, which browsers
      honour at parse time, and the fallback itself backs off from four seconds to twenty once
      there is an answer on the page to interrupt
      ([`tools/villagewell_web/assets/ask.js`](tools/villagewell_web/assets/ask.js),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#the-fallback-ran-for-everybody-invisibly-for-two-days)).
      What is left is the phone: nothing has been read on one.
- [ ] WP3/WP5: Let a reader ask by speaking, because a text box is the wrong question to put
      in front of this reader. **Nothing exists, and nothing in this file had asked for it until
      23 August 2026.** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) has named Whisper
      small/base via whisper.cpp a default model since the first draft, and says why in the table
      itself — *Speech to text — matters enormously for low-literacy users* — while
      [`docs/LICENSING.md`](docs/LICENSING.md) passed both the runtime and the weights on 6
      August 2026 under MIT, which is the unusual case where the licence work finished before the
      product work started. The [Service Set](docs/OS_IMAGE.md#service-set) even names "related
      speech services" in its model supervisor line. There is no service, no unit, no control on
      any page and no measurement.
      Three things have to be decided rather than assumed, and each is where this gets hard.
      **A phone's microphone is not reachable from a page served over plain HTTP**: `getUserMedia`
      is gated behind a secure context in every current browser, so this row and the HTTPS row at
      the bottom of this list share one problem, and a hub reached at
      `http://enable-ai-hub.local:8080` has neither a certificate nor an exemption. Recording
      through `<input type="file" accept="audio/*" capture>` is the fallback that survives an
      insecure context, and whether it works on the Android versions this project targets is a
      measurement nobody has taken. **Whisper is not free on this hardware**: the 62.6 s a 4B took
      to write one answer on four CPU cores is the warning, and what a Pi 5 costs to transcribe
      thirty seconds of speech *before generation starts* is a number this project does not have.
      **And the languages are the same trap as the answer languages**: Whisper's error rate in
      Kiswahili, Bengali or Urdu is not its rate in English, and a hub that mishears a question
      answers a different one fluently.
      Done when a page on the hub takes a spoken question in at least English and one
      non-Latin-script target language, **the transcription is shown to the reader before it is
      asked**, so a misheard question can be corrected rather than answered, the time to
      transcription is recorded as a measurement naming the machine it was taken on, and the whole
      path works on a phone joined to a hub with no internet.
- [ ] WP3/WP5: Play the answer aloud, in the language it was written in. **Moved up this list
      on 23 August 2026, and as the row stood it would have shipped a hub that speaks to English
      readers only.** [`docs/TTS.md`](docs/TTS.md) is a reviewed voice decision and a local
      benchmark: Piper is the runtime, `en_US-ljspeech-medium` is the one voice whose
      `MODEL_CARD` anyone has read, and that review deliberately refuses to let other voices
      inherit its verdict — correctly, since the `lessac` voices failed the same test on a
      research-only licence. Against that, the interface now offers **fifty-eight languages**,
      and the doc itself notes Piper supports thirty-five. One reviewed English voice behind a
      fifty-eight-language interface is the mistake this project already made and reversed once,
      in the closed row below where a model's weak languages were deciding which readers got an
      interface. It is worse here: for a reader who cannot read the answer, hearing it is not a
      convenience.
      **The player half is done**, as of 24 August 2026: the music shelf needed the same audio
      element and built it, so what is left of this row is Piper, a per-voice licence review and
      a service — not a way to put a sound on a page. There is still no speech service on the
      hub.
      Done when the image carries Piper and the reviewed `en_US-ljspeech-medium` voice with its
      licence text, **a per-voice `MODEL_CARD` review has been run for the languages this hub is
      most for and recorded per voice the way the English one was**, a page can play an answer on
      a phone with no network, the time to first audio is recorded as a measurement naming the
      machine it was taken on, and the build ships the GPL-3.0 source offer that shipping Piper
      obliges.
- [ ] WP5: Say what the hub is answering from in the documents, not only on the page. **The
      two-answers change made a sentence in [`PARTNER_BRIEF.md`](PARTNER_BRIEF.md) false, and it
      is the sentence a partner uses to decide whether to put this in front of children.** It
      reads: *There is no content filter today. Choosing the library is currently the main
      control a site has over what the assistant draws on.* That was true while every answer was
      grounded in the library and refused when the library could not cover the question. It
      stopped being true when the hub began answering from the model first, before a passage is
      read, for every question — which was the right decision, was made on a measurement, and is
      labelled honestly *on the page* as *From the model*. The other half was not done: the
      partner who owns the hub is still being told the library is their control, and the library
      no longer governs the first thing a reader reads.
      This is not a request to reverse the change or to build a filter; the brief's position that
      there is no filter is a defensible one to publish. It is that a brief which *overstates* a
      partner's control is worse than one that says plainly there is none. Done when the brief
      says what the two answers are and which of them the library governs, and the same
      correction is made everywhere else the claim appears.
- [ ] WP5: Let a reader search the books themselves. **Built, and not yet run at archive
      scale.** `/search?q=` is the same index, the same planner and the same citation links
      `/ask` uses, with the model taken out of the path entirely: nothing is generated, nothing
      is filed and nothing is waited for, so the passages are found and rendered in the same
      request. It shows **ten** passages rather than the three that fit in a 4B model's prompt,
      because a page offering three of 49 million chunks reads as a broken search rather than a
      selective one. The words the hub searched for are on the page, and so are both of the ways a word disappears: the ordinary
      English `index_tokens` removes before the planner ever runs, and the terms the planner
      sets aside as too common *in this library*. Which rung answered is said too — *every
      passage below has all of them* against *only 1 passage has all of the words, so this also
      shows passages with any one of them* — because a reader shown the widened set as though
      it were the strict one concludes the library is worse than it is. The box is on
      `/library` and under an answer and deliberately **not** on the front page, which was
      reduced to the question and nothing else on 17 August
      ([`tools/villagewell_web/pages.py`](tools/villagewell_web/pages.py),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#searching-the-books-with-the-reader-holding-the-words),
      [`docs/RETRIEVAL.md`](docs/RETRIEVAL.md#the-plan-is-something-a-reader-can-be-shown)).
      **The page is now in the reader's language too**, as of 23 August 2026 — it was the
      last English page on the hub, left until last on purpose and no longer left. Its four
      states are all measured, where only the page of hits had ever been rendered by anything,
      and the two sentences that could not be translated as they stood were rewritten in
      English first: a count line assembled out of two fragments in English word order, and an
      advice line whose example was two English medical words
      ([`tools/villagewell_web/words.py`](tools/villagewell_web/words.py),
      [`measurements/wp5-reader-path/`](measurements/wp5-reader-path/reader-path.md)).
      What is left is the two things a fixture cannot show. **Nothing has been searched at
      archive scale from the page**: every number in this row's design comes from the 22 ms
      retrieval measured under `/ask`, and a ten-result search that widens through every rung
      is a different query plan from a three-result one, so it has to be run on the build
      machine against the 16.96 GB index and recorded. And nothing has been read on a phone.
- [ ] WP5: Put the interface into the reader's language. **Fifty-eight languages, on every
      page, and now looked at.** A dropdown, added 19 August at the owner's
      direction, first offered twelve languages — English, Español, Français, Português, العربية,
      हिन्दी, বাংলা, 中文, Русский, Kiswahili, Bahasa Indonesia, اردو — each named in its own
      script, because a reader who cannot read the interface cannot read *Arabic* written in
      English either. Picking one changes the question the page asks, the hint and button under
      the box, the four questions a reader can tap, the shelves in the navigation and the skip
      link, and sets `lang` and `dir` on the document, so Arabic and Urdu lay out right to
      left; the stylesheet carries a logical property beside every physical one so an old
      browser that knows neither `padding-inline-start` nor right-to-left still renders what it
      rendered before. The choice lives in `?lang=` and nowhere else — no cookie, no session —
      so every internal link carries it and every form carries it as a hidden field, and a
      `lang` nobody recognises is answered in English rather than with an error. The dropdown
      is a plain GET form with a button: a `<select>` that needs a script to submit itself
      would be the one control here a reader without scripting could not use, and
      [`lang.js`](tools/villagewell_web/assets/lang.js) is layered on top of that rather than
      under it — picking a language submits, and the button is *removed* rather than hidden,
      because a hidden button is still in the accessibility tree
      ([`tools/villagewell_web/words.py`](tools/villagewell_web/words.py),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#the-reader-picks-the-language-and-the-interface-changes-words)).
      **Twelve became fifty-eight on 19 August 2026, and the reasoning that held it at twelve
      was wrong twice over.** Reading the interface and having the model write prose are
      different promises, and they had been conflated: the model was measured writing badly in
      Kiswahili and the conclusion drawn was that the hub should not offer Kiswahili, which
      punishes a reader for a limitation in a subsystem they were not asking to use. Somebody
      with a Kiswahili interface can navigate, search, open a title and read it; somebody
      without one cannot use the hub at all. The font argument was lazy too — stock Android and
      iOS render Devanagari, Bengali, Tamil, Telugu, Kannada, Malayalam, Sinhala, Thai, Khmer,
      Burmese, Ethiopic, Arabic, Hebrew, CJK and Hangul with nothing downloaded, and a handful
      of genuinely rare scripts had been generalised into a blanket blocker. So: two tiers.
      `words.STRINGS` keeps the whole interface in twelve; `more_languages.CORE` carries the
      words a reader touches — navigation, the question, the box, the button, the four
      examples, the two answer labels — in forty-six more, with English underneath for anything
      missing. Every language record now carries its **measured** answer capability, and where
      this hub has not been measured to write well the answer page says so over the answer: it
      can still find books ([`tools/villagewell_web/more_languages.py`](tools/villagewell_web/more_languages.py),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#fifty-eight-languages-in-two-tiers-each-named-in-its-own-script)).
      **The picker is on every page**, as of the same day. It was on the front page alone, and
      the reason written into the code was that a GET form on a page whose address carries a
      question would throw that question away — *unless it carried a copy of every parameter
      the page arrived with*. That last clause was the answer rather than the objection: the
      parameters are in the request and copying them into hidden fields is four lines. Until
      somebody wrote them, a reader who landed on an answer, a book or a search in a language
      they could not read had to find their way back to the front page and start over, in a
      language they could not read.
      **Every page a reader can reach is now translated**, `/search` included as of 23 August
      2026: the front page, the sentence that reaches a reader before it in the phone's
      sign-in window, `/ask` in all nine states it can be reached in, `/library`, the reading
      view down to its licence field labels, the not-found page, and `/search` in all four of
      its states. That is not a reading of the source, it is
      [measured](measurements/wp5-reader-path/reader-path.md) — every page rendered in English
      and in Kiswahili and compared run by run, because a sentence identical in two languages
      that share no vocabulary is one still sitting in the markup. **322 of 516 interface words
      on the path were English whatever a reader picked on 19 August; it is now 0 of 946.**
      `make reader-path-check` fails if one comes back, and there is no page left exempt from
      it.
      Two sentences on `/search` were rewritten in English rather than translated, both because
      they could not survive translation as they stood: the count line was assembled from
      *Only 3 passages has all of* plus *the words, so this also shows…*, one sentence built
      from two fragments in English word order, and the no-results advice ended *so `lockjaw`
      finds what `tetanus prophylaxis` may not* — two English medical words whose equivalent
      pair in Bengali is authorship rather than translation, and where being wrong teaches a
      reader the wrong word for a disease.
      The strings also moved into one row per sentence with its renderings under it, rather
      than one dictionary per language, because the next thing that has to happen to them is
      that somebody reads each one in a language they speak.
      **They have now been rendered, and the first minute of it found a defect every check
      here had passed over.** The skip link was hidden with `left: -9999px`, which is the usual
      trick and is wrong in a right-to-left document: the inline start is the right edge, so an
      element pushed 9999px left creates ten thousand pixels of scrollable page. In Arabic at
      390px the whole interface was a narrow strip down the right of a **20,778-pixel-wide**
      document. It cost nothing in English, which is why nothing found it — the tests assert on
      markup, the origin check parses documents and the budget counts words, three true
      statements about a page nobody had looked at
      ([`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#rendering-it-is-a-check-nothing-else-replaces)).
      What is left is two things. **No translation has been read by anyone
      who speaks the language**; they are written to be plain rather than clever and that is
      not the same as being right, and with the second tier there are now several hundred of
      them. And **no page in any of these languages has been read on a real phone** — a
      headless browser at 390px is not a device somebody is holding, and it renders whatever
      fonts this Mac has rather than whatever an old Android has. Done when every page a
      reader can reach is in the language they picked, each language has been read by somebody
      who speaks it, and a non-Latin and a right-to-left page have been read on a real phone.
- [x] WP5: Answer in the language the question was asked in. **Built 19 August 2026, and the
      measurement is bad news.** Both system prompts now carry the reader's language, the
      language is part of the record key so two readers who chose differently do not share one
      written answer, and the library's *we have nothing on this* is an exact
      `INSUFFICIENT_SOURCES` token rather than an English sentence a model translates along
      with everything else. English adds no instruction, being what the prompts were measured
      in. Asked on the build machine against the whole archive with `Qwen3-4B-Q4_K_M`:
      **English, Spanish and Arabic come back correct; Kiswahili collapses into a repetition
      loop at a 0.12 unique-word ratio; Hindi, Urdu and Bengali come back fluent and wrong** —
      the Hindi answer says boiling removes impurities *like soil or space*
      ([`measurements/wp5-answer-language/`](measurements/wp5-answer-language/answer-language.md)).
      The plumbing is not implicated: the three that work take the same path and the same
      instruction. It is a 4B model at Q4 with weak coverage of exactly the languages these
      hubs are for. What is left is the decision that follows, below.
- [x] WP5: Stop the model's weakness deciding who gets an interface. **This row asked for the
      wrong thing and the answer is a reversal of it.** It was written as *stop offering
      languages this hub cannot answer in*, with a Done clause reading "a hub cannot offer a
      language it has not been measured to answer in" — and that clause is the error. Putting a
      language in the dropdown is two promises, not one: that a reader can *read* the interface,
      and that the model can *write* prose. Withholding the first because the second is weak
      punishes somebody for a limitation in a subsystem they were not asking to use. A reader
      with a Kiswahili interface can navigate, search the books, open a title and read it; a
      reader without one cannot use the hub at all.
      **So both promises are now kept separately rather than one refused.** Every language
      record carries the answer capability this hub was measured at — `measured`, `poor` or
      `untested`, from
      [`measurements/wp5-answer-language/`](measurements/wp5-answer-language/answer-language.md) —
      and where this hub has not been measured to write well, the answer page says so over the
      answer: *This hub has not been checked for writing in this language. It can still find
      books for you.* A smaller promise, kept, instead of a bigger one implied and broken. The
      interface went the other way at the same time, from twelve languages to fifty-eight
      ([`tools/villagewell_web/words.py`](tools/villagewell_web/words.py),
      [`tools/villagewell_web/more_languages.py`](tools/villagewell_web/more_languages.py),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#both-promises-are-now-kept-rather-than-one-refused)).
      Fluent and wrong is still the worst of the model's failures and the label above it is
      still not a fix for it; what changed is that it is no longer treated as a reason to shut
      a reader out. The three ways out the original row listed — a larger or differently-trained
      model, a recorded per-language capability, books-only for the weak languages — are still
      the three, and the second is the one that got built. Forty-six of the fifty-eight are
      `untested` and the page says `untested` rather than implying anything, which is the
      remaining honest gap: measuring them is the answer-language row's work, not this one's.
- [ ] WP2/WP5: Measure the model in the languages this hub is for, and pick one on the result.
      **The two closed rows above ended the honest way — the hub says `untested` where it is
      untested — and closing them honestly did not make the finding go away.** On the build machine
      against the whole archive, `Qwen3-4B-Q4_K_M` came back correct in English, Spanish and
      Arabic; collapsed into a repetition loop in Kiswahili at a 0.12 unique-word ratio; and came
      back **fluent and wrong** in Hindi, Urdu and Bengali, one answer explaining that boiling
      water removes impurities *like soil or space*
      ([`measurements/wp5-answer-language/`](measurements/wp5-answer-language/answer-language.md)).
      Those are not incidental languages. Hindi, Bengali, Urdu and Kiswahili are four of the
      largest first languages in exactly the places a hub is meant to go, and **forty-six of the
      fifty-eight the interface offers have never been measured at all**. Fluent and wrong is the
      worst failure a small model has, and a label above it is a disclosure rather than a fix. The
      reversal row listed three ways out of this and named the one that got built. The first of the
      three has never been tried: **the model is a choice, not a constant.** Qwen3 at 8B, and
      anything else that passes [`docs/LICENSING.md`](docs/LICENSING.md), are one file swap on a
      hub that already picks its own backend, and the difference between them in Bengali is unknown
      because nobody has asked. It is also the row that decides how much memory a hub tier has to
      have, so it belongs in front of the hardware purchases rather than behind them.
      **This is the one row in this file where a rented cloud GPU is the right tool rather than a
      shortcut around the honest measurement**, checked 4 September 2026. Everything WP2 measures
      is *how fast a particular cheap card is*, and [`TOBUY.md`](TOBUY.md) rules cloud GPUs out
      for exactly that reason — they prove nothing about a second-hand P40. This row measures
      something else: **what a model writes**, which is a property of the weights and not of the
      machine running them. A wrong Hindi answer is wrong on a datacentre H100 and on a Pi 5. So
      the constraint that makes WP2 wait for hardware does not apply here, and the thing standing
      in the way is that the build machine's four CPU cores take 62 seconds an answer — which is
      why forty-six languages times several candidate models has never been attempted. Rented GPU
      time turns that from a week into an afternoon, and the resulting table is still honest,
      because the number in it is a judgement about language and not a throughput figure. What
      must not follow it onto a rented card is the throughput half: a tokens-per-second number
      taken there is a design target, not a measurement, and the table has to keep the two
      apart.
      Done when the twelve fully-translated languages have a measured answer-quality row per
      candidate model, on the same questions and the same archive, the default model for each
      tier is chosen against that table rather than against English, and the remaining forty-six
      are either measured or still say `untested` for a reason somebody wrote down.
- [ ] WP5: Hold the interface to as little as it can be, and make that a check rather than a
      habit. **Built on 19 August 2026, and it has already refused things.** Every page a
      reader can reach is counted in every language the hub offers —
      [`scripts/measure_reader_path.py`](scripts/measure_reader_path.py) — and
      [`scripts/validate_reader_path.py`](scripts/validate_reader_path.py) fails one that has
      grown past what it was measured at, the way
      [`scripts/validate_no_external_origins.py`](scripts/validate_no_external_origins.py)
      fails a page that reaches for the internet. `make reader-path-check`. Two numbers per
      page, interface words and choices, and what a reader *came for* is deliberately not
      counted, so the budget cannot create pressure to cut an answer; the seam is in the markup
      and `class="packname"`, `class="booktitle"` and `class="byline"` were added for it. The
      ceiling is set on English **and** on the worst language, which was found by trying only
      the second: Chinese is counted by character and runs a third high, and a ceiling generous
      enough for it let twenty-one English words onto the front page unnoticed. The first thing
      the budget refused was a translation — `lines 3-7` under every citation, which turned out
      not to deserve one — and it also took out the lede over the ask box, a clause explaining
      a link, and the seventeen licence labels that sat under every book
      ([`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#what-a-reader-has-to-get-through-and-the-ceiling-on-it),
      [`measurements/wp5-reader-path/`](measurements/wp5-reader-path/reader-path.md)).
      **The budget was also wrong once, and the correction is worth more than the numbers it
      changed.** It counted every `<option>` in the language picker as a word on the page and a
      decision in front of the reader. A collapsed `<select>` shows one value until somebody
      opens it. Counting fifty-eight of them made the picker the most expensive thing on the
      hub and put pressure on exactly the wrong lever — *offer fewer languages* — to satisfy a
      check whose whole purpose is protecting readers. A select counts once now and its options
      for nothing, and the front page went from 77 interface words to 63. The worst language
      also changed with the pool: it was Chinese out of twelve and is Japanese out of
      fifty-eight, which is denser still, and no page got wordier to cause it.
      What is left is two things. **The ceilings are numbers, not judgements**: each is what its
      page cost the day it was measured, and nobody has said what a page *should* cost to a
      reader who has never used an interface — that answer comes from watching one, which has
      not happened. And **the check only guards a page some state renders**, which is its weak
      point rather than the counting: two strings were English in every language purely
      because nothing had ever rendered the state that shows them, including the very first
      sentence a reader meets in the phone's sign-in window — and the same thing was true again
      on 23 August of three of `/search`'s four states, which nothing had rendered either. The
      count is now 18 pages rather than 15. Each addition is a state somebody thought of; the
      weak point is the states nobody has. Done when a page has been read by
      somebody who has not used an interface before and the ceilings have been revised, or kept,
      against what that showed.
- [ ] WP5: Watch somebody who has never used an interface use this one. **Every row in this
      section ends in the same missing clause: nobody has read any of this on a phone, and nobody
      who is not already fluent in interfaces has read it at all.** The pages have been rendered
      headless at 390px, which found a right-to-left defect in its first minute and is still a
      Mac's fonts rather than an old Android's. The word budget says the same thing about itself
      — its ceilings are
      [what each page cost the day it was measured](docs/WEB_INTERFACE.md#what-a-reader-has-to-get-through-and-the-ceiling-on-it),
      not what a page *should* cost somebody who has never used one. Four rows in this section
      carry that as a trailing caveat. It is not a caveat. For this audience it is the acceptance
      test, and it is the only thing here that cannot be built, only done.
      What makes it a task rather than a wish is that it needs a protocol, and the protocol can be
      written today: which questions somebody is asked to attempt, what is recorded, what counts
      as a failure of the interface rather than of the person, and the standing rule that a reader
      who cannot do something is evidence about the page. **The five things worth watching for are
      already named by the work above** — whether the box is understood as a question rather than
      a search, whether the four tappable questions read as examples or as the only four things
      the hub knows, whether the two answers are told apart, whether a citation is understood as
      something openable at all, and whether the language picker can be found by somebody who
      cannot read the page it sits on.
      Done when at least three people who have not used an interface before have used this one on
      a real phone in a language they read — the phone is bought under
      [Blocked on hardware](#blocked-on-hardware) — what they could not do is recorded with the
      phone and the browser named, and the reader-path ceilings have been revised or kept against
      what that showed rather than against the day they were taken.
- [ ] WP5: Browse the library, and open what an answer cited. One reader view over `/library`,
      entered either from a citation or from the pack list.
      [`docs/RETRIEVAL.md`](docs/RETRIEVAL.md) already returns `citation.open` as a path and
      line span — `content/example-public-domain-reader.md#L9-L13` — which is an anchor with
      nothing yet able to open it. The licence side is an obligation rather than a decoration:
      [`docs/CONTENT_PACKS.md`](docs/CONTENT_PACKS.md) requires per-title provenance and licence
      in the manifest, and a reader has to be able to see, for the thing they are reading, where
      it came from and what it is licensed under. Done when a citation from an answer opens the
      source document at the cited lines, the pack list and its titles are browsable without
      asking a question first, and each title shows its recorded provenance and licence. **Two
      of the three are built**: `/library` lists every pack and title on the hub, and a title
      page shows its provenance and licence records above its text, with the upstream address
      printed as text rather than as a link a reader on a hub with no internet cannot follow.
      The reading view already keeps the line numbers the citation format is written against,
      so `?lines=L9-L13` marks the cited passage. The first clause waits on the answer path,
      because nothing yet produces a citation to follow.
- [ ] WP5: Serve a long book as something a phone can open. The reading view renders a whole
      title as one page, which is 214 kB for `Alice's Adventures in Wonderland` and **4.2 MB
      for `War and Peace`** — measured off the running interface. The hub sends it in 50 ms
      over loopback; an old Android phone parsing four megabytes of HTML is the part nobody has
      watched. Done when a long title is paginated or streamed by chapter, a citation still
      opens at its cited lines across whatever boundary that introduces, and the served size of
      the largest title in the starter pack is recorded on a real phone.
- [ ] WP5: Let a reader choose Quick, Think or Deep Think, and say what the hub decided.
      [`docs/REQUEST_MODES.md`](docs/REQUEST_MODES.md) settles the contract and says outright
      that its five feedback strings are not the final UI copy — accepted as requested, accepted
      with a smaller model, accepted as a cheaper mode, rejected for memory, rejected for queue
      length. Turning those into something a reader understands is the product work, and a
      downgrade a reader is never told about is worse than a rejection they are. Done when the
      three modes are selectable, each of the five admission outcomes has reader-facing copy,
      and a rejected request says what would make it succeed rather than only that it failed.
- [ ] WP5: Finish HTTPS by putting a real certificate through it. **The serving path is built
      and verified; the certificate is not.** The interface serves HTTPS wherever
      `fullchain.pem` and `privkey.pem` are present and HTTP always, with no redirect between
      them — verified on the build machine against the whole archive: TLS 1.3 negotiated,
      TLS 1.1 refused, a question answered over HTTPS in 0.056 s, and `/generate_204` still
      answering 204 unredirected, because a portal that intercepts HTTPS is indistinguishable
      from an attacker. It is `ssl` from the standard library and no new dependency, because
      the hub consumes certificates and never speaks ACME
      ([`tools/villagewell_web/tls.py`](tools/villagewell_web/tls.py),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#serving-over-https)).
      What is left is everything that needs a domain: **no Let's Encrypt certificate has been
      issued or served.** DNS-01 is the only challenge type that works — no CA issues for
      `.local` or private addresses, and neither HTTP-01 nor TLS-ALPN-01 can reach a hub — so
      this needs a real domain name, resolved locally to the hub's own address by a DNS service
      that does not exist yet either. Done when a certificate obtained by DNS-01 is served by a
      hub, a phone gets a padlock rather than an interstitial, and the ninety-day renewal has
      been carried to a hub in an update bundle at least once, because a certificate that
      expires in the field produces the same warning as no certificate.

### Making the hub serve something

Nothing in the image serves anything yet. A booted hub carries a kernel, systemd, Python, the
first-boot health check and the update service; the five other entries in the
[Service Set](docs/OS_IMAGE.md#service-set) do not exist. The access point among them belongs
to the section above, because a reader who cannot join the hub has no way to reach anything
these rows produce. The rest are here, in dependency order — the API has nothing to retrieve
until the library is on the hub, and the UI above has nothing to talk to until the API is.

**The sizing row moved to the front of this list on 23 August 2026**, because it turned out to
sit under every other row rather than beside them: a hub whose `/library` cannot hold the model
it ships with cannot serve books, music, film, a voice or a transcriber either, and no amount of
deciding what a shelf should contain gets around it.

- [ ] WP1/WP5: Size a hub for what it is actually supposed to carry. **Decided and implemented
      on 24 August 2026; what is left is booting it.** The numbers stopped being arguable. A hub's whole disk
      image is **4096 MiB**, of which `/library` is **512 MiB**
      ([`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py)), and
      [`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#image-layout) puts *content packs, search indexes,
      model files and TTS voices* inside it. Measured against that, **the model alone does not
      fit**: `Qwen3-4B-Q4_K_M.gguf` is 2,497,280,256 bytes
      ([`docs/MEASUREMENTS.md`](docs/MEASUREMENTS.md)), which is **4.65× the entire `/library`** —
      512 MiB is 536,870,912 bytes — and 58% of the whole disk image. The Gutenberg pack is 38.85
      GB with a 16.96 GB index; a Piper voice, a Whisper model, a music shelf and a film shelf are
      all still to come and none of them has anywhere to go either. **512 MiB is not too small for
      the archive. It is too small for a hub that answers one question.** That is worth saying
      plainly because it means the layout was never sized against a measurement — it was sized
      before there was one, and nothing since has checked it.
      So this is a product question rather than a storage one, and it now has three parts instead
      of one. **What a hub carries**: a curated few thousand titles chosen for a place, or the
      whole archive on a disk sized for it — and the query planning that made the archive
      searchable would not have been needed at a few thousand books, which answered in 23 ms
      before any of it existed. **What the floor is**: the smallest hub that still works is a
      model, a voice, a transcriber and an index, and nobody has added those four up. **What the
      shelves add**: music is ~40 MB and film is ~225 MB an hour, so the two rows below have to
      be sized here rather than argued about there.
      **The answer was that the question was wrong.** It looked like *how big should `/library`
      be*, and it is not a storage question at all: an image is a flash artifact and a hub's disk
      is the truth. [`docs/HARDWARE.md`](docs/HARDWARE.md) has said since it was written that a
      Hub A carries **1–2 TB of NVMe** and, in the same table cell, that *the content library,
      not the model, sets this*. The intent had been recorded all along; nothing joined it to the
      image, so a hub flashed onto a terabyte had a 512 MiB library and 996 GiB it could not
      reach.
      So the root slots stay small on purpose — an update bundle carries a whole root slot and
      the update service already spends 94 seconds hashing 1.5 GiB of one — and `/library`
      becomes a **seed** rather than a size, grown to fill its disk on the first boot by
      [`scripts/hub_grow_library.py`](scripts/hub_grow_library.py), installed into the image and
      ordered before the mount. Three parts of that are traps somebody hits: **the GPT backup
      header sits at the end of the image, not the end of the disk**, and has to be relocated
      before anything can extend past it; **growth is decided by geometry rather than a marker
      file**, which is what makes it idempotent — a marker would have to live on `/state`, a
      partition it runs before trusting; and **the filesystem is extended last**, so a power cut
      mid-way leaves a large partition holding a small filesystem, which is a hub that grows on
      its next boot rather than a broken one. **Failing to grow is not a rollback trigger** and
      the design says so outright, because the other slot is on the same disk with the same
      geometry and the instinct here is otherwise
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#sizing-a-hubs-disk)).
      Two things are answered on the way. **`/library` may be a different disk entirely** and
      needs no code for it: the mount is by `LABEL=library`, so a hub whose library is a second
      NVMe mounts it unchanged and growth simply does not apply. And **the guard this row asked
      for cannot fire.** It was written as *refuse an image whose `/library` cannot hold the
      model it ships with*, and the image ships no model — models arrive in packs, by the same
      design that stops an OS rollback deleting the library — so that check would pass forever.
      The guard that can fire belongs to the pack-install row below: refuse a pack larger than
      the mounted `/library`.
      What is left is the proof. **Nothing has been booted.** Seventeen tests cover the decision
      and the command sequence against a fake disk, which is not the same as a kernel finding a
      grown partition; that needs the image rebuilt on a Linux host and booted under qemu with
      its disk resized underneath it, twice, to show the second boot does nothing. Done when
      that run is recorded the way the other boot tests are. **The product question this row was
      standing in front of is now free of it**: whether a hub carries a curated few thousand
      titles or the whole 38.85 GB archive is a choice about what a place needs, not about what
      fits.
- [ ] WP1/WP2: Put a model service and the OpenAI-compatible API into the image. `tools/` has a
      working selector and admission path, and `docs/REQUEST_MODES.md` has the request contract,
      but the build installs none of it and the image has no llama.cpp. Until something serves,
      the rollback trigger "required services fail before the first health mark" has no services
      to observe, and the health check's step 4 list stays prose. Done when a booted hub answers
      a `/v1/chat/completions` request over the local network, the boot test proves it from the
      console, and the health check fails a slot whose model service does not start.
- [ ] WP1/WP3: Fetch the whole archive, on the machine that can hold it. **Two of the three
      clauses are done.** The archive is on `vol-0e6ef9e4df05d279e`: 77,597 of 77,883 works,
      30.7 GB against the published 30.4 GB, fetched in **208 seconds** once the mirror was
      measured rather than assumed — ibiblio is 40× aleph and serves byte-identical files. It is
      packed and indexed: 59,585 titles, 49,031,013 chunks, a 17 GB index at 0.78× the text,
      117 minutes end to end. **The refusal rate against the whole archive is 23.2%**, not the
      17.5% the oldest two hundred files suggested, and 98.4% of it is one guard
      ([`measurements/wp3-gutenberg-full-archive/`](measurements/wp3-gutenberg-full-archive/),
      [`docs/MEASUREMENTS.md`](docs/MEASUREMENTS.md#the-whole-archive-actually-fetched)). What is
      left is the last clause: nothing is installed on a hub, which needs the `/library` layout
      row below, because 512 MiB does not hold 38 GB. The two rows underneath this one are what
      the run turned up on the way.
- [ ] WP3: Recover the 26% of the library the stripper is throwing away. **Built and measured
      against real mirror data; the rebuild is what is left.** The guard was right and this was
      stripping work, so the fix is three rules for the three recorded variants — the
      `End of Project Gutenberg's <title>, by <author>` closing line, the
      `Note: Project Gutenberg also has an HTML version` note, and the `E-text prepared by …`
      production credit above it. **Every rule is anchored to a position rather than to a
      phrase**: the run of paragraphs the body opens with, or the single paragraph it ends
      with, and nowhere else. That is the direction-of-risk decision made in code — the same
      three phrases in the middle of a book are left where they are and the title is refused,
      because a stripper that removes too little names the title it refused and one that removes
      too much silently edits a book under a licence record saying nothing was edited. Over a
      331-work sample spanning the whole archive — which reproduces the archive's own rate,
      22.7% against 23.2% — the refusal rate goes to **1.2%**, and the four titles left are
      books that genuinely name Project Gutenberg in their text. The safety side is measured
      rather than asserted: the largest block any rule removed from any book is **301 bytes**,
      259 bodies that matched no rule came back **byte-identical**, and in every body that was
      edited the text kept is a **contiguous run of the original's own lines**
      ([`scripts/build_gutenberg_content_pack.py`](scripts/build_gutenberg_content_pack.py),
      [`scripts/measure_gutenberg_refusals.py`](scripts/measure_gutenberg_refusals.py),
      `make gutenberg-refusal-census`,
      [`docs/CONTENT_PACKS.md`](docs/CONTENT_PACKS.md#the-boilerplate-inside-the-markers),
      [`measurements/wp3-boilerplate-recovery/`](measurements/wp3-boilerplate-recovery/boilerplate-recovery.md)).
      One thing the sample puts in doubt in the record above: the production credit is counted
      there at ~400 against ~2,990 HTML notes, but six of the seven works here carrying a note
      carry a credit above it, so recognising only the two variants this row names would have
      recovered one of those seven. That grouping was done by hand and cannot be re-run; the
      rebuild's census settles it. What is left is the last clause —
      **the archive has not been rebuilt**, so the archive-wide refusal rate after the fix is
      still the sample's estimate rather than a measurement over the same 77,597 works.
- [ ] WP3: Build the music shelf, Golden-Record-shaped. **The shelf is built and serves; what
      is on it is a fixture.** The owner named music as one of this project's four goals on 23
      August 2026, so the fork in this row closed, and on 24 August `/music` stopped being a page
      saying the hub has none. The part that turned out to be small is worth recording: **the
      manifest format already spoke audio.** `kind` in
      [`content-pack-manifest.schema.json`](schemas/content-pack-manifest.schema.json) has
      carried `audio` and `video` since the schema was written, with the same per-title
      provenance and licence records as a book, and nothing had ever read them — so a hub could
      have held a recording, listed it among the books, offered a reader a page saying it could
      not open it, and still shown an empty Music shelf. One field decides now, and a recording
      gets the same page a book gets with a player where the prose would be
      ([`tools/villagewell_web/library.py`](tools/villagewell_web/library.py),
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#music-and-film-which-the-navigation-had-been-offering-since-the-day-it-was-drawn)).
      **Range requests are the part that is a requirement rather than polish**: a browser opens
      with `Range: bytes=0-1` to find out whether it can seek, and an element served by a hub
      that answers 200 refuses to play on iOS Safari rather than degrading to a download. It is
      also what makes a film usable on one Wi-Fi radio at all. Single ranges, suffix ranges,
      416 past the end, `preload="none"` so a shelf moves no bytes for anything nobody asked
      for, and the traversal guard shared with the reading view — all verified over loopback
      through the real request handler
      ([`tests/test_web_media.py`](tests/test_web_media.py)).
      **Two things the word budget caught that nothing else had.** The empty shelf was
      hard-coded English in the markup — the last untranslated page on a hub that had counted
      its untranslated words to zero the day before, surviving because the check only guards a
      page some state renders and nothing had ever rendered a shelf. And a pack with no text in
      it gets an empty index, which is not harmless: it makes `/search` print *what the hub
      searched for* twice, once under the name of a pack that could never have answered.
      **There is music on it now**, as of 4 September 2026: eighteen recordings, 45 MB, fetched
      and built on the build machine and served through the interface
      ([`content-packs/music-starter.json`](content-packs/music-starter.json),
      [`measurements/wp3-media-packs/`](measurements/wp3-media-packs/media-packs.md)). Six were
      given away by living rights holders under CC BY or BY-SA -- the Congo, an Arabic song,
      an Argentine songwriter, Caribbean reggae, Brazilian samba, a Cherokee morning song --
      and twelve are public domain because their copyright ran out.
      **The Golden Record shape is back on, at the owner's direction of 4 September 2026, and
      the whole collection is down.** 565 tracks from 71 countries and traditions, 1.37 GB, on
      the build machine and served
      ([`content-packs/music-world.json`](content-packs/music-world.json),
      [`measurements/wp3-media-packs/world-shelf.md`](measurements/wp3-media-packs/world-shelf.md)).
      Cutting it to a Golden-Record-sized selection is the owner's to do, from the real thing
      rather than from a search result, and the per-country table in that measurement is what
      to cut from.
      The provenance check that had refused all of it was **overridden rather than removed**.
      Every one of the 565 carries `owner_accepted: true`, the reason sits in `licence.notes`
      after `PROVENANCE:`, and `default_image_allowed` is false on all of them -- so a partner
      can see exactly which records rest on judgement rather than on a verified date and drop
      those without touching the rest. The override does not reach a licence that forbids the
      use: an unverifiable date is missing evidence, `NC` and `ND` are restrictions somebody
      wrote down, and no flag turns those off.
      **What was true about the earlier refusal is still true and is now a disclosed risk
      rather than a hidden one.**
      Twenty-seven pieces standing for a civilisation needs recordings of the world's musical
      traditions, and under a licence this project can ship they do not exist on the Internet
      Archive. Restricting to public-domain marks returns opera and piano and almost nothing
      else; the one genuine world-music collection, `InternationalFolkDances` -- 555 tracks from
      forty countries -- is dated by its 2009 upload rather than by its recordings, which are
      78rpm transcriptions off mid-century labels, and it was **refused** because shipping it
      would have made every licence record in the manifest a guess. What is left is not a map of
      the world. It is an honest shelf with six living grants on it, and the gap is now
      documented rather than aspired to.
      Two things are left. **Nothing has been played** -- no sound has come out of a speaker,
      here or anywhere, and not on a phone. And **the shelf is now a 130 KB page**: `/music`
      renders all 583 titles at once, which is the defect found on 19 August when `/library` put
      59,585 books on one page, and it will be worse on the phone this has never been read on.
      Paging or grouping by country comes before anybody holds it. **The Voyager Golden Record is the right
      shape**: twenty-seven pieces chosen to stand for a whole civilisation, each with a reason —
      the same method as the twelve-title Gutenberg starter pack, and the opposite of shipping
      whatever is free and large. **What it cannot be is the Golden Record's own audio.** Under
      the Music Modernization Act's schedule, US recordings published through 1925 are public
      domain as of 2026, 1926 arrives in 2027 and 1927 in 2028, and anything fixed from 1957 to
      February 1972 is protected until **2067**. The Golden Record's earliest recordings are from
      1927 and its newest are from the 1950s and 60s, so **none of it is free to ship now**, and
      the two oldest arrive one year at a time from 2028. The shelf has to be built from what is
      actually free: US recordings published through 1925, Musopen's deliberately public-domain
      classical performances, field recordings on Wikimedia Commons and the Internet Archive, and
      CC-licensed modern music whose attribution the manifest format already carries per title.
      Sizing is not the problem — Opus at 64 kbps is about 0.5 MB a minute, so a twenty-seven-piece
      record of the world is ~40 MB against the 38.85 GB of books, and it is the one shelf that
      would fit inside today's 512 MiB `/library` with room to spare.
      The two things this row said did not exist both do now, and the second was the cheaper
      half of the *Play the answer aloud* row above: the interface serves sound, so what is left
      of that row is Piper and a per-voice licence review rather than a player. One
      thing it needs that is not code: **none of the outward-facing documents mentions music**, so
      [`FUNDING_BRIEF.md`](FUNDING_BRIEF.md), [`PARTNER_BRIEF.md`](PARTNER_BRIEF.md) and the
      README all describe a project that is books and answers. Done when the selection and its
      reasoning are recorded, a pack carries per-track provenance and licence, a hub serves it,
      one piece plays on a phone with no network, and the briefs say what the hub carries.
- [ ] WP3: Build the film shelf, and let its size be the argument rather than its existence.
      **The shelf is built and serves; what is on it is a fixture.** This row asked whether a
      film shelf is worth the disk it costs, and the owner answered on 23 August 2026 that film
      is one of the four things this project is for, so the open question is what a shelf holds
      and what a hub has to grow to hold it. `/film` serves a `<video>` with `playsinline`, off
      the same manifest fields, the same licence view and the same byte route as the music shelf
      — everything above about ranges is this row's as much as that one's. The open question is
      unchanged and is now the only one. Video is still the most expensive thing a hub could
      carry: an hour at 500 kbps is ~225 MB, so ten films is roughly what 59,585 books cost after
      compression. **The storage half of this row closed on 24 August 2026**: `/library` is grown
      to fill its disk on the first boot, so a Hub A's 1–2 TB is what a film shelf is measured
      against rather than 512 MiB, and ten films stopped being the whole partition. What is left
      is curation, and that is done as of 6 September 2026: **thirty-six films, 6.96 GB, on the
      shelf** and served ([`content-packs/film-starter.json`](content-packs/film-starter.json),
      [`measurements/wp3-media-packs/watching-shelf.md`](measurements/wp3-media-packs/watching-shelf.md)).
      Nosferatu, Caligari, Battleship Potemkin, Man With A Movie Camera, Keaton's *The General*
      and *Sherlock Jr.*, eight Chaplin shorts, Phantom of the Opera, The Lost World, Haxan,
      Intolerance, the 1910 Edison Frankenstein, Felix the Cat, the first cartoon Mickey Mouse
      speaks in -- and the five Blender open movies for colour and sound.
      **It was five films for two days, and the reason was a filter rather than a shortage.**
      This build required an explicit free `licenseurl` on every item, which is the wrong test
      for film: a Creative Commons URL is something an uploader types, and a film whose
      copyright expired has nobody to type one. The Archive holds 5,093 pre-1931 features and
      3,489 silent films and that requirement excluded almost all of them, while the search
      itself went to Prelinger and keyword queries and never asked `collection:feature_films` at
      all. Eight of the thirty-six carry no licence field whatsoever and are here on their date.
      **Two cutoffs, and confusing them is expensive both ways**: a published work gets 95 years
      so 1930 and earlier is free, while a sound recording runs on the Music Modernization Act's
      schedule where the line is 1925. A 1928 film is free and a 1928 recording is not. A pack
      declares which it is in `public_domain_year`.
      **Silent film is the answer to the language problem, at scale.** Big Buck Bunny was alone
      on the shelf because not one word is spoken in it; thirty-one silent films have the same
      property, and `Man With A Movie Camera` has no intertitles at all. On a hub offering
      fifty-eight interface languages to readers who may not read well in any of them, that is
      worth more than resolution.
      The premise this row was written on turned out to be wrong, which is worth keeping. It
      said film earns its place where showing beats telling -- splinting a limb, delivering a
      baby, grafting a tree -- and **that content does not exist under a licence this project can
      ship**. What is free is C-SPAN proceedings and 1950s American industrial films; the useful
      instruction (`Drill Your Own Water Well - Here's How` and its like) is uniformly NC or ND,
      which fails [`docs/LICENSING.md`](docs/LICENSING.md) condition 3. So the shelf is five
      good short films rather than a practical curriculum, and the practical curriculum is a
      commissioning problem rather than a search problem.
      Two are left out on purpose and both are one line for a site that wants them.
      `The Birth of a Nation` is public domain and is a recruiting film for the Ku Klux Klan;
      `Night of the Living Dead` is public domain and is graphic horror, and
      [`PARTNER_BRIEF.md`](PARTNER_BRIEF.md) says outright that this project ships no content
      filter. Neither goes on a default shelf for schools and clinics on our say-so.
      What is left is that **no film has been watched**, here or anywhere, and not on a phone --
      and that the shelf is a long page, the same defect `/music` has at 583 titles and
      `/library` had at 59,585 books.
      **Film earns its place where showing beats telling**: splinting a limb, delivering a baby,
      grafting a tree, wiring a pump — every one of them a thing a book on this hub already
      describes worse. That is the selection principle as well as the case, and it is narrow on
      purpose, because an hour of video displaces a hundred books and a film that could have been
      a chapter should be the chapter. Sources that are actually free exist — the Prelinger
      Archives' ephemeral and instructional films, pre-1930 features, US government footage — so
      this is a product and storage decision rather than a licensing one.
      One thing it still needs that a book never did — **subtitles**, because
      a hub offering fifty-eight interface languages behind a single soundtrack has put its most
      expensive content behind its narrowest door, and for a reader who cannot read, a film is the
      one shelf that needs no reading at all. Done when the selection and its reasoning are
      recorded against measured sizes and the settled partition layout, a pack carries per-title
      provenance and licence, a hub serves it, and one film plays on a phone with no network.
- [ ] WP3: Decide what the hub does for encyclopaedia content: a Kiwix ZIM snapshot or a
      writable MediaWiki. [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) names ZIM archives, and
      the two are not the same product. A ZIM is a read-only snapshot that costs nothing to run
      and needs article-URL citations that the retrieval path does not have. MediaWiki is a PHP
      and database service a site can write to, which is a real feature — local knowledge
      authored on site, surviving without a network — and a much heavier runtime to justify on a
      Pi 5, with a backup story on `/library` that nothing else needs. Done when the decision is
      recorded with its reasoning and the retrieval path for the chosen one is implemented
      against a real archive rather than a fixture.
- [ ] WP1/WP3: Get a real content pack onto a hub. Building a pack on a workstation and having a
      hub carry one are different problems, and the current partition layout cannot hold the
      answer: `/library` is 512 MiB, against roughly 75,000 Gutenberg books and a Wikipedia ZIM
      measured in tens of gigabytes. Done when the layout is revisited against real content
      sizes — including whether `/library` belongs on the same disk at all — and there is a
      command that installs a pack onto `/library` from removable media with the signature and
      hash verification the update path already has.
- [ ] WP1: Find out what a power cut costs, because the power will be cut. **The A/B design
      covers an update that fails; nothing covers a hub that simply stops.** Both outward-facing
      briefs describe a hub running on *15 to 25 W, which a 100 W solar panel and a 12 V battery
      can supply where mains power is unreliable*, and
      [`PARTNER_BRIEF.md`](PARTNER_BRIEF.md) asks a site for *one person who will look after it …
      willing to learn to power it down safely*. Those two sentences are the same admission read
      twice: the ordinary way this hub loses power is a battery running out at night, and there is
      no safe shutdown for that.
      What is at risk is named and none of it has been tested against this. `/library` is
      read-write ext4 carrying a **16.96 GB SQLite index**; `/state` carries the slot state record
      the bootloader reads back; and the update service *streams the root artifact into the
      inactive slot* and relabels it, which is a long write with a correctness-critical ordering.
      The first boot now also repartitions and resizes `/library`, which is the newest long write
      on that list and the one that runs on a hub nobody has finished setting up.
      A hub that comes back with a damaged index is a hub with no library and no way for the
      person looking after it to find out why — which is precisely the failure
      [`PARTNER_BRIEF.md`](PARTNER_BRIEF.md) already names as the most important one to learn
      about early: *a hub that fails in a way we cannot diagnose from the field.*
      Done when power is pulled under three loads — idle, a question being answered, and a USB
      update mid-install — at least ten times each under emulation, what survived each one is
      recorded the way the boot tests are, and the first-boot health check either detects a
      damaged library index or this row says in writing why it cannot.

## Blocked on hardware

The hardware these captures are waiting on, and what each purchase unblocks, is listed in
[`TOBUY.md`](TOBUY.md).

- [ ] WP2: Capture a real Tesla P40 Hub B probe, replace the constructed fixture, and record
      JSONL benchmark rows.
- [ ] WP2: Capture a real Instinct MI50 Hub B probe on the chosen runtime path, replace the
      constructed fixture, and record JSONL benchmark rows.
- [ ] WP2: Capture a real RK3588 Hub A probe, replace the constructed fixture, and record
      JSONL benchmark rows.
- [ ] WP2: Capture a real Raspberry Pi 5 Hub A probe, replace the constructed fixture, and
      record JSONL benchmark rows.
- [ ] WP2: Regenerate [`docs/TARGET_BENCHMARKS.md`](docs/TARGET_BENCHMARKS.md) after each real
      target run with `make target-benchmark-doc` so the table distinguishes measured rows from
      constructed rows.
- [ ] WP5: Capture a real phone joining a real hub. An access point is a radio, so the row
      above it in the product UI section can be built and boot-tested but not proved: neither
      this development machine nor qemu has one. Done when a phone with mobile data off joins
      the hub's access point, reaches the interface by the name a reader would be told to type,
      and the captive-portal prompt behaves the way the recorded decision says it should — with
      the phone, the Android version and the browser named in the capture.
- [ ] WP5: Buy the phone this interface is for, and read the interface on it. **Six rows in the
      product UI section carry the same last clause — that nothing here has been read on a phone
      — and they carry it because there is no phone.** [`TOBUY.md`](TOBUY.md) lists a used Kobo or Kindle for the
      e-ink tier and nothing else a reader would hold; the rendering that has been done is
      headless Chromium and WebKit at 390px on a Mac, using a Mac's fonts, at a Mac's speed. What
      that cannot show is the thing most likely to be wrong: whether an Android several versions
      behind has the Devanagari, Bengali, Ethiopic or Khmer glyphs the language rows assume are
      there, what a 4.2 MB `War and Peace` does to it, whether `capture` on a file input reaches
      the microphone, and how long a page takes to paint on a chip that is not an M-series. It is
      the cheapest hardware on any list here and it unblocks more open rows than anything else on
      them. Done when a second-hand Android phone at the low end of what this project targets has
      been bought, and the whole reader's path has been read on it in English, in a non-Latin
      script and in a right-to-left language, with the phone, its Android version and its browser
      named in the capture.
- [ ] WP4: Run the LoRa text-tier proof across two real radios instead of the local spool
      fixture.
- [ ] WP4: Run the data-tier sync proof across an intentionally interrupted real network link.
- [ ] WP1: Boot the image on real hub hardware. The emulated run proves the image is internally
      consistent; qemu `virt` with edk2 is neither a Raspberry Pi 5 nor an RK3588 board, and
      neither boots through that firmware path. Each board's console argument and boot chain is
      part of its own bring-up.

## The machine to build on

**Read [`CLAUDE.md`](CLAUDE.md) first. Nothing heavy runs on the development Mac.** A Gutenberg
fetch was run there on 11 August 2026 and took the machine to 993 MB free before a SQLite index
build failed with "database or disk is full"; all 10.8 GB of it was deleted afterwards. The
local Colima VM is not a substitute, because its disk image lives on the Mac's own filesystem.
Both halves of that are now answered rather than warned about: the fetch refuses a destination
that cannot hold what is being asked for, and there is somewhere else to send the work.

**The machine exists.** `vol-0e6ef9e4df05d279e`, 200 GB of gp3 in `us-east-1a`, USD 16 a month
standing, with no instance attached between builds — sizing, cost and reasoning in
[`docs/BUILD_MACHINE.md`](docs/BUILD_MACHINE.md), the run itself in
[`measurements/wp1-build-machine/`](measurements/wp1-build-machine/). Everything below the fetch
is already built and measured — the catalogue of all 79,134 works, an index at 0.75× the corpus
rather than 5.6×, mirror fetching, packing and serving. The whole pipeline has run end to end at
19,871 books and 2.83 million chunks. Only the full size is untried, and nothing but running it
is in the way now.

**A GPU cloud is not a cheaper version of this machine**, asked and answered on 4 September
2026 about RunPod and true of any provider whose product is containers. On price it looks like a
swap — a 4 vCPU/16 GB CPU pod is roughly USD 0.12–0.16 an hour against `m7g.xlarge`'s 0.1632,
and network volumes are about USD 0.07 per GB-month against gp3's 0.08, so 200 GB is USD 14
rather than 16. **Neither number is the reason, and neither is verified**: RunPod's CPU rate card
is a documented gap in an otherwise transparent one, so those figures come from their API
examples rather than from a bill this project has paid.

Two things rule it out and both are structural rather than about size. **It is x86-64 only.**
This builder is arm64 deliberately: it `debootstrap`s and `chroot`s into an arm64 root to produce
the images a Pi 5 and an RK3588 boot, and doing that on x86 needs `qemu-user-static` binfmt under
the one build whose whole purpose is that somebody else can reproduce it. **And a pod is a
container, not a machine.** `REQUIRED_TOOLS` in
[`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py) is `debootstrap`,
`parted`, `mkfs.ext4`, `mkfs.vfat` and `mcopy` — loop devices, a partition table and a chroot.
Loop devices are not namespaced, `debootstrap` under plain `--privileged` still fails on `/proc`,
and pods there are reported failing on device permissions outright. The boot test is
`qemu-system-aarch64`, which on an x86 host is full emulation with no KVM under it.

The one row a GPU cloud does belong to is
[measuring the model in the languages this hub is for](#the-product-ui), because that measures
what a model writes rather than how fast a cheap card writes it. The reasoning is in the row.

- [ ] WP6: Run a build on the VM rather than by hand. `scripts/aws_build_machine.sh` answers
      "get me a machine and put the tree on it"; it does not answer "run the build and bring the
      measurements back", and each of the older `scripts/*aws*` files still hard-codes its own
      ssh invocation. Done when one command runs a build on the provisioned machine and returns
      its measurements.

## Blocked on a second machine

- [ ] WP6: Produce one full reproducibility proof packet from a clean checkout on a second
      machine.

## Completed: runtime, library and client notes

- [x] WP2: Hardware probe and backend selector.
- [x] WP2: First local end-to-end llama.cpp/Metal measurement on the development machine.
- [x] WP2: Repeatable benchmark harness that records selection, machine state and timings.
- [x] WP2: Clean AWS x86_64 CPU-only control run.
- [x] WP2: Target-hardware benchmark table for P40, MI50, RK3588, Pi 5 and CPU-only x86.
- [x] WP2: Decide how runtime admission should handle low available memory.
- [x] WP2: Target benchmark capture validator so real hardware rows cannot be counted from
      constructed probes
      ([`scripts/validate_benchmark_capture.py`](scripts/validate_benchmark_capture.py),
      `make benchmark-capture-validate`).
- [x] WP2: Per-target benchmark capture command plan for replacing constructed fixtures with
      real probes and measured JSONL rows
      ([`scripts/target_benchmark_capture_plan.py`](scripts/target_benchmark_capture_plan.py),
      `make target-benchmark-capture-plan`).
- [x] WP2: Target benchmark capture status command that reports which real hardware captures
      remain open and validates measured rows before they count
      ([`scripts/target_benchmark_capture_status.py`](scripts/target_benchmark_capture_status.py),
      `make target-benchmark-capture-status`).

- [x] WP3: Content-pack manifest format with upstream licence records.
- [x] WP3: Minimal local index over one ZIM or ebook fixture.
- [x] WP3: Retrieval response path that returns citations a reader can open.
- [x] WP3: Grounded answer request path over retrieved local citations.
- [x] WP3: Harden retrieval with stopword filtering, overlapping chunks and a second fixture.
- [x] WP3: Add no-source-found response path that refuses model generation.
- [x] WP3: Default text-to-speech decision: select a reviewed Piper voice and record a
      repeatable local benchmark.
- [x] WP3: One real Project Gutenberg content pack. Twelve titles selected with a recorded
      reason each, fetched, boilerplate stripped, provenance and licence recorded per title,
      index built, and size and build time measured
      ([`content-packs/gutenberg-starter.json`](content-packs/gutenberg-starter.json),
      [`scripts/build_gutenberg_content_pack.py`](scripts/build_gutenberg_content_pack.py),
      `make gutenberg-pack`,
      [`docs/CONTENT_PACKS.md`](docs/CONTENT_PACKS.md#project-gutenberg-packs),
      [`measurements/wp3-gutenberg-pack/`](measurements/wp3-gutenberg-pack/)). The format
      question is answered: Gutenberg publishes plain text for essentially every title, so the
      pack normalises to text and the citation format does not grow a second kind. The demo
      pack stays in `examples/` as the fixture the tests use; it is no longer what a hub would
      carry.
- [x] WP3: Make search hold at archive scale. **The defect was worse than this row recorded,
      because the questions it was measured with were not questions.** All six queries behind
      the 0.5–0.6 s figure were keywords. Asked the way a reader types — *how do you treat a
      snake bite* — the same index and code took **17.7 s warm and 36 s cold**, because `do` is
      in 5.65 million of the 49 million chunks and `you` is in 9.44 million, and ranking a
      union has no early exit. A query is now planned before it is run: drop the words that are
      in more than 5% of the library, order the rest rarest-first, require all of them, and give
      up one word at a time if that finds too little. The threshold is where the archive's own
      frequencies leave a gap, not a round number — `sea` is 2.16% and `long` is 7.04%. That
      needed one fact FTS5 will not give away, so version 3 of the index stores how many chunks
      each common term appears in; the existing 16.96 GB index gained it in **928 seconds**
      without a rebuild. Twelve queries, median **2.488 s → 0.023 s**, every one answered by the
      first rung, 20.8 MB resident
      ([`tools/villagewell_content/store.py`](tools/villagewell_content/store.py),
      [`scripts/backfill_index_term_stats.py`](scripts/backfill_index_term_stats.py),
      `make content-search-benchmark`,
      [`docs/RETRIEVAL.md`](docs/RETRIEVAL.md#planning-a-query),
      [`measurements/wp3-search-at-scale/`](measurements/wp3-search-at-scale/search-at-scale.md)).
      Two things it does not fix, both recorded rather than hidden: a one-word query for a
      common word still costs what it costs (`ship`, 0.92 s), and requiring words changes what
      ranks — on the snake-bite question the old union's top hit was the better one.
- [x] WP3: A searchable directory of every work Project Gutenberg has. 79,134 works with
      title, author, language and subjects, from Gutenberg's published catalogue feed, in a
      29 MB database searched in under a millisecond; the reader view lists all of them and
      marks the ones the hub holds the text of, derived from the pack manifests so it cannot
      disagree with the library
      ([`scripts/build_gutenberg_catalogue.py`](scripts/build_gutenberg_catalogue.py),
      `make gutenberg-catalogue`,
      [`measurements/wp3-gutenberg-catalogue/`](measurements/wp3-gutenberg-catalogue/)).
- [x] WP3: An index a hub can hold. The JSON index was 5.6 times the size of the corpus and
      was loaded into memory per query. It is now SQLite with FTS5, opened rather than loaded:
      0.70 times the corpus, 1.5 ms per query, and 34 MB resident across 219,462 chunks. The
      chunk text is no longer stored twice — a passage is read back from the line span its
      citation names, which makes the citation and the text one fact
      ([`tools/villagewell_content/store.py`](tools/villagewell_content/store.py),
      [`docs/RETRIEVAL.md`](docs/RETRIEVAL.md)).
- [x] WP3: Fetch in bulk the way Gutenberg asks. Its robot policy forbids automated access to
      the website, so packs above fifty titles are refused over HTTP and read from a local
      rsync mirror instead, with selection by catalogue query rather than a hand-written list
      (`make gutenberg-mirror-list`, `make gutenberg-bulk-pack`,
      [`docs/CONTENT_PACKS.md`](docs/CONTENT_PACKS.md#bulk-mirrors-not-the-website)).
- [x] WP1/WP3: Provision a machine for corpus builds, keep its storage, terminate it after.
      `vol-0e6ef9e4df05d279e` is 200 GB of gp3 in `us-east-1a`, ext4 with no reserved blocks,
      196 GB usable, USD 16 a month standing. An `m7g.xlarge` mounts it in about two minutes and
      ran the suite there — 396 passed on arm64 Debian 12, Python 3.11. The volume outliving the
      instance is proved rather than asserted from the `DeleteOnTermination` flag: a marker
      written on `i-098d35f8159a79b8a`, that instance terminated, and the same bytes read back
      by hash on `i-04a66df8aa42f89b7`, whose `prepare` refused to reformat a volume that
      already had a filesystem. The size is the library's, not the model's — the whole model
      shelf at the recorded 8B ceiling is 25 GB against 84 GB for one archive
      ([`scripts/aws_build_machine.sh`](scripts/aws_build_machine.sh),
      [`docs/BUILD_MACHINE.md`](docs/BUILD_MACHINE.md),
      [`measurements/wp1-build-machine/`](measurements/wp1-build-machine/)). Both `t4g.nano`
      instances are still running and still unrelated to this; nothing here uses them.
- [x] WP1/WP3: Refuse to start a fetch that will not fit. `fetch_gutenberg_mirror.py` used to
      fill whatever disk it was pointed at, which is how the Mac ran out on 11 August 2026. It
      now weighs the outstanding works at the measured 392 kB average, measures what the
      destination already holds — a resumed fetch's index is built over that too — charges
      1.75× the pair for the normalised text and index, and refuses if that is more than the
      free space, naming how many works would fit instead. There is no override flag, because
      the failure being prevented is not the fetch running out of room but the build afterwards
      finding none left ([`scripts/fetch_gutenberg_mirror.py`](scripts/fetch_gutenberg_mirror.py),
      [`tests/test_gutenberg_fetch.py`](tests/test_gutenberg_fetch.py),
      [`docs/CONTENT_PACKS.md`](docs/CONTENT_PACKS.md#bulk-mirrors-not-the-website)). The same
      arithmetic prices the whole archive at 83.6 GB, which re-priced the volume above from
      64 GB to a 96 GB floor before it was provisioned at 200 GB for the reasons in
      [`docs/BUILD_MACHINE.md`](docs/BUILD_MACHINE.md).
- [x] WP3: Make search usable on a real pack. `search()` recomputed each term's index-wide
      weight once per chunk rather than once per query, which cost nothing on the two-file
      fixture and 67 seconds per query on the first real pack. Hoisting it out of the loop
      leaves the scores identical and returns in 15 ms; a test asserts the call count so it
      cannot come back
      ([`docs/MEASUREMENTS.md`](docs/MEASUREMENTS.md#the-first-real-content-pack)).

- [x] WP5: Let a reader ask a follow-up, and have the hub remember what they were talking
      about. A thread is a URL and nothing else — `/ask?q=…&after=<key>&on=model|books`, with
      the turn it follows in the key — so the scriptless four-second reload, `ask.js`'s poll,
      a bookmark and the back button all land on the same record instead of asking the model
      again. The earlier turns are **copied into** the follow-up rather than pointed at,
      because records are evicted oldest-first and the oldest record in a conversation is its
      own first turn. The page shows which of the two answers is being continued, and says
      what the hub keeps: memory only, gone on restart, the last 64 questions.
      **A follow-up does not go near the books**, decided on 17 August 2026 at the owner's
      direction: nothing is retrieved for it and no grounded pass runs. The version that
      shipped first searched the whole conversation, which worked and was still wrong — the
      hub was inventing search terms on a reader's behalf, never showing them, and charging a
      forty-second grounded pass that came back *nothing on this hub covers this*. Searching
      the books is its own feature and is now its own row, above.
      **Measured on the build machine against the whole 59,585-title archive, CPU-only**: a
      follow-up's first word costs **8.4 s more** than a first question's (2.121 s → 10.486 s),
      and all of it is prompt — 74 tokens against 327, at ~31 tok/s. The KV cache did not
      save it and the log says why: `llama-server` came up with four slots selected by
      least-recently-used rather than the one this repo had been claiming, so a follow-up
      lands on a slot that has never seen the conversation. When the same address was asked
      again and did land on a slot holding it, the prompt cost 1 token and 65 ms — so the
      lever, if this ever needs to be cheaper, is routing a thread's turns to one slot
      ([`tools/villagewell_web/ask.py`](tools/villagewell_web/ask.py),
      [`scripts/measure_follow_up_wait.py`](scripts/measure_follow_up_wait.py),
      `make follow-up-wait-measure`,
      [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#a-follow-up-and-what-it-costs-to-remember-one),
      [`measurements/wp5-follow-up/`](measurements/wp5-follow-up/follow-up.md)).
- [x] WP5: First concrete client device class install notes for Android/Termux
      ([`docs/CLIENT_ANDROID_TERMUX.md`](docs/CLIENT_ANDROID_TERMUX.md)).
- [x] WP5: Second concrete client device class install notes for Linux laptops
      ([`docs/CLIENT_LINUX_LAPTOP.md`](docs/CLIENT_LINUX_LAPTOP.md)).

## Completed: OS image, mesh, client and reproducibility

- [x] WP1: Minimal Debian image plan with A/B rollback design
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md)).
- [x] WP1: First ARM64 Debian image artifact from [`docs/OS_IMAGE.md`](docs/OS_IMAGE.md),
      built with [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py)
      and recorded in [`measurements/wp1-os-image-arm64/build-record.json`](measurements/wp1-os-image-arm64/build-record.json)
      with command log [`measurements/wp1-os-image-arm64/build.log`](measurements/wp1-os-image-arm64/build.log).
- [x] WP1: USB update package format and signature verification path
      ([`docs/UPDATE_BUNDLES.md`](docs/UPDATE_BUNDLES.md),
      [`scripts/validate_update_bundle.py`](scripts/validate_update_bundle.py)).
- [x] WP1: Apply a signed USB update bundle to a local image and record the command log
      ([`scripts/apply_update_bundle_to_image.py`](scripts/apply_update_bundle_to_image.py),
      `make usb-update-image-apply`,
      `measurements/wp1-usb-update-local-image/apply-log.json`).
- [x] WP1: Bootloader half of the A/B design: a `root_b` menu entry, `grubenv` candidate
      selection from the ESP, and the attempt-counter decrement charged before the kernel
      starts, with the environment block projected from the same slot state record the
      installer writes
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#bootloader-ab-implementation),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py)).
- [x] WP1: Userspace half of the A/B design: the first-boot health check promotes the slot the
      bootloader selected, marks a failed candidate bad and reboots, mirrors a rollback the
      bootloader made on its own, and writes both the slot state record and the matching
      `grubenv` block; the USB installer stages both representations too
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#userspace-ab-implementation),
      [`scripts/hub_firstboot_health.py`](scripts/hub_firstboot_health.py),
      [`scripts/firstboot_health_proof.py`](scripts/firstboot_health_proof.py),
      `make firstboot-health-proof`,
      [`measurements/wp1-firstboot-health/firstboot-health.md`](measurements/wp1-firstboot-health/firstboot-health.md)).
- [x] WP1: Make the local maintenance console reachable: `console=` arguments on every kernel
      line so the kernel and `systemd-getty-generator` agree where the console is, a
      `getty@tty1` on the screen the hub boots on, and a root credential the build must be given
      before it will run, so `sulogin` at an emergency prompt and `login` at a getty both have
      something to accept
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#local-maintenance-console),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py),
      `make os-image-build ... ROOT_PASSWORD_HASH_FILE=/path`).
- [x] WP1: Decide what a failed `local-fs.target` should do: route it into the existing health
      check rather than add a rollback trigger. `/boot/efi`, `/state` and `/library` mount
      `nofail` so a mount failure no longer stops the boot, and the health check reads the
      mount table instead of testing for a directory
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#failed-data-mounts-must-reach-the-health-check),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py)).
- [x] WP1: Boot-test the ARM64 image artifact under qemu/UEFI and record the serial
      transcripts. The first run did not boot; four stacked defects are described in
      [`docs/OS_IMAGE.md`](docs/OS_IMAGE.md)
      ([`scripts/boot_test_os_image.py`](scripts/boot_test_os_image.py),
      `make os-image-boot-test`,
      [`measurements/wp1-os-image-boot-test/`](measurements/wp1-os-image-boot-test/)).
- [x] WP1: Rebuild the ARM64 image on a Linux builder from current source and boot it. The
      10 August artifact reaches a login prompt in under 40 seconds with no failed unit: GRUB
      loads its own partition modules and boots slot A from a computed default, all four
      filesystems mount, `enable-ai-firstboot-health.service` passes and writes
      `/state/enable-ai/slot-state.json`, and the boot test logs in as `root` with the
      credential the build was given and asks the running hub thirteen read-only questions
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#boot-test-results),
      [`scripts/boot_test_os_image.py`](scripts/boot_test_os_image.py),
      `make os-image-boot-test ROOT_PASSWORD_FILE=/path`,
      [`measurements/wp1-os-image-arm64/build-record.json`](measurements/wp1-os-image-arm64/build-record.json),
      [`measurements/wp1-os-image-boot-test/`](measurements/wp1-os-image-boot-test/)).
- [x] WP1: Install a candidate on the hub instead of staging one. `enable-ai-update --from-usb`
      exists and runs on the hub: it finds a bundle on media that is not the disk the hub boots
      from, verifies every hash and signature against a key installed at build time, writes the
      root artifact into the inactive slot, relabels it before anything can select it, and
      stages the candidate in both representations. The bundle it installs is made and signed by
      `build_update_bundle.py`. Proved end to end under emulation, with the stick unplugged
      before the candidate boots, and a file written to `/library` first to show a promotion
      does not take the library with it
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#the-update-service),
      [`scripts/hub_update_service.py`](scripts/hub_update_service.py),
      [`scripts/build_update_bundle.py`](scripts/build_update_bundle.py),
      `make update-bundle-build`,
      `make os-image-candidate-boot-test ... USB_IMAGE=/path SCENARIO=usb-update`,
      [`measurements/wp1-os-image-candidate-boot-test/`](measurements/wp1-os-image-candidate-boot-test/)).
- [x] WP1: One root artifact, either slot. The image no longer names its own root slot in
      `/etc/fstab`; the root filesystem's mount options travel on the kernel command line as
      `rootflags=`, on all four kernel lines, and `/` comes from the mount table the initramfs
      hands over. Proved by absence: the candidate boot test copies slot A into slot B, sets the
      filesystem label and edits nothing, and the copy boots, mounts with `errors=remount-ro`
      and is promoted
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#one-root-artifact-either-slot),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py),
      [`measurements/wp1-os-image-arm64/build-record.json`](measurements/wp1-os-image-arm64/build-record.json)).
- [x] WP1: Boot-test the rows the fresh-flash boot did not reach. Three scenarios, ten boots,
      46 claims, all passing: an update staged into slot B boots and is promoted; a candidate
      that fails its health check is marked bad and reboots the hub onto the previous good slot;
      and a candidate that never reaches a kernel spends both attempts, one per boot, until the
      bootloader clears it and returns to slot A with no userspace involved. The last of those
      is what finally proves GRUB reads the `grubenv` block: slot B is unreachable from the
      config's own seeds, so a boot that starts it is a boot where `load_env` worked. The
      candidate state is staged by a fixture, not by an update service the image does not carry
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#staged-candidate-boot-tests),
      [`scripts/candidate_boot_test.py`](scripts/candidate_boot_test.py),
      [`scripts/stage_boot_candidate.py`](scripts/stage_boot_candidate.py),
      `make os-image-candidate-boot-test ROOT_PASSWORD_FILE=/path`,
      [`measurements/wp1-os-image-candidate-boot-test/`](measurements/wp1-os-image-candidate-boot-test/)).
- [x] WP1: Close the window between the login prompt and the health check's verdict. The build
      writes an `After=enable-ai-firstboot-health.service` drop-in on both getty templates, so
      no login prompt — screen or serial, on any board — appears before the slot has a verdict;
      the ordering is on the getty side because `Before=getty.target` on the health check would
      have repeated the same defect one step sideways. `write_json` builds its temporary from
      the writing process's pid and unlinks it on failure, so two writers cannot pick the same
      name, and the update service and the candidate stager import that function rather than
      reimplementing it. The booted hub is asked for the ordering systemd resolved, once per
      getty, as the fourteenth and fifteenth console checks
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#the-login-prompt-can-beat-the-health-check),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py),
      [`scripts/hub_firstboot_health.py`](scripts/hub_firstboot_health.py),
      [`scripts/boot_test_os_image.py`](scripts/boot_test_os_image.py)). The two new console
      checks have not been through a builder run yet.
- [x] WP1: Local A/B slot state machine and rollback simulation covering promotion, health
      failure and exhausted boot attempts, with the staged state pinned byte-identical to the
      state the USB installer writes
      ([`scripts/simulate_slot_rollback.py`](scripts/simulate_slot_rollback.py),
      `make slot-rollback-simulate`,
      `measurements/wp1-ab-rollback-simulation/rollback-simulation.json`).
- [x] WP5: User-selectable Quick / Think / Deep Think request modes with admission feedback.
- [x] WP4: Store-and-forward sync design for intermittent links
      ([`docs/SYNC.md`](docs/SYNC.md)).
- [x] WP4: LoRa text-tier proof of concept
      ([`docs/LORA_TEXT.md`](docs/LORA_TEXT.md),
      `villagewell-mesh lora-enqueue`, `make lora-text-demo`).
- [x] WP4: Local data-tier store-and-forward sync proof
      ([`docs/SYNC.md`](docs/SYNC.md),
      `villagewell-mesh data-pull`, `make data-sync-demo`).
- [x] WP4: Real-radio and interrupted-link field capture command plans
      ([`scripts/mesh_hardware_capture_plan.py`](scripts/mesh_hardware_capture_plan.py),
      `make mesh-hardware-capture-plan SCENARIO=lora-text`,
      `make mesh-hardware-capture-plan SCENARIO=data-sync`).
- [x] WP4: Field capture evidence validator for the real LoRa and interrupted data-link runs
      ([`scripts/validate_mesh_hardware_capture.py`](scripts/validate_mesh_hardware_capture.py),
      `make mesh-hardware-capture-validate`).
- [x] WP5: Offline-first client shell against the OpenAI-compatible hub endpoint
      ([`docs/CLIENT.md`](docs/CLIENT.md), `villagewell-client`, `make client-shell-demo`).
- [x] WP5: Prove the interface never reaches for the internet. A check asks the interface for
      every page and asset it serves and fails on anything a browser would fetch from
      elsewhere — scripts, styles, fonts, images, icons, form targets, CSS `@import` and
      `url()`, and meta refresh — reading attributes rather than text, so a licence record can
      print an upstream address without breaking the promise
      ([`scripts/validate_no_external_origins.py`](scripts/validate_no_external_origins.py),
      `make web-external-origin-check`, and a job in both CI definitions).
- [x] WP6: Third-party build checklist and reproducibility proof
      ([`docs/REPRODUCIBLE_BUILDS.md`](docs/REPRODUCIBLE_BUILDS.md),
      [`scripts/validate_reproducibility_proof.py`](scripts/validate_reproducibility_proof.py)).
- [x] WP6: Reproducibility proof validator requires the full checklist and verifies cited
      evidence files when a proof root is supplied
      ([`scripts/validate_reproducibility_proof.py`](scripts/validate_reproducibility_proof.py)).
- [x] WP6: Second-machine reproducibility proof capture plan with fixed evidence paths and
      proof template
      ([`scripts/reproducibility_proof_capture_plan.py`](scripts/reproducibility_proof_capture_plan.py),
      `make reproducibility-proof-capture-plan`).

## Done Criteria

- A task is done only when the repo contains the artifact, command or measurement needed for
  someone else to verify it.
- Measurements must identify hardware, backend, model file, model hash, command line, machine
  state, and whether the number was taken on real hardware or a constructed fixture.
- Design targets stay labelled as targets until this project has reproduced them.
