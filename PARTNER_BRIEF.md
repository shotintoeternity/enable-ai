# Partner Brief

Status as of 9 August 2026: outward-facing summary for organizations who would own and run a
hub. That means schools, clinics, libraries, community networks, refugee support groups, and
the NGOs working with them.

No site is running one yet. This describes what a hub does and what owning one involves, so an
organization can decide whether to be among the first. Anything not yet proven is marked as
such rather than described in the future tense.

## What A Hub Gives A Site

A single box, roughly the size of a thick book, sitting on a shelf with power and no internet
connection. It provides:

- **An AI assistant that works offline.** Tutoring, translation, summarizing, explaining, and
  help with writing and coding. It runs entirely on the box. Nothing is sent anywhere.
- **A library people can read.** Books, courses, reference works and encyclopedia archives,
  held locally and searchable.
- **Answers that cite the library.** When the assistant answers, it points at the document on
  the hub it drew from, so a reader can open the source and check it. When it has no source for
  a question, it says so rather than inventing an answer.
- **Messaging where there is no network.** Short text can cross a LoRa radio link to a device
  with no Wi-Fi at all, queued while offline and delivered when a link appears.
- **Access from devices people already have.** Ordinary Android phones, laptops too slow for a
  modern browser, and e-readers. No special device is required.

A Hub A serves roughly 5 to 15 people at once. A Hub B serves 30 to 60, or one classroom at
speed.

## What The Partner Organization Owns And Decides

This is the part that distinguishes the project, so it is stated plainly.

**You own the hardware outright.** Not leased, not loaned, not remotely managed. The design
contains no remote fleet management, by decision.

**You choose the library.** Content arrives as packs that you select, add to, and remove. The
relevant curriculum, language and subject matter is your decision, not ours.

**You own the data, because it never leaves.** Conversations stay on the hub. There are no
accounts, no telemetry, and no server for a subpoena or a breach to reach.

**You can build the next one.** The build instructions, parts lists and software are public and
Apache 2.0 licensed. A partner technician who can follow documentation should be able to
assemble a second hub without contacting us. Making that reliably true is a tracked work
package, and it is not finished yet.

## What A Site Needs To Provide

- Power. 15 to 25 W continuous for the entry tier, which a 100 W solar panel and a 12 V battery
  can supply where mains power is unreliable.
- A place to put it. Indoors, ventilated, physically secure. The hub is the site's library and
  should be treated like one.
- One person who will look after it. Not an engineer. Someone willing to learn to power it down
  safely, apply an update from a USB stick, and say what has stopped working.
- A decision about content. Someone who knows what the community needs to read.

## What It Costs

| | |
|---|---|
| Hardware, entry tier | USD 180 to 320 in parts |
| Hardware, classroom tier | USD 250 to 600 in parts, largely second-hand |
| Recurring cost | None. No subscription, no per-seat fee, no account |
| Client devices | Phones and laptops people already own, at no marginal cost |

Hubs are built from retired office hardware and second-hand accelerators, which is why the cost
is what it is. Full detail is in [`docs/HARDWARE.md`](docs/HARDWARE.md).

## What It Does Not Do

Trust here depends on being clear about limits.

- It is not the internet. It holds the library that was put on it, and nothing else.
- It is not a teacher. It is a tool a teacher or learner uses. Nobody involved thinks it
  replaces instruction.
- The model can still be wrong. It is a small model. Citations exist precisely so answers can be
  checked against a real source rather than trusted.
- There is no content filter today. Choosing the library is currently the main control a site
  has over what the assistant draws on. An organization working with children should know that
  before deploying, and should say so if filtering is a requirement.
- It has not been deployed anywhere yet. Everything above is built and tested, but no site has
  run one in daily use.

## What Being A First Partner Involves

An early deployment is a collaboration, not a delivery. It means working through installation
with us, and having the resulting documentation corrected by what actually goes wrong at the
site. It means telling us what breaks. A hub that fails in a way we cannot diagnose from the
field is the single most important thing to learn about early. Partners are credited or
anonymous, whichever they prefer.

In return, a first partner gets direct access to the people building it, help with hardware, and
genuine influence over what gets built next. At this stage the design is still being corrected
by contact with reality, and it has been corrected four times already.

## If This Project Stops Existing

That is the scenario the design is built around, and it is the reason for several decisions that
otherwise look inconvenient.

Everything first-party is Apache 2.0. The build is documented so a third party can reproduce it.
There is no server to shut down, no account system to expire, and no license to revoke. A hub
that is paid for is paid for, and it keeps working whether or not anyone involved in building it
is still around.

That is also how the project measures itself: hubs still operational at 24 months without our
involvement, and partner technicians able to build the next hub themselves.

## Where To Start

The design is in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), the hardware in
[`docs/HARDWARE.md`](docs/HARDWARE.md), and the current state of the work in
[`TASKS.md`](TASKS.md). What we would rather hear about first is deployment context: what a site
needs, what its connectivity and power actually look like, and what would make this useless. See
[`CONTRIBUTING.md`](CONTRIBUTING.md).
