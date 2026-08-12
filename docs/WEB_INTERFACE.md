# Web Interface

Status as of 11 August 2026: decided, and built as far as the pages listed below. It has been
served from this development machine and read in a desktop browser. **It has not been opened
on a phone, and the access point it is meant to be reached through does not exist yet**; see
[What has not been proved](#what-has-not-been-proved).

This is the reader-facing half of WP5. [`CLIENT.md`](CLIENT.md) covers the other half, the
offline-first spool that device clients wrap; the two share the hub's API and nothing else.

## What the interface is made of

**Decision: whole pages, rendered on the hub, sent complete. No client-side framework, no
build step, no JavaScript required for anything a reader can do.**

The constraint is unusual enough that this is not a style preference. Every byte is served by
the hub. At read time there is no CDN, no font host and no package registry, and frequently
no internet within a day's travel. The audience includes a phone several Android versions
behind, and an e-ink reader that redraws in seconds.

Under those conditions a server-rendered page and a JavaScript application are different
products, not two ways of building one:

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

Everything. Every page is complete when it arrives, every navigation is a link, and every
input is a form -- the catalogue search over 79,134 works is a `GET` form with server-rendered,
paginated results, and it works with scripting off. Nothing in the interface is added by
script.

That is a rule rather than an aspiration: `tests/test_web_interface.py` asserts that the
pages contain no `<script>` element and no event-handler attribute, and the
`Content-Security-Policy` the hub sends carries `script-src 'none'`, so a page that grew one
would be blocked by the browser as well as failed by the test.

Later rows may add script — a stream that fills in an answer as it arrives is the obvious
candidate — and when they do, the rule becomes: script may improve a page that already
works, and may never be what makes it work.

### How it is set

Chrome is set in the device's own sans face, and anything out of the library is set in its
serif. Nothing is downloaded, and a reader can tell what the hub said from what a book said
without being told which is which. Line spans and upstream addresses are set in the device's
monospace face, because they are strings to be compared and typed rather than read.

One colour carries meaning — a deep green used for the state band, links, the cited passage
and focus rings — and everything else is ink on paper. Contrast survives being rendered in
grey, because some of these screens have no colour at all.

There are no animations, and no large flooded dark areas. That is for the e-ink readers: an
animation on a display that redraws in seconds is a page that flickers for a minute, and a
full-bleed dark band is a slow, ugly refresh. Neither is a sacrifice on a phone.

There are no images in the interface. The only graphic is the icon, which is a few hundred
bytes of SVG served by the hub.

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
the same port when the row below installs them. `enable-ai-web` defaults to 8080 because on a
workstation binding 80 needs root and the default is for development; the unit in the image
is what has to say 80.

### What still has to exist for any of this to happen

The access point, the DHCP server that advertises option 114, and the wildcard DNS that makes
every name resolve to the hub. None of them is in the image yet. This document decides what
the hub answers; the row in [`TASKS.md`](../TASKS.md) that puts a radio and a name service
into the build is what makes anything ask.

## Pages served

| Path | What it is |
|---|---|
| `/` | The front page. What this is, what is on it, and the name to type to come back. |
| `/library` | Every content pack on the hub and every title in it. |
| `/catalogue` | Every work Project Gutenberg has, searchable, with the ones this hub holds marked. Served only when the hub carries a catalogue. |
| `/library/<pack>/<title>` | One title, with its provenance and licence, and its text. |
| `/style.css`, `/icon.svg` | The interface's own bytes. |

The reading view keeps the line numbers of the file it came from, so the
`content/example-public-domain-reader.md#L9-L13` anchor that
[`RETRIEVAL.md`](RETRIEVAL.md) returns can land on the passage that was cited rather than
near it. `?lines=L9-L13` marks that passage; `#cited` scrolls to it.

Provenance and licence are shown for the title being read, which
[`CONTENT_PACKS.md`](CONTENT_PACKS.md) requires the manifest to record. The upstream address
is shown as text and never as a link: on a hub with no internet, a link to the web is a dead
end dressed up as a way out. The address is still worth printing, because a reader who wants
to check a source can write it down and check it somewhere that has a connection.

## Running it

```sh
make web-ui-serve                      # http://0.0.0.0:8080 over this machine's network
make web-ui-serve PORT=8099 LIBRARY=/library
make web-ui-render PAGE=/library       # one page to stdout, no socket
```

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

## What is not built yet

- Asking a question. It needs the OpenAI-compatible API on the hub, which nothing installs
  yet. The front page deliberately offers no ask box rather than a broken one.
- Choosing Quick, Think or Deep Think, and reader-facing copy for the five admission outcomes
  in [`REQUEST_MODES.md`](REQUEST_MODES.md).
- Playing an answer aloud; there is no speech service on the hub.
- Opening a citation from an answer. The reading view can already be opened at a line span;
  nothing produces the link yet.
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
