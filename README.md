# The Village Well

**We help the developing world connect to the information they care about.**

The Village Well is a small computer that brings open source AI, books, music, videos, and chat
to remote communities. It works without the Internet, because the places that need this
knowledge the most are usually the last to get connected.

Website: [villagewellproject.org](https://villagewellproject.org)

> **Status: early.** The software runs, and has been tested on cloud servers. It has not yet
> been run on a Raspberry Pi, an old PC, or a graphics card, and no box is in use in a
> community. [What has been tested](#what-has-been-tested) has the details.

## What it does

Everything runs on the box itself.

- **Talk or type in your local language.** Ask a question and the AI answers, with links to the
  books it used so the answer can be checked. The interface comes in 58 languages.
- **Any device can join.** The box is designed to broadcast its own Wi-Fi. Phones, laptops, and
  e-readers can open the Village Well in a browser, and you don't need to install an app or make
  an account.
- **A library of books, films, and music.** The full build holds 59,585 books from Project
  Gutenberg, all searchable.
- **Share files.** Photos, recordings, videos, PDFs, and text, up to 25 MB each. Everyone
  connected can see everything that's shared.
- **Chat.** One shared room, typed or spoken, for everyone on the box.
- **An AI model that fits the hardware.** On first start the box looks for a graphics card,
  falls back to the processor, and picks a model sized to the memory it finds.

## Hardware

A box can be a Raspberry Pi 5, an old laptop, or an office PC. It runs on Linux, which is free
to install on most PCs that came with Windows. Windows, Mac, and Linux computers can all
connect to it.

| | |
|---|---|
| **Recommended processor** | 64-bit ARM, or Intel or AMD with AVX2 (most PCs since about 2015) |
| **Memory** | 4 GB minimum, 8 GB recommended, 32 GB for the largest model |
| **Graphics card** | Optional: NVIDIA GTX 900 series or newer, with at least 4 GB |
| **Parts** | USD 180 to 600 |
| **Power** | 15 to 25 W for the smallest box, from a 100 W solar panel |

These are design figures. [`docs/HARDWARE.md`](docs/HARDWARE.md) has the full list, including
AMD and Intel cards, which are untested.

### Which model runs on what

`villagewell-detect` makes this choice, and prints why it rejected each alternative.

| Model | Without a graphics card | With one |
|---|---|---|
| Qwen3 1.7B | 4 GB of memory | not needed |
| Qwen3 4B | 8 GB | 4 GB card |
| Qwen3 8B | not offered: too slow | 8 GB card |
| Gemma 4 26B-A4B | 32 GB | 24 GB card |

All are 4-bit GGUF files run by [llama.cpp](https://github.com/ggml-org/llama.cpp).

## Try it

You need Python 3.9 or newer and `make`. The Python code has no runtime dependencies.

```sh
git clone https://github.com/shotintoeternity/villagewell.git
cd villagewell
make detect          # which model this computer would run
make content-demo    # index the small sample library
make web-ui-serve    # open http://localhost:8080
```

This serves the sample library to your local network. With no model attached, questions return
matching passages instead of a written answer. To add one, start `llama-server` and pass its
address:

```sh
PYTHONPATH=tools python3 -m villagewell_web.cli serve \
  --library-root examples/content-packs --port 8080 \
  --model-endpoint http://127.0.0.1:8081
```

## Build a box

On a machine running Debian 12, from a checkout of this repository, with Internet access:

```sh
sudo COUNTRY=PH scripts/setup_box.sh       # web page, Wi-Fi, firewall; use your country code
sudo scripts/box_install_voice.sh          # speech recognition and spoken answers
```

The books and the model are added separately: see
[`docs/CONTENT_PACKS.md`](docs/CONTENT_PACKS.md) for the library, then set `--model-endpoint` in
`/etc/village-well/web.env`. **The Wi-Fi part of the setup script has never been run**, because
we haven't yet had a machine with a radio to try it on. If you try it, please
[tell us what happened](https://github.com/shotintoeternity/villagewell/issues).

## How it works

```
phone, laptop, e-reader ──Wi-Fi──▶ web interface (Python, no dependencies)
                                     ├── library search   SQLite FTS5
                                     ├── AI answers       llama.cpp
                                     ├── speech to text   whisper.cpp
                                     ├── text to speech   Piper
                                     └── files and chat   kept on the box
```

- **Answers come from the library.** The box searches its books first and gives the passages to
  the model, so a reader can open the source.
- **Pages are built on the box** and work without JavaScript. Nothing loads from another
  server, and an automated check enforces that.
- **The microphone needs HTTPS**, because browsers require it. Each box needs a certificate that
  is renewed from time to time, even offline.
  [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md#serving-over-https) explains how.
- **No accounts and no tracking.** Files and chat are visible to everyone on the box. There are
  no private messages.

| Path | Contents |
|---|---|
| [`tools/villagewell_web`](tools/villagewell_web) | The interface: questions, library, files, and chat |
| [`tools/villagewell_detect`](tools/villagewell_detect) | Hardware detection and model choice |
| [`tools/villagewell_content`](tools/villagewell_content) | Indexing, search, and citations |
| [`content-packs/`](content-packs) | Which books, films, and music go on a box |
| [`scripts/`](scripts) | Setup, library builds, and checks |
| [`site/`](site) | The public website |
| [`docs/`](docs) | Design documents, starting with [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) |

The project was called Enable AI until December 2026. Some file formats, older documents, and the
parked disk image still use that name.

## What has been tested

| | |
|---|---|
| **Search** | A passage found in 0.022 s across all 59,585 books, on a 4-core ARM cloud server |
| **AI answers** | Gemma 4 26B wrote 17 to 19 tokens a second on 4 ARM cores. A box will be slower: the server's memory is several times faster |
| **Speech recognition** | English, French, and Arabic heard correctly, in about 4 s for a 3 s question. Those recordings were computer-generated |
| **Spoken answers** | English only |
| **On a phone** | Tried once on an iPhone, connected over the Internet and not the box's own Wi-Fi |
| **Chat** | Tested in a desktop browser with a simulated microphone, not yet on a phone |
| **Translations** | Not yet reviewed by native speakers |

More numbers, and how they were taken, are in [`docs/MEASUREMENTS.md`](docs/MEASUREMENTS.md) and
[`measurements/`](measurements).

### Parked work

These parts exist in the repository, but nobody is working on them now:

- **A ready-made disk image** with signed USB updates and automatic rollback, built by
  [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py). The last build,
  `dist/enable-ai-hub-os-2026.08.11-arm64.img` (SHA-256
  `c8762986ef4422a0b34c09aee463ca090020a4c14606f5dd555cee307c13ba88`), boots in an emulator and
  is not available to download. See [`docs/OS_IMAGE.md`](docs/OS_IMAGE.md).
- **Mesh networking between boxes**, over Wi-Fi and LoRa radio. `make data-sync-demo` and
  `make lora-text-demo` show it on one computer. See [`docs/SYNC.md`](docs/SYNC.md).
- **A terminal client** that queues questions while offline. See [`docs/CLIENT.md`](docs/CLIENT.md).

## Our 2019 pilot in the Philippines

In 2019, Mesh Networking and our local partner, Social Light, deployed mesh routers at Nueva
Ecija University of Science and Technology (NEUST), in the university's library and computer
science department. We ran a one-year pilot and donated the equipment, along with Kindles.

The routers shipped with Information OS, software designed for many of the same goals as the
Village Well Project, but without AI and other features we've recently added.

## Get involved

**Run one of the first boxes.** We're looking for schools, clinics, and libraries. You own the
hardware and choose the books, and there's no subscription.
[Join as a founding partner](https://villagewellproject.org), or read the
[partner brief](PARTNER_BRIEF.md) or [funding brief](FUNDING_BRIEF.md).

**Help with the code.** The most useful things right now are trying it on real hardware and
checking a translation in a language you speak. See [`CONTRIBUTING.md`](CONTRIBUTING.md) and the
[task list](TASKS.md). Before sending a change:

```sh
make lint
make test
```

## Our Team

The Village Well was founded by Kevin Carter, an AI and cloud infrastructure leader with 20
years of experience. He was a Senior Security Consultant at Amazon Web Services and an Expert
Security Architecture Consultant at Nike. Before that, he was the founder and CEO of Mesh
Networking. [More about Kevin](https://villagewellproject.org/#about).

## License

Our code and documentation are under the [Apache License 2.0](LICENSE). AI models, books, films,
music, and the website's photographs keep their own licenses: see
[`docs/LICENSING.md`](docs/LICENSING.md) and the
[photo credits](https://villagewellproject.org/credits).

Built on [llama.cpp](https://github.com/ggml-org/llama.cpp),
[whisper.cpp](https://github.com/ggml-org/whisper.cpp),
[Piper](https://github.com/OHF-Voice/piper1-gpl), [Debian](https://www.debian.org), and
[Project Gutenberg](https://www.gutenberg.org).
