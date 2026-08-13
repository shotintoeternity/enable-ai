# The machine corpus builds run on

Nothing heavy runs on the development Mac — [`CLAUDE.md`](../CLAUDE.md) opens with why, and the
reason is a disk that filled. This is the machine that work goes to instead: what it is, how it
was sized, what it costs, and the one structural property that makes it worth having.

## The volume outlives the instance

A corpus takes hours to fetch and costs $0.08 per GB-month to keep. An instance costs money
every hour it exists and holds nothing that could not be rebuilt in minutes. So they are two
resources with two lifetimes, and the tooling enforces the split rather than asking anyone to
remember it: [`scripts/aws_build_machine.sh`](../scripts/aws_build_machine.sh) has a
`terminate` that never touches the volume and a `destroy-volume` that is a separate word, asks
for the volume id typed back, and is called by nothing.

```sh
scripts/aws_build_machine.sh create-volume   # once
scripts/aws_build_machine.sh launch          # per build session
scripts/aws_build_machine.sh prepare         # mount, toolchain
scripts/aws_build_machine.sh verify          # push the working tree, run the suite
scripts/aws_build_machine.sh terminate       # the volume stays
```

`prepare` makes a filesystem only on a blank volume and reports the existing one otherwise.
That guard matters more than it looks: a `prepare` that reformatted would be the one bug in
this design with no recovery, because the thing it would destroy is the thing the design exists
to keep.

## The size, and the arithmetic behind it

**200 GB.** Every line is measured or derived from something measured:

| | |
|---|---:|
| Project Gutenberg plain text, from the filelist every mirror publishes | 30.4 GB |
| Normalised text and FTS5 index built over it, at the measured 1.75× | 53.4 GB |
| Model shelf: the three `MODEL_TIERS` at Q4_K_M is 8.8 GiB; with the Q3/Q5/Q6 variants [`ARCHITECTURE.md`](ARCHITECTURE.md) allows for | 25 GB |
| OS image artifacts, update bundles, room for two or three builds | 20 GB |
| Piper voices, the 29 MB catalogue, measurement outputs | 2 GB |
| **Subtotal** | **131 GB** |
| Filesystem overhead and working slack | 69 GB |
| **Provisioned** | **200 GB** (196 GB usable, measured) |

The model is not what sizes this disk, and saying so is the point of the row above it.
[`ARCHITECTURE.md`](ARCHITECTURE.md) puts it plainly — *the library, not the model, sets
storage* — and the arithmetic agrees: every model this project has decided to run, in every
quantisation it would consider, is 25 GB against 84 GB of one archive. The largest tier
`select.py` will choose is 5.0 GiB of weights.

**Why not larger.** The encyclopaedia decision is still open — a Kiwix ZIM or a writable
MediaWiki — and an English Wikipedia ZIM is tens of gigabytes, so a box provisioned for it
today would be paying for a decision nobody has made. gp3 volumes grow online:

```sh
aws ec2 modify-volume --volume-id vol-… --size 400   # then resize2fs on the mounted filesystem
```

The growth is live and needs no downtime; **shrinking is not possible at all**, which is the
asymmetry that argues for the smaller honest number now. Guessing high costs $8/month per
100 GB forever, and guessing low costs one command.

**Why the fetch cannot silently outgrow it.**
[`fetch_gutenberg_mirror.py`](../scripts/fetch_gutenberg_mirror.py) refuses to start a fetch
that will not fit, counting what is already on the volume as well as what is being asked for.
The disk that filled on 11 August 2026 is the reason both that guard and this document exist.

## The instance, and why it is not the one the task list assumed

`m7g.xlarge` — 4 vCPU, 16 GiB, arm64, Debian 12.

The task list said *memory matters more than cores*, and the evidence for that is thinner than
it looked. What is measured is the serving side: 69 MB resident to search 2.83 million chunks.
The build's own peak memory has never been measured — it writes with `journal_mode = OFF` and
periodic commits, so it is expected to be modest, but expected is not measured and this document
will not claim it. 16 GiB is therefore chosen for `debootstrap` and qemu image builds, which do
want the room, and comes bundled with the cores anyway.

What actually bites is a **burstable** instance. A `t4g` running a multi-hour build exhausts
its CPU credits partway through and finishes at a fraction of the speed it started at — which
would not fail, it would just quietly produce a bad measurement of how long a build takes. That
is why this is a fixed-performance type. arm64 keeps the builder the same architecture as the
hub images it produces.

The two existing `t4g.nano` instances are unrelated to this and remain too small: 0.5 GiB of
RAM and 8 GiB root volumes.

## What it costs

Prices queried from the AWS pricing API for `us-east-1`, 11 August 2026:

| | |
|---|---:|
| 200 GB gp3, standing, whether or not anything is running | **USD 16.00 / month** |
| `m7g.xlarge`, while it exists | USD 0.1632 / hour |
| A full-archive fetch, pack and index — roughly 8 hours | **about USD 1.31** |

The instance is the cheap part, which is the whole argument for terminating it between
sessions rather than leaving it up: a month of idle `m7g.xlarge` is USD 119, and a month of
idle volume is USD 16 with the library still on it.

## What is deliberately not here

- **A GPU.** Renting a datacentre accelerator says nothing about a second-hand P40, which is
  what [`TOBUY.md`](../TOBUY.md) exists to buy and what the WP2 rows need.
- **Anything long-lived except the volume.** The key pair, security group and instance are
  disposable; the security group admits ssh from one address rather than from the internet.
- **The hub's own services.** This machine builds a library; it does not pretend to be a hub.

## Proof that the volume survives

[`measurements/wp1-build-machine/`](../measurements/wp1-build-machine/) records the run:
a marker written on one instance, the instance terminated, a second instance launched and the
same file read back with the same hash — not argued from the `DeleteOnTermination` flag.

## Bringing one up without rebuilding the toolchain

Two things on this machine take real time to make and no time to keep: a compiled `llama.cpp`,
and a 2.5 GB model file. Both now live on the volume rather than in an instance's home
directory, so terminating the machine costs neither of them:

```
/library/llama.cpp/build/bin/llama-server   built once, on the arm64 it runs on
/library/models/Qwen3-4B-Q4_K_M.gguf        2.5 GB, downloaded once
```

That is most of "easy next time" already, and it is a better place for weights than any image
layer.

### The image

[`docker/Dockerfile`](../docker/Dockerfile) carries what is slow to build and nothing that is
big to store: `llama.cpp` compiled at the pinned commit the benchmarks were taken against,
Python, and this package. **178 MB.** The library and the weights are mounts, never layers —
a 38.85 GB pack does not belong in an image, and on a development Mac a corpus written into a
container's writable layer is a corpus written onto the Mac's disk, which is the failure
[`CLAUDE.md`](../CLAUDE.md) exists because of.

```sh
docker build -f docker/Dockerfile -t enable-ai:local .          # on the build machine, arm64
LIBRARY=/library docker compose -f docker/docker-compose.yml up
```

Two services from one image. `web` serves the reader interface and `model` serves the
OpenAI-compatible API; they are separate because they fail separately, and a hub serving its
library with no model attached is a designed state rather than an outage — the page says so.
The image carries no development dependencies, pytest included, because the package declares
no runtime dependencies and the image keeps that promise; the suite runs in CI's
`python:3.9-slim` container instead.

**Measured on the build machine**, image built and run there: the containerised interface
serves the whole 59,585-title archive, front page in 0.57 s and a question answered with
citations in 0.26 s.

### The declared version, and the hazard in it

[`terraform/`](../terraform/) declares the same machine. Read the top of
[`main.tf`](../terraform/main.tf) before running it, because Terraform is hostile to the design
of this page by default: **`terraform destroy` destroys everything in state**, and if the
volume holding the archive were a `resource` there, one command in the wrong directory would
delete the library with a plan output that looks routine.

So the volume is a `data` source. Terraform reads it, attaches an instance to it, and has no
verb that can remove it. `terraform destroy` here does what
`aws_build_machine.sh terminate` does: it takes the machine away and leaves the library. This
is checked rather than asserted — `terraform plan` against the real account resolves
`vol-0e6ef9e4df05d279e (200 GB, us-east-1a)` and reports:

```
Plan: 3 to add, 0 to change, 0 to destroy.
```

The three are the instance, its security group and the attachment. Creating the volume stays
in the script, as a thing somebody types on purpose.

**The configuration has been validated and planned, and never applied.** The instance it would
create already exists, made by the script, and a `terraform apply` would build a second one
beside it. Creating paid resources is the owner's call. Until someone has applied it and said
so here, the script is the path that has been used and this is the path that has been checked.
