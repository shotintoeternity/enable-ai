# Contributing

This project is at the specification stage. There is no code to patch yet, which changes what
help actually looks like.

## What would help most right now

**Tell us where the design is wrong.** The architecture in [`docs/`](docs/) has not survived
contact with hardware. If you have run llama.cpp on a Tesla P40 or an Instinct MI50, indexed
large ZIM archives on a Pi-class device, or operated batman-adv across links that drop, you
know something this project currently does not. Open an issue.

Specific questions we would rather answer before writing code than after:

- Does batman-adv hold up for opportunistic bulk sync between nodes that are frequently
  unreachable, or is that the wrong layer for it?
- What actually breaks first when serving 30–60 concurrent turn-based sessions from a single
  second-hand accelerator?
- Which e-ink devices are realistically re-flashable in quantity on the used market, and which
  are more trouble than they are worth?

**Deployment context.** If you run a school, clinic, community network, or refugee support
organisation in a place where this would be useful, that is worth more than a code
contribution. The design assumes a partner organisation owns the hardware and chooses the
content, and that assumption needs testing by people who would actually be that partner.

## Ground rules

- **Nothing gets claimed that has not been measured.** If you contribute benchmarks, say what
  hardware, what model, what quantisation, and what you did not test.
- **Upstream first.** If a fix belongs in llama.cpp, Kiwix, Meshtastic or Debian, it goes
  there, not here.
- **No new hardware designs.** This project deliberately builds none. Proposals to design a
  custom device will be declined, however good — that is a different project.

## Licence

Contributions are accepted under the [Apache License 2.0](LICENSE). Content and model weights
carry their own upstream licences, recorded per content pack.
