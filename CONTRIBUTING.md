# Contributing

This project is mostly specification, with local proof slices under it. Design review is still
worth more than a patch, which changes what help actually looks like.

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

## Checks that run on every change

Six checks run on every push and pull request: the same commands the `Makefile` runs, plus a
no-dependencies install check that has no `make` equivalent.

| Check | What it proves |
|---|---|
| Byte-compile | Everything in `tools/`, `tests/` and `scripts/` compiles, including the scripts no test imports |
| Tests on Python 3.11 | The suite passes on the development version |
| Tests on Python 3.9 | It also passes on the oldest Python a stable Debian ships, which is what a hub image is built on |
| No runtime dependencies | The package installs and its CLI runs with nothing else present — if an import creeps in, it shows up here rather than on a hub with no connectivity |
| No external origins | Nothing the hub serves would be fetched from the internet — no CDN, no web font, no remote form target |
| Fixture matrix | The selector still reaches a decision for every supported machine |

Before opening a pull request:

```sh
make lint
make test
```

To run a step in the same container image the pipeline uses, pipe the tree in rather than
mounting it:

```sh
tar -cf - . | docker run --rm -i python:3.9-slim \
  sh -c 'mkdir /src && cd /src && tar -xf - && pip install --quiet -e ".[dev]" && pytest'
```

The pipeline is defined twice, in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) and in
[`.woodpecker.yml`](.woodpecker.yml). Actions is the copy that runs, because the repository is
already hosted on GitHub. Woodpecker is the portable copy: it runs on Codeberg's instance and
on any self-hosted one, so a fork does not inherit a dependency on this repository staying
where it is. The two must be changed together.

**Both are verified locally; neither has produced a hosted run yet.** All six steps pass in
the container images above, and both configuration files pass their own linters. The Actions
workflow will first run when this work is pushed.

## Ground rules

- **Nothing gets claimed that has not been measured.** If you contribute benchmarks, say what
  hardware, what model, what quantisation, and what you did not test.
  This applies to published numbers; an ordinary change does not need a measurement record.
- **Upstream first.** If a fix belongs in llama.cpp, Kiwix, Meshtastic or Debian, it goes
  there, not here.
- **No new hardware designs.** This project deliberately builds none. Proposals to design a
  custom device will be declined, however good — that is a different project.

## Licence

Contributions are accepted under the [Apache License 2.0](LICENSE). Content and model weights
carry their own upstream licences, recorded per content pack.
