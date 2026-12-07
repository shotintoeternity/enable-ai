# Working on this repository

## Nothing heavy runs on the local machine

**Downloads, corpus builds, index builds and long-running servers run on a VM, never on the
development Mac.** The working directory being local is not permission to compute in it.

This is a rule because it was broken. On 11 August 2026 a Project Gutenberg fetch put 7.4 GB of
text and ~7 GB of packs and indexes into `.build/` on the Mac, whose disk was already 87% full.
It took the machine to 993 MB free and a SQLite index build failed with *"database or disk is
full"*. All of it had to be deleted.

Before starting any fetch or build, decide where it runs and check the destination has room.
For the Gutenberg corpus that is the text plus roughly **1.75×** for normalised text and index.

**Colima is not the answer.** The local Colima VM runs Docker and the Python 3.9 CI checks, and
that is all it is for. Its disk image lives on the Mac's filesystem, so writing a corpus
"inside the VM" still fills the Mac's disk.

What may run locally: `make test`, `make lint`, the external-origin check, and the small
fixture demos. Everything else goes to the VM.

## The VM

**It exists.** `vol-0e6ef9e4df05d279e` — 200 GB of gp3 in `us-east-1a`, ext4, holding the
library between builds for USD 16 a month. There is no instance attached most of the time, and
that is the design: keep the storage, terminate the compute.

```sh
scripts/aws_build_machine.sh launch && scripts/aws_build_machine.sh prepare   # ~2 minutes
scripts/aws_build_machine.sh verify                                           # tree over, suite run
scripts/aws_build_machine.sh terminate                                        # volume stays
```

Sizing, cost and reasoning are in [`docs/BUILD_MACHINE.md`](docs/BUILD_MACHINE.md); the
provisioning run is in [`measurements/wp1-build-machine/`](measurements/wp1-build-machine/).
An instance costs USD 0.1632 an hour and holds nothing worth keeping, so **terminate it when the
build is done** rather than leaving it up between sessions. Growing the volume is one online
command; shrinking it is impossible, and `destroy-volume` deletes the library.

Creating further paid resources is still **the owner's call**, not something to do unasked.
Read-only inspection of the account is free and fine.

Two `t4g.nano` instances (`i-08106835cc5495abc`, `i-06149a1a52a126f0c`) are unrelated to this
and too small for it anyway: 0.5 GiB RAM, 8 GiB root volumes, and their `zztmmo-test-key`
private key is not on the Mac. They are still running and nothing here uses them.

## What this project values

**Scope is five things** — language identification, a model sized to the hardware, books, films
and music, file upload, and an interface for people new to phones. Everything else is parked;
the list is at the top of [`TASKS.md`](TASKS.md). Do not extend parked work unasked.

**Keep changes light.** The owner asked for less ceremony on 7 December 2026:

- Short commit messages and short notes. No essay per change.
- A measurement record is needed only for a number that goes to a funder, a partner or the
  README. When one is made, it still names the machine and whether the hardware was real.
- Do not add a guard script, a capture plan or a test that pins the wording of a document
  unless asked.
- Do not claim something works that has not been run. That rule is unchanged.

The remaining ground rules are in [`CONTRIBUTING.md`](CONTRIBUTING.md).

Before a pull request:

```sh
make lint
make test
```
